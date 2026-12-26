from __future__ import annotations

import csv
import functools
import hashlib
import io
import json
import os
import re
import shutil
import threading
import uuid
from contextlib import contextmanager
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
UNDOABLE_TYPES = ("label", "move", "label_and_move", "import", "conflict_resolve")
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif"}
VERSION_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
MAX_BACKUPS = 20


class TriageError(RuntimeError):
    status = 400
    code = "bad_request"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status: int | None = None,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message)
        if code is not None:
            self.code = code
        if status is not None:
            self.status = status
        self.details = details or {}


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


def _locked_method(fn):
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        with self.lock():
            return fn(self, *args, **kwargs)

    return wrapper


def _locked_store(fn):
    @functools.wraps(fn)
    def wrapper(store, *args, **kwargs):
        with store.lock():
            return fn(store, *args, **kwargs)

    return wrapper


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
        self.ignored_path = self.meta_dir / "ignored-conflicts.json"
        self.jobs_dir = self.meta_dir / "jobs"
        self._lock_path = self.root / ".triage.lock"
        self._rlock = threading.RLock()
        self._lock_depth = 0
        self._lock_handle = None
        self.max_backups = MAX_BACKUPS
        self._sha_cache: dict[tuple[str, int, int], str] = {}

    @contextmanager
    def lock(self):
        with self._rlock:
            if self._lock_depth == 0:
                self._lock_path.parent.mkdir(parents=True, exist_ok=True)
                handle = self._lock_path.open("a+")
                try:
                    try:
                        import fcntl

                        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                    except (ImportError, OSError):
                        pass
                    self._lock_handle = handle
                except Exception:
                    handle.close()
                    raise
            self._lock_depth += 1
            try:
                yield
            finally:
                self._lock_depth -= 1
                if self._lock_depth == 0:
                    handle = self._lock_handle
                    self._lock_handle = None
                    if handle is not None:
                        try:
                            try:
                                import fcntl

                                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                            except (ImportError, OSError):
                                pass
                        finally:
                            handle.close()

    def _cached_sha(self, path: Path) -> str:
        stat = path.stat()
        key = (str(path), stat.st_mtime_ns, stat.st_size)
        cached = self._sha_cache.get(key)
        if cached is not None:
            return cached
        digest = file_sha256(path)
        self._sha_cache[key] = digest
        return digest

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
        self._prune_backups()
        return target

    def _prune_backups(self) -> None:
        if not self.backup_dir.is_dir() or self.max_backups <= 0:
            return
        files = sorted(
            (p for p in self.backup_dir.glob(f"{self.labels_path.stem}-*{self.labels_path.suffix}") if p.is_file()),
            key=lambda p: (p.stat().st_mtime_ns, p.name),
        )
        for old in files[: max(0, len(files) - self.max_backups)]:
            old.unlink(missing_ok=True)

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
            if not row.get("filename") or "Zone.Identifier" in row["filename"]:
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
        with self.lock():
            current = _revision(path)
            if expected_revision is not None and current != expected_revision:
                raise ConflictError(
                    "labels.tsv 已被外部修改，请重新载入后再提交",
                    code="external_edit",
                )
            if self.labels_path.is_file() and backup:
                self._backup_labels()
            _atomic_write(path, self._serialize_labels(columns, rows))
            return _revision(path)

    # ----------------------------------------------------------------- actions
    def append_action(self, action: dict[str, Any]) -> None:
        with self.lock():
            _append_jsonl(self.actions_path, action)

    def actions(self) -> list[dict[str, Any]]:
        return _read_jsonl(self.actions_path)

    def _consumed_action_ids(self, actions: list[dict[str, Any]] | None = None) -> set[str]:
        entries = actions if actions is not None else self.actions()
        consumed: set[str] = set()
        for action in entries:
            if action.get("status") == "committed" and action.get("type") == "undo" and action.get("undone_action"):
                consumed.add(str(action["undone_action"]))
        return consumed

    def _undoable_actions(self, actions: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        entries = actions if actions is not None else self.actions()
        consumed = self._consumed_action_ids(entries)
        return [
            action
            for action in entries
            if action.get("status") == "committed"
            and action.get("type") in UNDOABLE_TYPES
            and action.get("action_id") not in consumed
        ]

    def latest_action_id(self) -> str | None:
        undoable = self._undoable_actions()
        return undoable[-1].get("action_id") if undoable else None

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

    def _run_action(
        self,
        action_type: str,
        items: list[dict[str, Any]],
        perform,
        extra=None,
        *,
        batch_id: str | None = None,
    ) -> dict[str, Any]:
        action = self._make_action(action_type, items, status="intent", extra=extra, batch_id=batch_id)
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
    @_locked_method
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
    def _conflict_id(self, conflict_type: str, filename: str, facts: dict[str, Any]) -> str:
        canonical = json.dumps([conflict_type, filename, facts], sort_keys=True, ensure_ascii=False)
        return hashlib.sha1(canonical.encode("utf-8")).hexdigest()[:12]

    def _load_ignored(self) -> dict[str, dict[str, Any]]:
        if not self.ignored_path.is_file():
            return {}
        try:
            payload = json.loads(self.ignored_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        if isinstance(payload, dict):
            return {str(k): dict(v) for k, v in payload.items() if isinstance(v, dict)}
        if isinstance(payload, list):
            return {str(item.get("id")): dict(item) for item in payload if isinstance(item, dict) and item.get("id")}
        return {}

    def _save_ignored(self, data: dict[str, dict[str, Any]]) -> None:
        _atomic_write(self.ignored_path, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))

    def _add_ignored(self, conflict: dict[str, Any], reason: str = "") -> None:
        data = self._load_ignored()
        data[conflict["id"]] = {
            "id": conflict["id"],
            "type": conflict["type"],
            "filename": conflict.get("filename", ""),
            "sha256": conflict.get("sha256", ""),
            "reason": reason,
            "created_at": _now(),
        }
        self._save_ignored(data)

    def _remove_ignored(self, conflict_id: str) -> None:
        data = self._load_ignored()
        if conflict_id in data:
            data.pop(conflict_id, None)
            self._save_ignored(data)

    def _resolved_orphan_ids(self, actions: list[dict[str, Any]] | None = None) -> set[str]:
        entries = actions if actions is not None else self.actions()
        consumed = self._consumed_action_ids(entries)
        resolved: set[str] = set()
        for action in entries:
            if (
                action.get("status") == "committed"
                and action.get("type") == "conflict_resolve"
                and action.get("action_id") not in consumed
                and action.get("resolves_action_id")
                and action.get("resolution") != "ignore"
            ):
                resolved.add(str(action["resolves_action_id"]))
        return resolved

    def _orphan_state(self, action: dict[str, Any]) -> dict[str, Any]:
        move_items = [item for item in action.get("items", []) if item.get("from") and item.get("to")]
        all_pre = True
        all_post = True
        can_rollback = True
        for item in move_items:
            src = Path(item["from"])
            dst = Path(item["to"])
            src_exists, dst_exists = src.is_file(), dst.is_file()
            if src_exists and not dst_exists:
                all_post = False
            elif dst_exists and not src_exists:
                all_pre = False
                if item.get("sha256") and file_sha256(dst) != item["sha256"]:
                    can_rollback = False
            else:
                all_pre = False
                all_post = False
                can_rollback = False
        return {
            "move_items": move_items,
            "all_pre": bool(move_items) and all_pre,
            "all_post": bool(move_items) and all_post,
            "can_rollback": bool(move_items) and can_rollback,
        }

    @_locked_method
    def reconcile_actions(self) -> list[dict[str, Any]]:
        entries = self.actions()
        resolved = self._resolved_orphan_ids(entries)
        by_id: dict[str, list[dict[str, Any]]] = {}
        for entry in entries:
            by_id.setdefault(entry.get("action_id", ""), []).append(entry)
        conflicts: list[dict[str, Any]] = []
        for action_id, items in by_id.items():
            if not action_id or action_id in resolved:
                continue
            statuses = [entry.get("status") for entry in items]
            if "committed" in statuses or "failed" in statuses:
                continue
            last = items[-1]
            move_items = [item for item in last.get("items", []) if item.get("from") and item.get("to")]
            if not move_items or last.get("type") not in ("move", "label_and_move", "import"):
                facts = {"action_id": action_id, "type": last.get("type", ""), "items": len(last.get("items", []))}
                conflicts.append(
                    {
                        "id": self._conflict_id("orphan_action", action_id, facts),
                        "type": "orphan_action",
                        "filename": action_id,
                        "sha256": "",
                        "bucket": "",
                        "action_id": action_id,
                        "detail": "未找到已提交或失败的动作记录",
                        "items": last.get("items", []),
                        "facts": facts,
                        "options": ["mark_failed", "ignore"],
                    }
                )
                continue
            state = self._orphan_state(last)
            if state["all_post"]:
                self.append_action({**last, "status": "committed", "ts": _now(), "result": {"recovered": True}})
            elif state["all_pre"]:
                self.append_action({**last, "status": "failed", "ts": _now(), "error": "rolled_back_on_startup"})
            else:
                facts = {
                    "action_id": action_id,
                    "items": [
                        {
                            "from": item.get("from", ""),
                            "to": item.get("to", ""),
                            "from_exists": Path(item.get("from", "")).is_file(),
                            "to_exists": Path(item.get("to", "")).is_file(),
                        }
                        for item in move_items
                    ],
                }
                options = ["ignore"]
                if state["all_pre"]:
                    options.append("mark_failed")
                if state["all_post"]:
                    options.append("mark_committed")
                if state["can_rollback"]:
                    options.append("rollback")
                conflicts.append(
                    {
                        "id": self._conflict_id("orphan_action", action_id, facts),
                        "type": "orphan_action",
                        "filename": action_id,
                        "sha256": "",
                        "bucket": "",
                        "action_id": action_id,
                        "detail": "动作中断且文件状态不一致",
                        "items": move_items,
                        "facts": facts,
                        "options": options,
                    }
                )
        return conflicts

    def _detect_conflicts(self) -> list[dict[str, Any]]:
        table = self.load_labels()
        result: list[dict[str, Any]] = []
        grouped: dict[str, list[dict[str, str]]] = {}
        for row in table.rows:
            grouped.setdefault(row["filename"], []).append(row)
        for filename, rows in grouped.items():
            if len(rows) > 1:
                facts = {
                    "count": len(rows),
                    "rows": [
                        {"label": r.get("label", ""), "sha256": r.get("sha256", ""), "note": r.get("note", "")}
                        for r in rows
                    ],
                }
                result.append(
                    {
                        "id": self._conflict_id("duplicate_filename", filename, facts),
                        "type": "duplicate_filename",
                        "filename": filename,
                        "sha256": rows[0].get("sha256", ""),
                        "bucket": "",
                        "detail": f"标签表中出现 {len(rows)} 行同名记录",
                        "count": len(rows),
                        "facts": facts,
                        "options": ["keep_first", "ignore"],
                    }
                )
        known: set[str] = set()
        for row in table.rows:
            filename = row["filename"]
            known.add(filename)
            image = self.find_image(filename, row.get("location", ""))
            if image is None:
                facts = {"location": row.get("location", ""), "sha256": row.get("sha256", ""), "label": row.get("label", "")}
                result.append(
                    {
                        "id": self._conflict_id("missing_file", filename, facts),
                        "type": "missing_file",
                        "filename": filename,
                        "sha256": row.get("sha256", ""),
                        "bucket": "",
                        "location": row.get("location", ""),
                        "detail": "标签存在但找不到图片",
                        "facts": facts,
                        "options": ["remove_label_to_backup", "ignore"],
                    }
                )
                continue
            actual_sha = self._cached_sha(image)
            if row.get("sha256") and actual_sha != row["sha256"]:
                facts = {"expected": row["sha256"], "actual": actual_sha, "location": str(image)}
                result.append(
                    {
                        "id": self._conflict_id("sha_changed", filename, facts),
                        "type": "sha_changed",
                        "filename": filename,
                        "sha256": actual_sha,
                        "bucket": self.bucket_of(image),
                        "expected": row["sha256"],
                        "actual": actual_sha,
                        "location": str(image),
                        "detail": "文件哈希与标签不一致",
                        "facts": facts,
                        "options": ["accept_new_sha", "ignore"],
                    }
                )
            if not self.frozen:
                bucket = self.bucket_of(image)
                label = normalize_label(row.get("label"))
                if label and bucket in BUCKET_LABEL and LABEL_BUCKET.get(label) != bucket:
                    facts = {"label": label, "bucket": bucket, "location": row.get("location", "")}
                    options = ["trust_dir"]
                    if not self.frozen:
                        options.append("trust_label")
                    options.append("ignore")
                    result.append(
                        {
                            "id": self._conflict_id("label_dir_mismatch", filename, facts),
                            "type": "label_dir_mismatch",
                            "filename": filename,
                            "sha256": row.get("sha256", ""),
                            "bucket": bucket,
                            "label": label,
                            "location": str(image),
                            "detail": "标签与所在桶不一致",
                            "facts": facts,
                            "options": options,
                        }
                    )
        if self.frozen:
            if self.images_dir.is_dir():
                for path in sorted(self.images_dir.iterdir()):
                    if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES and not path.name.startswith("."):
                        if path.name not in known:
                            sha = self._cached_sha(path)
                            facts = {"location": str(path), "sha256": sha, "bucket": "images"}
                            result.append(
                                {
                                    "id": self._conflict_id("unknown_file", path.name, facts),
                                    "type": "unknown_file",
                                    "filename": path.name,
                                    "sha256": sha,
                                    "bucket": "images",
                                    "location": str(path),
                                    "detail": "图片存在但标签表没有记录",
                                    "facts": facts,
                                    "options": ["add_blank_label", "ignore"],
                                }
                            )
        else:
            for bucket in BUCKETS:
                directory = self.root / bucket
                if not directory.is_dir():
                    continue
                for path in sorted(directory.iterdir()):
                    if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES and not path.name.startswith("."):
                        if path.name not in known:
                            sha = self._cached_sha(path)
                            facts = {"location": str(path), "sha256": sha, "bucket": bucket}
                            result.append(
                                {
                                    "id": self._conflict_id("unknown_file", path.name, facts),
                                    "type": "unknown_file",
                                    "filename": path.name,
                                    "sha256": sha,
                                    "bucket": bucket,
                                    "location": str(path),
                                    "detail": "图片存在但标签表没有记录",
                                    "facts": facts,
                                    "options": ["add_blank_label", "ignore"],
                                }
                            )
        for item in self.reconcile_actions():
            item.setdefault("options", ["ignore"])
            result.append(item)
        return result

    @_locked_method
    def conflicts(self, *, show_ignored: bool = False) -> list[dict[str, Any]]:
        ignored = self._load_ignored()
        result: list[dict[str, Any]] = []
        for conflict in self._detect_conflicts():
            is_ignored = conflict["id"] in ignored
            conflict["ignored"] = is_ignored
            if is_ignored and not show_ignored:
                continue
            result.append(conflict)
        return result

    @_locked_method
    def resolve_conflict(
        self,
        conflict_id: str,
        resolution: str,
        *,
        expected_revision: str | None = None,
        dry_run: bool = True,
    ) -> dict[str, Any]:
        all_conflicts = self._detect_conflicts()
        conflict = next((item for item in all_conflicts if item["id"] == conflict_id), None)
        if conflict is None:
            raise NotFoundError(f"找不到冲突：{conflict_id}", code="conflict_not_found")
        options = conflict.get("options", [])
        if resolution not in options:
            raise TriageError(
                f"冲突类型 {conflict['type']} 不支持动作：{resolution}",
                code="invalid_resolution",
                details={"options": options},
            )
        table = self.load_labels()
        if expected_revision is not None and expected_revision != table.revision:
            raise ConflictError("labels.tsv 已被外部修改，请重新载入后再提交", code="external_edit")
        resolve_batch = uuid.uuid4().hex
        if dry_run:
            return {
                "dry_run": True,
                "conflict": conflict,
                "resolution": resolution,
                "revision": table.revision,
            }
        ctype = conflict["type"]
        before = None
        before_rows: list[dict[str, str]] | None = None
        file_moves: list[dict[str, Any]] = []
        ignore_id = conflict_id if resolution == "ignore" else ""
        resolves_action_id = conflict.get("action_id", "") if ctype == "orphan_action" else ""
        if ctype == "orphan_action":
            entries = self.actions()
            targets = [a for a in entries if a.get("action_id") == conflict.get("action_id")]
            if not targets or any(a.get("status") in ("committed", "failed") for a in targets):
                raise ConflictError("该动作已不在待处理状态", code="stale_conflict")
            last = targets[-1]
            state = self._orphan_state(last)
            if resolution == "mark_failed" and state["move_items"] and not state["all_pre"]:
                raise ConflictError("文件状态与动作前不一致，不能标为 failed", code="stale_conflict")
            if resolution == "mark_committed" and (not state["move_items"] or not state["all_post"]):
                raise ConflictError("文件状态与动作后不一致，不能标为 committed", code="stale_conflict")
            if resolution == "rollback":
                if not state["can_rollback"]:
                    raise ConflictError("文件状态无法安全回滚", code="stale_conflict")
                for item in state["move_items"]:
                    src, dst = Path(item["from"]), Path(item["to"])
                    if dst.is_file() and not src.exists():
                        file_moves.append(
                            {
                                "filename": item.get("filename", dst.name),
                                "from": str(dst),
                                "to": str(src),
                                "sha256": item.get("sha256", ""),
                            }
                        )
        elif ctype == "duplicate_filename":
            rows = list(table.rows)
            if resolution == "keep_first":
                before_rows = [dict(row) for row in rows]
                first_index = next(i for i, row in enumerate(rows) if row["filename"] == conflict["filename"])
                extras = [row for i, row in enumerate(rows) if row["filename"] == conflict["filename"] and i != first_index]
                archive = self.meta_dir / f"duplicate-rows-{resolve_batch}.tsv"
                self._archive_rows(archive, extras, "duplicate_filename")
                table.rows = [row for i, row in enumerate(rows) if not (row["filename"] == conflict["filename"] and i != first_index)]
        elif ctype == "missing_file":
            if resolution == "remove_label_to_backup":
                rows = list(table.rows)
                before_rows = [dict(row) for row in rows]
                removed = [row for row in rows if row["filename"] == conflict["filename"]]
                archive = self.meta_dir / "orphan-rows.tsv"
                self._archive_rows(archive, removed, "missing_file")
                table.rows = [row for row in rows if row["filename"] != conflict["filename"]]
        elif ctype == "unknown_file":
            if resolution == "add_blank_label":
                rows = list(table.rows)
                before_rows = [dict(row) for row in rows]
                image = Path(conflict["location"])
                if not image.is_file():
                    raise ConflictError("未知文件已不存在", code="missing_file")
                row = {column: "" for column in LABEL_COLUMNS}
                if self.frozen:
                    location = _location_for(self, conflict["filename"], table.rows)
                    split = "pool"
                    source = "unknown-file"
                else:
                    location = f"{conflict.get('bucket', 'review')}/{conflict['filename']}"
                    split = f"work-{self.root.name}"
                    source = "unknown-file"
                row.update(
                    {
                        "filename": conflict["filename"],
                        "label": "",
                        "note": "",
                        "source": source,
                        "location": location,
                        "split": split,
                        "sieve_verdict": "",
                        "sha256": conflict.get("sha256") or self._cached_sha(image),
                    }
                )
                table.rows.append(row)
        elif ctype == "sha_changed":
            if resolution == "accept_new_sha":
                before_rows = [dict(row) for row in table.rows]
                for row in table.rows:
                    if row["filename"] == conflict["filename"]:
                        row["sha256"] = conflict["actual"]
        elif ctype == "label_dir_mismatch":
            if resolution == "trust_dir":
                before_rows = [dict(row) for row in table.rows]
                for row in table.rows:
                    if row["filename"] == conflict["filename"]:
                        row["label"] = BUCKET_LABEL.get(conflict["bucket"], "")
            elif resolution == "trust_label":
                if self.frozen:
                    raise ReadOnlyError("冻结目录不能按标签移动文件")
                image = Path(conflict["location"])
                if not image.is_file():
                    raise ConflictError("冲突文件已不存在", code="missing_file")
                target_bucket = LABEL_BUCKET.get(conflict.get("label", ""), "review")
                target = self.root / target_bucket / conflict["filename"]
                if target.exists():
                    raise ConflictError(f"目标桶已存在同名文件：{target.name}", code="target_exists")
                sha = self._cached_sha(image)
                before_rows = [dict(row) for row in table.rows]
                file_moves.append(
                    {
                        "filename": conflict["filename"],
                        "from": str(image),
                        "to": str(target),
                        "sha256": sha,
                    }
                )
                for row in table.rows:
                    if row["filename"] == conflict["filename"]:
                        row["location"] = f"{target_bucket}/{conflict['filename']}"
        if resolution == "ignore":
            pass
        before = (
            {"columns": list(table.columns), "rows": [dict(row) for row in before_rows]}
            if before_rows is not None
            else None
        )

        def perform(_action: dict[str, Any]) -> dict[str, Any]:
            for move in file_moves:
                src, dst = Path(move["from"]), Path(move["to"])
                if not src.is_file():
                    raise ConflictError(f"源文件已不存在：{src.name}", code="missing_file")
                if dst.exists():
                    raise ConflictError(f"目标位置已存在文件：{dst.name}", code="target_exists")
                if move.get("sha256") and file_sha256(src) != move["sha256"]:
                    raise ConflictError(f"文件哈希不一致：{src.name}", code="sha_changed")
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dst))
                self._sha_cache.clear()
            if resolution == "ignore":
                self._add_ignored(conflict)
                revision = table.revision
            elif before_rows is not None:
                revision = self.save_labels(table.columns, table.rows, expected_revision=table.revision)
            else:
                revision = table.revision
            return {"revision": revision, "conflict_id": conflict_id, "resolution": resolution}

        return self._run_action(
            "conflict_resolve",
            file_moves,
            perform,
            extra={
                "conflict_id": conflict_id,
                "conflict_type": ctype,
                "resolution": resolution,
                "before": before,
                "ignore_id": ignore_id,
                "resolves_action_id": resolves_action_id,
            },
            batch_id=resolve_batch,
        )

    def _archive_rows(self, path: Path, rows: list[dict[str, str]], reason: str) -> None:
        if not rows:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        columns = list(LABEL_COLUMNS) + ["archived_at", "archived_reason"]
        exists = path.is_file()
        with path.open("a", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=columns, delimiter="\t", lineterminator="\n")
            if not exists:
                writer.writeheader()
            for row in rows:
                out = {column: row.get(column, "") for column in LABEL_COLUMNS}
                out["archived_at"] = _now()
                out["archived_reason"] = reason
                writer.writerow(out)

    # -------------------------------------------------------------- labels ops
    def label_items(
        self,
        filenames: Iterable[str],
        label: str | None,
        note: str | None = None,
        *,
        expected_revision: str | None = None,
        overwrite_notes: bool = False,
    ) -> dict[str, Any]:
        normalized = normalize_label(label) if label is not None else None
        names = list(dict.fromkeys(_safe_name(name) for name in filenames))
        if not names:
            raise TriageError("至少需要一个文件名", code="empty_selection")
        with self.lock():
            table = self.load_labels()
            if expected_revision is not None and expected_revision != table.revision:
                raise ConflictError("labels.tsv 已被外部修改，请重新载入后再提交", code="external_edit")
            rows_by_name = {row["filename"]: row for row in table.rows}
            missing = [name for name in names if name not in rows_by_name]
            if missing:
                raise NotFoundError(f"标签表中不存在：{', '.join(missing[:5])}", code="unknown_file", details={"missing": missing})
            preflight: list[dict[str, Any]] = []
            for name in names:
                row = rows_by_name[name]
                image = self.find_image(name, row.get("location", ""))
                if image is None:
                    preflight.append({"filename": name, "reason": "missing_file"})
                    continue
                if row.get("sha256") and self._cached_sha(image) != row["sha256"]:
                    preflight.append({"filename": name, "reason": "sha_changed"})
            if preflight:
                raise ConflictError(
                    f"预检失败，整批未修改：{len(preflight)} 项有问题",
                    code="preflight_failed",
                    details={"items": preflight},
                )
            if note is not None and not overwrite_notes:
                note_conflicts = [
                    {"filename": name, "reason": "note_differs", "note": rows_by_name[name].get("note", "")}
                    for name in names
                    if rows_by_name[name].get("note", "") not in ("", note)
                ]
                if note_conflicts:
                    raise ConflictError(
                        "所选图片已有不同备注，需要 overwrite_notes=true 才覆盖",
                        code="note_conflict",
                        details={"items": note_conflicts},
                    )
            action_items = []
            for name in names:
                row = rows_by_name[name]
                action_items.append(
                    {
                        "filename": name,
                        "sha256": row.get("sha256", ""),
                        "old_label": row.get("label", ""),
                        "new_label": row.get("label", "") if normalized is None else normalized,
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
                        if normalized is not None:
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
        planned: list[dict[str, Any]] = []
        occupied: set[Path] = set()
        errors: list[dict[str, Any]] = []
        for name in names:
            row = rows_by_name[name]
            source = self.find_image(name, row.get("location", ""))
            if source is None:
                errors.append({"filename": name, "reason": "missing_file"})
                continue
            sha = self._cached_sha(source)
            if row.get("sha256") and row["sha256"] != sha:
                errors.append({"filename": name, "reason": "sha_changed", "expected": row["sha256"], "actual": sha})
                continue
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
        if errors:
            raise ConflictError(
                f"预检失败，整批未移动：{len(errors)} 项有问题",
                code="preflight_failed",
                details={"items": errors},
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
        with self.lock():
            table = self.load_labels()
            if expected_revision is not None and expected_revision != table.revision:
                raise ConflictError("labels.tsv 已被外部修改，请重新载入后再提交", code="external_edit")
            rows_by_name = {row["filename"]: row for row in table.rows}
            missing = [name for name in names if name not in rows_by_name]
            if missing:
                raise NotFoundError(f"标签表中不存在：{', '.join(missing[:5])}", code="unknown_file", details={"missing": missing})
            label_after = BUCKET_LABEL[to_bucket] if label_mode == "label_and_move" else None
            (self.root / to_bucket).mkdir(parents=True, exist_ok=True)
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
                    self._sha_cache.clear()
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
        with self.lock():
            actions = self.actions()
            undoable = self._undoable_actions(actions)
            if not undoable:
                raise TriageError("没有可以撤销的动作", code="nothing_to_undo")
            latest = undoable[-1]
            if action_id is not None and action_id != latest.get("action_id"):
                raise ConflictError("只能撤销最近一次动作", code="not_latest_action")
            action_type = latest.get("type")
            if self.frozen and action_type in ("move", "label_and_move"):
                raise ReadOnlyError("冻结目录不能撤销移动动作")
            items = latest.get("items", [])
            current = self.load_labels()
            revision_after = (latest.get("result") or {}).get("revision", "")
            if action_type in ("label", "label_and_move"):
                rows_by_name = {row["filename"]: row for row in current.rows}
                for item in items:
                    name = item["filename"]
                    row = rows_by_name.get(name)
                    if row is None:
                        raise ConflictError(f"撤销目标已不存在：{name}", code="missing_file")
                    if row.get("label") != item.get("new_label", "") or row.get("note", "") != item.get("new_note", ""):
                        raise ConflictError(f"标签或备注已被外部修改：{name}", code="external_edit")
            if action_type in ("move", "label_and_move"):
                for item in items:
                    target = Path(item["to"])
                    if not target.is_file():
                        raise ConflictError(f"待撤销目标文件不存在：{item['filename']}", code="missing_file")
                    if item.get("sha256") and file_sha256(target) != item["sha256"]:
                        raise ConflictError(f"目标文件已被改动：{item['filename']}", code="sha_changed")
                    source = Path(item["from"])
                    if source.exists():
                        raise ConflictError(f"原位置已存在同名文件：{source.name}", code="target_exists")
            if action_type == "import":
                mode = latest.get("mode") or (latest.get("result") or {}).get("mode", "copy")
                rows_by_name = {row["filename"]: row for row in current.rows}
                for item in items:
                    name = item["filename"]
                    target = Path(item["to"])
                    row = rows_by_name.get(name)
                    if not target.is_file() or row is None:
                        raise ConflictError(f"导入文件或标签已不存在：{name}", code="missing_file")
                    if item.get("sha256") and file_sha256(target) != item["sha256"]:
                        raise ConflictError(f"导入文件已被改动：{name}", code="sha_changed")
                    if row.get("sha256") and row["sha256"] != item["sha256"]:
                        raise ConflictError(f"标签哈希与导入记录不一致：{name}", code="sha_changed")
                    if mode == "move":
                        original = Path(item["from"])
                        if original.exists():
                            raise ConflictError(f"原位置已存在同名文件：{original.name}", code="target_exists")
            if action_type == "conflict_resolve":
                if latest.get("before") and current.revision != revision_after:
                    raise ConflictError("labels.tsv 在解决冲突后已被修改，无法撤销", code="external_edit")
                for move in items:
                    if not move.get("from") or not move.get("to"):
                        continue
                    target = Path(move["to"])
                    source = Path(move["from"])
                    if not target.is_file():
                        raise ConflictError(f"待撤销文件不存在：{move['filename']}", code="missing_file")
                    if move.get("sha256") and file_sha256(target) != move["sha256"]:
                        raise ConflictError(f"文件已被改动：{move['filename']}", code="sha_changed")
                    if source.exists():
                        raise ConflictError(f"原位置已存在同名文件：{source.name}", code="target_exists")

            def perform(_action: dict[str, Any]) -> dict[str, Any]:
                if action_type in ("move", "label_and_move"):
                    for item in items:
                        target = Path(item["to"])
                        source = Path(item["from"])
                        source.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(target), str(source))
                        self._sha_cache.clear()
                elif action_type == "import":
                    mode = latest.get("mode") or (latest.get("result") or {}).get("mode", "copy")
                    quarantine = self.root / ".triage-undo" / latest["batch_id"]
                    for item in items:
                        target = Path(item["to"])
                        if mode == "copy":
                            quarantine.mkdir(parents=True, exist_ok=True)
                            dest = _unique_name(quarantine, item["filename"])
                        else:
                            dest = Path(item["from"])
                            dest.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(target), str(dest))
                        self._sha_cache.clear()
                elif action_type == "conflict_resolve":
                    for move in items:
                        if not move.get("from") or not move.get("to"):
                            continue
                        target = Path(move["to"])
                        source = Path(move["from"])
                        source.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(target), str(source))
                        self._sha_cache.clear()
                    ignore_id = latest.get("ignore_id")
                    if ignore_id:
                        self._remove_ignored(ignore_id)
                fresh = self.load_labels()
                if action_type in ("label", "label_and_move"):
                    by_name = {row["filename"]: row for row in fresh.rows}
                    for item in items:
                        row = by_name.get(item["filename"])
                        if row is None:
                            continue
                        row["label"] = item.get("old_label", "")
                        row["note"] = item.get("old_note", "")
                        if item.get("old_location"):
                            row["location"] = item["old_location"]
                elif action_type == "import":
                    names = {item["filename"] for item in items}
                    fresh.rows = [row for row in fresh.rows if row["filename"] not in names]
                elif action_type == "conflict_resolve":
                    before = latest.get("before")
                    if before:
                        fresh = LabelTable(
                            columns=list(before.get("columns") or fresh.columns),
                            rows=list(before.get("rows") or []),
                            revision=fresh.revision,
                            encoding=fresh.encoding,
                        )
                needs_label_write = action_type in ("label", "label_and_move", "import") or (
                    action_type == "conflict_resolve" and bool(latest.get("before"))
                )
                if needs_label_write:
                    revision = self.save_labels(fresh.columns, fresh.rows, expected_revision=fresh.revision)
                else:
                    revision = fresh.revision
                result = {"revision": revision, "undone_action": latest.get("action_id"), "undone_type": action_type}
                if action_type == "import":
                    result["quarantine"] = str(self.root / ".triage-undo" / latest["batch_id"])
                    result["quarantined_batch"] = latest["batch_id"]
                return result

            reverse_items = [
                {
                    **item,
                    "from": item.get("to", ""),
                    "to": item.get("from", ""),
                    "old_label": item.get("new_label", ""),
                    "new_label": item.get("old_label", ""),
                    "old_note": item.get("new_note", ""),
                    "new_note": item.get("old_note", ""),
                }
                for item in items
            ]
            return self._run_action(
                "undo",
                reverse_items,
                perform,
                extra={"undone_action": latest.get("action_id"), "undone_type": action_type},
            )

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

    @_locked_method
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
            if not filename or "Zone.Identifier" in filename:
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


