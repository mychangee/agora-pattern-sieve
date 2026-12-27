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
    report: Path | None = opt(None, cli="report", help="report.json 路径。", path=True)
    dest: Path | None = opt(None, cli="--dest", help="搬运目标目录。", path=True, write=True)
    verdict: str = opt("both", cli="--verdict", help="both | reject | review", choices=("both", "reject", "review"))
    yes: bool = opt(False, cli="--yes", help="真正执行搬运；默认 dry-run。", danger=True)
    plan_hash: str | None = opt(None, api="plan_hash", help="预览计划哈希。")
    timestamp: str | None = opt(None, api="timestamp", help="预览批次时间戳。")
    undo: Path | None = opt(None, cli="--undo", help="按 mapping.tsv 回滚搬运。", path=True)
    allow_unverified: bool = opt(False, cli="--allow-unverified", help="允许回滚无 sha256 的旧 mapping。")
    allow_partial: bool = opt(False, cli="--allow-partial", help="允许回滚 mapping.partial.tsv。")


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
    if request.report is None or request.dest is None:
        raise ServiceError("apply 需要 report 与 --dest", code="validation_error", field_errors={"report": ["必填字段"], "dest": ["必填字段"]})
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


@dataclass
class ApplyUndoRequest:
    mapping: Path | None = opt(None, cli="--undo", help="mapping.tsv 路径。", path=True)
    yes: bool = opt(False, cli="--yes", help="真正执行回滚；默认 dry-run。", danger=True)
    allow_unverified: bool = opt(False, cli="--allow-unverified", help="允许回滚无 sha256 的旧 mapping。")
    allow_partial: bool = opt(False, cli="--allow-partial", help="允许回滚 mapping.partial.tsv。")


