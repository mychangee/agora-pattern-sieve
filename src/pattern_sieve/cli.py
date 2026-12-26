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
from .prompt_analysis import (
    PromptAnalysisError,
    build_prompt_report,
    compare_reports,
    write_compare_outputs,
    write_prompt_report_outputs,
)
from .prompt_variants import generate_variants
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
) -> None:
    root = Path(root)
    if not root.is_dir():
        typer.echo(f"错误：扫描目录不存在或不是目录：{root}", err=True)
        raise typer.Exit(2)
    try:
        cfg = load_config(Path(config) if config else None)
    except ConfigError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(2)

    if print_config:
        typer.echo(
            json.dumps(
                {"config_hash": config_hash(cfg), "config": cfg},
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    root_resolved = root.resolve()
    out_resolved = Path(out).resolve()
    if out_resolved == root_resolved or root_resolved in out_resolved.parents:
        typer.echo(f"错误：输出目录不能位于被扫描目录内部：{out}", err=True)
        raise typer.Exit(2)

    console = Console()
    def _run_scan():
        if quiet:
            return run_pipeline(root, cfg)
        if console.is_terminal:
            with Progress(
                TextColumn("{task.description}"),
                BarColumn(),
                MofNCompleteColumn(),
                TimeElapsedColumn(),
                console=console,
                transient=True,
            ) as progress:
                task = progress.add_task("扫描", total=None)

                def callback(done: int, total: int, label: str) -> None:
                    description = "扫描 " + (label[:48] if label else "")
                    progress.update(task, completed=done, total=total or None, description=description)

                return run_pipeline(root, cfg, progress=callback)
        last = [-1]

        def plain_callback(done: int, total: int, label: str) -> None:
            percent = int(done * 100 / total) if total else 100
            if percent == 100 or percent >= last[0] + 10:
                last[0] = percent
                typer.echo(f"扫描进度 {done}/{total} ({percent}%) {label}".rstrip())

        return run_pipeline(root, cfg, progress=plain_callback)

    try:
        records = _run_scan()
    except ModelError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(2)
    all_verdicts, dim_counts = summary_counts(records)
    report_records = [r for r in records if r.verdict != "keep"] if only_failed else records
    paths = write_report(Path(out), report_records, root, cfg)

    if not quiet:
        console.print(
            f"扫描 {len(records)} 张：reject {all_verdicts.get('reject', 0)}，"
            f"review {all_verdicts.get('review', 0)}，keep {all_verdicts.get('keep', 0)}"
        )
        if dim_counts:
            table = Table(title="各维度命中数")
            table.add_column("维度")
            table.add_column("code")
            table.add_column("级别")
            table.add_column("数量", justify="right")
            for (dimension, code, level), count in sorted(dim_counts.items()):
                table.add_row(dimension, code, level, str(count))
            console.print(table)
        suspicious = sorted(
            records,
            key=lambda r: (-sum(len(res.flags) for res in r.results), r.rel_path.as_posix()),
        )[:10]
        if suspicious:
            top = Table(title="Top 可疑文件")
            top.add_column("文件")
            top.add_column("verdict")
            top.add_column("flags", justify="right")
            for record in suspicious:
                top.add_row(
                    record.rel_path.as_posix(),
                    record.verdict,
                    str(sum(len(res.flags) for res in record.results)),
                )
            console.print(top)
        console.print(
            f"报告：{paths['json']}  {paths['tsv']}  {paths['html']}"
        )
    else:
        typer.echo(str(paths["json"]))


@app.command("apply")
def apply_command(
    report: Path = typer.Argument(..., help="report.json 路径。"),
    dest: Path = typer.Option(..., "--dest", help="搬运目标目录。"),
    verdict: str = typer.Option("both", "--verdict", help="both | reject | review"),
    yes: bool = typer.Option(False, "--yes", help="真正执行搬运；默认 dry-run。"),
) -> None:
    report_path = Path(report)
    try:
        payload = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        typer.echo(f"错误：无法读取报告 {report}: {exc}", err=True)
        raise typer.Exit(2)
    if not isinstance(payload, dict) or "images" not in payload:
        typer.echo(f"错误：报告格式不正确：{report}", err=True)
        raise typer.Exit(2)
    if verdict not in ("both", "reject", "review"):
        typer.echo(f"错误：未知 --verdict 值：{verdict}", err=True)
        raise typer.Exit(2)
    dest = Path(dest)
    if dest.exists() and not dest.is_dir():
        typer.echo(f"错误：--dest 不是目录：{dest}", err=True)
        raise typer.Exit(2)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    batch_dir = unique_batch_dir(dest, timestamp)
    moves, skipped = plan_moves(payload, dest, verdict, timestamp)
    for item in skipped:
        if item["reason"] == "drift":
            typer.echo(
                f"跳过（文件哈希与报告不一致）：{item['source']}", err=True
            )
        else:
            typer.echo(f"跳过（文件不存在）：{item['source']}", err=True)

    if not yes:
        for move in moves:
            typer.echo(f"[dry-run] {move['source']} -> {move['target']}")
        typer.echo(f"dry-run：计划搬运 {len(moves)} 张，跳过 {len(skipped)} 张；加 --yes 才执行。")
        return

    mapping = execute_moves(moves, batch_dir)
    if mapping is None:
        typer.echo(f"没有需要搬运的文件（跳过 {len(skipped)} 张）。")
        return
    typer.echo(f"已搬运 {len(moves)} 张到 {batch_dir}，mapping：{mapping}")


@models_app.command("list")
def models_list_command(
    only: Optional[str] = typer.Option(None, "--only", help="clip | ocr | 模型名 / 前缀"),
    model_dir: Optional[Path] = typer.Option(None, "--model-dir", help="本地模型目录"),
) -> None:
    try:
        rows = model_status(only=only, model_dir=str(model_dir) if model_dir else None)
    except ModelError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(2)
    table = Table(title="模型状态")
    table.add_column("模型")
    table.add_column("角色")
    table.add_column("状态")
    table.add_column("大小")
    table.add_column("路径")
    for row in rows:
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
    def _run_fetch():
        if quiet:
            return fetch_models(
                only=only,
                mirror=mirror,
                model_dir=str(model_dir) if model_dir else None,
                force=force,
                quiet=quiet,
            )
        if console.is_terminal:
            with Progress(
                TextColumn("{task.description}"),
                BarColumn(),
                MofNCompleteColumn(),
                TimeElapsedColumn(),
                console=console,
                transient=True,
            ) as progress:
                task = progress.add_task("获取模型", total=None)

                def callback(done: int, total: int, label: str) -> None:
                    description = "模型 " + (label[:48] if label else "")
                    progress.update(task, completed=done, total=total or None, description=description)

                return fetch_models(
                    only=only,
                    mirror=mirror,
                    model_dir=str(model_dir) if model_dir else None,
                    force=force,
                    quiet=quiet,
                    progress=callback,
                )
        last = [-1]

        def plain_callback(done: int, total: int, label: str) -> None:
            percent = int(done * 100 / total) if total else 100
            if percent == 100 or percent >= last[0] + 10:
                last[0] = percent
                typer.echo(
                    f"模型进度 {done / 1_000_000:.1f}MB/{total / 1_000_000:.1f}MB ({percent}%) {label}".rstrip()
                )

        return fetch_models(
            only=only,
            mirror=mirror,
            model_dir=str(model_dir) if model_dir else None,
            force=force,
            quiet=quiet,
            progress=plain_callback,
        )

    try:
        results = _run_fetch()
    except ModelError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(2)
    for filename, status in results.items():
        typer.echo(f"{filename}\t{status}")


@models_app.command("verify")
def models_verify_command(
    only: Optional[str] = typer.Option(None, "--only", help="clip | ocr | 模型名 / 前缀"),
    model_dir: Optional[Path] = typer.Option(None, "--model-dir", help="本地模型目录"),
) -> None:
    try:
        errors = verify_models(only=only, model_dir=str(model_dir) if model_dir else None)
    except ModelError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(2)
    if errors:
        for error in errors:
            typer.echo(f"校验失败：{error}", err=True)
        raise typer.Exit(1)
    typer.echo("所有模型校验通过。")


@app.command("collect")
def collect_command(
    report: Optional[Path] = typer.Argument(None, help="report.json 路径；--undo 时不需要。"),
    to: Path = typer.Option(..., "--to", help="annotation 目录。"),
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
    store = TriageStore(to)
    try:
        if undo:
            if not batch:
                typer.echo("错误：--undo 需要 --batch", err=True)
                raise typer.Exit(2)
            result = collect_undo(store, batch, yes=yes)
        else:
            if report is None:
                typer.echo("错误：缺少 report.json 路径", err=True)
                raise typer.Exit(2)
            result = collect_commit(
                store,
                report,
                count=count,
                strategy=strategy,
                seed=seed,
                max_per_prompt=max_per_prompt,
                min_per_verdict=min_per_verdict,
                max_bytes=max_bytes,
                dry_run=not yes,
            )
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
    try:
        result = build_prompt_report(reports, labels, min_support=min_support, splits=splits)
        paths = write_prompt_report_outputs(result, out)
    except (PromptAnalysisError, TriageError) as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(exc.status if 0 < getattr(exc, "status", 2) < 125 else 2)
    summary = result["summary"]
    baseline = result["baseline"]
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
    try:
        result = generate_variants(
            prompt_report,
            out,
            base_prompt=base_prompt,
            base_file=base_file,
            max_base=max_base,
            overwrite=overwrite,
        )
    except (PromptAnalysisError, TriageError) as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(exc.status if 0 < getattr(exc, "status", 2) < 125 else 2)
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
    out: Path = typer.Option(Path("sieve-compare-out"), "-o", "--out", help="输出目录。"),
) -> None:
    try:
        result = compare_reports(before, after, before_labels=before_labels, after_labels=after_labels)
        paths = write_compare_outputs(result, out)
    except (PromptAnalysisError, TriageError) as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(exc.status if 0 < getattr(exc, "status", 2) < 125 else 2)
    typer.echo(
        f"对比：before {result['reports']['before']['total']} 张，after {result['reports']['after']['total']} 张；"
        f"报告：{paths['json']}  {paths['tsv']}  {paths['md']}"
    )


@triage_app.command("serve")
def triage_serve_command(
    root: Path = typer.Argument(Path("annotation"), help="annotation 或普通 triage 工作区。"),
    labels: Optional[Path] = typer.Option(None, "--labels", help="自定义 labels.tsv 路径"),
    port: int = typer.Option(0, "--port", help="端口，0 表示随机"),
    allow_root: list[Path] = typer.Option(None, "--allow-root", help="允许 API 访问的根目录，可重复"),
    thumb_cache_max_mb: float = typer.Option(200.0, "--thumb-cache-max-mb", help="缩略图缓存上限（MB）"),
) -> None:
    try:
        server = create_server(
            root,
            labels_path=labels,
            port=port,
            allow_roots=allow_root or None,
            thumb_cache_max_mb=thumb_cache_max_mb,
        )
    except TriageError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(2)
    url = f"http://127.0.0.1:{server.port}/?token={server.token}"
    typer.echo(f"审阅工作台：{url}")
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
    store = TriageStore(root)
    try:
        result = store.migrate_annotation(dry_run=not yes)
    except TriageError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(2)
    typer.echo(json.dumps(result, ensure_ascii=False, indent=2))


@triage_app.command("import")
def triage_import_command(
    report: Optional[Path] = typer.Argument(None, help="report.json 路径；与 --source-buckets 互斥"),
    workdir: Path = typer.Option(..., "--workdir", help="普通 triage 工作区。"),
    source_buckets: Optional[Path] = typer.Option(None, "--source-buckets", help="旧 待筛选_<timestamp> 桶目录"),
    latest: bool = typer.Option(False, "--latest", help="仅导入最新的旧桶"),
    move: bool = typer.Option(False, "--move", help="移动源文件；默认复制"),
    yes: bool = typer.Option(False, "--yes", help="真正执行；默认 dry-run。"),
) -> None:
    if (report is None) == (source_buckets is None):
        typer.echo("错误：必须且只能提供 REPORT 或 --source-buckets 之一", err=True)
        raise typer.Exit(2)
    try:
        if source_buckets is not None:
            result = import_source_buckets(
                source_buckets,
                workdir,
                mode="move" if move else "copy",
                dry_run=not yes,
                latest=latest,
            )
        else:
            assert report is not None
            result = import_report_to_triage(report, workdir, mode="move" if move else "copy", dry_run=not yes)
    except TriageError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(exc.status if 0 < exc.status < 125 else 2)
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
    store = TriageStore(root)
    try:
        if not yes:
            table = store.load_labels()
            rows = {row["filename"]: row for row in table.rows}
            for name in filenames:
                if name not in rows:
                    raise TriageError(f"标签表中不存在：{name}", code="unknown_file")
                typer.echo(f"[dry-run] {name}: {store.bucket_of(store.find_image(name, rows[name].get('location','')) or store.root)} -> {to}")
            typer.echo("dry-run：加 --yes 才移动。")
            return
        result = store.move_items(
            filenames,
            to,
            label_mode="label_and_move" if with_label else "move",
            expected_revision=revision,
        )
    except TriageError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(exc.status if 0 < exc.status < 125 else 2)
    typer.echo(f"已移动 {result.get('result', {}).get('moved', 0)} 张到 {to}，revision {result.get('result', {}).get('revision', '')}")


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
        result = store.label_items(filenames, label, note=note, expected_revision=revision)
    except TriageError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(exc.status if 0 < exc.status < 125 else 2)
    typer.echo(f"已更新 {len(filenames)} 张，revision {result.get('result', {}).get('revision', '')}")


@triage_app.command("export-labels")
def triage_export_labels_command(
    root: Path = typer.Argument(..., help="annotation 或普通 triage 工作区。"),
    out: Optional[Path] = typer.Option(None, "-o", "--out", help="输出路径；省略则打印到 stdout"),
    bom: bool = typer.Option(False, "--bom", help="输出 UTF-8 BOM（方便 Excel）"),
) -> None:
    store = TriageStore(root)
    try:
        text = store.export_labels_text(bom=bom)
    except TriageError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(2)
    if out:
        out.write_text(text, encoding="utf-8")
        typer.echo(str(out))
    else:
        typer.echo(text, nl=False)


@triage_app.command("import-labels")
def triage_import_labels_command(
    root: Path = typer.Argument(..., help="annotation 或普通 triage 工作区。"),
    source: Path = typer.Argument(..., help="要导入的 TSV 标签文件。"),
    revision: Optional[str] = typer.Option(None, "--revision", help="If-Match 版本"),
) -> None:
    store = TriageStore(root)
    try:
        result = store.import_labels(source, expected_revision=revision)
    except TriageError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(exc.status if 0 < exc.status < 125 else 2)
    typer.echo(json.dumps(result, ensure_ascii=False))


@triage_app.command("undo")
def triage_undo_command(
    root: Path = typer.Argument(..., help="annotation 或普通 triage 工作区。"),
    action_id: Optional[str] = typer.Option(None, "--action", help="只允许撤销最近一次动作 ID"),
) -> None:
    store = TriageStore(root)
    try:
        result = store.undo_last(action_id)
    except TriageError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(exc.status if 0 < exc.status < 125 else 2)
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
    try:
        result = export_validation(
            root,
            name,
            labels_path=labels,
            splits=splits,
            require_binary=require_binary,
            copy_images=copy_images,
            dry_run=not yes,
        )
    except TriageError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(exc.status if 0 < exc.status < 125 else 2)
    typer.echo(json.dumps(result, ensure_ascii=False, indent=2))


@triage_app.command("verify-validation")
def triage_verify_validation_command(
    version_dir: Path = typer.Argument(..., help="annotation/versions/<version> 目录。"),
) -> None:
    try:
        result = verify_validation_version(version_dir)
    except TriageError as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(exc.status if 0 < exc.status < 125 else 2)
    typer.echo(json.dumps(result, ensure_ascii=False, indent=2))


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
            result = store.resolve_conflict(
                resolve,
                resolution,
                expected_revision=revision,
                dry_run=not yes,
            )
        except TriageError as exc:
            typer.echo(f"错误：{exc}", err=True)
            raise typer.Exit(exc.status if 0 < exc.status < 125 else 2)
        typer.echo(json.dumps(result, ensure_ascii=False, indent=2))
        return
    typer.echo(json.dumps(store.conflicts(show_ignored=show_ignored), ensure_ascii=False, indent=2))


def main() -> None:
    app()