@_locked_store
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


@_locked_store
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


@_locked_store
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
    with store.lock():
        return _import_report_to_triage_locked(store, report_path, workdir, planned, mode)


def _import_report_to_triage_locked(store, report_path, workdir, planned, mode):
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
        extra={"mode": mode},
    )
    return {"dry_run": False, "imported": len(actions), "revision": revision, "mode": mode, "items": planned}


# ------------------------------------------------------- validation versions
def _parse_splits(splits: Iterable[str] | str | None) -> list[str]:
    if splits is None:
        return [FROZEN_BASELINE_SPLIT]
    if isinstance(splits, str):
        parts = splits.split(",")
    else:
        parts = list(splits)
    cleaned = [str(part).strip() for part in parts if str(part).strip()]
    if not cleaned:
        raise TriageError("至少需要一个 split", code="invalid_splits")
    return cleaned


def export_validation(
    root: Path | str,
    name: str,
    *,
    labels_path: Path | str | None = None,
    splits: Iterable[str] | str | None = None,
    require_binary: bool = False,
    copy_images: bool = False,
    dry_run: bool = True,
) -> dict[str, Any]:
    root = Path(root)
    if not VERSION_NAME_RE.match(name) or name in (".", ".."):
        raise TriageError(f"非法版本名：{name!r}", code="invalid_version_name")
    if not (root / "images").is_dir():
        raise TriageError(f"不是 annotation 目录：{root}", code="not_annotation")
    labels = Path(labels_path) if labels_path else root / "labels.tsv"
    if not labels.is_file():
        raise NotFoundError(f"找不到 labels.tsv：{labels}")
    table = TriageStore(root, labels_path=labels).load_labels(labels)
    split_list = _parse_splits(splits)
    split_set = set(split_list)
    selected = [dict(row) for row in table.rows if row.get("split", "") in split_set]
    if require_binary:
        selected = [row for row in selected if row.get("label") in ("good", "bad")]
    if not selected:
        raise TriageError("筛选后没有可导出的样本", code="empty_version")
    seen: set[str] = set()
    duplicates: list[str] = []
    for row in selected:
        filename = row["filename"]
        if filename in seen:
            duplicates.append(filename)
        seen.add(filename)
    if duplicates:
        raise ConflictError(
            f"存在重复文件名：{', '.join(duplicates[:5])}",
            code="duplicate_filename",
            details={"items": duplicates},
        )
    issues: list[dict[str, Any]] = []
    files: dict[str, dict[str, Any]] = {}
    total_bytes = 0
    counts = {"good": 0, "bad": 0, "review": 0, "unlabeled": 0}
    for row in selected:
        filename = _safe_name(row["filename"])
        image = root / "images" / filename
        counts[row.get("label") or "unlabeled"] = counts.get(row.get("label") or "unlabeled", 0) + 1
        if not image.is_file():
            issues.append({"filename": filename, "reason": "missing_file"})
            continue
        actual = _hash_image_simple(image)
        if not row.get("sha256"):
            issues.append({"filename": filename, "reason": "missing_sha256"})
            continue
        if actual != row["sha256"]:
            issues.append({"filename": filename, "reason": "sha_mismatch", "expected": row["sha256"], "actual": actual})
            continue
        size = image.stat().st_size
        total_bytes += size
        files[filename] = {"sha256": actual, "size": size}
    if issues:
        raise ConflictError(
            f"验证集校验失败：{len(issues)} 个文件有问题",
            code="validation_failed",
            details={"items": issues},
        )
    versions_dir = root / "versions"
    version_dir = versions_dir / name
    if version_dir.exists():
        raise ConflictError(f"版本已存在：{name}", code="version_exists")
    if dry_run:
        return {
            "dry_run": True,
            "version": name,
            "version_dir": str(version_dir),
            "splits": split_list,
            "require_binary": require_binary,
            "copy_images": copy_images,
            "total": len(selected),
            "counts": counts,
            "total_bytes": total_bytes,
        }
    store = TriageStore(root, labels_path=labels)
    with store.lock():
        if version_dir.exists():
            raise ConflictError(f"版本已存在：{name}", code="version_exists")
        versions_dir.mkdir(parents=True, exist_ok=True)
        if copy_images:
            free = shutil.disk_usage(root if root.exists() else versions_dir).free
            needed = int(total_bytes * 1.1) + 1024
            if free < needed:
                raise TriageError(f"磁盘空间不足：需要约 {needed} 字节，剩余 {free}", code="disk_full")
        temp_dir = versions_dir / f".tmp-{name}-{uuid.uuid4().hex[:8]}"
        temp_dir.mkdir(parents=True)
        try:
            if copy_images:
                (temp_dir / "images").mkdir()
            out_rows: list[dict[str, str]] = []
            manifest_files: dict[str, dict[str, Any]] = {}
            for row in selected:
                filename = row["filename"]
                out_row = {column: row.get(column, "") for column in table.columns}
                if copy_images:
                    dest = temp_dir / "images" / filename
                    shutil.copy2(root / "images" / filename, dest)
                    if _hash_image_simple(dest) != row["sha256"]:
                        raise ConflictError(f"复制后哈希校验失败：{filename}", code="sha_changed")
                    out_row["location"] = f"images/{filename}"
                    rel = f"images/{filename}"
                else:
                    rel = Path(os.path.relpath(root / "images" / filename, temp_dir)).as_posix()
                out_rows.append(out_row)
                manifest_files[filename] = {
                    "path": rel,
                    "sha256": row["sha256"],
                    "size": (root / "images" / filename).stat().st_size,
                }
            columns = list(table.columns)
            for standard in LABEL_COLUMNS:
                if standard not in columns:
                    columns.append(standard)
            labels_bytes = store._serialize_labels(columns, out_rows)
            (temp_dir / "labels.tsv").write_bytes(labels_bytes)
            labels_sha = hashlib.sha256(labels_bytes).hexdigest()
            created_at = _now()
            from . import __version__ as tool_version

            manifest = {
                "schema_version": 1,
                "version": name,
                "created_at": created_at,
                "tool_version": tool_version,
                "source_labels": str(labels.resolve()),
                "source_labels_revision": table.revision,
                "source_labels_sha256": _revision(labels),
                "splits": split_list,
                "require_binary": require_binary,
                "copy_images": copy_images,
                "total": len(out_rows),
                "counts": counts,
                "labels_sha256": labels_sha,
                "files": manifest_files,
            }
            (temp_dir / "manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            readme = [
                f"# 验证集版本 {name}",
                "",
                f"- 生成时间：{created_at}",
                f"- 纳入 split：{', '.join(split_list)}",
                f"- 仅二分类（good/bad）：{'是' if require_binary else '否'}",
                f"- 复制图片：{'是' if copy_images else '否（引用 annotation/images）'}",
                f"- 样本数：{len(out_rows)}（good {counts.get('good', 0)}，bad {counts.get('bad', 0)}，review {counts.get('review', 0)}，未标注 {counts.get('unlabeled', 0)}）",
                f"- 源 labels revision：{table.revision}",
                f"- labels sha256：{labels_sha}",
                "",
            ]
            (temp_dir / "README.md").write_text("\n".join(readme), encoding="utf-8")
            temp_dir.rename(version_dir)
            index_path = versions_dir / "index.tsv"
            index_columns = [
                "version",
                "created_at",
                "splits",
                "total",
                "good",
                "bad",
                "review",
                "copy_images",
                "labels_sha256",
            ]
            index_row = {
                "version": name,
                "created_at": created_at,
                "splits": ",".join(split_list),
                "total": str(len(out_rows)),
                "good": str(counts.get("good", 0)),
                "bad": str(counts.get("bad", 0)),
                "review": str(counts.get("review", 0)),
                "copy_images": "true" if copy_images else "false",
                "labels_sha256": labels_sha,
            }
            existing_index: list[dict[str, str]] = []
            if index_path.is_file():
                reader = csv.DictReader(io.StringIO(index_path.read_text(encoding="utf-8")), delimiter="\t")
                existing_index = [dict(row) for row in reader if row.get("version") != name]
            output = io.StringIO()
            writer = csv.DictWriter(output, fieldnames=index_columns, delimiter="\t", lineterminator="\n")
            writer.writeheader()
            writer.writerows(existing_index)
            writer.writerow(index_row)
            _atomic_write(index_path, output.getvalue().encode("utf-8"))
        except Exception:
            shutil.rmtree(temp_dir, ignore_errors=True)
            raise
    return {
        "dry_run": False,
        "version": name,
        "version_dir": str(version_dir),
        "manifest": str(version_dir / "manifest.json"),
        "labels": str(version_dir / "labels.tsv"),
        "total": len(selected),
        "counts": counts,
        "total_bytes": total_bytes,
        "labels_sha256": labels_sha,
        "splits": split_list,
        "require_binary": require_binary,
        "copy_images": copy_images,
    }


