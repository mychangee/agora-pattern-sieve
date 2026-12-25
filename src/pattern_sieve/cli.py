from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from . import __version__
from .config import ConfigError, config_hash, load_config
from .mover import execute_moves, plan_moves, unique_batch_dir
from .pipeline import run_pipeline
from .report import summary_counts, write_report

app = typer.Typer(help="按多个维度筛选 SD1.5 生成的图片。", no_args_is_help=True)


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

    records = run_pipeline(root, cfg)
    all_verdicts, dim_counts = summary_counts(records)
    report_records = [r for r in records if r.verdict != "keep"] if only_failed else records
    paths = write_report(Path(out), report_records, root, cfg)

    if not quiet:
        console = Console()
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


def main() -> None:
    app()
