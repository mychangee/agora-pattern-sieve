from __future__ import annotations

import hashlib
import io
import json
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
from .workspace import ArtifactRegistry, OperationLock

BASE_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}

MAX_BODY = 2 * 1024 * 1024
MAX_THUMB_BYTES = 100 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
MAX_REPORT_BYTES = 50 * 1024 * 1024
MAX_REPORT_IMAGES = 20000
MAX_IDS = 5000
MAX_FS_ENTRIES = 2000
BOOTSTRAP_TTL_SECONDS = 600
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


def _csp_header(nonce: str | None = None) -> str:
    script = f"script-src 'self' 'nonce-{nonce}'" if nonce else "script-src 'self'"
    return f"default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; {script}"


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


def _list_items(
    store: TriageStore,
    *,
    index: dict[str, dict[str, Any]] | None = None,
    conflicts: list[dict[str, Any]] | None = None,
    query: str = "",
    filter_name: str = "all",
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
    if f == "unlabeled":
        items = [item for item in items if not item["label"]]
    elif f == "pool":
        items = [item for item in items if item["split"] == "pool"]
    elif f == "baseline":
        items = [item for item in items if item["split"].startswith("baseline")]
    elif f == "has_note":
        items = [item for item in items if item["note"]]
    elif f in ("keep", "review", "reject"):
        items = [item for item in items if item["bucket"] == f or item["sieve_verdict"] == f]
    elif f.startswith("flag:"):
        code = f.split(":", 1)[1]
        items = [item for item in items if code in item["flags"]]
    elif f == "conflicts":
        items = [item for item in items if item["conflicts"]]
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
    ):
        super().__init__(address, TriageRequestHandler)
        self.store = store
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
        *,
        csp_nonce: str | None = None,
    ) -> None:
        self.send_response(status)
        if status != 304:
            self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in BASE_HEADERS.items():
            self.send_header(key, value)
        extra_headers = extra or {}
        if "Content-Security-Policy" not in extra_headers:
            self.send_header("Content-Security-Policy", _csp_header(csp_nonce))
        for key, value in extra_headers.items():
            self.send_header(key, value)
        self.end_headers()
        if status == 304 or not body:
            return
        try:
            self.wfile.write(body)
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
                        "Location": path,
                        "Set-Cookie": f"sieve_session={self.server.token}; HttpOnly; SameSite=Strict; Path=/",
                    },
                )
                return
            if path == "/":
                if not self._authorized():
                    self._json(401, {"ok": False, "code": "unauthorized", "message": "需要 token"})
                    return
                nonce = secrets.token_urlsafe(16)
                self._send(
                    200,
                    _html_page(self.server.token, nonce).encode("utf-8"),
                    "text/html; charset=utf-8",
                    csp_nonce=nonce,
                )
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
                    self._json(200, {"ok": True, "result": result})
                    return
                if path == "/api/undo":
                    result = store.undo_last(payload.get("action_id"))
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
                    self._json(200, {"ok": True, "result": result})
                    return
                if path == "/api/collect/undo":
                    if not payload.get("yes"):
                        raise TriageError("collect undo 需要 yes=true 确认", code="confirmation_required")
                    collect_store = self._collect_store(payload)
                    result = collect_undo(collect_store, str(payload.get("batch", "")), yes=True)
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
) -> TriageHTTPServer:
    if host not in ("127.0.0.1", "localhost"):
        raise TriageError("只允许绑定 127.0.0.1 / localhost", code="invalid_host")
    store = TriageStore(root, labels_path=labels_path)
    token = token or secrets.token_urlsafe(24)
    roots = [Path(item) for item in allow_roots] if allow_roots else [store.root, Path.cwd()]
    return TriageHTTPServer(
        (host, port),
        store,
        token,
        allow_roots=roots,
        thumb_cache_max_mb=thumb_cache_max_mb,
    )


def _html_page(token: str, nonce: str) -> str:
    html = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>pattern-sieve 审阅工作台</title>
