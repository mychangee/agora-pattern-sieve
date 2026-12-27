from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from .errors import ServiceError
from .mover import execute_moves, plan_moves, unique_batch_dir, write_mapping
from .scanner import file_sha256
from .service_common import ensure_within, opt
from .workspace import ArtifactRegistry, OperationLock


class ApplyCancelled(RuntimeError):
    def __init__(self, partial_mapping: str = "", moved: int = 0):
        super().__init__("搬运已取消")
        self.partial_mapping = partial_mapping
        self.moved = moved


@dataclass
class ApplyRequest:
    report: Path = opt(cli="report", help="report.json 路径。", path=True)
    dest: Path = opt(cli="--dest", help="搬运目标目录。", path=True, write=True)
    verdict: str = opt("both", cli="--verdict", help="both | reject | review", choices=("both", "reject", "review"))
    yes: bool = opt(False, cli="--yes", help="真正执行搬运；默认 dry-run。", danger=True)
    plan_hash: str | None = opt(None, api="plan_hash", help="预览计划哈希。")
    timestamp: str | None = opt(None, api="timestamp", help="预览批次时间戳。")


def _load_report(report: Path) -> tuple[dict[str, Any], str]:
    try:
        raw = report.read_bytes()
        payload = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ServiceError(f"无法读取报告 {report}: {exc}", code="invalid_report") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("images"), list):
        raise ServiceError(f"报告格式不正确：{report}", code="invalid_report")
    return payload, hashlib.sha256(raw).hexdigest()


def _validate_moves(moves: list[dict[str, Any]], allow_roots: list[Path] | None, forbidden_roots: list[Path] | None) -> None:
    for move in moves:
        source = ensure_within(move["source"], allow_roots, label="源文件")
        if forbidden_roots:
            for forbidden in forbidden_roots:
                forbidden = Path(forbidden).resolve()
                if source == forbidden or forbidden in source.parents:
                    raise ServiceError(f"禁止搬运冻结目录文件：{source}", code="path_not_allowed")
        ensure_within(move["target"], allow_roots, label="目标路径")


