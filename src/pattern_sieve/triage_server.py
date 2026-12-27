from __future__ import annotations

import hashlib
import io
import json
import mimetypes
import os
import secrets
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from PIL import Image

from .errors import ServiceError
from .models import ModelError
from .prompt_analysis import PromptAnalysisError
from .triage import (
    NotFoundError,
    TriageError,
    TriageStore,
    collect_candidates,
    collect_commit,
    collect_undo,
)
from .triage_jobs import JobManager
from .web import WebContext, dispatch_route
from .workspace import ArtifactRegistry, OperationLock, record_operation

BASE_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}

MAX_BODY = 2 * 1024 * 1024
MAX_THUMB_BYTES = 100 * 1024 * 1024
MAX_IMAGE_BYTES = 50 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
MAX_REPORT_BYTES = 50 * 1024 * 1024
MAX_REPORT_IMAGES = 20000
MAX_IDS = 5000
MAX_FS_ENTRIES = 2000
BOOTSTRAP_TTL_SECONDS = 600
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


def _csp_header() -> str:
    return "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'"


def _parse_report_file(path: Path) -> dict[str, dict[str, Any]]:
    data: dict[str, dict[str, Any]] = {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return data
    for image in payload.get("images", []):
        filename = Path(image.get("path", "")).name or Path(image.get("rel_path", "")).name
        if not filename or filename in data:
            continue
        measures: dict[str, float] = {}
        flags: list[dict[str, Any]] = []
        for result in image.get("results", []):
            for key, value in (result.get("measures") or {}).items():
                try:
                    measures[key] = float(value)
                except (TypeError, ValueError):
                    pass
            for flag in result.get("flags", []):
                flags.append(flag)
        data[filename] = {"measures": measures, "flags": flags, "meta": image.get("meta") or {}}
    return data


def _report_index(
    store: TriageStore,
    cache: dict[str, tuple[int, int, dict[str, dict[str, Any]]]] | None = None,
) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for report_dir in (store.root / "reports", store.root):
        if not report_dir.is_dir():
            continue
        for path in sorted(report_dir.glob("*.json")):
            if path.name.startswith("pool-") or path.name in ("report.json", "report-real-97.json", "report-good-64.json"):
                try:
                    stat = path.stat()
                except OSError:
                    continue
                key = str(path)
                cached = cache.get(key) if cache is not None else None
                if cached and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
                    parsed = cached[2]
                else:
                    parsed = _parse_report_file(path)
                    if cache is not None:
                        cache[key] = (stat.st_mtime_ns, stat.st_size, parsed)
                for filename, info in parsed.items():
                    index.setdefault(filename, info)
    return index


def _item_dict(row: dict[str, str], store: TriageStore, index: dict[str, dict[str, Any]], conflicts: list[dict[str, Any]]) -> dict[str, Any]:
    filename = row["filename"]
    image = store.find_image(filename, row.get("location", ""))
    info = index.get(filename, {})
    flag_codes = [flag.get("code", "") for flag in info.get("flags", []) if flag.get("code")]
    conflict_types = [c.get("type", "") for c in conflicts if c.get("filename") == filename]
    return {
        "filename": filename,
        "label": row.get("label", ""),
        "note": row.get("note", ""),
        "source": row.get("source", ""),
        "location": row.get("location", ""),
        "split": row.get("split", ""),
        "sieve_verdict": row.get("sieve_verdict", ""),
        "sha256": row.get("sha256", ""),
        "bucket": store.bucket_of(image) if image else "missing",
        "missing": image is None,
        "flags": flag_codes,
        "measures": {
            key: info.get("measures", {}).get(key)
            for key in ("aesthetic_score", "clip_similarity", "ocr_text_count")
            if key in info.get("measures", {})
        },
        "prompt": info.get("meta", {}).get("prompt_full") or info.get("meta", {}).get("prompt_base") or "",
        "meta": info.get("meta", {}),
        "conflicts": conflict_types,
        "thumb_url": "/api/thumb/" + urllib.parse.quote(filename),
    }


def _matches_filter(item: dict[str, Any], f: str) -> bool:
    f = (f or "all").strip()
    if f in ("", "all"):
        return True
    if f == "unlabeled":
        return not item["label"]
    if f == "pool":
        return item["split"] == "pool"
    if f == "baseline":
        return item["split"].startswith("baseline")
    if f == "has_note":
        return bool(item["note"])
    if f in ("keep", "review", "reject"):
        return item["bucket"] == f or item["sieve_verdict"] == f
    if f == "conflicts":
        return bool(item["conflicts"])
    prefix, _, value = f.partition(":")
    if prefix == "flag":
        return value in item["flags"]
    if prefix == "source":
        return item["source"] == value
    if prefix == "split":
        return item["split"] == value
    if prefix == "sieve_verdict":
        return item["sieve_verdict"] == value
    if prefix == "bucket":
        return item["bucket"] == value
    if prefix == "conflict":
        return value in item["conflicts"]
    return True


def _list_items(
    store: TriageStore,
    *,
    index: dict[str, dict[str, Any]] | None = None,
    conflicts: list[dict[str, Any]] | None = None,
    query: str = "",
    filter_name: str = "all",
    filters: list[str] | None = None,
    sort: str = "filename",
    page: int = 1,
    page_size: int = 200,
    ids_only: bool = False,
) -> dict[str, Any]:
    table = store.load_labels()
    if conflicts is None:
        conflicts = store.conflicts()
    if index is None:
        index = _report_index(store)
    items = [_item_dict(row, store, index, conflicts) for row in table.rows]
    q = query.lower().strip()
    if q:
        items = [
            item for item in items
            if q in item["filename"].lower()
            or q in item["note"].lower()
            or q in str(item["meta"].get("seed", "")).lower()
            or q in item["prompt"].lower()
        ]
    f = (filter_name or "all").strip()
    if f and f != "all":
        items = [item for item in items if _matches_filter(item, f)]
    if filters:
        groups: dict[str, list[str]] = {}
        for raw in filters:
            value = str(raw or "").strip()
            if not value or value == "all":
                continue
            prefix = value.partition(":")[0] if ":" in value else "filter"
            groups.setdefault(prefix, []).append(value)
        for values in groups.values():
            items = [item for item in items if any(_matches_filter(item, value) for value in values)]
    reverse = sort.startswith("-")
    key = sort.lstrip("-")
    sorters = {
        "filename": lambda item: item["filename"],
        "label": lambda item: item["label"],
        "verdict": lambda item: item["sieve_verdict"],
        "aesthetic_score": lambda item: item["measures"].get("aesthetic_score", float("-inf")),
        "clip_similarity": lambda item: item["measures"].get("clip_similarity", float("-inf")),
        "flags": lambda item: len(item["flags"]),
    }
    keyfn = sorters.get(key, sorters["filename"])
    items.sort(key=keyfn, reverse=reverse)
    total = len(items)
    if ids_only:
        if total > MAX_IDS:
            raise TriageError(
                f"匹配 {total} 项，超过一次全选上限 {MAX_IDS}，请先缩小筛选",
                code="too_many_items",
                details={"total": total, "limit": MAX_IDS},
            )
        return {
            "items": [{"filename": item["filename"], "sha256": item["sha256"]} for item in items],
            "total": total,
            "ids_only": True,
            "revision": table.revision,
        }
    page = max(1, int(page))
    page_size = min(500, max(1, int(page_size)))
    start = (page - 1) * page_size
    return {
        "items": items[start : start + page_size],
        "total": total,
        "page": page,
        "page_size": page_size,
        "revision": table.revision,
    }


def _make_thumb(
    path: Path,
    cache_dir: Path,
    cache_key: str,
    *,
    max_cache_bytes: int | None = None,
    cache_lock: threading.Lock | None = None,
) -> bytes:
    cache_dir.mkdir(parents=True, exist_ok=True)
    key_hash = hashlib.sha256(cache_key.encode("utf-8")).hexdigest()
    cached = cache_dir / f"{key_hash}_160.jpg"
    if cached.is_file():
        try:
            return cached.read_bytes()
        except OSError:
            pass
    if not path.is_file() or path.stat().st_size > MAX_THUMB_BYTES:
        raise NotFoundError("缩略图源不存在或过大", code="thumb_unavailable")
    try:
        with Image.open(path) as image:
            rgb = image.convert("RGB")
            rgb.thumbnail((160, 160), Image.Resampling.LANCZOS)
            buffer = io.BytesIO()
            rgb.save(buffer, "JPEG", quality=70)
            data = buffer.getvalue()
    except Exception as exc:  # noqa: BLE001
        raise NotFoundError(f"无法生成缩略图：{exc}", code="thumb_unavailable") from exc
    tmp = cached.with_name(f".{key_hash}.{secrets.token_hex(4)}.tmp")
    tmp.write_bytes(data)
    tmp.replace(cached)
    if max_cache_bytes and max_cache_bytes > 0:
        lock = cache_lock or threading.Lock()
        with lock:
            files = [(p, p.stat()) for p in cache_dir.glob("*.jpg") if p.is_file()]
            total = sum(stat.st_size for _, stat in files)
            if total > max_cache_bytes:
                files.sort(key=lambda pair: pair[1].st_mtime_ns)
                for old, stat in files:
                    if total <= max_cache_bytes:
                        break
                    if old == cached:
                        continue
                    old.unlink(missing_ok=True)
                    total -= stat.st_size
    return data


def _is_within(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def _natural_key(value: str) -> list[tuple[int, Any]]:
    parts: list[tuple[int, Any]] = []
    buffer = ""
    digits = False
    for char in value:
        is_digit = char.isdigit()
        if buffer and is_digit != digits:
            parts.append((1, int(buffer)) if digits else (0, buffer.casefold()))
            buffer = ""
        buffer += char
        digits = is_digit
    if buffer:
        parts.append((1, int(buffer)) if digits else (0, buffer.casefold()))
    return parts


def _list_fs_directory(
    allow_roots: list[Path] | tuple[Path, ...],
    *,
    raw_path: str = "",
    mode: str = "dir",
    ext: str = "",
    hidden: bool = False,
    max_entries: int = MAX_FS_ENTRIES,
) -> dict[str, Any]:
    if mode not in ("dir", "file"):
        raise TriageError(f"未知浏览模式：{mode}", code="invalid_query")
    roots: list[Path] = []
    for root in allow_roots:
        resolved_root = Path(root).resolve()
        if resolved_root not in roots:
            roots.append(resolved_root)
    if raw_path:
        if "\x00" in raw_path:
            raise TriageError("路径非法", code="invalid_query")
        try:
            target = Path(raw_path).expanduser().resolve()
        except (OSError, RuntimeError) as exc:
            raise TriageError(f"路径无法解析：{raw_path}", code="invalid_query") from exc
        matching = [root for root in roots if _is_within(target, root)]
        if not matching:
            raise TriageError(f"路径不在允许的根目录内：{raw_path}", code="path_not_allowed", status=403)
        root = max(matching, key=lambda item: len(item.parts))
        if not target.exists():
            raise NotFoundError(f"目录不存在：{raw_path}", code="dir_not_found")
        if not target.is_dir():
            raise TriageError(f"路径不是目录：{raw_path}", code="not_a_directory")
    else:
        if not roots:
            raise TriageError("没有允许的根目录", code="no_roots", status=403)
        root = roots[0]
        target = root
        if not target.is_dir():
            raise NotFoundError(f"根目录不存在：{root}", code="dir_not_found")
    parent = None if target == root else target.parent
    exts = {part.strip().lstrip(".").lower() for part in str(ext).split(",") if part.strip()} if ext else set()
    entries: list[dict[str, str]] = []
    truncated = False
    try:
        with os.scandir(target) as iterator:
            for entry in iterator:
                name = entry.name
                if not name or (name.startswith(".") and not hidden):
                    continue
                full = target / name
                try:
                    resolved = full.resolve(strict=True)
                except (OSError, RuntimeError):
                    continue
                if not any(_is_within(resolved, allowed) for allowed in roots):
                    continue
                try:
                    is_dir = resolved.is_dir()
                    is_file = resolved.is_file()
                except OSError:
                    continue
                if is_dir:
                    entry_type = "dir"
                elif is_file:
                    entry_type = "file"
                else:
                    continue
                if mode == "dir" and entry_type != "dir":
                    continue
                if mode == "file" and entry_type == "file" and exts:
                    if resolved.suffix.lower().lstrip(".") not in exts:
                        continue
                entries.append({"name": name, "path": str(resolved), "type": entry_type})
                if len(entries) > max(1, max_entries) * 5:
                    truncated = True
                    break
    except FileNotFoundError as exc:
        raise NotFoundError(f"目录不存在：{target}", code="dir_not_found") from exc
    except PermissionError as exc:
        raise TriageError(f"目录不可读：{target}", code="unreadable_dir", status=403) from exc
    except NotADirectoryError as exc:
        raise TriageError(f"路径不是目录：{target}", code="not_a_directory") from exc
    except OSError as exc:
        raise TriageError(f"无法读取目录：{exc}", code="unreadable_dir", status=403) from exc
    entries.sort(key=lambda item: (0 if item["type"] == "dir" else 1, _natural_key(item["name"])))
    if len(entries) > max_entries:
        truncated = True
        entries = entries[:max_entries]
    return {
        "ok": True,
        "root": str(root),
        "path": str(target),
        "parent": str(parent) if parent is not None else None,
        "roots": [str(item) for item in roots],
        "entries": entries,
        "truncated": truncated,
    }


class TriageHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        address: tuple[str, int],
        store: TriageStore,
        token: str,
        *,
        allow_roots: list[Path] | None = None,
        thumb_cache_max_mb: float = 200.0,
        sort_store: TriageStore | None = None,
    ):
        super().__init__(address, TriageRequestHandler)
        self.store = store
        self.sort_store = sort_store
        self.token = token
        self.port = self.server_address[1]
        self.allow_roots = [Path(root).resolve() for root in (allow_roots or [store.root, Path.cwd()])]
        self.thumb_cache_max_bytes = int(thumb_cache_max_mb * 1024 * 1024)
        self.thumb_cache_lock = threading.Lock()
        self.report_cache_lock = threading.Lock()
        self.report_cache: dict[str, tuple[int, int, dict[str, dict[str, Any]]]] = {}
        self.bootstrap_used = False
        self.bootstrap_expires = time.monotonic() + BOOTSTRAP_TTL_SECONDS
        self.artifacts = ArtifactRegistry(store.root, allow_roots=self.allow_roots)
        self.jobs = JobManager(store, self.allow_roots, artifact_registry=self.artifacts)

    def close(self) -> None:
        self.jobs.shutdown()
        super().close()


class TriageRequestHandler(BaseHTTPRequestHandler):
    server: TriageHTTPServer
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    # --------------------------------------------------------------- plumbing
    def _send(
        self,
        status: int,
        body: bytes,
        content_type: str = "application/json; charset=utf-8",
        extra: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        if status != 304:
            self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in BASE_HEADERS.items():
            self.send_header(key, value)
        extra_headers = extra or {}
        if "Content-Security-Policy" not in extra_headers:
            self.send_header("Content-Security-Policy", _csp_header())
        for key, value in extra_headers.items():
            self.send_header(key, value)
        self.end_headers()
        if status == 304 or not body:
            return
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_file(self, status: int, path: Path, content_type: str, extra: dict[str, str] | None = None) -> None:
        size = path.stat().st_size
        extra_headers = extra or {}
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(size))
        for key, value in BASE_HEADERS.items():
            if key not in extra_headers:
                self.send_header(key, value)
        if "Content-Security-Policy" not in extra_headers:
            self.send_header("Content-Security-Policy", _csp_header())
        for key, value in extra_headers.items():
            self.send_header(key, value)
        self.end_headers()
        try:
            with path.open("rb") as handle:
                while True:
                    chunk = handle.read(1 << 20)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, status: int, payload: Any, extra: dict[str, str] | None = None) -> None:
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), extra=extra)

    def _error(self, exc: Exception) -> None:
        if isinstance(exc, ServiceError):
            self._json(exc.http_status, exc.payload())
        elif isinstance(exc, TriageError):
            payload: dict[str, Any] = {"ok": False, "code": exc.code, "message": str(exc), "exit_code": exc.status if 0 < exc.status < 125 else 2}
            if exc.details:
                payload["details"] = exc.details
            self._json(exc.status, payload)
        elif isinstance(exc, (ModelError, PromptAnalysisError)):
            self._json(400, {"ok": False, "code": getattr(exc, "code", "bad_request"), "message": str(exc), "exit_code": 2})
        else:
            self._json(500, {"ok": False, "code": "internal_error", "message": str(exc), "exit_code": 2})

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        port = self.server.port
        return host in (f"127.0.0.1:{port}", f"localhost:{port}")

    def _origin_ok(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            return True
        port = self.server.port
        return origin in (f"http://127.0.0.1:{port}", f"http://localhost:{port}")

    def _token_from_request(self) -> str | None:
        auth = self.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        cookie = self.headers.get("Cookie", "")
        for part in cookie.split(";"):
            if "=" in part:
                key, value = part.strip().split("=", 1)
                if key == "sieve_session":
                    return value
        return None

    def _authorized(self) -> bool:
        token = self._token_from_request()
        return bool(token) and secrets.compare_digest(token, self.server.token)

    def _bootstrap_valid(self, query: dict[str, list[str]]) -> bool:
        raw = (query.get("token") or [""])[0]
        if not raw or self.server.bootstrap_used or time.monotonic() > self.server.bootstrap_expires:
            return False
        return secrets.compare_digest(raw, self.server.token)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise TriageError("请求体过大", code="payload_too_large", status=413)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TriageError(f"请求不是合法 JSON：{exc}", code="invalid_json") from exc
        if not isinstance(payload, dict):
            raise TriageError("请求 JSON 必须是对象", code="invalid_json")
        return payload

    def _resolve_allowed(self, raw: str | Path, label: str) -> Path:
        if not raw:
            raise TriageError(f"缺少 {label} 路径", code="invalid_path")
        path = Path(raw).expanduser().resolve()
        for root in self.server.allow_roots:
            if _is_within(path, root):
                return path
        raise TriageError(f"{label} 不在允许的根目录内：{raw}", code="path_not_allowed", status=403)

    def _record_legacy_operation(self, kind: str, payload: dict[str, Any], artifacts: list[dict[str, Any]] | None = None) -> None:
        try:
            record_operation(
                self.server.store.root,
                kind,
                payload,
                exit_code=0,
                artifact_ids=[str(item.get("id")) for item in (artifacts or []) if isinstance(item, dict) and item.get("id")],
            )
        except OSError:
            pass

    def _collect_store(self, payload: dict[str, Any]) -> TriageStore:
        if payload.get("to"):
            target = self._resolve_allowed(payload.get("to"), "annotation 目录")
            return TriageStore(target)
        return self.server.store

    def _validate_collect_report(self, raw: Any, target_store: TriageStore | None = None) -> Path:
        target_store = target_store or self.server.store
        report = self._resolve_allowed(str(raw or ""), "报告路径")
        if not report.is_file():
            raise NotFoundError(f"找不到报告：{report}", code="missing_report")
        if report.stat().st_size > MAX_REPORT_BYTES:
            raise TriageError("报告文件过大（上限 50 MB）", code="payload_too_large", status=413)
        try:
            payload = json.loads(report.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise TriageError(f"无法读取报告：{exc}", code="invalid_report") from exc
        images = payload.get("images")
        if not isinstance(images, list):
            raise TriageError("报告缺少 images 列表", code="invalid_report")
        if len(images) > MAX_REPORT_IMAGES:
            raise TriageError("报告图片条目过多（上限 20000）", code="payload_too_large", status=413)
        images_dir = target_store.images_dir.resolve()
        for image in images:
            raw_path = image.get("path") if isinstance(image, dict) else None
            if not raw_path:
                continue
            source = Path(str(raw_path)).expanduser().resolve()
            if not any(_is_within(source, root) for root in self.server.allow_roots):
                raise TriageError(f"候选源文件不在允许的根目录内：{raw_path}", code="path_not_allowed", status=403)
            if target_store.frozen and _is_within(source, images_dir):
                raise TriageError(f"候选源不能来自冻结图片目录：{raw_path}", code="path_not_allowed", status=403)
            if source.exists() and not source.is_file():
                raise TriageError(f"候选源不是普通文件：{raw_path}", code="invalid_path")
        return report

    def _report_index_cached(self) -> dict[str, dict[str, Any]]:
        with self.server.report_cache_lock:
            return _report_index(self.server.store, self.server.report_cache)

    # ------------------------------------------------------------------- GET
    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(parsed.query)
        if not self._host_ok():
            self._json(403, {"ok": False, "code": "bad_host", "message": "Host 不被允许"})
            return
        path = parsed.path
        try:
            if path in ("/", "/app") and self._bootstrap_valid(query):
                self.server.bootstrap_used = True
                self._send(
                    303,
                    b"",
                    "text/plain; charset=utf-8",
                    extra={
                        "Location": "/app" if path == "/" else path,
                        "Set-Cookie": f"sieve_session={self.server.token}; HttpOnly; SameSite=Strict; Path=/",
                    },
                )
                return
            if path == "/":
                if not self._authorized():
                    self._json(401, {"ok": False, "code": "unauthorized", "message": "需要 token"})
                    return
                self._send(303, b"", "text/plain; charset=utf-8", extra={"Location": "/app"})
                return
            if not self._authorized():
                self._json(401, {"ok": False, "code": "unauthorized", "message": "需要 token"})
                return
            if dispatch_route(WebContext(self.server, self, "GET", path, query, {}, None)):
                return
            if path == "/api/fs/list":
                mode = (query.get("mode") or ["dir"])[0]
                raw_hidden = (query.get("hidden") or ["0"])[0].strip().lower()
                if raw_hidden not in ("0", "1", "true", "false"):
                    raise TriageError(f"hidden 参数非法：{raw_hidden}", code="invalid_query")
                result = _list_fs_directory(
                    self.server.allow_roots,
                    raw_path=(query.get("path") or [""])[0],
                    mode=mode,
                    ext=(query.get("ext") or [""])[0],
                    hidden=raw_hidden in ("1", "true"),
                    max_entries=MAX_FS_ENTRIES,
                )
                self._json(200, result)
                return
            if path == "/api/state":
                table = self.server.store.load_labels()
                conflicts = self.server.store.conflicts()
                counts: dict[str, int] = {}
                for row in table.rows:
                    key = row.get("label") or "unlabeled"
                    counts[key] = counts.get(key, 0) + 1
                self._json(
                    200,
                    {
                        "ok": True,
                        "root": str(self.server.store.root.resolve()),
                        "frozen": self.server.store.frozen,
                        "revision": table.revision,
                        "counts": counts,
                        "total": len(table.rows),
                        "conflicts": len(conflicts),
                    },
                )
                return
            if path == "/api/items":
                params = query
                try:
                    page = int((params.get("page") or ["1"])[0])
                    page_size = int((params.get("page_size") or ["200"])[0])
                except ValueError as exc:
                    raise TriageError("分页参数必须是整数", code="invalid_query") from exc
                result = _list_items(
                    self.server.store,
                    index=self._report_index_cached(),
                    conflicts=self.server.store.conflicts(),
                    query=(params.get("query") or [""])[0],
                    filter_name=(params.get("filter") or ["all"])[0],
                    filters=params.get("filters") or [],
                    sort=(params.get("sort") or ["filename"])[0],
                    page=page,
                    page_size=page_size,
                    ids_only=bool(params.get("ids_only")),
                )
                result["ok"] = True
                body = json.dumps(result, ensure_ascii=False).encode("utf-8")
                etag = '"' + hashlib.sha256(body).hexdigest() + '"'
                if self.headers.get("If-None-Match") == etag:
                    self._send(304, b"", extra={"ETag": etag})
                    return
                self._send(200, body, extra={"ETag": etag})
                return
            if path == "/api/facets":
                table = self.server.store.load_labels()
                index = self._report_index_cached()
                flags: set[str] = set()
                verdicts: set[str] = set()
                for row in table.rows:
                    if row.get("sieve_verdict"):
                        verdicts.add(row["sieve_verdict"])
                    for code in index.get(row["filename"], {}).get("flags", []):
                        if isinstance(code, dict) and code.get("code"):
                            flags.add(str(code["code"]))
                for info in index.values():
                    for flag in info.get("flags", []):
                        if isinstance(flag, dict) and flag.get("code"):
                            flags.add(str(flag["code"]))
                splits = sorted({row.get("split", "") for row in table.rows if row.get("split")})
                sources = sorted({row.get("source", "") for row in table.rows if row.get("source")})
                bucket_set: set[str] = set()
                for row in table.rows:
                    image_path = self.server.store.find_image(row["filename"], row.get("location", ""))
                    bucket_set.add(self.server.store.bucket_of(image_path) if image_path else "missing")
                buckets = sorted(bucket_set)
                conflicts = sorted({str(c.get("type", "")) for c in self.server.store.conflicts(show_ignored=True) if c.get("type")})
                self._json(200, {"ok": True, "flags": sorted(flags), "verdicts": sorted(verdicts), "splits": splits, "sources": sources, "buckets": buckets, "conflicts": conflicts})
                return
            if path == "/api/duplicates":
                clusters = []
                seen: set[str] = set()
                for report_dir in (self.server.store.root / "reports", self.server.store.root):
                    if not report_dir.is_dir():
                        continue
                    for report_path in sorted(report_dir.glob("*.json")):
                        try:
                            payload = json.loads(report_path.read_text(encoding="utf-8"))
                        except (OSError, json.JSONDecodeError):
                            continue
                        for cluster in payload.get("duplicate_clusters") or []:
                            if isinstance(cluster, dict) and cluster.get("cluster_id") and cluster["cluster_id"] not in seen:
                                seen.add(cluster["cluster_id"])
                                clusters.append(cluster)
                self._json(200, {"ok": True, "clusters": clusters})
                return
            if path.startswith("/api/image/"):
                raw_name = urllib.parse.unquote(path[len("/api/image/") :])
                if not raw_name or raw_name in (".", "..") or "/" in raw_name or "\\" in raw_name:
                    raise TriageError("非法文件名", code="invalid_filename")
                table = self.server.store.load_labels()
                row = next((r for r in table.rows if r["filename"] == raw_name), None)
                image_path = self.server.store.find_image(raw_name, row.get("location", "") if row else "")
                if image_path is None or not image_path.is_file():
                    raise NotFoundError(f"找不到图片：{raw_name}", code="missing_file")
                if image_path.stat().st_size > MAX_IMAGE_BYTES:
                    raise TriageError("图片过大", code="payload_too_large", status=413)
                ctype = mimetypes.guess_type(image_path.name)[0] or "application/octet-stream"
                self._send_file(200, image_path, ctype, extra={"Cache-Control": "private, max-age=60"})
                return
            if path.startswith("/api/thumb/"):
                raw_name = urllib.parse.unquote(path[len("/api/thumb/") :])
                if "/" in raw_name or "\\" in raw_name:
                    raise TriageError("非法文件名", code="invalid_filename")
                table = self.server.store.load_labels()
                row = next((r for r in table.rows if r["filename"] == raw_name), None)
                image = self.server.store.find_image(raw_name, row.get("location", "") if row else "")
                if image is None:
                    raise NotFoundError(f"找不到图片：{raw_name}", code="missing_file")
                key = (row.get("sha256") if row else "") or hashlib_sha(image)
                data = _make_thumb(
                    image,
                    self.server.store.thumb_dir,
                    key,
                    max_cache_bytes=self.server.thumb_cache_max_bytes,
                    cache_lock=self.server.thumb_cache_lock,
                )
                self._send(200, data, "image/jpeg")
                return
            if path == "/api/conflicts":
                raw_show = (query.get("show_ignored") or ["0"])[0].strip().lower()
                show_ignored = raw_show in ("1", "true", "yes")
                self._json(200, {"ok": True, "conflicts": self.server.store.conflicts(show_ignored=show_ignored)})
                return
            if path == "/api/labels/export":
                text = self.server.store.export_labels_text(bom=bool(query.get("bom")))
                self._send(
                    200,
                    text.encode("utf-8"),
                    "text/tab-separated-values; charset=utf-8",
                    extra={"Content-Disposition": 'attachment; filename="labels.tsv"'},
                )
                return
            if path == "/api/jobs":
                self._json(200, {"ok": True, "jobs": self.server.jobs.list_jobs()})
                return
            if path.startswith("/api/jobs/"):
                job_id = path[len("/api/jobs/") :]
                self._json(200, {"ok": True, "job": self.server.jobs.get(job_id)})
                return
            raise NotFoundError(f"未知路径：{path}", code="not_found")
        except Exception as exc:  # noqa: BLE001
            self._error(exc)

    # ------------------------------------------------------------------ POST
    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        if not self._host_ok():
            self._json(403, {"ok": False, "code": "bad_host", "message": "Host 不被允许"})
            return
        if not self._authorized():
            self._json(401, {"ok": False, "code": "unauthorized", "message": "需要 token"})
            return
        if not self._origin_ok():
            self._json(403, {"ok": False, "code": "bad_origin", "message": "Origin 不被允许"})
            return
        content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if content_type != "application/json":
            self._json(415, {"ok": False, "code": "bad_content_type", "message": "需要 application/json"})
            return
        auth = self.headers.get("Authorization", "").lower().startswith("bearer ")
        if not auth and not secrets.compare_digest(self.headers.get("X-CSRF-Token") or "", self.server.token):
            self._json(403, {"ok": False, "code": "bad_csrf", "message": "缺少 X-CSRF-Token"})
            return
        try:
            payload = self._read_json()
            path = parsed.path
            if dispatch_route(WebContext(self.server, self, "POST", path, urllib.parse.parse_qs(parsed.query), {}, payload)):
                return
            store = self.server.store
            lock_ctx = None
            mutation_paths = {"/api/action", "/api/undo", "/api/conflicts/resolve"}
            if path in mutation_paths or path.startswith("/api/collect/"):
                lock_store = self._collect_store(payload) if path.startswith("/api/collect/") else store
                lock_ctx = OperationLock(lock_store.root, mode="exclusive", blocking=False)
                lock_ctx.__enter__()
            try:
                store = self.server.store
                if path == "/api/action":
                    action = payload.get("action")
                    filenames = payload.get("filenames") or []
                    if not isinstance(filenames, list) or not all(isinstance(x, str) for x in filenames):
                        raise TriageError("filenames 必须是字符串数组", code="invalid_request")
                    expected = payload.get("revision")
                    if action == "label":
                        result = store.label_items(
                            filenames,
                            payload.get("label", ""),
                            note=payload.get("note"),
                            expected_revision=expected,
                            overwrite_notes=bool(payload.get("overwrite_notes")),
                        )
                    elif action == "note":
                        result = store.label_items(
                            filenames,
                            None,
                            note=str(payload.get("note", "")),
                            expected_revision=expected,
                            overwrite_notes=bool(payload.get("overwrite_notes")),
                        )
                    elif action in ("move", "label_and_move"):
                        to = payload.get("to")
                        if to not in ("keep", "review", "reject"):
                            raise TriageError(f"未知目标桶：{to}", code="invalid_bucket")
                        result = store.move_items(
                            filenames,
                            to,
                            label_mode=action,
                            expected_revision=expected,
                        )
                    else:
                        raise TriageError(f"未知 action：{action}", code="invalid_action")
                    self._record_legacy_operation("action", payload)
                    self._json(200, {"ok": True, "result": result})
                    return
                if path == "/api/undo":
                    result = store.undo_last(payload.get("action_id"))
                    self._record_legacy_operation("undo", payload)
                    self._json(200, {"ok": True, "result": result})
                    return
                if path == "/api/conflicts/resolve":
                    if not payload.get("confirm"):
                        raise TriageError("解决冲突需要 confirm=true", code="confirmation_required")
                    result = store.resolve_conflict(
                        str(payload.get("conflict_id", "")),
                        str(payload.get("resolution", "")),
                        expected_revision=payload.get("revision"),
                        dry_run=False,
                    )
                    self._record_legacy_operation("conflict-resolve", payload)
                    self._json(200, {"ok": True, "result": result})
                    return
                if path == "/api/collect/preview":
                    collect_store = self._collect_store(payload)
                    report = self._validate_collect_report(payload.get("report"), collect_store)
                    result = collect_candidates(
                        collect_store,
                        report,
                        count=int(payload.get("count", 30)),
                        strategy=str(payload.get("strategy", "boundary")),
                        seed=int(payload.get("seed", 42)),
                        max_per_prompt=int(payload.get("max_per_prompt", 2)),
                        min_per_verdict=int(payload.get("min_per_verdict", 2)),
                        max_bytes=payload.get("max_bytes"),
                        dry_run=True,
                    )
                    self._json(200, {"ok": True, "result": result})
                    return
                if path == "/api/collect/commit":
                    if not payload.get("yes"):
                        raise TriageError("collect commit 需要 yes=true 确认", code="confirmation_required")
                    collect_store = self._collect_store(payload)
                    report = self._validate_collect_report(payload.get("report"), collect_store)
                    result = collect_commit(
                        collect_store,
                        report,
                        count=int(payload.get("count", 30)),
                        strategy=str(payload.get("strategy", "boundary")),
                        seed=int(payload.get("seed", 42)),
                        max_per_prompt=int(payload.get("max_per_prompt", 2)),
                        min_per_verdict=int(payload.get("min_per_verdict", 2)),
                        max_bytes=payload.get("max_bytes"),
                        dry_run=False,
                    )
                    subset = result.get("report_subset")
                    if subset and Path(subset).is_file():
                        result["artifacts"] = self.server.artifacts.register_files(
                            [subset], kind="collect-report", command="collect"
                        )
                    self._record_legacy_operation("collect-commit", payload, result.get("artifacts"))
                    self._json(200, {"ok": True, "result": result})
                    return
                if path == "/api/collect/undo":
                    if not payload.get("yes"):
                        raise TriageError("collect undo 需要 yes=true 确认", code="confirmation_required")
                    collect_store = self._collect_store(payload)
                    result = collect_undo(collect_store, str(payload.get("batch", "")), yes=True)
                    self._record_legacy_operation("collect-undo", payload)
                    self._json(200, {"ok": True, "result": result})
                    return
                if path == "/api/jobs/scan":
                    try:
                        job = self.server.jobs.submit_scan(
                            payload.get("root", ""),
                            out=payload.get("out") or None,
                            config=payload.get("config") or None,
                            overwrite_out=bool(payload.get("overwrite_out")),
                            only_failed=bool(payload.get("only_failed")),
                            quiet=bool(payload.get("quiet")),
                            cache_dir=payload.get("cache_dir") or None,
                            no_cache=bool(payload.get("no_cache")),
                            refresh=bool(payload.get("refresh")),
                            cache_max_mb=int(payload.get("cache_max_mb") or 512),
                        )
                    except ValueError as exc:
                        raise TriageError(f"任务参数非法：{exc}", code="invalid_request") from exc
                    self._json(200, {"ok": True, "job": job})
                    return
                if path.startswith("/api/jobs/") and path.endswith("/cancel"):
                    job_id = path[len("/api/jobs/") : -len("/cancel")]
                    job = self.server.jobs.cancel(job_id)
                    self._json(200, {"ok": True, "job": job})
                    return
                raise NotFoundError(f"未知路径：{path}", code="not_found")
            finally:
                if lock_ctx is not None:
                    lock_ctx.__exit__(None, None, None)
        except Exception as exc:  # noqa: BLE001
            self._error(exc)


def hashlib_sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def create_server(
    root: Path | str,
    *,
    labels_path: Path | str | None = None,
    host: str = "127.0.0.1",
    port: int = 0,
    token: str | None = None,
    allow_roots: list[Path | str] | None = None,
    thumb_cache_max_mb: float = 200.0,
    sort_root: Path | str | None = None,
) -> TriageHTTPServer:
    if host not in ("127.0.0.1", "localhost"):
        raise TriageError("只允许绑定 127.0.0.1 / localhost", code="invalid_host")
    from .sort_workspace import ensure_sort_workspace

    store = TriageStore(root, labels_path=labels_path)
    token = token or secrets.token_urlsafe(24)
    roots = [Path(item) for item in allow_roots] if allow_roots else [store.root, Path.cwd()]
    resolved_roots = [item.resolve() for item in roots]
    sort_store = None
    if sort_root is not None:
        try:
            raw_sort = Path(sort_root).expanduser()
            if not raw_sort.is_absolute():
                raw_sort = (Path.cwd() / raw_sort)
            if not any(raw_sort.resolve() == r or r in raw_sort.resolve().parents for r in resolved_roots):
                raise ServiceError(f"分拣工作区不在允许的根目录内：{sort_root}", code="path_not_allowed", http_status=403)
            sort_store = ensure_sort_workspace(raw_sort, forbidden_roots=[store.root] if store.frozen else None)
        except ServiceError as exc:
            raise TriageError(str(exc), code=exc.code, status=2) from exc
    elif not store.frozen:
        sort_store = store
    return TriageHTTPServer(
        (host, port),
        store,
        token,
        allow_roots=roots,
        thumb_cache_max_mb=thumb_cache_max_mb,
        sort_store=sort_store,
    )
