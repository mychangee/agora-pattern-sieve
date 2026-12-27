from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import ServiceError
from .prompt_analysis import atomic_write_text
from .service_common import ensure_within, opt
from .workspace import OperationLock

from .triage import (
    LABEL_COLUMNS,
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


def _wrap(exc: Exception) -> ServiceError:
    if isinstance(exc, ServiceError):
        return exc
    if isinstance(exc, TriageError):
        return ServiceError(str(exc), code=exc.code if exc.code else "bad_request", http_status=exc.status, details=exc.details)
    return ServiceError(str(exc), code="service_failed")


@dataclass
class TriageImportRequest:
    report: Path | None = opt(None, cli="report", help="report.json 路径；与 source_buckets 互斥。", path=True)
    source_buckets: Path | None = opt(None, cli="--source-buckets", help="旧桶目录。", path=True)
    latest: bool = opt(False, cli="--latest", help="仅导入最新旧桶。")
    move: bool = opt(False, cli="--move", help="移动源文件，默认复制。")
    variant_map: Path | None = opt(None, cli="--variant-map", help="variant-map.jsonl 模板/映射。", path=True)
    variant_id: str | None = opt(None, cli="--variant-id", help="强制本批 variant_id。")
    yes: bool = opt(False, cli="--yes", help="真正执行；默认 dry-run。", danger=True)


@dataclass
class TriageMoveRequest:
    to: str = opt(cli="--to", help="keep | review | reject", choices=("keep", "review", "reject"))
    filenames: list[str] = opt(cli="filenames", help="文件名列表")
    with_label: bool = opt(False, cli="--with-label", help="同时更新标签。")
    yes: bool = opt(False, cli="--yes", help="真正移动；默认 dry-run。", danger=True)
    revision: str | None = opt(None, cli="--revision", help="If-Match 版本。")


@dataclass
class TriageImportLabelsRequest:
    source: Path = opt(cli="source", help="要导入的标签 TSV。", path=True)
    revision: str | None = opt(None, cli="--revision", help="If-Match 版本。")
    variant_map: Path | None = opt(None, cli="--variant-map", help="variant-map.jsonl 模板/映射。", path=True)
    variant_id: str | None = opt(None, cli="--variant-id", help="强制本批 variant_id。")


@dataclass
class ExportLabelsRequest:
    out: Path | None = opt(None, cli=("-o", "--out"), help="输出路径；省略则返回文本。", path=True, write=True)
    bom: bool = opt(False, cli="--bom", help="输出 UTF-8 BOM。")


@dataclass
class ExportValidationRequest:
    name: str = opt(cli="--name", help="新验证集版本名")
    labels: Path | None = opt(None, cli="--labels", help="源 labels.tsv。", path=True)
    splits: str | None = opt(None, cli="--splits", help="逗号分隔 split；默认 baseline-161。")
    require_binary: bool = opt(False, cli="--require-binary", help="只保留 good/bad。")
    copy_images: bool = opt(False, cli="--copy-images", help="复制图片为独立版本。")
    yes: bool = opt(False, cli="--yes", help="写入版本目录；默认 dry-run。", danger=True)


@dataclass
class MigrateRequest:
    yes: bool = opt(False, cli="--yes", help="写入迁移；默认 dry-run。", danger=True)


@dataclass
class VerifyValidationRequest:
    version_dir: Path = opt(cli="version_dir", help="annotation/versions/<version> 目录。", path=True)



def _write_import_variant_map(root_path: Path, variant_map: Path | None, variant_id: str | None, allow_roots: list[Path] | None, row_names: set[str] | None = None) -> str:
    from .variant_tracking import load_variant_map, merge_variant_map, template_by_variant_id, variant_map_path

    store = TriageStore(root_path)
    template_path = ensure_within(variant_map, allow_roots, label="variant-map") if variant_map else None
    templates = load_variant_map(template_path)
    by_id = template_by_variant_id(templates)
    unique_ids = sorted(by_id)
    rows = store.load_labels().rows
    if row_names is not None:
        rows = [row for row in rows if row.get("filename", "") in row_names]
    entries = []
    for row in rows:
        selected_id = variant_id
        if not selected_id:
            source = str(row.get("source", "") or "")
            if source in by_id:
                selected_id = source
            elif len(unique_ids) == 1:
                selected_id = unique_ids[0]
        if not selected_id:
            continue
        tpl = by_id.get(selected_id, {})
        entries.append(
            {
                "schema_version": 1,
                "variant_id": selected_id,
                "filename": row.get("filename", ""),
                "sha256": row.get("sha256", ""),
                "source": row.get("source", ""),
                "prompt_file": tpl.get("prompt_file", ""),
                "prompt_file_sha256": tpl.get("prompt_file_sha256", ""),
                "prompt_hash": tpl.get("prompt_hash", ""),
            }
        )
    if not entries:
        return ""
    path = variant_map_path(store.meta_dir)
    merge_variant_map(path, entries)
    return str(path)


def triage_import(root: Path, request: TriageImportRequest, *, allow_roots: list[Path] | None) -> dict[str, Any]:
    if (request.report is None) == (request.source_buckets is None):
        raise ServiceError("必须且只能提供 report 或 source-buckets 之一", code="validation_error")
    try:
        root_path = ensure_within(root, allow_roots, label="工作区")
        if request.source_buckets is not None:
            source = ensure_within(request.source_buckets, allow_roots, label="旧桶目录")
            with OperationLock(root_path, mode="exclusive", blocking=False):
                result = import_source_buckets(source, root_path, mode="move" if request.move else "copy", dry_run=not request.yes, latest=request.latest)
        else:
            assert request.report is not None
            report = ensure_within(request.report, allow_roots, label="报告路径")
            with OperationLock(root_path, mode="exclusive", blocking=False):
                result = import_report_to_triage(report, root_path, mode="move" if request.move else "copy", dry_run=not request.yes)
    except Exception as exc:  # noqa: BLE001
        raise _wrap(exc) from exc
    if request.yes:
        imported_names = {str(item.get("filename", "")) for item in result.get("items", []) if item.get("filename")}
        mapping_path = _write_import_variant_map(root_path, request.variant_map, request.variant_id, allow_roots, imported_names or None)
        if mapping_path:
            result["variant_map"] = mapping_path
    return {"exit_code": 0, **result}


def triage_import_labels(root: Path, request: TriageImportLabelsRequest, *, allow_roots: list[Path] | None) -> dict[str, Any]:
    try:
        root_path = ensure_within(root, allow_roots, label="工作区")
        source = ensure_within(request.source, allow_roots, label="标签文件")
        with OperationLock(root_path, mode="exclusive", blocking=False):
            result = TriageStore(root_path).import_labels(source, expected_revision=request.revision)
    except Exception as exc:  # noqa: BLE001
        raise _wrap(exc) from exc
    from .labels import read_labels

    source_table = read_labels(source)
    imported_names = {row.get("filename", "") for row in source_table.rows if row.get("filename")}
    mapping_path = _write_import_variant_map(root_path, request.variant_map, request.variant_id, allow_roots, imported_names or None)
    if mapping_path:
        result["variant_map"] = mapping_path
    return {"exit_code": 0, **result}


def export_labels(
    root: Path,
    request: ExportLabelsRequest,
    *,
    allow_roots: list[Path] | None,
    artifacts=None,
    register_artifacts: bool = False,
) -> dict[str, Any]:
    try:
        root_path = ensure_within(root, allow_roots, label="工作区")
        with OperationLock(root_path, mode="shared", blocking=False):
            store = TriageStore(root_path)
            text = store.export_labels_text(bom=request.bom)
            out_path = None
            if request.out is not None:
                out_path = ensure_within(request.out, allow_roots, label="输出路径")
                if out_path.exists() and not out_path.is_file():
                    raise ServiceError("输出路径不是文件", code="invalid_path")
                atomic_write_text(out_path, text)
        registered = []
        if register_artifacts and artifacts is not None and out_path is not None:
            registered = artifacts.register_files([out_path], kind="labels-export", command="export-labels")
        return {"exit_code": 0, "text": text, "out": str(out_path) if out_path else None, "artifacts": registered}
    except Exception as exc:  # noqa: BLE001
        raise _wrap(exc) from exc


def export_validation_service(
    root: Path,
    request: ExportValidationRequest,
    *,
    allow_roots: list[Path] | None,
    artifacts=None,
    register_artifacts: bool = False,
) -> dict[str, Any]:
    try:
        root_path = ensure_within(root, allow_roots, label="annotation 目录")
        labels = ensure_within(request.labels, allow_roots, label="标签文件") if request.labels else None
        with OperationLock(root_path, mode="exclusive" if request.yes else "shared", blocking=False):
            result = export_validation(
                root_path,
                request.name,
                labels_path=labels,
                splits=request.splits,
                require_binary=request.require_binary,
                copy_images=request.copy_images,
                dry_run=not request.yes,
            )
    except Exception as exc:  # noqa: BLE001
        raise _wrap(exc) from exc
    registered = []
    if register_artifacts and artifacts is not None and request.yes:
        version_dir = Path(result["version_dir"])
        candidates = [
            version_dir / "manifest.json",
            version_dir / "labels.tsv",
            version_dir / "README.md",
            Path(result.get("index", root_path / "versions" / "index.tsv")),
        ]
        registered = artifacts.register_files(candidates, kind="validation-version", command="export-validation")
    return {"exit_code": 0, **result, "artifacts": registered}


def verify_validation_service(request: VerifyValidationRequest, *, allow_roots: list[Path] | None) -> dict[str, Any]:
    try:
        version_dir = ensure_within(request.version_dir, allow_roots, label="版本目录")
        result = verify_validation_version(version_dir)
    except Exception as exc:  # noqa: BLE001
        raise _wrap(exc) from exc
    return {"exit_code": 0, **result}


def migrate_annotation_service(root: Path, request: MigrateRequest, *, allow_roots: list[Path] | None) -> dict[str, Any]:
    try:
        root_path = ensure_within(root, allow_roots, label="annotation 目录")
        with OperationLock(root_path, mode="exclusive" if request.yes else "shared", blocking=False):
            result = TriageStore(root_path).migrate_annotation(dry_run=not request.yes)
    except Exception as exc:  # noqa: BLE001
        raise _wrap(exc) from exc
    return {"exit_code": 0, **result}


def move_service(root: Path, request: TriageMoveRequest, *, allow_roots: list[Path] | None) -> dict[str, Any]:
    try:
        root_path = ensure_within(root, allow_roots, label="工作区")
        store = TriageStore(root_path)
        names = list(dict.fromkeys(request.filenames))
        if not names:
            raise ServiceError("至少需要一个文件名", code="empty_selection")
        with OperationLock(root_path, mode="exclusive" if request.yes else "shared", blocking=False):
            if not request.yes:
                table = store.load_labels()
                rows = {row["filename"]: row for row in table.rows}
                planned = []
                for name in names:
                    if name not in rows:
                        raise ServiceError(f"标签表中不存在：{name}", code="unknown_file")
                    image = store.find_image(name, rows[name].get("location", ""))
                    planned.append({"filename": name, "bucket": store.bucket_of(image) if image else "", "to": request.to, "label": rows[name].get("label", "")})
                return {"exit_code": 0, "dry_run": True, "planned": planned, "mode": "label_and_move" if request.with_label else "move"}
            result = store.move_items(
                names,
                request.to,
                label_mode="label_and_move" if request.with_label else "move",
                expected_revision=request.revision,
            )
        return {"exit_code": 0, "dry_run": False, "result": result}
    except Exception as exc:  # noqa: BLE001
        raise _wrap(exc) from exc


def undo_service(root: Path, *, action_id: str | None, allow_roots: list[Path] | None) -> dict[str, Any]:
    try:
        root_path = ensure_within(root, allow_roots, label="工作区")
        with OperationLock(root_path, mode="exclusive", blocking=False):
            result = TriageStore(root_path).undo_last(action_id)
    except Exception as exc:  # noqa: BLE001
        raise _wrap(exc) from exc
    return {"exit_code": 0, "result": result.get("result", {}), "action": result}


def list_actions(root: Path, *, limit: int = 50, allow_roots: list[Path] | None) -> dict[str, Any]:
    try:
        root_path = ensure_within(root, allow_roots, label="工作区")
        actions = TriageStore(root_path).actions()
    except Exception as exc:  # noqa: BLE001
        raise _wrap(exc) from exc
    rows = []
    for action in reversed(actions[-max(1, min(limit, 500)):]):
        rows.append(
            {
                "action_id": action.get("action_id", ""),
                "batch_id": action.get("batch_id", ""),
                "type": action.get("type", ""),
                "status": action.get("status", ""),
                "ts": action.get("ts", ""),
                "items": len(action.get("items", []) or []),
            }
        )
    return {"exit_code": 0, "actions": rows}


@dataclass
class CollectRequest:
    report: Path | None = opt(None, cli="report", help="report.json 路径；--undo 时不需要。", path=True)
    to: Path = opt(Path("annotation"), cli="--to", help="annotation 目录。", path=True, write=True)
    count: int = opt(30, cli="--count", help="采集数量。")
    strategy: str = opt("boundary", cli="--strategy", help="boundary | stratified | random", choices=("boundary", "stratified", "random"))
    seed: int = opt(42, cli="--seed", help="随机种子。")
    max_per_prompt: int = opt(2, cli="--max-per-prompt", help="每提示词上限。")
    min_per_verdict: int = opt(2, cli="--min-per-verdict", help="每 verdict 保底。")
    max_bytes: int | None = opt(None, cli="--max-bytes", help="最大总字节。")
    undo: bool = opt(False, cli="--undo", help="撤销指定批次。", danger=True)
    batch: str | None = opt(None, cli="--batch", help="撤销批次 ID。")
    yes: bool = opt(False, cli="--yes", help="真正复制/撤销；默认 dry-run。", danger=True)


def collect_service(request: CollectRequest, *, allow_roots: list[Path] | None, lock: bool = True) -> dict[str, Any]:
    lock_ctx = None
    try:
        to = ensure_within(request.to, allow_roots, label="annotation 目录")
        store = TriageStore(to)
        if lock:
            lock_ctx = OperationLock(to, mode="exclusive" if request.yes else "shared", blocking=False)
            lock_ctx.__enter__()
        if request.undo:
            if not request.batch:
                raise ServiceError("--undo 需要 --batch", code="validation_error", field_errors={"batch": ["必填字段"]})
            result = collect_undo(store, request.batch, yes=request.yes)
        else:
            if request.report is None:
                raise ServiceError("缺少 report.json 路径", code="validation_error", field_errors={"report": ["必填字段"]})
            report = ensure_within(request.report, allow_roots, label="报告路径")
            result = collect_commit(
                store,
                report,
                count=request.count,
                strategy=request.strategy,
                seed=request.seed,
                max_per_prompt=request.max_per_prompt,
                min_per_verdict=request.min_per_verdict,
                max_bytes=request.max_bytes,
                dry_run=not request.yes,
            )
    except Exception as exc:  # noqa: BLE001
        raise _wrap(exc) from exc
    finally:
        if lock_ctx is not None:
            lock_ctx.__exit__(None, None, None)
    return {"exit_code": 0, **result}
