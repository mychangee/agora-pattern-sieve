from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn, TimeElapsedColumn
from rich.table import Table

from . import __version__
from .config import ConfigError, config_hash, load_config
from .models import ModelError, fetch_models, model_status, verify_models
from .mover import execute_moves, plan_moves, unique_batch_dir
from .pipeline import run_pipeline
from .errors import ServiceError
from .prompt_analysis import PromptAnalysisError
from .service_apply import ApplyRequest, ApplyUndoRequest, apply_report, apply_undo
from .service_common import ServiceError as _ServiceError  # noqa: F401
from .service_eval import EvalRequest, run_eval
from .service_doctor import DoctorRequest, run_doctor
from .service_models import (
    ModelsFetchRequest,
    ModelsRequest,
    fetch_models_service,
    list_models_service,
    verify_models_service,
)
from .service_prompt import (
    CompareRequest,
    PromptReportRequest,
    PromptVariantsRequest,
    run_compare,
    run_prompt_report,
    run_prompt_variants,
)
from .service_scan import ScanRequest, run_scan
from .workspace import OperationLock
from .service_triage import (
    CollectRequest,
    ExportLabelsRequest,
    ExportValidationRequest,
    MigrateRequest,
    TriageImportLabelsRequest,
    TriageImportRequest,
    TriageMoveRequest,
    VerifyValidationRequest,
    collect_service,
    export_labels,
    export_validation_service,
    list_actions,
    migrate_annotation_service,
    move_service,
    triage_import,
    triage_import_labels,
    undo_service,
    verify_validation_service,
)
from .report import summary_counts, write_report
from .triage import (
    TriageError,
    TriageStore,
    collect_candidates,
    collect_commit,
    collect_undo,
    export_validation,
    import_report_to_triage,
    import_source_buckets,
    verify_validation_version,
)
from .triage_server import create_server

app = typer.Typer(help="按多个维度筛选 SD1.5 生成的图片。", no_args_is_help=True)
models_app = typer.Typer(help="下载、查看与校验可选 ML / OCR 模型。")
app.add_typer(models_app, name="models")
triage_app = typer.Typer(help="标注与审阅工作台（本地 Web + CLI）。")
app.add_typer(triage_app, name="triage")


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(__version__)
        raise typer.Exit()


@app.callback()
def main_callback(
    version: bool = typer.Option(
        False, "--version", callback=_version_callback, is_eager=True, help="显示版本号。"
    ),
) -> None:
    pass