def _plan(request: ApplyRequest, *, allow_roots: list[Path] | None, forbidden_roots: list[Path] | None, timestamp: str | None = None) -> dict[str, Any]:
    if request.verdict not in ("both", "reject", "review"):
        raise ServiceError(f"未知 --verdict 值：{request.verdict}", code="validation_error", field_errors={"verdict": ["只能取 both/reject/review"]})
    report = ensure_within(request.report, allow_roots, label="报告路径")
    dest = ensure_within(request.dest, allow_roots, label="搬运目标目录")
    if dest.exists() and not dest.is_dir():
        raise ServiceError(f"--dest 不是目录：{request.dest}", code="invalid_path")
    if forbidden_roots:
        for forbidden in forbidden_roots:
            forbidden = Path(forbidden).resolve()
            if dest == forbidden or forbidden in dest.parents:
                raise ServiceError(f"搬运目标不能在冻结目录内：{request.dest}", code="path_not_allowed")
    payload, report_sha = _load_report(report)
    stamp = timestamp or datetime.now().strftime("%Y%m%d_%H%M%S")
    moves, skipped = plan_moves(payload, dest, request.verdict, stamp)
    _validate_moves(moves, allow_roots, forbidden_roots)
    batch_dir = unique_batch_dir(dest, stamp)
    total_bytes = sum(Path(move["source"]).stat().st_size for move in moves if Path(move["source"]).is_file())
    existing_parent = dest
    while not existing_parent.exists() and existing_parent != existing_parent.parent:
        existing_parent = existing_parent.parent
    free = shutil.disk_usage(existing_parent).free if existing_parent.exists() else 0
    if total_bytes and free < total_bytes:
        raise ServiceError(f"磁盘剩余空间不足：需要 {total_bytes}，剩余 {free}", code="service_failed", http_status=409)
    canonical_moves = [
        {
            "source": str(Path(move["source"]).resolve()),
            "target": str(Path(move["target"]).resolve()),
            "verdict": move.get("verdict", ""),
        }
        for move in moves
    ]
    digest_input = {
        "report_sha256": report_sha,
        "dest": str(dest.resolve()),
        "verdict": request.verdict,
        "timestamp": stamp,
        "moves": canonical_moves,
    }
    plan_hash = hashlib.sha256(
        json.dumps(digest_input, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {
        "report": str(report),
        "dest": str(dest),
        "batch_dir": str(batch_dir),
        "timestamp": stamp,
        "moves": [
            {
                **move,
                "source": str(Path(move["source"]).resolve()),
                "target": str(Path(move["target"]).resolve()),
            }
            for move in moves
        ],
        "skipped": skipped,
        "total_bytes": total_bytes,
        "plan_hash": plan_hash,
    }


def preview_apply(
    request: ApplyRequest,
    *,
    allow_roots: list[Path] | None = None,
    forbidden_roots: list[Path] | None = None,
    move_limit: int = 200,
) -> dict[str, Any]:
    plan = _plan(request, allow_roots=allow_roots, forbidden_roots=forbidden_roots, timestamp=request.timestamp)
    all_moves = plan["moves"]
    truncated = len(all_moves) > move_limit
    return {
        "exit_code": 0,
        "dry_run": True,
        **plan,
        "moves": all_moves[:move_limit],
        "moves_total": len(all_moves),
        "truncated": truncated,
    }


def execute_apply(
    request: ApplyRequest,
    *,
    allow_roots: list[Path] | None = None,
    forbidden_roots: list[Path] | None = None,
    artifacts: ArtifactRegistry | None = None,
    register_artifacts: bool = False,
    job_id: str = "",
    progress: Callable[[int, int, str], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    if not request.yes:
        return preview_apply(request, allow_roots=allow_roots, forbidden_roots=forbidden_roots)
    if request.plan_hash:
        if not request.timestamp:
            raise ServiceError("使用 plan_hash 提交时必须同时提供 timestamp", code="validation_error")
        plan = _plan(request, allow_roots=allow_roots, forbidden_roots=forbidden_roots, timestamp=request.timestamp)
        if plan["plan_hash"] != request.plan_hash:
            raise ServiceError("搬运计划已变化，请重新预览", code="plan_drift")
    else:
        plan = _plan(request, allow_roots=allow_roots, forbidden_roots=forbidden_roots, timestamp=request.timestamp)
    moves = plan["moves"]
    if not moves:
        return {"exit_code": 0, "dry_run": False, "moved": 0, "skipped": plan["skipped"], "mapping": None, "batch_dir": plan["batch_dir"], "artifacts": [], "plan_hash": plan["plan_hash"]}
    batch_dir = Path(plan["batch_dir"])
    lock_ctx = OperationLock(Path(plan["dest"]), mode="exclusive", blocking=False)
    lock_ctx.__enter__()
    completed: list[dict[str, Any]] = []
    total = len(moves)
    partial_mapping_path = ""

    def write_partial() -> str:
        nonlocal partial_mapping_path
        if not completed:
            return ""
        try:
            mapping_path = write_mapping(batch_dir, completed)
            partial = batch_dir / "mapping.partial.tsv"
            shutil.copy2(mapping_path, partial)
            partial_mapping_path = str(partial)
        except OSError:
            partial_mapping_path = ""
        return partial_mapping_path

    if progress:
        progress(0, total, "")
    try:
        batch_dir.mkdir(parents=True, exist_ok=True)
        for index, move in enumerate(moves, start=1):
            if should_cancel and should_cancel():
                write_partial()
                raise ApplyCancelled(partial_mapping_path, len(completed))
            source = Path(move["source"])
            target = Path(move["target"])
            if not source.is_file():
                raise ServiceError(f"源文件不存在：{source}", code="missing_file")
            if target.exists():
                raise ServiceError(f"目标文件已存在：{target}", code="target_exists")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(target))
            completed.append(move)
            if progress:
                progress(index, total, Path(move["source"]).name)
            if should_cancel and should_cancel():
                write_partial()
                raise ApplyCancelled(partial_mapping_path, len(completed))
        mapping = write_mapping(batch_dir, completed)
    except ApplyCancelled:
        raise
    except Exception as exc:
        partial_mapping = write_partial()
        if isinstance(exc, ServiceError):
            exc.details.setdefault("moved", len(completed))
            exc.details.setdefault("mapping", partial_mapping)
            exc.details.setdefault("partial", bool(completed))
            raise
        raise ServiceError(
            f"搬运失败：{exc}",
            code="apply_partial",
            details={"moved": len(completed), "mapping": partial_mapping, "partial": bool(completed)},
        ) from exc
    finally:
        lock_ctx.__exit__(None, None, None)
    registered: list[dict[str, Any]] = []
    if register_artifacts and artifacts is not None:
        registered = artifacts.register_files([mapping], kind="apply-mapping", job_id=job_id, command="apply")
    return {
        "exit_code": 0,
        "dry_run": False,
        "moved": len(completed),
        "skipped": plan["skipped"],
        "mapping": str(mapping),
        "batch_dir": str(batch_dir),
        "artifacts": registered,
        "plan_hash": plan["plan_hash"],
    }


def apply_report(
    request: ApplyRequest,
    *,
    allow_roots: list[Path] | None = None,
    forbidden_roots: list[Path] | None = None,
    artifacts: ArtifactRegistry | None = None,
    register_artifacts: bool = False,
    job_id: str = "",
) -> dict[str, Any]:
    if not request.yes:
        return preview_apply(request, allow_roots=allow_roots, forbidden_roots=forbidden_roots)
    return execute_apply(
        request,
        allow_roots=allow_roots,
        forbidden_roots=forbidden_roots,
        artifacts=artifacts,
        register_artifacts=register_artifacts,
        job_id=job_id,
    )