def verify_validation_version(version_dir: Path | str) -> dict[str, Any]:
    version_dir = Path(version_dir)
    manifest_path = version_dir / "manifest.json"
    if not manifest_path.is_file():
        raise NotFoundError(f"版本缺少 manifest.json：{version_dir}", code="missing_manifest")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TriageError(f"manifest.json 无法解析：{exc}", code="invalid_manifest") from exc
    labels_path = version_dir / "labels.tsv"
    if not labels_path.is_file():
        raise NotFoundError(f"版本缺少 labels.tsv：{version_dir}", code="missing_labels")
    labels_bytes = labels_path.read_bytes()
    labels_sha = hashlib.sha256(labels_bytes).hexdigest()
    if manifest.get("labels_sha256") != labels_sha:
        raise ConflictError("labels.tsv 与 manifest 哈希不一致", code="labels_mismatch")
    issues: list[dict[str, Any]] = []
    for filename, info in (manifest.get("files") or {}).items():
        rel = info.get("path", "")
        path = (version_dir / rel).resolve()
        if not path.is_file():
            issues.append({"filename": filename, "reason": "missing_file", "path": rel})
            continue
        actual = _hash_image_simple(path)
        if actual != info.get("sha256"):
            issues.append({"filename": filename, "reason": "sha_mismatch", "expected": info.get("sha256"), "actual": actual})
    if issues:
        raise ConflictError(
            f"版本文件校验失败：{len(issues)} 项", code="validation_failed", details={"items": issues}
        )
    return {"ok": True, "version": manifest.get("version"), "total": manifest.get("total"), "manifest": manifest}