@app.command("scan")
def scan_command(
    root: Path = typer.Argument(..., help="要扫描的图片目录。"),
    out: Path = typer.Option(Path("sieve-out"), "-o", "--out", help="报告输出目录。"),
    config: Optional[Path] = typer.Option(None, "--config", help="TOML 覆盖配置。"),
    only_failed: bool = typer.Option(False, "--only-failed", help="报告只包含 reject 与 review。"),
    print_config: bool = typer.Option(False, "--print-config", help="打印合并后的配置与哈希，不写报告。"),
    quiet: bool = typer.Option(False, "--quiet", help="不打印汇总表。"),
    cache_dir: Optional[Path] = typer.Option(None, "--cache-dir", help="扫描缓存目录。"),
    no_cache: bool = typer.Option(False, "--no-cache", help="禁用扫描缓存读写。"),
    refresh: bool = typer.Option(False, "--refresh", help="忽略旧缓存并写入新结果。"),
    cache_max_mb: int = typer.Option(512, "--cache-max-mb", help="缓存目录上限（MB）。"),
) -> None:
    request = ScanRequest(
        root=Path(root),
        out=Path(out),
        config=Path(config) if config else None,
        only_failed=only_failed,
        print_config=print_config,
        quiet=quiet,
        cache_dir=Path(cache_dir) if cache_dir else None,
        no_cache=no_cache,
        refresh=refresh,
        cache_max_mb=cache_max_mb,
    )
    console = Console()

    def _progress_callback():
        if quiet:
            return None
        if console.is_terminal:
            progress_ctx = Progress(
                TextColumn("{task.description}"),
                BarColumn(),
                MofNCompleteColumn(),
                TimeElapsedColumn(),
                console=console,
                transient=True,
            )
            progress_ctx.start()
            task = progress_ctx.add_task("扫描", total=None)

            def callback(done: int, total: int, label: str) -> None:
                description = "扫描 " + (label[:48] if label else "")
                progress_ctx.update(task, completed=done, total=total or None, description=description)

            def close() -> None:
                progress_ctx.stop()

            return callback, close
        last = [-1]

        def plain_callback(done: int, total: int, label: str) -> None:
            percent = int(done * 100 / total) if total else 100
            if percent == 100 or percent >= last[0] + 10:
                last[0] = percent
                typer.echo(f"扫描进度 {done}/{total} ({percent}%) {label}".rstrip())

        return plain_callback, lambda: None

    progress_callback, close_progress = _progress_callback()
    try:
        result = run_scan(request, progress=progress_callback)
    except ServiceError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(exc.exit_code)
    except ModelError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(2)
    finally:
        close_progress()
    if result.get("print_config"):
        typer.echo(
            json.dumps(
                {"config_hash": result["config_hash"], "config": result["config"]},
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    paths = result["reports"]
    if not quiet:
        verdicts = result["verdicts"]
        console.print(
            f"扫描 {result['total']} 张：reject {verdicts['reject']}，"
            f"review {verdicts['review']}，keep {verdicts['keep']}"
        )
        if result["dimensions"]:
            table = Table(title="各维度命中数")
            table.add_column("维度")
            table.add_column("code")
            table.add_column("级别")
            table.add_column("数量", justify="right")
            for row in result["dimensions"]:
                table.add_row(row["dimension"], row["code"], row["level"], str(row["count"]))
            console.print(table)
        if result["suspicious"]:
            top = Table(title="Top 可疑文件")
            top.add_column("文件")
            top.add_column("verdict")
            top.add_column("flags", justify="right")
            for row in result["suspicious"]:
                top.add_row(row["rel_path"], row["verdict"], str(row["flag_count"]))
            console.print(top)
        console.print(f"报告：{paths['json']}  {paths['tsv']}  {paths['html']}")
    else:
        typer.echo(str(paths["json"]))


@app.command("apply")
def apply_command(
    report: Optional[Path] = typer.Argument(None, help="report.json 路径；--undo 时不需要。"),
    dest: Optional[Path] = typer.Option(None, "--dest", help="搬运目标目录；--undo 时不需要。"),
    verdict: str = typer.Option("both", "--verdict", help="both | reject | review"),
    yes: bool = typer.Option(False, "--yes", help="真正执行搬运；默认 dry-run。"),
    undo: Optional[Path] = typer.Option(None, "--undo", help="按 mapping.tsv 回滚搬运。"),
    allow_unverified: bool = typer.Option(False, "--allow-unverified", help="允许回滚无 sha256 的旧 mapping。"),
    allow_partial: bool = typer.Option(False, "--allow-partial", help="允许回滚 mapping.partial.tsv。"),
) -> None:
    try:
        if undo is not None:
            if report is not None or dest is not None:
                raise ServiceError("--undo 不能同时提供 report 或 --dest", code="validation_error")
            result = apply_undo(
                ApplyUndoRequest(mapping=Path(undo), yes=yes, allow_unverified=allow_unverified, allow_partial=allow_partial),
                forbidden_roots=[Path.cwd() / "annotation" / "images"],
            )
        else:
            request = ApplyRequest(report=Path(report) if report else None, dest=Path(dest) if dest else None, verdict=verdict, yes=yes)
            result = apply_report(request)
    except ServiceError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(exc.exit_code)
    if undo is not None:
        if result.get("dry_run"):
            for move in result.get("moves", []):
                typer.echo(f"[dry-run] 回滚 {move['target']} -> {move['source']}")
            typer.echo(f"dry-run：计划回滚 {len(result.get('moves', []))} 张，已完成 {len(result.get('already_done', []))} 张；加 --yes 才执行。")
            return
        typer.echo(f"已回滚 {result.get('moved', 0)} 张，mapping：{result.get('mapping')}，日志：{result.get('undo_log')}")
        return
    for item in result.get("skipped", []):
        if item["reason"] == "drift":
            typer.echo(f"跳过（文件哈希与报告不一致）：{item['source']}", err=True)
        else:
            typer.echo(f"跳过（文件不存在）：{item['source']}", err=True)
    if result.get("dry_run"):
        for move in result.get("moves", []):
            typer.echo(f"[dry-run] {move['source']} -> {move['target']}")
        typer.echo(
            f"dry-run：计划搬运 {len(result.get('moves', []))} 张，跳过 {len(result.get('skipped', []))} 张；加 --yes 才执行。"
        )
        return
    if not result.get("mapping"):
        typer.echo(f"没有需要搬运的文件（跳过 {result.get('skipped', 0)} 张）。")
        return
    typer.echo(f"已搬运 {result.get('moved', 0)} 张到 {result.get('batch_dir')}，mapping：{result['mapping']}")


@app.command("doctor")
def doctor_command(
    root: Path = typer.Option(Path("."), "--root", help="检查的根目录。"),
    config: Optional[Path] = typer.Option(None, "--config", help="可选 TOML 配置。"),
    strict: bool = typer.Option(False, "--strict", help="warn 也返回非零退出码。"),
) -> None:
    try:
        result = run_doctor(DoctorRequest(root=Path(root), config=Path(config) if config else None, strict=strict))
    except ServiceError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(exc.exit_code)
    for check in result["checks"]:
        line = f"[{check['status']}] {check['name']}: {check['message']}"
        if check.get("suggestion"):
            line += f"；建议：{check['suggestion']}"
        typer.echo(line)
    if result["exit_code"]:
        raise typer.Exit(result["exit_code"])


@app.command("eval")
def eval_command(
    reports: list[Path] = typer.Argument(..., help="一个或多个 report.json 路径。"),
    labels: Path = typer.Option(Path("annotation/labels.tsv"), "--labels", help="标签 TSV 路径。"),
    config: Optional[Path] = typer.Option(None, "--config", help="可选 TOML 配置。"),
    splits: Optional[str] = typer.Option(None, "--splits", help="逗号分隔 split 过滤。"),
    min_support: int = typer.Option(5, "--min-support", help="最小样本数。"),
    out: Path = typer.Option(Path("sieve-eval-out"), "-o", "--out", help="输出目录。"),
) -> None:
    request = EvalRequest(
        reports=[Path(path) for path in reports],
        labels=Path(labels),
        config=Path(config) if config else None,
        splits=splits,
        min_support=min_support,
        out=Path(out),
    )
    try:
        result = run_eval(request)
    except ServiceError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(exc.exit_code)
    summary = result["result"]["summary"]
    files = result["files"]
    typer.echo(
        f"评估：good {summary['human_good']}，bad {summary['human_bad']}，review {summary['human_review']}，"
        f"未标注 {summary['human_unlabeled']}；报告：{files['json']}  {files['tsv']}  {files['md']}"
    )


@models_app.command("list")
def models_list_command(
    only: Optional[str] = typer.Option(None, "--only", help="clip | ocr | 模型名 / 前缀"),
    model_dir: Optional[Path] = typer.Option(None, "--model-dir", help="本地模型目录"),
) -> None:
    try:
        result = list_models_service(ModelsRequest(only=only, model_dir=Path(model_dir) if model_dir else None))
    except ServiceError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(exc.exit_code)
    table = Table(title="模型状态")
    table.add_column("模型")
    table.add_column("角色")
    table.add_column("状态")
    table.add_column("大小")
    table.add_column("路径")
    for row in result["models"]:
        size = row.get("size") or 0
        table.add_row(
            str(row["model"]),
            str(row.get("role") or ""),
            str(row["status"]),
            f"{size / 1_000_000:.1f}MB" if size else "",
            str(row.get("path") or ""),
        )
    Console().print(table)


@models_app.command("fetch")
def models_fetch_command(
    only: Optional[str] = typer.Option(None, "--only", help="clip | ocr | 模型名 / 前缀"),
    mirror: Optional[str] = typer.Option(None, "--mirror", help="镜像基址，如 https://hf-mirror.com"),
    model_dir: Optional[Path] = typer.Option(None, "--model-dir", help="从本地模型目录复制"),
    force: bool = typer.Option(False, "--force", help="强制重新获取"),
    quiet: bool = typer.Option(False, "--quiet", help="不打印下载进度"),
) -> None:
    console = Console()
    progress_callback = None
    close_progress = lambda: None
    if not quiet:
        if console.is_terminal:
            progress_ctx = Progress(
                TextColumn("{task.description}"),
                BarColumn(),
                MofNCompleteColumn(),
                TimeElapsedColumn(),
                console=console,
                transient=True,
            )
            progress_ctx.start()
            task = progress_ctx.add_task("获取模型", total=None)

            def callback(done: int, total: int, label: str) -> None:
                description = "模型 " + (label[:48] if label else "")
                progress_ctx.update(task, completed=done, total=total or None, description=description)

            progress_callback = callback
            close_progress = lambda: progress_ctx.stop()
        else:
            last = [-1]

            def plain_callback(done: int, total: int, label: str) -> None:
                percent = int(done * 100 / total) if total else 100
                if percent == 100 or percent >= last[0] + 10:
                    last[0] = percent
                    typer.echo(
                        f"模型进度 {done / 1_000_000:.1f}MB/{total / 1_000_000:.1f}MB ({percent}%) {label}".rstrip()
                    )

            progress_callback = plain_callback
    request = ModelsFetchRequest(
        only=only,
        mirror=mirror,
        model_dir=Path(model_dir) if model_dir else None,
        force=force,
        quiet=quiet,
    )
    try:
        result = fetch_models_service(request, progress=progress_callback)
    except ServiceError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(exc.exit_code)
    except ModelError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(2)
    finally:
        close_progress()
    for filename, status in result["results"].items():
        typer.echo(f"{filename}\t{status}")


@models_app.command("verify")
def models_verify_command(
    only: Optional[str] = typer.Option(None, "--only", help="clip | ocr | 模型名 / 前缀"),
    model_dir: Optional[Path] = typer.Option(None, "--model-dir", help="本地模型目录"),
) -> None:
    try:
        result = verify_models_service(ModelsRequest(only=only, model_dir=Path(model_dir) if model_dir else None))
    except ServiceError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(exc.exit_code)
    if result["errors"]:
        for error in result["errors"]:
            typer.echo(f"校验失败：{error}", err=True)
        raise typer.Exit(result["exit_code"] or 1)
    typer.echo("所有模型校验通过。")


@app.command("collect")
def collect_command(
    report: Optional[Path] = typer.Argument(None, help="report.json 路径；--undo 时不需要。"),
    to: Path = typer.Option(Path("annotation"), "--to", help="annotation 目录。"),
    count: int = typer.Option(30, "--count", min=1),
    strategy: str = typer.Option("boundary", "--strategy", help="boundary | stratified | random"),
    seed: int = typer.Option(42, "--seed"),
    max_per_prompt: int = typer.Option(2, "--max-per-prompt"),
    min_per_verdict: int = typer.Option(2, "--min-per-verdict"),
    max_bytes: Optional[int] = typer.Option(None, "--max-bytes"),
    undo: bool = typer.Option(False, "--undo", help="撤销指定批次（配 --batch 与 --yes）"),
    batch: Optional[str] = typer.Option(None, "--batch"),
    yes: bool = typer.Option(False, "--yes", help="真正复制并追加标签；默认 dry-run"),
) -> None:
    request = CollectRequest(
        report=Path(report) if report else None,
        to=Path(to),
        count=count,
        strategy=strategy,
        seed=seed,
        max_per_prompt=max_per_prompt,
        min_per_verdict=min_per_verdict,
        max_bytes=max_bytes,
        undo=undo,
        batch=batch,
        yes=yes,
    )
    try:
        if undo and not batch:
            typer.echo("错误：--undo 需要 --batch", err=True)
            raise typer.Exit(2)
        if not undo and report is None:
            typer.echo("错误：缺少 report.json 路径", err=True)
            raise typer.Exit(2)
        result = collect_service(request)
    except ServiceError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(exc.exit_code)
    except TriageError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(exc.status if 0 < exc.status < 125 else 2)
    if result.get("dry_run"):
        typer.echo(
            f"候选 {result.get('total_candidates', 0)}，选中 {len(result.get('selected', []))}，"
            f"重复跳过 {result.get('skipped_duplicate', 0)}，警告：{'；'.join(result.get('warnings', [])) or '无'}"
        )
        for item in result.get("selected", []) or result.get("items", []):
            typer.echo(f"  {item.get('filename')} | {item.get('verdict', item.get('bucket', ''))} | {item.get('reason', '')}")
        if not yes:
            typer.echo("dry-run：加 --yes 才复制。")
    else:
        if "batch" in result:
            typer.echo(f"批次 {result['batch']}：复制 {len(result.get('copied', []))} 张，revision {result.get('revision', '')}")
        else:
            typer.echo(f"完成：{result}")


@app.command("prompt-report")
def prompt_report_command(
    reports: list[Path] = typer.Argument(..., help="一个或多个 report.json 路径。"),
    labels: Path = typer.Option(Path("annotation/labels.tsv"), "--labels", help="标签 TSV 路径。"),
    out: Path = typer.Option(Path("sieve-prompt-out"), "-o", "--out", help="输出目录。"),
    min_support: int = typer.Option(5, "--min-support", min=1, help="support 阈值。"),
    splits: Optional[str] = typer.Option(None, "--splits", help="逗号分隔的 split 过滤。"),
) -> None:
    request = PromptReportRequest(
        reports=[Path(path) for path in reports],
        labels=Path(labels),
        out=Path(out),
        min_support=min_support,
        splits=splits,
    )
    try:
        result = run_prompt_report(request)
    except (ServiceError, PromptAnalysisError, TriageError) as exc:
        typer.echo(f"错误：{exc}", err=True)
        code = getattr(exc, "exit_code", 2)
        raise typer.Exit(code if 0 < code < 125 else 2)
    summary = result["summary"]
    baseline = result["baseline"]
    paths = result["files"]
    typer.echo(
        f"标签 {summary['labels_total']}，joined {summary['joined']}，二分类 good {baseline['good']} / bad {baseline['bad']}，"
        f"no_prompt {summary['no_prompt']}，sha_mismatch {summary['sha_mismatch']}，ambig {summary['ambiguous']}"
    )
    typer.echo(f"报告：{paths['json']}  {paths['tsv']}  {paths['md']}")


@app.command("prompt-variants")
def prompt_variants_command(
    prompt_report: Path = typer.Option(..., "--prompt-report", help="prompt-report.json 路径。"),
    out: Path = typer.Option(Path("sieve-variants-out"), "-o", "--out", help="输出目录。"),
    base_prompt: Optional[str] = typer.Option(None, "--base-prompt", help="单条 base prompt。"),
    base_file: Optional[Path] = typer.Option(None, "--base-file", help="每行一条 base prompt 文件。"),
    max_base: int = typer.Option(3, "--max-base", min=1, help="默认从报告中取前几个 good prompt。"),
    overwrite: bool = typer.Option(False, "--overwrite", help="允许覆盖已生成文件。"),
) -> None:
    request = PromptVariantsRequest(
        prompt_report=Path(prompt_report),
        out=Path(out),
        base_prompt=base_prompt,
        base_file=Path(base_file) if base_file else None,
        max_base=max_base,
        overwrite=overwrite,
    )
    try:
        result = run_prompt_variants(request)
    except (ServiceError, PromptAnalysisError, TriageError) as exc:
        typer.echo(f"错误：{exc}", err=True)
        code = getattr(exc, "exit_code", 2)
        raise typer.Exit(code if 0 < code < 125 else 2)
    typer.echo(
        f"变体生成：{result['written']} 写入，{result['skipped']} 跳过，base {result['bases']}；"
        f"manifest：{result['manifest']}"
    )


@app.command("compare")
def compare_command(
    before: Path = typer.Argument(..., help="before report.json。"),
    after: Path = typer.Argument(..., help="after report.json。"),
    before_labels: Optional[Path] = typer.Option(None, "--before-labels", help="before 标签 TSV。"),
    after_labels: Optional[Path] = typer.Option(None, "--after-labels", help="after 标签 TSV。"),
    before_variants: Optional[Path] = typer.Option(None, "--before-variants", help="before variant-map.jsonl。"),
    after_variants: Optional[Path] = typer.Option(None, "--after-variants", help="after variant-map.jsonl。"),
    out: Path = typer.Option(Path("sieve-compare-out"), "-o", "--out", help="输出目录。"),
) -> None:
    request = CompareRequest(
        before=Path(before),
        after=Path(after),
        before_labels=Path(before_labels) if before_labels else None,
        after_labels=Path(after_labels) if after_labels else None,
        before_variants=Path(before_variants) if before_variants else None,
        after_variants=Path(after_variants) if after_variants else None,
        out=Path(out),
    )
    try:
        result = run_compare(request)
    except (ServiceError, PromptAnalysisError, TriageError) as exc:
        typer.echo(f"错误：{exc}", err=True)
        code = getattr(exc, "exit_code", 2)
        raise typer.Exit(code if 0 < code < 125 else 2)
    reports = result["result"]["reports"]
    paths = result["files"]
    typer.echo(
        f"对比：before {reports['before']['total']} 张，after {reports['after']['total']} 张；"
        f"报告：{paths['json']}  {paths['tsv']}  {paths['md']}"
    )


@triage_app.command("serve")
def triage_serve_command(
    root: Path = typer.Argument(Path("annotation"), help="annotation 或普通 triage 工作区。"),
    labels: Optional[Path] = typer.Option(None, "--labels", help="自定义 labels.tsv 路径"),
    port: int = typer.Option(0, "--port", help="端口，0 表示随机"),
    allow_root: list[Path] = typer.Option(None, "--allow-root", help="允许 API 访问的根目录，可重复"),
    thumb_cache_max_mb: float = typer.Option(200.0, "--thumb-cache-max-mb", help="缩略图缓存上限（MB）"),
    sort_root: Optional[Path] = typer.Option(None, "--sort-root", help="独立分拣工作区目录（可为任意允许目录；缺省时非冻结 root 自身可作分拣区）"),
) -> None:
    try:
        server = create_server(
            root,
            labels_path=labels,
            port=port,
            allow_roots=allow_root or None,
            thumb_cache_max_mb=thumb_cache_max_mb,
            sort_root=sort_root,
        )
    except TriageError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(2)
    url = f"http://127.0.0.1:{server.port}/app?token={server.token}"
    typer.echo(f"工作台：{url}")
    typer.echo("按 Ctrl+C 停止。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        typer.echo("已停止。")


@triage_app.command("migrate-annotation")
def triage_migrate_command(
    root: Path = typer.Argument(Path("annotation"), help="annotation 目录。"),
    yes: bool = typer.Option(False, "--yes", help="写入迁移；默认 dry-run。"),
) -> None:
    try:
        result = migrate_annotation_service(Path(root), MigrateRequest(yes=yes))
    except (ServiceError, TriageError) as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(getattr(exc, "exit_code", 2))
    typer.echo(json.dumps(result, ensure_ascii=False, indent=2))


@triage_app.command("import")
def triage_import_command(
    report: Optional[Path] = typer.Argument(None, help="report.json 路径；与 --source-buckets 互斥"),
    workdir: Path = typer.Option(..., "--workdir", help="普通 triage 工作区。"),
    source_buckets: Optional[Path] = typer.Option(None, "--source-buckets", help="旧 待筛选_<timestamp> 桶目录"),
    latest: bool = typer.Option(False, "--latest", help="仅导入最新的旧桶"),
    move: bool = typer.Option(False, "--move", help="移动源文件；默认复制"),
    variant_map: Optional[Path] = typer.Option(None, "--variant-map", help="variant-map.jsonl 模板/映射。"),
    variant_id: Optional[str] = typer.Option(None, "--variant-id", help="强制本批 variant_id。"),
    yes: bool = typer.Option(False, "--yes", help="真正执行；默认 dry-run。"),
) -> None:
    if (report is None) == (source_buckets is None):
        typer.echo("错误：必须且只能提供 REPORT 或 --source-buckets 之一", err=True)
        raise typer.Exit(2)
    request = TriageImportRequest(
        report=Path(report) if report else None,
        source_buckets=Path(source_buckets) if source_buckets else None,
        latest=latest,
        move=move,
        variant_map=Path(variant_map) if variant_map else None,
        variant_id=variant_id,
        yes=yes,
    )
    try:
        result = triage_import(Path(workdir), request, allow_roots=None)
    except (ServiceError, TriageError) as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(getattr(exc, "exit_code", 2))
    if result.get("dry_run"):
        if "source_buckets" in result:
            typer.echo(
                f"dry-run：计划导入 {len(result.get('planned', []))} 张（模式 {result.get('mode')}），"
                f"跳过 {len(result.get('skipped', []))}，警告：{'；'.join(result.get('warnings', [])) or '无'}"
            )
            for item in result.get("planned", []):
                typer.echo(f"  {item['bucket']}/{item['filename']} <- {item['source']} | verdict={item['verdict']}")
            for item in result.get("skipped", []):
                typer.echo(f"  [skip:{item.get('reason', '')}] {item.get('source', '')}")
        else:
            typer.echo(f"dry-run：计划导入 {len(result.get('planned', []))} 张（模式 {result.get('mode')}）；加 --yes 才执行。")
            for item in result.get("planned", []):
                typer.echo(f"  {item['verdict']}/{item['filename']} <- {item['source']}")
        typer.echo("加 --yes 才执行。")
    else:
        typer.echo(
            f"导入 {result.get('imported', 0)} 张（模式 {result.get('mode')}），"
            f"失败 {len(result.get('failed', []) or [])}，revision {result.get('revision', '')}，batch {result.get('batch', '')}"
        )
        for item in result.get("failed", []) or []:
            typer.echo(f"  [failed:{item.get('reason', '')}] {item.get('source', '')}")


@triage_app.command("move")
def triage_move_command(
    root: Path = typer.Argument(..., help="普通 triage 工作区。"),
    to: str = typer.Option(..., "--to", help="keep | review | reject"),
    filenames: list[str] = typer.Argument(..., help="文件名列表"),
    with_label: bool = typer.Option(False, "--with-label", help="同时更新 good/bad/review 标签"),
    yes: bool = typer.Option(False, "--yes", help="真正移动；默认 dry-run。"),
    revision: Optional[str] = typer.Option(None, "--revision", help="If-Match 版本"),
) -> None:
    request = TriageMoveRequest(to=to, filenames=list(filenames), with_label=with_label, yes=yes, revision=revision)
    try:
        result = move_service(Path(root), request, allow_roots=None)
    except (ServiceError, TriageError) as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(getattr(exc, "exit_code", 2))
    if result.get("dry_run"):
        for item in result.get("planned", []):
            typer.echo(f"[dry-run] {item['filename']}: {item['bucket']} -> {to}")
        typer.echo("dry-run：加 --yes 才移动。")
        return
    typer.echo(f"已移动 {result.get('result', {}).get('result', {}).get('moved', 0)} 张到 {to}，revision {result.get('result', {}).get('result', {}).get('revision', '')}")


@triage_app.command("label")
def triage_label_command(
    root: Path = typer.Argument(..., help="annotation 或普通 triage 工作区。"),
    filenames: list[str] = typer.Argument(..., help="文件名列表"),
    label: str = typer.Option(..., "--label", help="good | bad | review | 空字符串"),
    note: Optional[str] = typer.Option(None, "--note"),
    revision: Optional[str] = typer.Option(None, "--revision", help="If-Match 版本"),
) -> None:
    store = TriageStore(root)
    try:
        with OperationLock(Path(root), mode="exclusive", blocking=False):
            result = store.label_items(filenames, label, note=note, expected_revision=revision)
    except (ServiceError, TriageError) as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(getattr(exc, "exit_code", getattr(exc, "status", 2)))
    typer.echo(f"已更新 {len(filenames)} 张，revision {result.get('result', {}).get('revision', '')}")


@triage_app.command("export-labels")
def triage_export_labels_command(
    root: Path = typer.Argument(..., help="annotation 或普通 triage 工作区。"),
    out: Optional[Path] = typer.Option(None, "-o", "--out", help="输出路径；省略则打印到 stdout"),
    bom: bool = typer.Option(False, "--bom", help="输出 UTF-8 BOM（方便 Excel）"),
) -> None:
    try:
        result = export_labels(Path(root), ExportLabelsRequest(out=Path(out) if out else None, bom=bom))
    except (ServiceError, TriageError) as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(getattr(exc, "exit_code", 2))
    if result.get("out"):
        typer.echo(result["out"])
    else:
        typer.echo(result["text"], nl=False)


@triage_app.command("import-labels")
def triage_import_labels_command(
    root: Path = typer.Argument(..., help="annotation 或普通 triage 工作区。"),
    source: Path = typer.Argument(..., help="要导入的 TSV 标签文件。"),
    revision: Optional[str] = typer.Option(None, "--revision", help="If-Match 版本"),
    variant_map: Optional[Path] = typer.Option(None, "--variant-map", help="variant-map.jsonl 模板/映射。"),
    variant_id: Optional[str] = typer.Option(None, "--variant-id", help="强制本批 variant_id。"),
) -> None:
    try:
        result = triage_import_labels(
            Path(root),
            TriageImportLabelsRequest(
                source=Path(source),
                revision=revision,
                variant_map=Path(variant_map) if variant_map else None,
                variant_id=variant_id,
            ),
        )
    except (ServiceError, TriageError) as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(getattr(exc, "exit_code", 2))
    payload = {key: value for key, value in result.items() if key != "exit_code"}
    typer.echo(json.dumps(payload, ensure_ascii=False))


@triage_app.command("undo")
def triage_undo_command(
    root: Path = typer.Argument(..., help="annotation 或普通 triage 工作区。"),
    action_id: Optional[str] = typer.Option(None, "--action", help="只允许撤销最近一次动作 ID"),
) -> None:
    try:
        result = undo_service(Path(root), action_id=action_id, allow_roots=None)
    except (ServiceError, TriageError) as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(getattr(exc, "exit_code", 2))
    typer.echo(json.dumps(result.get("result", {}), ensure_ascii=False))


@triage_app.command("export-validation")
def triage_export_validation_command(
    root: Path = typer.Argument(Path("annotation"), help="annotation 目录。"),
    name: str = typer.Option(..., "--name", help="新验证集版本名"),
    labels: Optional[Path] = typer.Option(None, "--labels", help="源 labels.tsv；默认 ROOT/labels.tsv"),
    splits: Optional[str] = typer.Option(None, "--splits", help="逗号分隔的 split；默认 baseline-161"),
    require_binary: bool = typer.Option(False, "--require-binary", help="只保留 good/bad"),
    copy_images: bool = typer.Option(False, "--copy-images", help="复制图片为独立冻结版本"),
    yes: bool = typer.Option(False, "--yes", help="写入版本目录；默认 dry-run。"),
) -> None:
    request = ExportValidationRequest(
        name=name,
        labels=Path(labels) if labels else None,
        splits=splits,
        require_binary=require_binary,
        copy_images=copy_images,
        yes=yes,
    )
    try:
        result = export_validation_service(Path(root), request, allow_roots=None)
    except (ServiceError, TriageError) as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(getattr(exc, "exit_code", 2))
    payload = {key: value for key, value in result.items() if key != "exit_code"}
    typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))


@triage_app.command("verify-validation")
def triage_verify_validation_command(
    version_dir: Path = typer.Argument(..., help="annotation/versions/<version> 目录。"),
) -> None:
    try:
        result = verify_validation_service(VerifyValidationRequest(version_dir=Path(version_dir)))
    except (ServiceError, TriageError) as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(getattr(exc, "exit_code", 2))
    payload = {key: value for key, value in result.items() if key != "exit_code"}
    typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))


