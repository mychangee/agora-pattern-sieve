from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import shutil
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from PIL import Image

from .scanner import file_sha256

SCHEMA_VERSION = 1
LABEL_COLUMNS = [
    "filename",
    "label",
    "note",
    "source",
    "location",
    "split",
    "sieve_verdict",
    "sha256",
]
VALID_LABELS = {"", "good", "bad", "review"}
BUCKETS = ("keep", "review", "reject")
BUCKET_LABEL = {"keep": "good", "review": "review", "reject": "bad"}
LABEL_BUCKET = {"good": "keep", "review": "review", "bad": "reject"}
FROZEN_BASELINE_SPLIT = "baseline-161"


class TriageError(RuntimeError):
    status = 400
    code = "bad_request"

    def __init__(self, message: str, *, code: str | None = None, status: int | None = None):
        super().__init__(message)
        if code is not None:
            self.code = code
        if status is not None:
            self.status = status


class ReadOnlyError(TriageError):
    status = 403
    code = "read_only"


class ConflictError(TriageError):
    status = 409
    code = "conflict"


class NotFoundError(TriageError):
    status = 404
    code = "not_found"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalize_label(value: str | None) -> str:
    raw = (value or "").strip().lower()
    if raw in ("reviwe", "review"):
        return "review"
    if raw in ("good", "bad"):
        return raw
    if raw == "":
        return ""
    raise TriageError(f"未知标签：{value!r}", code="invalid_label")


def _decode_text(raw: bytes) -> tuple[str, str]:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    raise TriageError("标签文件编码无法识别（支持 UTF-8 / UTF-8 BOM / GB18030）")


def _revision(path: Path) -> str:
    if not path.is_file():
        return ""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp-{os.getpid()}-{uuid.uuid4().hex[:8]}")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line)
        handle.flush()


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def _unique_name(directory: Path, name: str) -> Path:
    target = directory / name
    if not target.exists():
        return target
    stem = Path(name).stem
    suffix = Path(name).suffix
    index = 1
    while True:
        candidate = directory / f"{stem}-{index}{suffix}"
        if not candidate.exists():
            return candidate
        index += 1


def _safe_name(name: str) -> str:
    if not name or "/" in name or "\\" in name or name in (".", ".."):
        raise TriageError(f"非法文件名：{name!r}", code="invalid_filename")
    return name


def is_annotation_root(root: Path | str) -> bool:
    root = Path(root)
    return (root / "images").is_dir() and (root / "labels.tsv").is_file()