<style>
:root { --bg:#f5f3ee; --card:#fffdf8; --line:#ddd6c8; --ink:#24211c; --muted:#6d665b; --accent:#355c7d; }
* { box-sizing:border-box; }
body { margin:0; font-family:system-ui,-apple-system,"Segoe UI",sans-serif; background:var(--bg); color:var(--ink); }
header { position:sticky; top:0; z-index:5; display:flex; flex-wrap:wrap; gap:8px; align-items:center; padding:8px 14px; background:var(--card); border-bottom:1px solid var(--line); }
h1 { font-size:15px; margin:0 10px 0 0; }
button,select,input,textarea { font:inherit; font-size:13px; padding:4px 7px; border:1px solid var(--line); background:#fff; border-radius:5px; }
button { cursor:pointer; }
button:disabled { opacity:0.45; cursor:not-allowed; }
button.good { border-color:#3f6b3a; color:#2f5a2a; }
button.bad { border-color:#a32a1f; color:#8d2218; }
button.pending { border-color:#9a6a12; color:#80560c; }
button.danger { color:#8d2218; }
.tabs { display:flex; gap:6px; }
.tabs button.active { background:var(--accent); color:#fff; border-color:var(--accent); }
.panel { display:none; padding:12px 14px; }
.panel.active { display:block; }
.grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(230px,1fr)); gap:12px; }
.card { position:relative; background:var(--card); border:1px solid var(--line); border-radius:8px; overflow:hidden; display:flex; flex-direction:column; }
.card.focused { outline:2px solid var(--accent); }
.card .pick { position:absolute; top:8px; left:8px; z-index:2; background:#fff; padding:2px; border-radius:4px; }
.card img { width:100%; aspect-ratio:1; object-fit:contain; background:#e8e3d8; display:block; }
.card .body { padding:8px; display:flex; flex-direction:column; gap:5px; font-size:12px; }
.name { font-weight:600; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.row { display:flex; gap:5px; flex-wrap:wrap; align-items:center; }
.badge { font-size:11px; padding:1px 5px; border-radius:4px; border:1px solid var(--line); }
.badge.good { color:#2f5a2a; border-color:#9bbf8f; }
.badge.bad { color:#8d2218; border-color:#d59a91; }
.badge.review { color:#80560c; border-color:#d8bc7b; }
.badge.info { color:#455b70; border-color:#a9bccd; }
.note { width:100%; }
.flags { color:var(--muted); font-size:11px; line-height:1.4; overflow-wrap:anywhere; }
.selection-bar { position:sticky; top:58px; z-index:4; background:#eef2f5; border:1px solid #b9c7d2; border-radius:8px; padding:8px; margin-bottom:10px; display:flex; gap:6px; flex-wrap:wrap; align-items:center; }
.toast { position:fixed; right:14px; bottom:14px; background:#222; color:#fff; padding:8px 12px; border-radius:6px; font-size:13px; display:none; }
.muted { color:var(--muted); font-size:12px; }
.list { display:flex; flex-direction:column; gap:6px; }
.list-item { background:var(--card); border:1px solid var(--line); padding:8px; border-radius:6px; font-size:12px; }
.progress { height:10px; background:#ddd; border-radius:5px; overflow:hidden; margin:6px 0; }
.progress > div { height:100%; width:0; background:var(--accent); transition:width 0.2s; }
pre { white-space:pre-wrap; font-size:12px; }
.error { color:#a32a1f; font-size:12px; white-space:pre-wrap; }
.field { display:flex; gap:4px; align-items:center; }
.picker { width:min(760px, 92vw); max-height:88vh; border:1px solid var(--line); border-radius:10px; padding:12px; background:var(--card); color:var(--ink); }
.picker::backdrop { background:rgba(0,0,0,0.3); }
.picker-list { margin-top:8px; max-height:46vh; overflow:auto; border:1px solid var(--line); border-radius:6px; padding:4px; display:flex; flex-direction:column; gap:2px; background:#fff; }
.picker-entry { display:flex; gap:8px; align-items:center; text-align:left; border:1px solid transparent; background:#fff; padding:5px 7px; border-radius:4px; cursor:pointer; width:100%; }
.picker-entry.selected { border-color:var(--accent); background:#eef2f5; }
.crumb { padding:2px 6px; font-size:12px; }
</style>
</head>
<body>
<header>
  <h1>pattern-sieve 审阅工作台</h1>
  <span id="state-info" class="muted"></span>
  <div class="tabs">
    <button data-tab="review" class="active">审阅标注</button>
    <button data-tab="collect">候选采集</button>
    <button data-tab="conflicts">冲突</button>
  </div>
  <select id="mode">
    <option value="label">仅标注</option>
    <option value="label_and_move">标注并移动</option>
    <option value="move">仅移动</option>
  </select>
  <select id="filter"></select>
  <input id="query" placeholder="搜索 filename / seed / 提示词">
  <select id="sort"><option value="filename">文件名</option><option value="aesthetic_score">美学分↑</option><option value="-aesthetic_score">美学分↓</option><option value="flags">flag 数</option></select>
  <button id="reload">刷新</button>
  <a href="/api/labels/export" target="_blank"><button>导出 labels.tsv</button></a>
  <button id="undo" class="danger">撤销 Z</button>
</header>
<section id="panel-review" class="panel active">
  <div class="selection-bar">
    <span id="selected-info" class="muted">未选择</span>
    <button id="select-filtered">全选当前筛选</button>
    <button id="invert-page">反选本页</button>
    <button id="clear-selection">清空选择</button>
    <span class="muted">批量：</span>
    <button class="good" data-bulk="good">G good</button>
    <button class="pending" data-bulk="review">U review</button>
    <button class="bad" data-bulk="bad">B bad</button>
    <button data-bulk="keep" data-move-bulk="1">→ keep</button>
    <button data-bulk="review" data-move-bulk="1">→ review</button>
    <button data-bulk="reject" data-move-bulk="1">→ reject</button>
    <input id="bulk-note" placeholder="批量备注">
    <label class="muted"><input id="overwrite-notes" type="checkbox"> 覆盖已有备注</label>
    <button id="apply-note">应用备注</button>
  </div>
  <div id="selection-errors" class="error"></div>
  <div id="items" class="grid"></div>
  <div id="pager" class="row" style="margin-top:10px"></div>
</section>
<section id="panel-collect" class="panel">
  <h3 style="font-size:14px">扫描任务</h3>
  <div class="row">
    <span class="field"><input id="scan-root" placeholder="扫描目录（需在 --allow-root 内）" style="min-width:300px"><button type="button" data-picker="scan-root">浏览</button></span>
    <span class="field"><input id="scan-out" placeholder="输出目录（可选）" style="min-width:200px"><button type="button" data-picker="scan-out">浏览</button><button type="button" data-picker-clear="scan-out">清空</button></span>
    <span class="field"><input id="scan-config" placeholder="sieve.toml（可选）" style="min-width:170px"><button type="button" data-picker="scan-config">浏览</button><button type="button" data-picker-clear="scan-config">清空</button></span>
    <button id="scan-start">开始扫描</button>
    <button id="scan-cancel" class="danger">取消任务</button>
  </div>
  <div id="job-box" class="list-item" style="margin-top:8px">
    <div id="job-status" class="muted">没有运行中的任务</div>
    <div class="progress"><div id="job-progress"></div></div>
    <div id="job-detail" class="muted"></div>
    <button id="use-report" style="display:none">用此报告预览采集</button>
  </div>
  <h3 style="font-size:14px;margin-top:14px">候选采集</h3>
  <div class="row">
    <span class="field"><input id="report-path" placeholder="report.json 路径" style="min-width:400px"><button type="button" data-picker="report-path">浏览</button><button type="button" data-picker-clear="report-path">清空</button></span>
    <select id="strategy"><option value="boundary">boundary</option><option value="stratified">stratified</option><option value="random">random</option></select>
    <input id="count" type="number" value="30" min="1" style="width:80px">
    <input id="seed" type="number" value="42" style="width:80px">
    <button id="preview-btn">预览</button>
    <button id="commit-btn" class="danger">确认复制</button>
  </div>
  <p class="muted">先预览，再确认复制；仅追加到 annotation/images 与空白标签（split=pool）。</p>
  <div id="collect-result" class="list"></div>
  <div id="collect-undo-row" class="row" style="margin-top:12px">
    <input id="undo-batch" placeholder="要撤销的批次 ID">
    <button id="collect-undo-btn" class="danger">撤销批次</button>
  </div>
</section>
<section id="panel-conflicts" class="panel">
  <div class="row">
    <button id="conflicts-btn">刷新冲突</button>
    <label class="muted"><input id="show-ignored" type="checkbox"> 显示已忽略</label>
  </div>
  <div id="conflicts-list" class="list" style="margin-top:8px"></div>
</section>
<dialog id="picker-dialog" class="picker" aria-labelledby="picker-title">
  <div class="row" style="justify-content:space-between">
    <strong id="picker-title">选择目录</strong>
    <span class="field"><span class="muted">允许根</span><select id="picker-roots"></select></span>
  </div>
  <div class="row" style="margin-top:8px">
    <button type="button" id="picker-up">上一级</button>
    <span id="picker-crumbs" class="row"></span>
    <button type="button" id="picker-refresh">刷新</button>
    <label class="muted"><input id="picker-hidden" type="checkbox"> 显示隐藏</label>
  </div>
  <div class="row" style="margin-top:8px">
    <input id="picker-jump" placeholder="粘贴路径后回车前往" style="flex:1;min-width:240px">
    <button type="button" id="picker-go">前往</button>
  </div>
  <div id="picker-path" class="muted" style="margin-top:6px"></div>
  <div id="picker-error" class="error"></div>
  <div id="picker-list" class="picker-list" role="listbox" aria-label="目录与文件"></div>
  <div id="picker-truncated" class="muted" style="display:none">目录项过多，只显示前 2000 项；可粘贴路径直接前往。</div>
  <div class="row" id="picker-new-row" style="display:none;margin-top:8px">
    <input id="picker-new-name" placeholder="新建子目录名（单个路径段）">
    <span class="muted">或选择已有目录</span>
  </div>
  <div class="row" style="justify-content:flex-end;margin-top:10px">
    <span id="picker-hint" class="muted"></span>
    <button type="button" id="picker-choose-dir" class="good">选择当前目录</button>
    <button type="button" id="picker-choose-file" class="good" style="display:none">选择此文件</button>
    <button type="button" id="picker-cancel">取消</button>
  </div>
</dialog>
<div id="toast" class="toast"></div>
<script nonce="__NONCE__">
const TOKEN = __TOKEN__;
let REVISION = "";
let ITEMS = [];
let PAGE = 1;
let FROZEN = false;
let FOCUSED = null;
let LAST_INDEX = -1;
const SELECTED = new Map();
let currentJobId = localStorage.getItem("sieveJob") || "";
let jobTimer = null;
const $ = (id) => document.getElementById(id);
function esc(value) {
  return String(value == null ? "" : value).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;");
}
function errText(err) {
  let text = err.message || String(err);
  if (err.details && Array.isArray(err.details.items)) {
    text += "\n" + err.details.items.map((item) => {
      if (typeof item === "string") return item;
      return (item.filename || item.source || "") + ": " + (item.reason || item.detail || JSON.stringify(item));
    }).join("\n");
  }
  return text;
}
async function api(path, opts = {}) {
  const headers = Object.assign({"Content-Type": "application/json", "X-CSRF-Token": TOKEN}, opts.headers || {});
  const res = await fetch(path, Object.assign({}, opts, {headers}));
  let data = {};
  try { data = await res.json(); } catch (err) { data = {}; }
  if (!res.ok || data.ok === false) {
    const error = new Error(data.message || (res.status + " " + res.statusText));
    error.code = data.code || "";
    error.details = data.details || {};
    throw error;
  }
  return data;
}
function toast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.style.display = "block";
  setTimeout(() => { t.style.display = "none"; }, 2500);
}
async function refreshState() {
  const s = await api("/api/state");
  FROZEN = !!s.frozen;
  REVISION = s.revision || "";
  $("state-info").textContent = `${s.total} 张 · good ${s.counts.good || 0} · bad ${s.counts.bad || 0} · review ${s.counts.review || 0} · 未标注 ${s.counts.unlabeled || 0} · 冲突 ${s.conflicts}${FROZEN ? " · 冻结只读" : ""}`;
  const mode = $("mode");
  if (FROZEN) { mode.value = "label"; mode.disabled = true; } else { mode.disabled = false; }
  document.querySelectorAll("[data-move-bulk]").forEach((b) => { b.disabled = FROZEN; });
  return s;
}
function renderSelection() {
  const onPage = ITEMS.filter((item) => SELECTED.get(item.filename) === item.sha256).length;
  $("selected-info").textContent = `本页已选 ${onPage} / 总选中 ${SELECTED.size} 张`;
  for (const card of document.querySelectorAll(".card")) {
    const box = card.querySelector("input.select");
    if (box) box.checked = SELECTED.get(card.dataset.filename) === card.dataset.sha;
  }
}
async function pruneSelection() {
  if (!SELECTED.size) return;
  try {
    const data = await api("/api/items?ids_only=1&filter=all&query=&sort=filename");
    const present = new Map(data.items.map((item) => [item.filename, item.sha256]));
    for (const [name, sha] of Array.from(SELECTED.entries())) {
      if (!present.has(name) || present.get(name) !== sha) SELECTED.delete(name);
    }
    renderSelection();
  } catch (err) {
    // Too many rows to validate; keep selection and let the action preflight decide.
  }
}
async function loadItems() {
  await refreshState();
  const filter = $("filter").value || "all";
  const q = $("query").value.trim();
  const sort = $("sort").value;
  const data = await api(`/api/items?query=${encodeURIComponent(q)}&filter=${encodeURIComponent(filter)}&sort=${encodeURIComponent(sort)}&page=${PAGE}&page_size=48`);
  REVISION = data.revision || REVISION;
  ITEMS = data.items || [];
  renderItems(data);
  renderSelection();
  pruneSelection();
}
function renderItems(data) {
  const box = $("items");
  box.innerHTML = "";
  ITEMS.forEach((item, index) => {
    const card = document.createElement("article");
    card.className = "card" + (FOCUSED === item.filename ? " focused" : "");
    card.dataset.filename = item.filename;
    card.dataset.sha = item.sha256 || "";
    card.dataset.index = String(index);
    const label = item.label || "unlabeled";
    const flags = (item.flags || []).join(", ");
    const measures = Object.entries(item.measures || {}).map(([k, v]) => `${k}=${Number(v).toFixed(3)}`).join(" ");
    const canMove = !FROZEN;
    const checked = SELECTED.get(item.filename) === item.sha256 ? " checked" : "";
    card.innerHTML = `
      <input class="pick select" type="checkbox"${checked} aria-label="选择">
      <img loading="lazy" src="${esc(item.thumb_url)}" alt="">
      <div class="body">
        <div class="name" title="${esc(item.filename)}">${esc(item.filename)}</div>
        <div class="row"><span class="badge ${label === 'good' ? 'good' : label === 'bad' ? 'bad' : label === 'review' ? 'review' : 'info'}">${esc(label)}</span>
        <span class="badge">${esc(item.sieve_verdict || "?")}</span><span class="badge">${esc(item.split || "")}</span><span class="badge">${esc(item.bucket)}</span></div>
        <div class="flags">${esc(flags)}${measures ? " · " + esc(measures) : ""}</div>
        <input class="note" placeholder="备注" value="${esc(item.note || "")}">
        <div class="row">
          <button class="good" data-act="good">G good</button>
          <button class="pending" data-act="review">U review</button>
          <button class="bad" data-act="bad">B bad</button>
        </div>
        ${canMove ? `<div class="row">
          <button data-move="keep">→ keep</button><button data-move="review">→ review</button><button data-move="reject">→ reject</button>
        </div>` : ""}
      </div>`;
    box.appendChild(card);
  });
  const pager = $("pager");
  pager.innerHTML = "";
  const pages = Math.max(1, Math.ceil((data.total || 0) / (data.page_size || 48)));
  const info = document.createElement("span");
  info.className = "muted";
  info.textContent = `第 ${data.page} / ${pages} 页，共 ${data.total} 条`;
  pager.appendChild(info);
  if (data.page > 1) {
    const b = document.createElement("button");
    b.textContent = "上一页";
    b.onclick = () => { PAGE--; loadItems(); };
    pager.appendChild(b);
  }
  if (data.page < pages) {
    const b = document.createElement("button");
    b.textContent = "下一页";
    b.onclick = () => { PAGE++; loadItems(); };
    pager.appendChild(b);
  }
  if (!ITEMS.length) pager.appendChild(Object.assign(document.createElement("div"), {className: "muted", textContent: "没有符合条件的图片"}));
}
function showSelectionError(err) {
  $("selection-errors").textContent = err ? errText(err) : "";
}
async function doLabel(filename, label, note) {
  const item = ITEMS.find((x) => x.filename === filename);
  const mode = $("mode").value;
  const payload = {filenames: [filename], revision: REVISION};
  if (note !== undefined) payload.note = note;
  else payload.note = item ? item.note : "";
  if (mode === "label_and_move") {
    payload.action = "label_and_move";
    payload.to = label === "good" ? "keep" : label === "bad" ? "reject" : "review";
    payload.label = label;
  } else if (mode === "move") {
    payload.action = "move";
    payload.to = label === "good" ? "keep" : label === "bad" ? "reject" : "review";
  } else {
    payload.action = "label";
    payload.label = label;
  }
  await api("/api/action", {method: "POST", body: JSON.stringify(payload)});
  await loadItems();
}
async function doNote(filename, note) {
  const item = ITEMS.find((x) => x.filename === filename);
  const data = await api("/api/action", {method: "POST", body: JSON.stringify({
    action: "note", filenames: [filename], note, overwrite_notes: true, revision: REVISION
  })});
  const revision = data && data.result && data.result.result && data.result.result.revision;
  if (revision) REVISION = revision;
  if (item) item.note = note;
  toast("备注已保存");
}
async function bulkLabel(label) {
  const names = Array.from(SELECTED.keys());
  if (!names.length) { toast("请先选择图片"); return; }
  const mode = $("mode").value;
  const payload = {filenames: names, revision: REVISION};
  if (mode === "label_and_move") {
    payload.action = "label_and_move";
    payload.label = label;
    payload.to = label === "good" ? "keep" : label === "bad" ? "reject" : "review";
  } else if (mode === "move") {
    payload.action = "move";
    payload.to = label === "good" ? "keep" : label === "bad" ? "reject" : "review";
  } else {
    payload.action = "label";
    payload.label = label;
  }
  const isMove = payload.action !== "label";
  if (isMove && FROZEN) { toast("冻结目录禁止移动"); return; }
  if (names.length > 10 || isMove) {
    if (!confirm(`确认对 ${names.length} 张执行 ${payload.action} -> ${payload.to || payload.label}？${FROZEN ? "（冻结目录）" : ""}`)) return;
  }
  try {
    showSelectionError(null);
    await api("/api/action", {method: "POST", body: JSON.stringify(payload)});
    SELECTED.clear();
    FOCUSED = null;
    await loadItems();
    toast(`已批量更新 ${names.length} 张`);
  } catch (err) {
    showSelectionError(err);
    alert(errText(err));
  }
}
async function bulkMove(bucket) {
  const names = Array.from(SELECTED.keys());
  if (!names.length) { toast("请先选择图片"); return; }
  if (FROZEN) { toast("冻结目录禁止移动"); return; }
  if (!confirm(`确认将 ${names.length} 张移动到 ${bucket}？`)) return;
  try {
    showSelectionError(null);
    await api("/api/action", {method: "POST", body: JSON.stringify({
      action: "move", filenames: names, to: bucket, revision: REVISION
    })});
    SELECTED.clear();
    FOCUSED = null;
    await loadItems();
    toast(`已移动 ${names.length} 张到 ${bucket}`);
  } catch (err) {
    showSelectionError(err);
    alert(errText(err));
  }
}
async function bulkNote() {
  const names = Array.from(SELECTED.keys());
  if (!names.length) { toast("请先选择图片"); return; }
  const note = $("bulk-note").value;
  const overwrite = $("overwrite-notes").checked;
  if (!confirm(`确认将 ${names.length} 张的备注写为「${note}」？${overwrite ? "将覆盖已有不同备注" : "已有不同备注会被拒绝"}`)) return;
  try {
    showSelectionError(null);
    await api("/api/action", {method: "POST", body: JSON.stringify({
      action: "note", filenames: names, note, overwrite_notes: overwrite, revision: REVISION
    })});
    toast(`已更新 ${names.length} 张备注`);
    await loadItems();
  } catch (err) {
    showSelectionError(err);
    alert(errText(err));
  }
}
async function selectFiltered() {
  const filter = $("filter").value || "all";
  const q = $("query").value.trim();
  const sort = $("sort").value;
  try {
    const data = await api(`/api/items?ids_only=1&filter=${encodeURIComponent(filter)}&query=${encodeURIComponent(q)}&sort=${encodeURIComponent(sort)}`);
    if (!data.items.length) { toast("没有匹配项"); return; }
    if (!confirm(`全选当前筛选结果 ${data.items.length} 张？`)) return;
    for (const item of data.items) SELECTED.set(item.filename, item.sha256);
    renderSelection();
    toast(`已选择 ${SELECTED.size} 张`);
  } catch (err) {
    showSelectionError(err);
    alert(errText(err));
  }
}
function toggleSelect(card, checked, shiftKey) {
  const index = Number(card.dataset.index);
  if (shiftKey && LAST_INDEX >= 0) {
    const start = Math.min(LAST_INDEX, index);
    const end = Math.max(LAST_INDEX, index);
    for (let i = start; i <= end; i++) {
      const item = ITEMS[i];
      if (!item) continue;
      if (checked) SELECTED.set(item.filename, item.sha256);
      else SELECTED.delete(item.filename);
    }
  } else if (checked) {
    SELECTED.set(card.dataset.filename, card.dataset.sha);
  } else {
    SELECTED.delete(card.dataset.filename);
  }
  LAST_INDEX = index;
  renderSelection();
}
document.addEventListener("click", async (e) => {
  const t = e.target;
  if (!(t instanceof HTMLElement)) return;
  if (t.dataset.tab) {
    document.querySelectorAll(".tabs button").forEach((b) => b.classList.remove("active"));
    t.classList.add("active");
    document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
    $("panel-" + t.dataset.tab).classList.add("active");
    if (t.dataset.tab === "conflicts") loadConflicts();
    return;
  }
  if (t.dataset.bulk) {
    if (t.dataset.moveBulk) await bulkMove(t.dataset.bulk);
    else await bulkLabel(t.dataset.bulk);
    return;
  }
  if (t.dataset.conflictId) {
    const label = t.textContent;
    if (!confirm(`确认用「${label}」解决冲突？`)) return;
    try {
      await api("/api/conflicts/resolve", {method: "POST", body: JSON.stringify({
        conflict_id: t.dataset.conflictId, resolution: t.dataset.resolution, revision: REVISION, confirm: true
      })});
      toast("冲突已处理");
      await refreshState();
      await loadConflicts();
      await loadItems();
    } catch (err) {
      alert(errText(err));
      if (err.code === "external_edit" || err.code === "stale_conflict") await loadItems();
    }
    return;
  }
  const card = t.closest(".card");
  if (card) {
    const filename = card.dataset.filename;
    if (t instanceof HTMLInputElement && t.classList.contains("select")) {
      toggleSelect(card, t.checked, e.shiftKey);
      return;
    }
    if (t.dataset.act) {
      try { await doLabel(filename, t.dataset.act); toast("已更新 " + filename); } catch (err) { alert(errText(err)); }
    } else if (t.dataset.move) {
      if (FROZEN) { toast("冻结目录禁止移动"); return; }
      try {
        await api("/api/action", {method: "POST", body: JSON.stringify({action: "move", filenames: [filename], to: t.dataset.move, revision: REVISION})});
        await loadItems();
        toast("已移动 " + filename);
      } catch (err) { alert(errText(err)); }
    } else {
      FOCUSED = filename;
      document.querySelectorAll(".card").forEach((c) => c.classList.remove("focused"));
      card.classList.add("focused");
    }
  }
});
document.addEventListener("change", async (e) => {
  const t = e.target;
  if (!(t instanceof HTMLElement)) return;
  if (t.classList && t.classList.contains("note")) {
    const card = t.closest(".card");
    if (!card) return;
    try { await doNote(card.dataset.filename, t.value); } catch (err) { alert(errText(err)); }
  }
});
document.addEventListener("keydown", async (e) => {
  if (e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement || e.target instanceof HTMLTextAreaElement) return;
  const key = e.key.toLowerCase();
  if (!["g", "b", "u", "z"].includes(key)) return;
  if (key === "z") {
    await undoAction();
    return;
  }
  const map = {g: "good", b: "bad", u: "review"};
  if (SELECTED.size) { await bulkLabel(map[key]); return; }
  const target = ITEMS.find((x) => x.filename === FOCUSED) || ITEMS[0];
  if (!target) return;
  try { await doLabel(target.filename, map[key]); toast("已标注 " + target.filename); } catch (err) { alert(errText(err)); }
});
async function loadConflicts() {
  try {
    const show = $("show-ignored").checked ? "1" : "0";
    const data = await api(`/api/conflicts?show_ignored=${show}`);
    const box = $("conflicts-list");
    box.innerHTML = "";
    for (const c of data.conflicts) {
      const el = document.createElement("div");
      el.className = "list-item";
      const title = `${c.type} | ${c.filename} | ${c.id}${c.ignored ? " | 已忽略" : ""}`;
      const detail = c.detail || "";
      const actions = (c.options || []).map((option) => `<button data-conflict-id="${esc(c.id)}" data-resolution="${esc(option)}">${esc(option)}</button>`).join(" ");
      el.innerHTML = `<div><strong>${esc(title)}</strong></div><div class="muted">${esc(detail)}</div><div class="row" style="margin-top:6px">${actions}</div>`;
      box.appendChild(el);
    }
    if (!data.conflicts.length) box.textContent = "没有冲突";
  } catch (err) { alert(errText(err)); }
}
function renderJob(job) {
  if (!job) return;
  $("job-status").textContent = `任务 ${job.id.slice(0, 8)}：${job.status} ${job.done}/${job.total}${job.cancel_requested ? "（取消中）" : ""}`;
  const pct = job.total ? Math.round(job.done * 100 / job.total) : (job.status === "done" ? 100 : 0);
  $("job-progress").style.width = pct + "%";
  let detail = job.current ? `当前：${job.current}` : "";
  if (job.report_path) detail += ` | 报告：${job.report_path}`;
  if (job.error_message) detail += ` | ${job.error_code}: ${job.error_message}（退出码 ${job.exit_code}）`;
  if (job.counts && job.status === "done") detail += ` | keep ${job.counts.keep || 0} / review ${job.counts.review || 0} / reject ${job.counts.reject || 0}`;
  $("job-detail").textContent = detail;
  $("use-report").style.display = job.status === "done" && job.report_path ? "inline-block" : "none";
}
async function pollJob(jobId) {
  if (!jobId) return;
  try {
    const data = await api(`/api/jobs/${encodeURIComponent(jobId)}`);
    const job = data.job;
    currentJobId = job.id;
    localStorage.setItem("sieveJob", job.id);
    renderJob(job);
    if (job.status === "queued" || job.status === "running") {
      clearTimeout(jobTimer);
      jobTimer = setTimeout(() => pollJob(job.id), 500);
    }
  } catch (err) {
    $("job-status").textContent = "任务查询失败：" + errText(err);
  }
}
async function submitScan(payload, retried) {
  try {
    const data = await api("/api/jobs/scan", {method: "POST", body: JSON.stringify(payload)});
    renderJob(data.job);
    pollJob(data.job.id);
  } catch (err) {
    if (err.code === "out_not_empty" && !retried && confirm(err.message + "\n确认覆盖该目录下的 report 文件？")) {
      payload.overwrite_out = true;
      await submitScan(payload, true);
      return;
    }
    alert(errText(err));
  }
}
async function startScan() {
  const root = $("scan-root").value.trim();
  if (!root) { alert("请输入扫描目录"); return; }
  const payload = {root};
  if ($("scan-out").value.trim()) payload.out = $("scan-out").value.trim();
  if ($("scan-config").value.trim()) payload.config = $("scan-config").value.trim();
  await submitScan(payload, false);
}
async function cancelScan() {
  if (!currentJobId) return;
  try {
    const data = await api(`/api/jobs/${encodeURIComponent(currentJobId)}/cancel`, {method: "POST", body: JSON.stringify({})});
    renderJob(data.job);
    pollJob(currentJobId);
  } catch (err) { alert(errText(err)); }
}
function collectPayload() {
  return {report: $("report-path").value.trim(), strategy: $("strategy").value, count: Number($("count").value), seed: Number($("seed").value)};
}
function renderCollect(result) {
  const box = $("collect-result");
  box.innerHTML = "";
  const summary = document.createElement("div");
  summary.className = "muted";
  summary.textContent = `候选 ${result.total_candidates}，选中 ${(result.selected || []).length}，跳过重复 ${result.skipped_duplicate || 0}，警告：${(result.warnings || []).join("；") || "无"}`;
  box.appendChild(summary);
  for (const c of (result.selected || [])) {
    const el = document.createElement("div");
    el.className = "list-item";
    el.textContent = `${c.filename} | ${c.verdict} | ${c.reason || ""}`;
    box.appendChild(el);
  }
  if (result.batch) {
    $("undo-batch").value = result.batch;
    const b = document.createElement("div");
    b.className = "muted";
    b.textContent = "已复制批次 " + result.batch;
    box.appendChild(b);
  }
}
$("filter").innerHTML = `<option value="all">全部</option><option value="unlabeled">未标注</option><option value="pool">pool</option><option value="baseline">baseline-161</option><option value="has_note">有备注</option><option value="conflicts">有冲突</option><option value="flag:aesthetic_too_low">aesthetic_too_low</option><option value="flag:aesthetic_low">aesthetic_low</option><option value="flag:ocr_text_detected">ocr_text_detected</option><option value="flag:density_mismatch">density_mismatch</option>`;
$("reload").onclick = () => loadItems();
$("filter").onchange = () => { PAGE = 1; loadItems(); };
$("query").onkeydown = (e) => { if (e.key === "Enter") { PAGE = 1; loadItems(); } };
async function undoAction() {
  try {
    await api("/api/undo", {method: "POST", body: JSON.stringify({})});
    await loadItems();
    if ($("panel-conflicts").classList.contains("active")) await loadConflicts();
    toast("已撤销");
  } catch (err) { alert(errText(err)); }
}
$("undo").onclick = undoAction;
$("select-filtered").onclick = selectFiltered;
$("clear-selection").onclick = () => { SELECTED.clear(); renderSelection(); };
$("invert-page").onclick = () => {
  for (const item of ITEMS) {
    if (SELECTED.get(item.filename) === item.sha256) SELECTED.delete(item.filename);
    else SELECTED.set(item.filename, item.sha256);
  }
  renderSelection();
};
$("apply-note").onclick = bulkNote;
$("conflicts-btn").onclick = loadConflicts;
$("show-ignored").onchange = loadConflicts;
$("preview-btn").onclick = async () => {
  try {
    const data = await api("/api/collect/preview", {method: "POST", body: JSON.stringify(collectPayload())});
    renderCollect(data.result);
  } catch (err) { alert(errText(err)); }
};
$("commit-btn").onclick = async () => {
  if (!confirm("确认复制候选图片到 annotation/images 并追加空白标签？")) return;
  try {
    const p = collectPayload();
    p.yes = true;
    const data = await api("/api/collect/commit", {method: "POST", body: JSON.stringify(p)});
    renderCollect(data.result);
    toast("采集完成");
    await loadItems();
  } catch (err) { alert(errText(err)); }
};
$("collect-undo-btn").onclick = async () => {
  const batch = $("undo-batch").value.trim();
  if (!batch) return;
  if (!confirm("确认撤销批次 " + batch + "？文件会移动到 meta/collect-undo，不删除。")) return;
  try {
    const data = await api("/api/collect/undo", {method: "POST", body: JSON.stringify({batch, yes: true})});
    $("collect-result").textContent = JSON.stringify(data.result, null, 2);
    await loadItems();
    toast("已撤销批次");
  } catch (err) { alert(errText(err)); }
};
$("scan-start").onclick = startScan;
$("scan-cancel").onclick = cancelScan;
$("use-report").onclick = () => {
  const detail = $("job-detail").textContent;
  const match = detail.match(/报告：([^|]+)/);
  if (match) $("report-path").value = match[1].trim();
  $("preview-btn").click();
};
const PICKER_FIELDS = {
  "scan-root": {mode: "dir", title: "选择扫描目录"},
  "scan-out": {mode: "dir", allowNewSubdir: true, title: "选择输出目录"},
  "scan-config": {mode: "file", exts: ["toml"], title: "选择配置文件"},
  "report-path": {mode: "file", exts: ["json"], title: "选择报告文件"},
};
let picker = null;
function pickerParent(value) {
  const trimmed = String(value || "").replace(/\/+$/, "");
  const index = trimmed.lastIndexOf("/");
  if (index < 0) return "";
  if (index === 0) return "/";
  return trimmed.slice(0, index);
}
function pickerJoin(base, name) {
  return base.endsWith("/") ? base + name : base + "/" + name;
}
function pickerShowError(err) {
  $("picker-error").textContent = err ? errText(err) : "";
}
async function pickerLoad(path, options = {}) {
  if (!picker) return;
  const seq = ++picker.seq;
  const params = new URLSearchParams();
  if (path) params.set("path", path);
  params.set("mode", picker.config.mode);
  if (picker.config.exts) params.set("ext", picker.config.exts.join(","));
  params.set("hidden", $("picker-hidden").checked ? "1" : "0");
  let data;
  try {
    data = await api("/api/fs/list?" + params.toString());
  } catch (err) {
    if (seq === picker.seq) throw err;
    return;
  }
  if (!picker || seq !== picker.seq) return;
  picker.data = data;
  picker.selected = null;
  if (options.preselect) {
    const found = data.entries.find((entry) => entry.name === options.preselect);
    if (found) picker.selected = found;
  }
  pickerShowError(null);
  renderPicker();
  if (data.path) localStorage.setItem("sievePicker:" + picker.field, data.path);
}
async function pickerNavigate(path) {
  try { await pickerLoad(path); } catch (err) { pickerShowError(err); }
}
function renderPicker() {
  const data = picker.data;
  if (!data) return;
  $("picker-path").textContent = data.path;
  $("picker-truncated").style.display = data.truncated ? "block" : "none";
  $("picker-up").disabled = !data.parent;
  const roots = $("picker-roots");
  roots.innerHTML = data.roots.map((root) => `<option value="${esc(root)}">${esc(root)}</option>`).join("");
  roots.value = data.root;
  const crumbs = $("picker-crumbs");
  crumbs.innerHTML = "";
  const rootParts = data.root.split("/").filter(Boolean);
  const rootLabel = rootParts.length ? rootParts[rootParts.length - 1] : "/";
  const rootButton = document.createElement("button");
  rootButton.type = "button";
  rootButton.className = "crumb";
  rootButton.textContent = rootLabel;
  rootButton.onclick = () => pickerNavigate(data.root);
  crumbs.appendChild(rootButton);
  const relative = data.path === data.root ? "" : data.path.slice(data.root.length).replace(/^\/+/, "");
  let accumulated = data.root;
  for (const part of relative ? relative.split("/") : []) {
    accumulated = pickerJoin(accumulated, part);
    const target = accumulated;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "crumb";
    button.textContent = part;
    button.onclick = () => pickerNavigate(target);
    crumbs.appendChild(button);
  }
  const list = $("picker-list");
  list.innerHTML = "";
  if (!data.entries.length) {
    const empty = document.createElement("div");
    empty.className = "muted";
    empty.textContent = picker.config.mode === "dir" ? "这里没有子目录" : "这里没有可选项";
    list.appendChild(empty);
  }
  data.entries.forEach((entry) => {
    const row = document.createElement("button");
    row.type = "button";
    row.className = "picker-entry" + (picker.selected && picker.selected.path === entry.path ? " selected" : "");
    row.setAttribute("role", "option");
    row.setAttribute("aria-selected", picker.selected && picker.selected.path === entry.path ? "true" : "false");
    row.textContent = (entry.type === "dir" ? "📁 " : "📄 ") + entry.name;
    row.title = entry.path;
    row.onclick = () => { picker.selected = entry; renderPicker(); };
    row.ondblclick = () => {
      if (entry.type === "dir") pickerNavigate(entry.path);
      else if (picker.config.mode === "file") pickerChooseFile();
    };
    list.appendChild(row);
  });
  const isDirMode = picker.config.mode === "dir";
  $("picker-choose-dir").style.display = isDirMode ? "inline-block" : "none";
  $("picker-choose-file").style.display = isDirMode ? "none" : "inline-block";
  $("picker-choose-file").disabled = !(picker.selected && picker.selected.type === "file");
  $("picker-new-row").style.display = picker.config.allowNewSubdir ? "flex" : "none";
  $("picker-hint").textContent = picker.config.allowNewSubdir
    ? "可选已有目录或填新子目录名；非空目录提交时会要求确认"
    : (isDirMode ? "只能选择允许根目录内的目录" : "只能选择允许根目录内的文件");
}
function closePicker() {
  const dialog = $("picker-dialog");
  if (dialog.open) dialog.close();
}
function pickerChooseFile() {
  if (!picker || !picker.selected || picker.selected.type !== "file") return;
  $(picker.field).value = picker.selected.path;
  closePicker();
}
async function openPicker(field) {
  const config = PICKER_FIELDS[field];
  if (!config) return;
  picker = {field, config, seq: 0, data: null, selected: null, returnFocus: document.activeElement};
  $("picker-title").textContent = config.title;
  $("picker-hidden").checked = false;
  $("picker-new-name").value = "";
  $("picker-jump").value = "";
  $("picker-list").innerHTML = "";
  $("picker-path").textContent = "";
  pickerShowError(null);
  $("picker-dialog").showModal();
  const remembered = localStorage.getItem("sievePicker:" + field) || "";
  let candidate = ($(field).value.trim() || remembered).trim();
  let preselect = "";
  if (candidate && config.mode === "file") {
    preselect = candidate.split("/").filter(Boolean).pop() || "";
  }
  let steps = 0;
  while (candidate && steps < 40) {
    try {
      await pickerLoad(candidate, {preselect});
      return;
    } catch (err) {
      if (err.code === "not_a_directory") {
        preselect = candidate.split("/").filter(Boolean).pop() || "";
        candidate = pickerParent(candidate);
      } else if (err.code === "dir_not_found" || err.code === "path_not_allowed") {
        candidate = pickerParent(candidate);
      } else {
        pickerShowError(err);
        try { await pickerLoad("", {}); } catch (fallbackErr) { pickerShowError(fallbackErr); }
        return;
      }
      steps++;
    }
  }
  try { await pickerLoad("", {}); } catch (err) { pickerShowError(err); }
  if (steps > 0) toast("原路径不可用，已回到允许根目录");
}
document.querySelectorAll("[data-picker]").forEach((button) => {
  button.addEventListener("click", () => openPicker(button.dataset.picker));
});
document.querySelectorAll("[data-picker-clear]").forEach((button) => {
  button.addEventListener("click", () => {
    const field = button.dataset.pickerClear;
    $(field).value = "";
    $(field).focus();
  });
});
$("picker-roots").onchange = () => { if ($("picker-roots").value) pickerNavigate($("picker-roots").value); };
$("picker-up").onclick = () => { if (picker && picker.data && picker.data.parent) pickerNavigate(picker.data.parent); };
$("picker-refresh").onclick = () => { if (picker && picker.data) pickerNavigate(picker.data.path); };
$("picker-hidden").onchange = () => { if (picker && picker.data) pickerNavigate(picker.data.path); };
$("picker-go").onclick = () => {
  const value = $("picker-jump").value.trim();
  if (value) pickerNavigate(value);
};
$("picker-jump").onkeydown = (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    const value = $("picker-jump").value.trim();
    if (value) pickerNavigate(value);
  }
};
$("picker-choose-dir").onclick = () => {
  if (!picker || !picker.data) return;
  let value = picker.data.path;
  if (picker.config.allowNewSubdir) {
    const newName = $("picker-new-name").value.trim();
    if (newName) {
      if (newName.includes("/") || newName.includes("\\") || newName === "." || newName === "..") {
        pickerShowError(new Error("新建子目录名只能是单个路径段"));
        return;
      }
      value = pickerJoin(value, newName);
    }
  }
  $(picker.field).value = value;
  closePicker();
};
$("picker-choose-file").onclick = pickerChooseFile;
$("picker-cancel").onclick = closePicker;
$("picker-dialog").addEventListener("cancel", (event) => { event.preventDefault(); closePicker(); });
$("picker-dialog").addEventListener("close", () => {
  const target = picker && picker.returnFocus;
  if (target && typeof target.focus === "function") target.focus();
});
loadItems().catch((err) => { document.body.insertAdjacentHTML("afterbegin", `<pre class="error">${esc(errText(err))}</pre>`); });
if (currentJobId) pollJob(currentJobId);
</script>
</body>
</html>
"""
    return html.replace("__NONCE__", nonce).replace("__TOKEN__", json.dumps(token))