# ------------------------------------------------------------ old bucket import
def _image_decodes(path: Path) -> bool:
    try:
        with Image.open(path) as image:
            image.verify()
        return True
    except Exception:  # noqa: BLE001
        return False


def _read_mapping(bucket_dir: Path) -> tuple[dict[str, dict[str, Any]], list[str]]:
    path = bucket_dir / "mapping.tsv"
    warnings: list[str] = []
    merged: dict[str, dict[str, Any]] = {}
    if not path.is_file():
        return merged, ["缺少 mapping.tsv，按桶名推断 verdict"]
    try:
        text, _encoding = _decode_text(path.read_bytes())
    except TriageError as exc:
        return merged, [f"mapping.tsv 无法解码：{exc}"]
    reader = csv.DictReader(io.StringIO(text), delimiter="\t")
    for raw in reader:
        target = (raw.get("target") or raw.get("source") or "").strip()
        filename = Path(target.replace("\\", "/")).name
        if not filename:
            continue
        entry = merged.setdefault(
            filename,
            {"verdict": "", "dimensions": set(), "codes": set(), "reasons": [], "mapping_rows": 0},
        )
        entry["mapping_rows"] += 1
        verdict = (raw.get("verdict") or "").strip()
        if verdict in BUCKETS and not entry["verdict"]:
            entry["verdict"] = verdict
        for key, field in (("dimensions", "dimensions"), ("codes", "codes")):
            for value in (raw.get(field) or "").split(","):
                value = value.strip()
                if value:
                    entry[key].add(value)
        for value in (raw.get("reasons") or "").split(" | "):
            value = value.strip()
            if value and value not in entry["reasons"]:
                entry["reasons"].append(value)
    normalized: dict[str, dict[str, Any]] = {}
    for filename, entry in merged.items():
        normalized[filename] = {
            "verdict": entry["verdict"],
            "dimensions": sorted(entry["dimensions"]),
            "codes": sorted(entry["codes"]),
            "reasons": entry["reasons"],
            "mapping_rows": entry["mapping_rows"],
        }
    return normalized, warnings