def _hash_image_simple(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _dhash(path: Path) -> int | None:
    try:
        with Image.open(path) as image:
            gray = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
            pixels = list(gray.getdata())
    except Exception:  # noqa: BLE001 - corrupt images are handled by callers
        return None
    bits = 0
    k = 0
    for y in range(8):
        for x in range(8):
            bits |= (1 if pixels[y * 9 + x] > pixels[y * 9 + x + 1] else 0) << k
            k += 1
    return bits


@dataclass
class LabelTable:
    columns: list[str]
    rows: list[dict[str, str]]
    revision: str
    encoding: str


class TriageStore:
    def __init__(self, root: Path | str, labels_path: Path | str | None = None):
        self.root = Path(root)
        self.frozen = is_annotation_root(self.root)
        self.labels_path = Path(labels_path) if labels_path else self.root / "labels.tsv"
        self.meta_dir = self.root / "meta"
        self.backup_dir = self.meta_dir / "backups"
        self.actions_path = self.meta_dir / "actions.jsonl" if self.frozen else self.root / "actions.jsonl"
        self.collect_log_path = self.root / "collect-log.jsonl"
        self.schema_path = self.meta_dir / "schema.json"
        self.thumb_dir = self.root / ".triage-cache" / "thumbs"
        self._lock_path = self.root / ".triage.lock"

    # --------------------------------------------------------------- utilities
    @property
    def images_dir(self) -> Path:
        return self.root / "images"

    def buckets(self) -> list[Path]:
        return [self.root / bucket for bucket in BUCKETS]

    def _image_candidates(self, filename: str, location: str = "") -> list[Path]:
        name = _safe_name(filename)
        candidates: list[Path] = []
        if self.frozen:
            candidates.append(self.images_dir / name)
        else:
            for bucket in BUCKETS:
                candidates.append(self.root / bucket / name)
        if location:
            loc = Path(location)
            candidates.append(loc if loc.is_absolute() else self.root / loc)
            if not loc.is_absolute():
                candidates.append(Path.cwd() / loc)
        return candidates

    def find_image(self, filename: str, location: str = "") -> Path | None:
        for candidate in self._image_candidates(filename, location):
            if candidate.is_file():
                return candidate
        return None

    def bucket_of(self, path: Path) -> str:
        if self.frozen and self.images_dir in path.parents:
            return "images"
        if path.parent.parent == self.root and path.parent.name in BUCKETS:
            return path.parent.name
        return ""

    def _backup_labels(self) -> Path | None:
        if not self.labels_path.is_file():
            return None
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        target = self.backup_dir / f"{self.labels_path.stem}-{stamp}-{uuid.uuid4().hex[:6]}{self.labels_path.suffix}"
        shutil.copy2(self.labels_path, target)
        return target

    # ------------------------------------------------------------------ labels
    def load_labels(self, labels_path: Path | None = None) -> LabelTable:
        path = Path(labels_path) if labels_path else self.labels_path
        if not path.is_file():
            return LabelTable(columns=list(LABEL_COLUMNS), rows=[], revision="", encoding="utf-8")
        text, encoding = _decode_text(path.read_bytes())
        reader = csv.DictReader(io.StringIO(text), delimiter="\t")
        columns = list(reader.fieldnames or LABEL_COLUMNS)
        rows: list[dict[str, str]] = []
        for raw in reader:
            row = {column: (raw.get(column) or "").strip() for column in columns}
            if not row.get("filename"):
                continue
            if "label" in row:
                row["label"] = normalize_label(row.get("label"))
            for standard in LABEL_COLUMNS:
                row.setdefault(standard, "")
            rows.append(row)
        return LabelTable(columns=columns, rows=rows, revision=_revision(path), encoding=encoding)

    def _serialize_labels(self, columns: list[str], rows: list[dict[str, str]]) -> bytes:
        ordered = list(columns)
        for standard in LABEL_COLUMNS:
            if standard not in ordered:
                ordered.append(standard)
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=ordered, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({column: str(row.get(column, "")) for column in ordered})
        return output.getvalue().encode("utf-8")

    def save_labels(
        self,
        columns: list[str],
        rows: list[dict[str, str]],
        *,
        expected_revision: str | None = None,
        labels_path: Path | None = None,
        backup: bool = True,
    ) -> str:
        path = Path(labels_path) if labels_path else self.labels_path
        current = _revision(path)
        if expected_revision is not None and current != expected_revision:
            raise ConflictError(
                "labels.tsv 已被外部修改，请重新载入后再提交",
                code="external_edit",
            )
        # Lock around read-check-write; kept coarse and local-only.
        self._lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock = self._lock_path.open("a+")
        try:
            try:
                import fcntl

                fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            except (ImportError, OSError):
                pass
            if self.labels_path.is_file() and backup:
                self._backup_labels()
            _atomic_write(path, self._serialize_labels(columns, rows))
        finally:
            try:
                import fcntl

                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
            except (ImportError, OSError):
                pass
            lock.close()
        return _revision(path)

    # ----------------------------------------------------------------- actions
    def append_action(self, action: dict[str, Any]) -> None:
        _append_jsonl(self.actions_path, action)

    def actions(self) -> list[dict[str, Any]]:
        return _read_jsonl(self.actions_path)

    def latest_action_id(self) -> str | None:
        for action in reversed(self.actions()):
            if action.get("status") == "committed" and action.get("type") != "undo":
                return action.get("action_id")
        return None

    def _make_action(
        self,
        action_type: str,
        items: list[dict[str, Any]],
        *,
        batch_id: str | None = None,
        status: str = "intent",
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        action = {
            "schema_version": SCHEMA_VERSION,
            "action_id": uuid.uuid4().hex,
            "batch_id": batch_id or uuid.uuid4().hex,
            "type": action_type,
            "status": status,
            "ts": _now(),
            "items": items,
        }
        if extra:
            action.update(extra)
        return action

    def _run_action(self, action_type: str, items: list[dict[str, Any]], perform, extra=None) -> dict[str, Any]:
        action = self._make_action(action_type, items, status="intent", extra=extra)
        self.append_action(action)
        try:
            result = perform(action) or {}
        except Exception as exc:
            failed = {**action, "status": "failed", "ts": _now(), "error": str(exc)}
            self.append_action(failed)
            raise
        committed = {**action, "status": "committed", "ts": _now(), "result": result}
        self.append_action(committed)
        return committed

    # --------------------------------------------------------------- migration
    def migrate_annotation(self, *, dry_run: bool = False) -> dict[str, Any]:
        if not (self.root / "labels.tsv").is_file():
            raise NotFoundError(f"找不到 labels.tsv：{self.root / 'labels.tsv'}")
        table = self.load_labels()
        columns = list(LABEL_COLUMNS) + [c for c in table.columns if c not in LABEL_COLUMNS]
        rows = table.rows
        changed = 0
        missing = 0
        for row in rows:
            filename = _safe_name(row["filename"])
            row["label"] = normalize_label(row.get("label"))
            if not row.get("split"):
                row["split"] = FROZEN_BASELINE_SPLIT
                changed += 1
            image_path = self.images_dir / filename
            if image_path.is_file():
                sha = file_sha256(image_path)
                if row.get("sha256") != sha:
                    row["sha256"] = sha
                    changed += 1
            else:
                missing += 1
                row.setdefault("sha256", "")
        schema = {
            "schema_version": SCHEMA_VERSION,
            "frozen": True,
            "columns": columns,
            "tables": {
                "labels": ["filename", "label", "note", "source", "location", "split", "sieve_verdict", "sha256"],
                "actions": "actions.jsonl",
                "collect_log": "collect-log.jsonl",
            },
        }
        if not dry_run:
            self.save_labels(columns, rows, expected_revision=table.revision)
            _atomic_write(self.schema_path, (json.dumps(schema, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        return {
            "dry_run": dry_run,
            "rows": len(rows),
            "changed": changed,
            "missing_images": missing,
            "columns": columns,
        }

    # -------------------------------------------------------------- conflicts
    def reconcile_actions(self) -> list[dict[str, Any]]:
        entries = self.actions()
        by_id: dict[str, list[dict[str, Any]]] = {}
        for entry in entries:
            by_id.setdefault(entry.get("action_id", ""), []).append(entry)
        conflicts: list[dict[str, Any]] = []
        for action_id, items in by_id.items():
            if not action_id:
                continue
            statuses = [entry.get("status") for entry in items]
            if "committed" in statuses or "failed" in statuses:
                continue
            last = items[-1]
            move_items = [item for item in last.get("items", []) if item.get("from") and item.get("to")]
            if not move_items or last.get("type") not in ("move", "label_and_move", "import"):
                conflicts.append(
                    {
                        "type": "orphan_action",
                        "action_id": action_id,
                        "detail": "未找到已提交或失败的动作记录",
                    }
                )
                continue
            all_done = True
            all_pending = True
            for item in move_items:
                src = Path(item["from"])
                dst = Path(item["to"])
                if dst.is_file() and not src.exists():
                    all_pending = False
                elif src.is_file() and not dst.exists():
                    all_done = False
                else:
                    all_done = False
                    all_pending = False
            if all_done:
                self.append_action({**last, "status": "committed", "ts": _now(), "result": {"recovered": True}})
            elif all_pending:
                self.append_action({**last, "status": "failed", "ts": _now(), "error": "rolled_back_on_startup"})
            else:
                conflicts.append(
                    {
                        "type": "orphan_action",
                        "action_id": action_id,
                        "detail": "动作中断且文件状态不一致",
                        "items": move_items,
                    }
                )
        return conflicts

    def conflicts(self) -> list[dict[str, Any]]:
        table = self.load_labels()
        result: list[dict[str, Any]] = []
        seen: dict[str, int] = {}
        for row in table.rows:
            seen[row["filename"]] = seen.get(row["filename"], 0) + 1
        for filename, count in seen.items():
            if count > 1:
                result.append({"type": "duplicate_filename", "filename": filename, "count": count})
        known: set[str] = set()
        for row in table.rows:
            filename = row["filename"]
            known.add(filename)
            image = self.find_image(filename, row.get("location", ""))
            if image is None:
                result.append(
                    {
                        "type": "missing_file",
                        "filename": filename,
                        "location": row.get("location", ""),
                        "detail": "标签存在但找不到图片",
                    }
                )
                continue
            if row.get("sha256") and file_sha256(image) != row["sha256"]:
                result.append(
                    {
                        "type": "sha_changed",
                        "filename": filename,
                        "expected": row["sha256"],
                        "actual": file_sha256(image),
                    }
                )
            if not self.frozen:
                bucket = self.bucket_of(image)
                label = normalize_label(row.get("label"))
                if label and bucket in BUCKET_LABEL and LABEL_BUCKET.get(label) != bucket:
                    result.append(
                        {
                            "type": "label_dir_mismatch",
                            "filename": filename,
                            "label": label,
                            "bucket": bucket,
                        }
                    )
        # Unknown files check
        if self.frozen:
            if self.images_dir.is_dir():
                for path in sorted(self.images_dir.iterdir()):
                    if path.is_file() and path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif"}:
                        if path.name not in known:
                            result.append({"type": "unknown_file", "filename": path.name, "location": str(path)})
        else:
            for bucket in BUCKETS:
                directory = self.root / bucket
                if not directory.is_dir():
                    continue
                for path in sorted(directory.iterdir()):
                    if path.is_file() and path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif"}:
                        if path.name not in known:
                            result.append({"type": "unknown_file", "filename": path.name, "bucket": bucket})
        result.extend(self.reconcile_actions())
        return result

    # -------------------------------------------------------------- labels ops
    def label_items(
        self,
        filenames: Iterable[str],
        label: str,
        note: str | None = None,
        *,
        expected_revision: str | None = None,
    ) -> dict[str, Any]:
        normalized = normalize_label(label)
        names = list(dict.fromkeys(_safe_name(name) for name in filenames))
        if not names:
            raise TriageError("至少需要一个文件名", code="empty_selection")
        table = self.load_labels()
        rows_by_name = {row["filename"]: row for row in table.rows}
        missing = [name for name in names if name not in rows_by_name]
        if missing:
            raise NotFoundError(f"标签表中不存在：{', '.join(missing[:5])}", code="unknown_file")
        action_items = []
        for name in names:
            row = rows_by_name[name]
            action_items.append(
                {
                    "filename": name,
                    "sha256": row.get("sha256", ""),
                    "old_label": row.get("label", ""),
                    "new_label": normalized,
                    "old_note": row.get("note", ""),
                    "new_note": row.get("note", "") if note is None else note,
                }
            )
        expected = table.revision if expected_revision is None else expected_revision

        def perform(_action: dict[str, Any]) -> dict[str, Any]:
            current = self.load_labels()
            if current.revision != table.revision:
                raise ConflictError("labels.tsv 已被外部修改，请重新载入后再提交", code="external_edit")
            name_set = set(names)
            for row in current.rows:
                if row["filename"] in name_set:
                    row["label"] = normalized
                    if note is not None:
                        row["note"] = note
            revision = self.save_labels(current.columns, current.rows, expected_revision=expected)
            return {"revision": revision, "updated": names}

        return self._run_action("label", action_items, perform)

    # ---------------------------------------------------------------- moving ops
    def _move_plan(
        self,
        names: list[str],
        to_bucket: str,
        *,
        label_after: str | None,
        rows_by_name: dict[str, dict[str, str]],
    ) -> list[dict[str, Any]]:
        target_dir = self.root / to_bucket
        target_dir.mkdir(parents=True, exist_ok=True)
        planned: list[dict[str, Any]] = []
        occupied: set[Path] = set()
        for name in names:
            row = rows_by_name[name]
            source = self.find_image(name, row.get("location", ""))
            if source is None:
                raise NotFoundError(f"找不到图片：{name}", code="missing_file")
            sha = file_sha256(source)
            if row.get("sha256") and row["sha256"] != sha:
                raise ConflictError(f"文件哈希与标签不一致：{name}", code="sha_changed")
            target = target_dir / name
            if target.exists() or target in occupied:
                stem, suffix = target.stem, target.suffix
                index = 1
                while True:
                    candidate = target_dir / f"{stem}-{index}{suffix}"
                    if not candidate.exists() and candidate not in occupied:
                        target = candidate
                        break
                    index += 1
            occupied.add(target)
            planned.append(
                {
                    "filename": name,
                    "sha256": sha,
                    "from": str(source),
                    "to": str(target),
                    "bucket": to_bucket,
                    "old_label": row.get("label", ""),
                    "new_label": row.get("label", "") if label_after is None else label_after,
                    "old_note": row.get("note", ""),
                    "new_note": row.get("note", ""),
                    "old_location": row.get("location", ""),
                }
            )
        return planned

    def move_items(
        self,
        filenames: Iterable[str],
        to_bucket: str,
        *,
        label_mode: str = "move",
        expected_revision: str | None = None,
    ) -> dict[str, Any]:
        if self.frozen:
            raise ReadOnlyError("annotation/ 是只读目录，禁止移动已有基准图片；请先复制到普通工作区")
        if to_bucket not in BUCKETS:
            raise TriageError(f"未知目标桶：{to_bucket}", code="invalid_bucket")
        if label_mode not in ("move", "label_and_move"):
            raise TriageError(f"未知移动模式：{label_mode}", code="invalid_mode")
        names = list(dict.fromkeys(_safe_name(name) for name in filenames))
        if not names:
            raise TriageError("至少需要一个文件名", code="empty_selection")
        table = self.load_labels()
        if expected_revision is not None and expected_revision != table.revision:
            raise ConflictError("labels.tsv 已被外部修改，请重新载入后再提交", code="external_edit")
        rows_by_name = {row["filename"]: row for row in table.rows}
        missing = [name for name in names if name not in rows_by_name]
        if missing:
            raise NotFoundError(f"标签表中不存在：{', '.join(missing[:5])}", code="unknown_file")
        label_after = BUCKET_LABEL[to_bucket] if label_mode == "label_and_move" else None
        planned = self._move_plan(names, to_bucket, label_after=label_after, rows_by_name=rows_by_name)
        action_type = "label_and_move" if label_mode == "label_and_move" else "move"

        def perform(_action: dict[str, Any]) -> dict[str, Any]:
            for item in planned:
                src, dst = Path(item["from"]), Path(item["to"])
                if not src.is_file():
                    raise ConflictError(f"源文件已不存在：{src.name}", code="missing_file")
                if dst.exists():
                    raise ConflictError(f"目标文件已存在：{dst.name}", code="target_exists")
                if file_sha256(src) != item["sha256"]:
                    raise ConflictError(f"移动前哈希校验失败：{src.name}", code="sha_changed")
                shutil.move(str(src), str(dst))
            current = self.load_labels()
            if expected_revision is not None and current.revision != expected_revision:
                raise ConflictError("labels.tsv 已被外部修改，请重新载入后再提交", code="external_edit")
            if label_mode == "label_and_move":
                plan_by_name = {item["filename"]: item for item in planned}
                for row in current.rows:
                    item = plan_by_name.get(row["filename"])
                    if item is not None:
                        row["label"] = label_after or ""
                        try:
                            row["location"] = Path(item["to"]).relative_to(self.root).as_posix()
                        except ValueError:
                            row["location"] = item["to"]
            revision = self.save_labels(
                current.columns,
                current.rows,
                expected_revision=current.revision,
                backup=False,
            ) if label_mode == "label_and_move" else current.revision
            return {"revision": revision, "moved": len(planned), "bucket": to_bucket}

        return self._run_action(action_type, planned, perform)

    # -------------------------------------------------------------------- undo
    def undo_last(self, action_id: str | None = None) -> dict[str, Any]:
        actions = self.actions()
        committed = [
            a
            for a in actions
            if a.get("status") == "committed" and a.get("type") in ("label", "move", "label_and_move")
        ]
        if not committed:
            raise TriageError("没有可以撤销的动作", code="nothing_to_undo")
        latest = committed[-1]
        if action_id is not None and action_id != latest.get("action_id"):
            raise ConflictError("只能撤销最近一次动作", code="not_latest_action")
        if self.frozen and latest.get("type") in ("move", "label_and_move"):
            raise ReadOnlyError("冻结目录不能撤销移动动作")
        items = latest.get("items", [])
        current = self.load_labels()
        rows_by_name = {row["filename"]: row for row in current.rows}
        # Verify current state equals post-action state before reversing.
        for item in items:
            name = item["filename"]
            row = rows_by_name.get(name)
            if row is None:
                raise ConflictError(f"撤销目标已不存在：{name}", code="missing_file")
            if item.get("to"):
                target = Path(item["to"])
                if not target.is_file():
                    raise ConflictError(f"待撤销目标文件不存在：{name}", code="missing_file")
                if item.get("sha256") and file_sha256(target) != item["sha256"]:
                    raise ConflictError(f"目标文件已被改动：{name}", code="sha_changed")
            if latest.get("type") in ("label", "label_and_move"):
                if row.get("label") != item.get("new_label", ""):
                    raise ConflictError(f"标签已被外部修改：{name}", code="external_edit")
        reverse_items = []
        for item in items:
            reverse_items.append(
                {
                    **item,
                    "from": item.get("to", ""),
                    "to": item.get("from", ""),
                    "old_label": item.get("new_label", ""),
                    "new_label": item.get("old_label", ""),
                    "old_note": item.get("new_note", ""),
                    "new_note": item.get("old_note", ""),
                }
            )

        def perform(_action: dict[str, Any]) -> dict[str, Any]:
            if latest.get("type") in ("move", "label_and_move"):
                for item in items:
                    target = Path(item["to"])
                    source = Path(item["from"])
                    if source.exists():
                        raise ConflictError(f"原位置已存在同名文件：{source.name}", code="target_exists")
                    source.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(target), str(source))
            fresh = self.load_labels()
            if latest.get("type") in ("label", "label_and_move"):
                for row in fresh.rows:
                    for item in items:
                        if row["filename"] == item["filename"]:
                            row["label"] = item.get("old_label", "")
                            row["note"] = item.get("old_note", "")
                            if item.get("old_location"):
                                row["location"] = item["old_location"]
            revision = (
                self.save_labels(fresh.columns, fresh.rows, expected_revision=fresh.revision)
                if latest.get("type") in ("label", "label_and_move")
                else fresh.revision
            )
            return {"revision": revision, "undone_action": latest.get("action_id")}

        return self._run_action("undo", reverse_items, perform, extra={"undone_action": latest.get("action_id")})

    # ------------------------------------------------------------ export/import
    def export_labels_text(self, *, bom: bool = False) -> str:
        table = self.load_labels()
        columns = list(LABEL_COLUMNS)
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=columns, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        for row in table.rows:
            writer.writerow({column: str(row.get(column, "")) for column in columns})
        text = output.getvalue()
        return ("\ufeff" + text) if bom else text

    def import_labels(self, source: Path | str, *, expected_revision: str | None = None) -> dict[str, Any]:
        incoming_text, encoding = _decode_text(Path(source).read_bytes())
        reader = csv.DictReader(io.StringIO(incoming_text), delimiter="\t")
        incoming_rows = list(reader)
        table = self.load_labels()
        if expected_revision is not None and expected_revision != table.revision:
            raise ConflictError("labels.tsv 已被外部修改，请重新载入后再提交", code="external_edit")
        by_name = {row["filename"]: row for row in table.rows}
        additions = 0
        updates = 0
        skipped = 0
        for raw in incoming_rows:
            filename = (raw.get("filename") or raw.get("file") or "").strip()
            if not filename:
                skipped += 1
                continue
            filename = _safe_name(filename)
            raw_label = (raw.get("label") or "").strip()
            label = normalize_label(raw_label)
            note = (raw.get("note") or "").strip()
            if filename in by_name:
                row = by_name[filename]
                if row.get("label") != label or row.get("note") != note:
                    row["label"] = label
                    row["note"] = note
                    updates += 1
                else:
                    skipped += 1
            else:
                row = {column: "" for column in LABEL_COLUMNS}
                row.update(
                    {
                        "filename": filename,
                        "label": label,
                        "note": note,
                        "source": (raw.get("source") or "imported").strip(),
                        "split": (raw.get("split") or "pool").strip(),
                        "sieve_verdict": (raw.get("sieve_verdict") or "").strip(),
                    }
                )
                table.rows.append(row)
                by_name[filename] = row
                additions += 1
        revision = self.save_labels(table.columns, table.rows, expected_revision=table.revision)
        return {"revision": revision, "added": additions, "updated": updates, "skipped": skipped}


# ------------------------------------------------------------------ collect
def _report_image_map(report_path: Path) -> list[dict[str, Any]]:
    try:
        payload = json.loads(Path(report_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TriageError(f"无法读取报告：{report_path}：{exc}", code="invalid_report") from exc
    images = payload.get("images")
    if not isinstance(images, list):
        raise TriageError(f"报告缺少 images 列表：{report_path}", code="invalid_report")
    return images


def _measures_and_flags(image: dict[str, Any]) -> tuple[dict[str, float], list[str]]:
    measures: dict[str, float] = {}
    flags: list[str] = []
    for result in image.get("results", []):
        for key, value in (result.get("measures") or {}).items():
            try:
                measures[key] = float(value)
            except (TypeError, ValueError):
                continue
        for flag in result.get("flags", []):
            code = flag.get("code")
            if code:
                flags.append(str(code))
    return measures, flags


def _parse_candidate_image(image: dict[str, Any], root: Path) -> dict[str, Any] | None:
    path = Path(image.get("path", ""))
    filename = path.name or Path(image.get("rel_path", "")).name
    if not filename or not path.is_file():
        return None
    try:
        filename = _safe_name(filename)
    except TriageError:
        return None
    measures, flags = _measures_and_flags(image)
    return {
        "image": image,
        "filename": filename,
        "path": path,
        "sha256": image.get("sha256") or file_sha256(path),
        "verdict": image.get("verdict", "keep"),
        "measures": measures,
        "flags": flags,
        "width": int(image.get("width") or 0),
        "height": int(image.get("height") or 0),
        "prompt": (image.get("meta") or {}).get("prompt_full") or (image.get("meta") or {}).get("prompt_base") or "",
        "meta": image.get("meta") or {},
    }


def _candidate_reason(c: dict[str, Any]) -> str:
    parts = [f"verdict={c['verdict']}"]
    score = c["measures"].get("aesthetic_score")
    if score is not None:
        parts.append(f"aesthetic={score:.2f} (距 3.5={abs(score - 3.5):.2f}, 距 4.5={abs(score - 4.5):.2f})")
    clip = c["measures"].get("clip_similarity")
    if clip is not None:
        parts.append(f"clip={clip:.3f} (距阈值={abs(clip - 0.22):.3f})")
    if "semantic_inference_failed" in c["flags"]:
        parts.append("semantic_inference_failed")
    if c["flags"]:
        parts.append("flags=" + ",".join(sorted(set(c["flags"]))[:4]))
    return "; ".join(parts)


def _boundary_score(c: dict[str, Any]) -> float:
    score = 0.0
    if c["verdict"] == "review":
        score += 10.0
    elif c["verdict"] == "reject":
        score += 2.0
    elif c["verdict"] == "keep":
        score += 1.0
    aesthetic = c["measures"].get("aesthetic_score")
    if aesthetic is not None:
        distance = min(abs(aesthetic - 3.5), abs(aesthetic - 4.5))
        score += max(0.0, 2.0 - distance) * 4.0
    clip = c["measures"].get("clip_similarity")
    if clip is not None:
        distance = abs(clip - 0.22)
        score += max(0.0, 0.2 - distance) * 4.0
    if "semantic_inference_failed" in c["flags"]:
        score += 3.0
    if any(flag in c["flags"] for flag in ("aesthetic_too_low", "aesthetic_low", "clip_similarity_low", "ocr_text_detected")):
        score += 1.0
    return score


def _select_candidates(
    candidates: list[dict[str, Any]],
    *,
    count: int,
    strategy: str,
    seed: int,
    max_per_prompt: int,
    min_per_verdict: int,
    max_per_cluster: int = 2,
    cluster_distance: int = 10,
) -> list[dict[str, Any]]:
    if count <= 0:
        return []
    if strategy not in ("boundary", "stratified", "random"):
        raise TriageError(f"未知采集策略：{strategy}", code="invalid_strategy")
    import random

    rng = random.Random(seed)
    selected: list[dict[str, Any]] = []
    used_hashes: set[int] = set()
    cluster_hashes: list[tuple[int, int]] = []  # (dhash, count)
    prompt_count: dict[str, int] = {}
    verdict_count: dict[str, int] = {}

    def prompt_key(c: dict[str, Any]) -> str:
        return c["prompt"] or c["filename"]

    def can_add(c: dict[str, Any]) -> bool:
        if prompt_key(c) in prompt_count and prompt_count[prompt_key(c)] >= max_per_prompt:
            return False
        d = c.get("dhash")
        if d is not None:
            for existing, used in cluster_hashes:
                if bin(existing ^ d).count("1") <= cluster_distance and used >= max_per_cluster:
                    return False
        return True

    def add(c: dict[str, Any]) -> None:
        selected.append(c)
        prompt_count[prompt_key(c)] = prompt_count.get(prompt_key(c), 0) + 1
        verdict_count[c["verdict"]] = verdict_count.get(c["verdict"], 0) + 1
        d = c.get("dhash")
        if d is not None:
            for idx, (existing, used) in enumerate(cluster_hashes):
                if bin(existing ^ d).count("1") <= cluster_distance:
                    cluster_hashes[idx] = (existing, used + 1)
                    break
            else:
                cluster_hashes.append((d, 1))

    def ordered() -> list[dict[str, Any]]:
        if strategy == "boundary":
            return sorted(candidates, key=lambda c: (-_boundary_score(c), c["filename"]))
        if strategy == "random":
            pool = list(candidates)
            rng.shuffle(pool)
            return pool
        # stratified: round-robin across verdict/size/prompt-strata-ish groups
        groups: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
        for c in candidates:
            key = (c["verdict"], c["width"], c["height"], (c["meta"].get("fields") or {}).get("motif", [""])[0] if (c["meta"].get("fields") or {}).get("motif") else "")
            groups.setdefault(key, []).append(c)
        for group in groups.values():
            rng.shuffle(group)
        ordered_pool: list[dict[str, Any]] = []
        while any(groups.values()):
            for key in sorted(groups):
                group = groups[key]
                if group:
                    ordered_pool.append(group.pop())
        return ordered_pool

    pool = ordered()
    # Preserve a few keep and reject samples first so the pool is not all review.
    for verdict in ("keep", "reject"):
        picked = 0
        for c in pool:
            if c["verdict"] != verdict or c.get("_picked"):
                continue
            if can_add(c):
                c["_picked"] = True
                add(c)
                picked += 1
                if picked >= min_per_verdict or len(selected) >= count:
                    break
            if len(selected) >= count:
                break
    for c in pool:
        if len(selected) >= count:
            break
        if c.get("_picked"):
            continue
        if can_add(c):
            c["_picked"] = True
            add(c)
    for c in selected:
        c.pop("_picked", None)
    # Attach reasons
    for c in selected:
        c["reason"] = _candidate_reason(c) if strategy == "boundary" else f"strategy={strategy}; verdict={c['verdict']}"
    return selected


def collect_candidates(
    store: TriageStore,
    report_path: Path | str,
    *,
    count: int = 30,
    strategy: str = "boundary",
    seed: int = 42,
    max_per_prompt: int = 2,
    min_per_verdict: int = 2,
    max_bytes: int | None = None,
    dry_run: bool = True,
) -> dict[str, Any]:
    if not store.frozen:
        raise TriageError("collect 目标必须是 annotation 目录", code="not_annotation")
    images = _report_image_map(Path(report_path))
    table = store.load_labels()
    known_names = {row["filename"] for row in table.rows}
    known_sha = {row.get("sha256") for row in table.rows if row.get("sha256")}
    if store.images_dir.is_dir():
        for path in store.images_dir.iterdir():
            if path.is_file() and path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif"}:
                known_names.add(path.name)
                try:
                    known_sha.add(file_sha256(path))
                except OSError:
                    pass
    candidates: list[dict[str, Any]] = []
    skipped_missing = 0
    skipped_duplicate = 0
    for image in images:
        c = _parse_candidate_image(image, store.root)
        if c is None:
            skipped_missing += 1
            continue
        if c["sha256"] in known_sha:
            skipped_duplicate += 1
            continue
        c["dhash"] = _dhash(c["path"])
        candidates.append(c)
    selected = _select_candidates(
        candidates,
        count=count,
        strategy=strategy,
        seed=seed,
        max_per_prompt=max_per_prompt,
        min_per_verdict=min_per_verdict,
    )
    total_bytes = sum(c["path"].stat().st_size for c in selected)
    warnings: list[str] = []
    if max_bytes is not None and total_bytes > max_bytes:
        warnings.append(f"选中总大小 {total_bytes} 超过 --max-bytes {max_bytes}，未复制")
        selected = []
    elif total_bytes:
        free = shutil.disk_usage(store.images_dir if store.images_dir.exists() else store.root).free
        if free < total_bytes:
            warnings.append(f"磁盘剩余空间不足：需要 {total_bytes}，剩余 {free}")
            selected = []
    has_semantic = any(
        any(k in c["measures"] for k in ("aesthetic_score", "clip_similarity")) for c in candidates
    )
    if not has_semantic:
        warnings.append("报告缺少 semantic measures，boundary 策略已降级为 verdict + flags")
    selected_public = []
    for c in selected:
        item = dict(c)
        item.pop("image", None)
        if isinstance(item.get("path"), Path):
            item["path"] = str(item["path"])
        selected_public.append(item)
    return {
        "dry_run": dry_run,
        "report": str(report_path),
        "strategy": strategy,
        "seed": seed,
        "selected": selected_public,
        "total_candidates": len(candidates),
        "skipped_missing": skipped_missing,
        "skipped_duplicate": skipped_duplicate,
        "total_bytes": total_bytes,
        "warnings": warnings,
    }


def _location_for(store: TriageStore, filename: str, existing_rows: list[dict[str, str]]) -> str:
    for row in existing_rows:
        loc = row.get("location", "")
        if "/images/" in loc:
            return loc.rsplit("/", 1)[0] + "/" + filename
    return (store.images_dir / filename).resolve().as_posix()


def collect_commit(
    store: TriageStore,
    report_path: Path | str,
    *,
    count: int = 30,
    strategy: str = "boundary",
    seed: int = 42,
    max_per_prompt: int = 2,
    min_per_verdict: int = 2,
    max_bytes: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    preview = collect_candidates(
        store,
        report_path,
        count=count,
        strategy=strategy,
        seed=seed,
        max_per_prompt=max_per_prompt,
        min_per_verdict=min_per_verdict,
        max_bytes=max_bytes,
        dry_run=True,
    )
    if dry_run:
        return preview
    selected = preview["selected"]
    if not selected:
        return preview
    table = store.load_labels()
    images_dir = store.images_dir
    images_dir.mkdir(parents=True, exist_ok=True)
    batch = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]
    source_tag = f"pool-{batch}"
    copied: list[dict[str, Any]] = []
    new_rows: list[dict[str, str]] = []
    existing_names = {row["filename"] for row in table.rows} | {p.name for p in images_dir.iterdir() if p.is_file()}
    try:
        for c in selected:
            target_name = c["filename"]
            if target_name in existing_names:
                target_name = f"{Path(c['filename']).stem}-{c['sha256'][:8]}{Path(c['filename']).suffix}"
            if target_name in existing_names:
                target_name = f"{Path(target_name).stem}-{uuid.uuid4().hex[:4]}{Path(target_name).suffix}"
            target = images_dir / target_name
            tmp = target.with_name(target.name + ".part")
            shutil.copy2(Path(c["path"]), tmp)
            if file_sha256(tmp) != c["sha256"]:
                tmp.unlink(missing_ok=True)
                raise ConflictError(f"复制后哈希校验失败：{c['filename']}", code="sha_changed")
            os.replace(tmp, target)
            existing_names.add(target_name)
            location = _location_for(store, target_name, table.rows)
            row = {column: "" for column in LABEL_COLUMNS}
            row.update(
                {
                    "filename": target_name,
                    "label": "",
                    "note": "",
                    "source": source_tag,
                    "location": location,
                    "split": "pool",
                    "sieve_verdict": c["verdict"],
                    "sha256": c["sha256"],
                }
            )
            new_rows.append(row)
            copied.append(
                {
                    "filename": target_name,
                    "original_name": c["filename"],
                    "sha256": c["sha256"],
                    "source_path": str(c["path"]),
                    "batch": batch,
                    "reason": c.get("reason", ""),
                    "split": "pool",
                }
            )
        revision = store.save_labels(table.columns, table.rows + new_rows, expected_revision=table.revision)
        # Save selected report subset and collect log.
        reports_dir = store.root / "reports"
        reports_dir.mkdir(parents=True, exist_ok=True)
        subset_path = reports_dir / f"pool-{batch}.json"
        orig_report = json.loads(Path(report_path).read_text(encoding="utf-8"))
        selected_names = {c["filename"] for c in selected}
        orig_report["images"] = [
            image for image in orig_report.get("images", [])
            if Path(image.get("path", "")).name in selected_names
        ]
        _atomic_write(subset_path, json.dumps(orig_report, ensure_ascii=False, indent=2).encode("utf-8"))
        log_entry = {
            "schema_version": SCHEMA_VERSION,
            "batch": batch,
            "report": str(report_path),
            "strategy": strategy,
            "seed": seed,
            "created_at": _now(),
            "items": copied,
        }
        _append_jsonl(store.collect_log_path, log_entry)
    except Exception:
        # Best effort rollback of files copied in this batch.
        for item in copied:
            target = images_dir / item["filename"]
            if target.exists():
                target.rename(target.with_name(target.name + ".failed"))
        raise
    return {
        "dry_run": False,
        "batch": batch,
        "revision": revision,
        "copied": copied,
        "report_subset": str(subset_path),
        "total_bytes": preview["total_bytes"],
        "warnings": preview["warnings"],
    }


def collect_undo(store: TriageStore, batch: str, *, yes: bool = False) -> dict[str, Any]:
    if not store.frozen:
        raise TriageError("collect undo 只能用于 annotation 目录", code="not_annotation")
    log_entries = _read_jsonl(store.collect_log_path)
    entry = next((item for item in reversed(log_entries) if item.get("batch") == batch and item.get("items")), None)
    if entry is None:
        raise NotFoundError(f"找不到采集批次：{batch}", code="unknown_batch")
    items = entry.get("items", [])
    if not yes:
        return {"dry_run": True, "batch": batch, "items": items, "count": len(items)}
    table = store.load_labels()
    names = {item["filename"] for item in items}
    by_name = {row["filename"]: row for row in table.rows}
    quarantine = store.meta_dir / "collect-undo" / batch
    quarantine.mkdir(parents=True, exist_ok=True)
    moved = []
    skipped = []
    for item in items:
        name = item["filename"]
        src = store.images_dir / name
        row = by_name.get(name)
        if not src.is_file() or row is None:
            skipped.append({"filename": name, "reason": "missing"})
            continue
        if file_sha256(src) != item.get("sha256"):
            skipped.append({"filename": name, "reason": "sha_changed"})
            continue
        dst = _unique_name(quarantine, name)
        shutil.move(str(src), str(dst))
        moved.append({"filename": name, "from": str(src), "to": str(dst)})
    remaining_rows = [row for row in table.rows if row["filename"] not in {m["filename"] for m in moved}]
    revision = store.save_labels(table.columns, remaining_rows, expected_revision=table.revision)
    _append_jsonl(
        store.collect_log_path,
        {
            "schema_version": SCHEMA_VERSION,
            "batch": batch,
            "action": "undo",
            "ts": _now(),
            "moved": moved,
            "skipped": skipped,
            "revision": revision,
        },
    )
    return {"dry_run": False, "batch": batch, "moved": moved, "skipped": skipped, "revision": revision}


def import_report_to_triage(
    report_path: Path | str,
    workdir: Path | str,
    *,
    mode: str = "copy",
    dry_run: bool = True,
) -> dict[str, Any]:
    if mode not in ("copy", "move"):
        raise TriageError(f"未知导入模式：{mode}", code="invalid_mode")
    workdir = Path(workdir)
    if is_annotation_root(workdir):
        raise ReadOnlyError("不能向冻结的 annotation/ 目录导入三桶；请用普通 triage 工作区")
    images = _report_image_map(Path(report_path))
    planned = []
    for image in images:
        path = Path(image.get("path", ""))
        filename = path.name or Path(image.get("rel_path", "")).name
        if not filename or not path.is_file():
            continue
        verdict = image.get("verdict", "keep")
        if verdict not in BUCKETS:
            verdict = "review"
        target = workdir / verdict / filename
        if target.exists():
            target = _unique_name(workdir / verdict, filename)
        planned.append(
            {
                "filename": target.name,
                "original": filename,
                "sha256": image.get("sha256") or file_sha256(path),
                "source": str(path),
                "to": str(target),
                "verdict": verdict,
            }
        )
    if dry_run:
        return {"dry_run": True, "planned": planned, "mode": mode}
    workdir.mkdir(parents=True, exist_ok=True)
    for bucket in BUCKETS:
        (workdir / bucket).mkdir(parents=True, exist_ok=True)
    store = TriageStore(workdir)
    table = store.load_labels()
    by_name = {row["filename"]: row for row in table.rows}
    actions = []
    for item in planned:
        src = Path(item["source"])
        dst = Path(item["to"])
        dst.parent.mkdir(parents=True, exist_ok=True)
        if mode == "move":
            shutil.move(str(src), str(dst))
        else:
            shutil.copy2(src, dst)
        if file_sha256(dst) != item["sha256"]:
            raise ConflictError(f"导入后哈希校验失败：{item['filename']}", code="sha_changed")
        if item["filename"] not in by_name:
            row = {column: "" for column in LABEL_COLUMNS}
            row.update(
                {
                    "filename": item["filename"],
                    "label": "",
                    "note": "",
                    "source": Path(report_path).name,
                    "location": f"{item['verdict']}/{item['filename']}",
                    "split": f"work-{workdir.name}",
                    "sieve_verdict": item["verdict"],
                    "sha256": item["sha256"],
                }
            )
            table.rows.append(row)
            by_name[item["filename"]] = row
        actions.append(
            {
                "filename": item["filename"],
                "sha256": item["sha256"],
                "from": item["source"],
                "to": str(dst),
                "bucket": item["verdict"],
                "old_label": "",
                "new_label": "",
            }
        )
    revision = store.save_labels(table.columns, table.rows, expected_revision=table.revision)
    store._run_action(
        "import",
        actions,
        lambda _action: {"revision": revision, "mode": mode, "imported": len(actions)},
    )
    return {"dry_run": False, "imported": len(actions), "revision": revision, "mode": mode, "items": planned}