@triage_app.command("conflicts")
def triage_conflicts_command(
    root: Path = typer.Argument(..., help="annotation 或普通 triage 工作区。"),
    action: Optional[str] = typer.Argument(None, help="解决动作（配合 --resolve ID）"),
    show_ignored: bool = typer.Option(False, "--show-ignored", help="包含已忽略冲突"),
    resolve: Optional[str] = typer.Option(None, "--resolve", help="要解决的冲突 ID"),
    resolution: Optional[str] = typer.Option(None, "--resolution", help="解决动作"),
    revision: Optional[str] = typer.Option(None, "--revision", help="If-Match 版本"),
    yes: bool = typer.Option(False, "--yes", help="真正执行解决动作；默认 dry-run。"),
) -> None:
    store = TriageStore(root)
    if resolution and action:
        typer.echo("错误：解决动作只能通过位置参数或 --resolution 提供一次", err=True)
        raise typer.Exit(2)
    resolution = resolution or action
    if resolve or resolution:
        if not resolve or not resolution:
            typer.echo("错误：--resolve 与解决动作必须一起提供", err=True)
            raise typer.Exit(2)
        try:
            with OperationLock(Path(root), mode="exclusive" if yes else "shared", blocking=False):
                result = store.resolve_conflict(
                    resolve,
                    resolution,
                    expected_revision=revision,
                    dry_run=not yes,
                )
        except (ServiceError, TriageError) as exc:
            typer.echo(f"错误：{exc}", err=True)
            raise typer.Exit(getattr(exc, "exit_code", getattr(exc, "status", 2)))
        typer.echo(json.dumps(result, ensure_ascii=False, indent=2))
        return
    typer.echo(json.dumps(store.conflicts(show_ignored=show_ignored), ensure_ascii=False, indent=2))


def main() -> None:
    app()
