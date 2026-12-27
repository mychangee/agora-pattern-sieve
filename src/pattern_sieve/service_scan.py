from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .config import ConfigError, config_hash, load_config, load_config_text
from .errors import ServiceError
from .models import ModelCancelled, ModelError
from .pipeline import PipelineCancelled, run_pipeline
from .scan_cache import ScanCache
from .report import summary_counts, write_report
from .service_common import ensure_within, opt
from .workspace import ArtifactRegistry, OperationLock


@dataclass
class ScanRequest:
    root: Path = opt(cli="root", help="要扫描的图片目录。", path=True)
    out: Path = opt(Path("sieve-out"), cli=("-o", "--out"), help="报告输出目录。", path=True, write=True)
    config: Path | None = opt(None, cli="--config", help="TOML 覆盖配置。", path=True)
    only_failed: bool = opt(False, cli="--only-failed", help="报告只包含 reject 与 review。")
    print_config: bool = opt(False, cli="--print-config", help="打印合并后的配置与哈希，不写报告。")
    quiet: bool = opt(False, cli="--quiet", help="不打印汇总表。")
    cache_dir: Path | None = opt(None, cli="--cache-dir", help="扫描缓存目录。", path=True)
    no_cache: bool = opt(False, cli="--no-cache", help="禁用扫描缓存读写。")
    refresh: bool = opt(False, cli="--refresh", help="忽略旧缓存并写入新结果。")
    cache_max_mb: int = opt(512, cli="--cache-max-mb", help="缓存目录上限（MB）。")


def scan_config_preview(
    *,
    config_path: Path | str | None = None,
    config_text: str | None = None,
    allow_roots: list[Path] | None = None,
) -> dict[str, Any]:
    if config_path and config_text is not None and str(config_text).strip():
        raise ServiceError("config_path 与 config_text 只能提供一个", code="validation_error")
    if config_text is not None and len(str(config_text)) > 200_000:
        raise ServiceError("config_text 过长（上限 200000 字符）", code="payload_too_large")
    try:
        if config_text is not None and str(config_text).strip():
            cfg = load_config_text(str(config_text))
            source = "text"
        elif config_path:
            path = ensure_within(config_path, allow_roots, label="配置文件")
            if not path.is_file():
                raise ServiceError(f"找不到配置文件：{config_path}", code="invalid_config")
            cfg = load_config(path)
            source = str(path)
        else:
            cfg = load_config(None)
            source = "default"
    except ConfigError as exc:
        raise ServiceError(str(exc), code="invalid_config") from exc
    return {"exit_code": 0, "source": source, "config_hash": config_hash(cfg), "config": cfg}


def run_scan(
    request: ScanRequest,
    *,
    progress: Callable[[int, int, str], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
    allow_roots: list[Path] | None = None,
    protected_roots: list[Path] | None = None,
    artifacts: ArtifactRegistry | None = None,
    register_artifacts: bool = False,
    job_id: str = "",
    lock: bool = True,
) -> dict[str, Any]:
    root = ensure_within(request.root, allow_roots, label="扫描目录")
    if not root.is_dir():
        raise ServiceError(f"扫描目录不存在或不是目录：{request.root}", code="invalid_path")
    try:
        cfg = load_config(request.config) if request.config else load_config(None)
    except ConfigError as exc:
        raise ServiceError(str(exc), code="invalid_config") from exc
    if request.print_config:
        return {
            "exit_code": 0,
            "print_config": True,
            "config": cfg,
            "config_hash": config_hash(cfg),
        }
    out = ensure_within(request.out, allow_roots, label="输出目录")
    if not request.quiet and allow_roots is None and not out.is_absolute():
        out = Path(request.out).resolve()
    if out == root or root in out.parents:
        raise ServiceError(f"输出目录不能位于被扫描目录内部：{request.out}", code="invalid_path")
    if protected_roots:
        for protected in protected_roots:
            protected = Path(protected).resolve()
            if out == protected or protected in out.parents:
                raise ServiceError(f"输出目录不能位于冻结目录内部：{request.out}", code="path_not_allowed")
    cache_dir = ensure_within(request.cache_dir, allow_roots, label="缓存目录") if (request.cache_dir and allow_roots is not None) else request.cache_dir
    if cache_dir is not None:
        cache_resolved = Path(cache_dir).expanduser().resolve()
        if cache_resolved == root or root in cache_resolved.parents:
            raise ServiceError(f"缓存目录不能位于被扫描目录内部：{cache_dir}", code="path_not_allowed")
        protected = [Path(p).resolve() for p in (protected_roots or [])]
        cwd_annotation = Path.cwd().resolve() / "annotation"
        if cwd_annotation.is_dir():
            protected.append(cwd_annotation)
        if any(cache_resolved == p or p in cache_resolved.parents for p in protected):
            raise ServiceError(f"缓存目录不能位于冻结目录内部：{cache_dir}", code="path_not_allowed")
        cache_dir = cache_resolved
    scan_cache = ScanCache(
        cfg,
        enabled=not request.no_cache,
        refresh=request.refresh,
        cache_dir=cache_dir,
        max_bytes=max(0, int(request.cache_max_mb)) * 1024 * 1024,
    )
    lock_ctx = OperationLock(root, mode="shared", blocking=False) if lock else None
    if lock_ctx:
        lock_ctx.__enter__()
    try:
        try:
            records = run_pipeline(root, cfg, progress=progress, should_cancel=should_cancel, cache=scan_cache)
        except ModelCancelled:
            raise
        except ModelError as exc:
            raise ServiceError(str(exc), code="model_error") from exc
        except PipelineCancelled:
            raise
        all_verdicts, dim_counts = summary_counts(records)
        report_records = [record for record in records if record.verdict != "keep"] if request.only_failed else records
        paths = write_report(out, report_records, root, cfg)
        suspicious = sorted(
            records,
            key=lambda record: (-sum(len(res.flags) for res in record.results), record.rel_path.as_posix()),
        )[:10]
        suspicious_rows = [
            {
                "rel_path": record.rel_path.as_posix(),
                "verdict": record.verdict,
                "flag_count": sum(len(res.flags) for res in record.results),
            }
            for record in suspicious
        ]
        dim_rows = [
            {"dimension": dimension, "code": code, "level": level, "count": count}
            for (dimension, code, level), count in sorted(dim_counts.items())
        ]
        registered: list[dict[str, Any]] = []
        if register_artifacts and artifacts is not None:
            registered = artifacts.register_files(
                [paths["json"], paths["tsv"], paths["html"], paths["duplicates"]],
                kind="scan-report",
                job_id=job_id,
                command="scan",
            )
        return {
            "exit_code": 0,
            "total": len(records),
            "verdicts": {
                "reject": all_verdicts.get("reject", 0),
                "review": all_verdicts.get("review", 0),
                "keep": all_verdicts.get("keep", 0),
            },
            "dimensions": dim_rows,
            "suspicious": suspicious_rows,
            "reports": {key: str(value) for key, value in paths.items()},
            "report_records": len(report_records),
            "artifacts": registered,
        }
    finally:
        try:
            scan_cache.cleanup_if_due()
        except OSError:
            pass
        if lock_ctx:
            lock_ctx.__exit__(None, None, None)
