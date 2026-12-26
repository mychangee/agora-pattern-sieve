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
from .report import summary_counts, write_report

app = typer.Typer(help="按多个维度筛选 SD1.5 生成的图片。", no_args_is_help=True)
models_app = typer.Typer(help="下载、查看与校验可选 ML / OCR 模型。")
app.add_typer(models_app, name="models")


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


def main() -> None:
    app()