def import_source_buckets(
    source: Path | str,
    workdir: Path | str,
    *,
    mode: str = "copy",
    dry_run: bool = True,
    latest: bool = False,
) -> dict[str, Any]:
    if mode not in ("copy", "move"):
        raise TriageError(f"未知导入模式：{mode}", code="invalid_mode")
    source = Path(source)
    workdir = Path(workdir)
    if not source.is_dir():
        raise NotFoundError(f"源目录不存在：{source}", code="source_not_found")
    if is_annotation_root(workdir):
        raise ReadOnlyError("不能向冻结的 annotation/ 目录导入三桶；请用普通 triage 工作区")
    candidates_roots: list[Path] = []
    if any((source / bucket).is_dir() for bucket in BUCKETS) or (source / "mapping.tsv").is_file():
        candidates_roots = [source]
    else:
        children = [
            child
            for child in sorted(source.iterdir())
            if child.is_dir() and any((child / bucket).is_dir() for bucket in BUCKETS)
        ]
        if children:
            candidates_roots = [children[-1]] if latest else children
        elif source.name.startswith("待筛选"):
            candidates_roots = [source]
    if not candidates_roots:
        raise NotFoundError(f"没有找到旧桶目录（review / reject）：{source}", code="no_source_buckets")
    warnings_all: list[str] = []
    mapping_source_by_bucket: dict[str, str] = {}
    planned: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    known_names: set[str] = set()
    known_shas: set[str] = set()
    if workdir.is_dir():
        for bucket in BUCKETS:
            directory = workdir / bucket
            if directory.is_dir():
                for path in directory.iterdir():
                    if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES:
                        known_names.add(path.name)
                        try:
                            known_shas.add(file_sha256(path))
                        except OSError:
                            pass
        if (workdir / "labels.tsv").is_file():
            for row in TriageStore(workdir).load_labels().rows:
                known_names.add(row["filename"])
                if row.get("sha256"):
                    known_shas.add(row["sha256"])
    planned_names: set[str] = set()
    for bucket_dir in candidates_roots:
        mapping, warnings = _read_mapping(bucket_dir)
        warnings_all.extend(f"{bucket_dir.name}: {warning}" for warning in warnings)
        mapping_source_by_bucket[str(bucket_dir)] = str(bucket_dir / "mapping.tsv") if (bucket_dir / "mapping.tsv").is_file() else "inferred"
        for bucket in ("reject", "review"):
            directory = bucket_dir / bucket
            if not directory.is_dir():
                continue
            for path in sorted(directory.iterdir()):
                if not path.is_file():
                    continue
                name = path.name
                if "Zone.Identifier" in name or name.startswith("."):
                    skipped.append({"source": str(path), "filename": name, "reason": "ignored_file"})
                    continue
                if path.suffix.lower() not in IMAGE_SUFFIXES:
                    continue
                if not _image_decodes(path):
                    skipped.append({"source": str(path), "filename": name, "reason": "corrupt"})
                    continue
                sha = file_sha256(path)
                if sha in known_shas:
                    skipped.append({"source": str(path), "filename": name, "reason": "duplicate_sha"})
                    continue
                info = mapping.get(name)
                original_verdict = (info or {}).get("verdict") or bucket
                if original_verdict not in BUCKETS:
                    original_verdict = bucket
                target_name = name
                if target_name in known_names or target_name in planned_names:
                    target_name = f"{path.stem}-{sha[:8]}{path.suffix}"
                counter = 1
                while target_name in known_names or target_name in planned_names:
                    target_name = f"{Path(target_name).stem}-{counter}{Path(target_name).suffix}"
                    counter += 1
                target = workdir / bucket / target_name
                planned.append(
                    {
                        "filename": target_name,
                        "original": name,
                        "sha256": sha,
                        "source": str(path),
                        "to": str(target),
                        "bucket": bucket,
                        "verdict": original_verdict,
                        "dimensions": (info or {}).get("dimensions", []),
                        "codes": (info or {}).get("codes", []),
                        "reasons": (info or {}).get("reasons", []),
                        "mapping_source": mapping_source_by_bucket[str(bucket_dir)],
                        "mapping_matched": info is not None,
                    }
                )
                planned_names.add(target_name)
                known_shas.add(sha)
                if info is None:
                    warnings_all.append(f"{name}: mapping 无记录，按桶 {bucket} 推断 verdict")
    if dry_run:
        return {
            "dry_run": True,
            "mode": mode,
            "source_buckets": [str(path) for path in candidates_roots],
            "planned": planned,
            "skipped": skipped,
            "warnings": warnings_all,
            "total_planned": len(planned),
        }
    workdir.mkdir(parents=True, exist_ok=True)
    for bucket in BUCKETS:
        (workdir / bucket).mkdir(parents=True, exist_ok=True)
    store = TriageStore(workdir)
    with store.lock():
        table = store.load_labels()
        existing_names = {row["filename"] for row in table.rows}
        existing_sha = {row.get("sha256") for row in table.rows if row.get("sha256")}
        batch = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]
        succeeded: list[dict[str, Any]] = []
        failed: list[dict[str, Any]] = []
        new_rows: list[dict[str, str]] = []
        copied_paths: list[Path] = []
        try:
            for item in planned:
                src = Path(item["source"])
                dst = Path(item["to"])
                if item["sha256"] in existing_sha:
                    skipped.append({"source": str(src), "filename": item["original"], "reason": "duplicate_sha"})
                    continue
                if dst.exists() or item["filename"] in existing_names:
                    failed.append({**item, "reason": "target_exists"})
                    continue
                try:
                    if not src.is_file() or file_sha256(src) != item["sha256"]:
                        raise ConflictError(f"源文件哈希变化：{src.name}", code="sha_changed")
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    if mode == "move":
                        shutil.move(str(src), str(dst))
                    else:
                        shutil.copy2(src, dst)
                        copied_paths.append(dst)
                    if file_sha256(dst) != item["sha256"]:
                        raise ConflictError(f"导入后哈希校验失败：{dst.name}", code="sha_changed")
                except Exception as exc:  # noqa: BLE001
                    failed.append({**item, "reason": str(exc)})
                    continue
                source_tag = f"absorb-{item['bucket']}"
                row = {column: "" for column in LABEL_COLUMNS}
                row.update(
                    {
                        "filename": item["filename"],
                        "label": "",
                        "note": "",
                        "source": source_tag,
                        "location": f"{item['bucket']}/{item['filename']}",
                        "split": f"work-{workdir.name}",
                        "sieve_verdict": item["verdict"],
                        "sha256": item["sha256"],
                    }
                )
                new_rows.append(row)
                existing_names.add(item["filename"])
                existing_sha.add(item["sha256"])
                succeeded.append(
                    {
                        "filename": item["filename"],
                        "original": item["original"],
                        "sha256": item["sha256"],
                        "source": str(src),
                        "to": str(dst),
                        "bucket": item["bucket"],
                        "verdict": item["verdict"],
                        "dimensions": item["dimensions"],
                        "codes": item["codes"],
                        "reasons": item["reasons"],
                        "mapping_source": item["mapping_source"],
                    }
                )
            revision = (
                store.save_labels(table.columns, table.rows + new_rows, expected_revision=table.revision)
                if new_rows
                else table.revision
            )
        except Exception:
            quarantine = workdir / ".triage-undo" / batch
            for path in copied_paths:
                if path.exists():
                    quarantine.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(path), str(_unique_name(quarantine, path.name)))
            raise
        action_items = [
            {
                "filename": item["filename"],
                "sha256": item["sha256"],
                "from": item["source"],
                "to": item["to"],
                "bucket": item["bucket"],
                "old_label": "",
                "new_label": "",
            }
            for item in succeeded
        ]
        action_id = ""
        if succeeded:
            committed = store._run_action(
                "import",
                action_items,
                lambda _action: {
                    "revision": revision,
                    "mode": mode,
                    "imported": len(succeeded),
                    "failed": len(failed),
                    "batch": batch,
                },
                extra={"mode": mode, "source_buckets": [str(path) for path in candidates_roots]},
            )
            action_id = committed["action_id"]
            effective_batch = committed["batch_id"]
        else:
            effective_batch = batch
        if failed:
            store.append_action(
                store._make_action(
                    "import",
                    [{**item, "from": item["source"], "to": item["to"]} for item in failed],
                    batch_id=effective_batch,
                    status="failed",
                    extra={"mode": mode, "error": "partial_import_failed", "source_buckets": [str(path) for path in candidates_roots]},
                )
            )
        log_entries = []
        for item in succeeded:
            log_entries.append({"batch": effective_batch, "action_id": action_id, "status": "imported", **item})
        for item in failed:
            log_entries.append({"batch": effective_batch, "action_id": action_id, "status": "failed", "reason": item.get("reason", ""), **{k: v for k, v in item.items() if k != "reason"}})
        if log_entries:
            log_path = workdir / "import-log.jsonl"
            for entry in log_entries:
                _append_jsonl(log_path, {"schema_version": SCHEMA_VERSION, "ts": _now(), **entry})
    return {
        "dry_run": False,
        "mode": mode,
        "batch": effective_batch,
        "action_id": action_id,
        "revision": revision,
        "imported": len(succeeded),
        "failed": failed,
        "skipped": skipped,
        "warnings": warnings_all,
        "source_buckets": [str(path) for path in candidates_roots],
        "items": succeeded,
    }