def _decode_mapping(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ServiceError("mapping.tsv 编码无法识别", code="invalid_mapping")


def _read_mapping_rows(mapping: Path) -> list[dict[str, str]]:
    import csv
    import io

    text = _decode_mapping(mapping.read_bytes())
    reader = csv.DictReader(io.StringIO(text), delimiter="\t")
    if not reader.fieldnames or "source" not in reader.fieldnames or "target" not in reader.fieldnames:
        raise ServiceError("mapping.tsv 缺少 source/target 列", code="invalid_mapping")
    rows = [dict(row) for row in reader if (row.get("source") or "").strip() and (row.get("target") or "").strip()]
    if not rows:
        raise ServiceError("mapping.tsv 没有可回滚的行", code="invalid_mapping")
    return rows


def _check_forbidden(path: Path, forbidden_roots: list[Path] | None) -> None:
    if not forbidden_roots:
        return
    resolved = path.resolve()
    for forbidden in forbidden_roots:
        forbidden = Path(forbidden).resolve()
        if resolved == forbidden or forbidden in resolved.parents:
            raise ServiceError(f"禁止回滚冻结目录文件：{path}", code="path_not_allowed")


def apply_undo(
    request: ApplyUndoRequest | ApplyRequest,
    *,
    allow_roots: list[Path] | None = None,
    forbidden_roots: list[Path] | None = None,
) -> dict[str, Any]:
    mapping = request.undo if isinstance(request, ApplyRequest) else request.mapping
    if mapping is None:
        raise ServiceError("apply --undo 需要 mapping.tsv 路径", code="validation_error", field_errors={"undo": ["必填字段"]})
    mapping = ensure_within(mapping, allow_roots, label="mapping 路径")
    if not mapping.is_file():
        raise ServiceError(f"找不到 mapping.tsv：{mapping}", code="missing_mapping")
    if mapping.name == "mapping.partial.tsv" and not request.allow_partial:
        raise ServiceError("mapping.partial.tsv 默认不允许回滚；如确认请加 --allow-partial", code="partial_mapping")
    batch_dir = mapping.resolve().parent
    rows = _read_mapping_rows(mapping)
    conflicts: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    already_done: list[dict[str, Any]] = []
    seen_sources: set[Path] = set()
    seen_targets: set[Path] = set()
    for index, row in enumerate(rows, start=2):
        source = Path(row["source"]).expanduser().resolve()
        target = Path(row["target"]).expanduser().resolve()
        expected_sha = (row.get("sha256") or "").strip()
        if source in seen_sources or target in seen_targets:
            conflicts.append({"line": index, "source": str(source), "target": str(target), "reason": "duplicate_path"})
            continue
        seen_sources.add(source)
        seen_targets.add(target)
        try:
            _check_forbidden(source, forbidden_roots)
            _check_forbidden(target, forbidden_roots)
        except ServiceError as exc:
            conflicts.append({"line": index, "source": str(source), "target": str(target), "reason": exc.code, "message": str(exc)})
            continue
        if batch_dir not in target.parents:
            conflicts.append({"line": index, "source": str(source), "target": str(target), "reason": "target_outside_batch"})
            continue
        if source.exists() and not source.is_file():
            conflicts.append({"line": index, "source": str(source), "target": str(target), "reason": "source_not_file"})
            continue
        if target.exists() and not target.is_file():
            conflicts.append({"line": index, "source": str(source), "target": str(target), "reason": "target_not_file"})
            continue
        if not expected_sha and not request.allow_unverified:
            conflicts.append({"line": index, "source": str(source), "target": str(target), "reason": "unverified_mapping"})
            continue
        if target.exists() and source.exists():
            conflicts.append({"line": index, "source": str(source), "target": str(target), "reason": "source_occupied"})
            continue
        if target.exists():
            actual_sha = file_sha256(target)
            if expected_sha and actual_sha != expected_sha:
                conflicts.append({"line": index, "source": str(source), "target": str(target), "reason": "sha_changed", "expected": expected_sha, "actual": actual_sha})
                continue
            pending.append({"source": str(source), "target": str(target), "sha256": actual_sha, "line": index})
            continue
        if source.exists():
            actual_sha = file_sha256(source)
            if expected_sha and actual_sha != expected_sha:
                conflicts.append({"line": index, "source": str(source), "target": str(target), "reason": "sha_changed", "expected": expected_sha, "actual": actual_sha})
                continue
            already_done.append({"source": str(source), "target": str(target), "line": index})
            continue
        conflicts.append({"line": index, "source": str(source), "target": str(target), "reason": "target_missing"})
    if conflicts:
        raise ServiceError(
            "mapping 回滚预检失败，整批拒绝",
            code="undo_conflict",
            http_status=409,
            details={"conflicts": conflicts, "pending": pending, "already_done": already_done},
        )
    if not request.yes:
        return {
            "exit_code": 0,
            "dry_run": True,
            "mapping": str(mapping),
            "moves": pending,
            "moves_total": len(pending),
            "already_done": already_done,
            "conflicts": [],
        }
    lock_ctx = OperationLock(batch_dir, mode="exclusive", blocking=False)
    lock_ctx.__enter__()
    completed: list[dict[str, Any]] = []
    try:
        for move in pending:
            source = Path(move["source"])
            target = Path(move["target"])
            if source.exists() or not target.is_file():
                raise ServiceError(f"回滚预检后文件状态变化：{target}", code="undo_conflict", http_status=409)
            source.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(target), str(source))
            completed.append(move)
    except Exception:
        for move in reversed(completed):
            source = Path(move["source"])
            target = Path(move["target"])
            if source.is_file() and not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(source), str(target))
        raise
    finally:
        lock_ctx.__exit__(None, None, None)
    log_path = mapping.with_name(mapping.name + ".undo.jsonl")
    record = {
        "undone_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "mapping": str(mapping),
        "moved": completed,
        "already_done": already_done,
        "exit_code": 0,
    }
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return {
        "exit_code": 0,
        "dry_run": False,
        "mapping": str(mapping),
        "moved": len(completed),
        "moves": completed,
        "already_done": already_done,
        "conflicts": [],
        "undo_log": str(log_path),
    }
