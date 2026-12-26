from __future__ import annotations

import json
import secrets
import threading
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from PIL import Image

from .triage import (
    ConflictError,
    NotFoundError,
    ReadOnlyError,
    TriageError,
    TriageStore,
    collect_candidates,
    collect_commit,
    collect_undo,
)

SHARED_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}

MAX_BODY = 2 * 1024 * 1024
MAX_THUMB_BYTES = 100 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


def _report_index(store: TriageStore) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for report_dir in (store.root / "reports", store.root):
        if not report_dir.is_dir():
            continue
        for path in sorted(report_dir.glob("*.json")):
            if path.name.startswith("pool-") or path.name in ("report.json", "report-real-97.json", "report-good-64.json"):
                try:
                    payload = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                for image in payload.get("images", []):
                    filename = Path(image.get("path", "")).name or Path(image.get("rel_path", "")).name
                    if not filename or filename in index:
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
                    index[filename] = {"measures": measures, "flags": flags, "meta": image.get("meta") or {}}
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
    query: str = "",
    filter_name: str = "all",
    sort: str = "filename",
    page: int = 1,
    page_size: int = 200,
) -> dict[str, Any]:
    table = store.load_labels()
    conflicts = store.conflicts()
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


def _make_thumb(path: Path, cache_dir: Path, cache_key: str) -> bytes:
    cache_dir.mkdir(parents=True, exist_ok=True)
    cached = cache_dir / f"{cache_key}_160.jpg"
    if cached.is_file():
        return cached.read_bytes()
    if not path.is_file() or path.stat().st_size > MAX_THUMB_BYTES:
        raise NotFoundError("缩略图源不存在或过大", code="thumb_unavailable")
    import io

    try:
        with Image.open(path) as image:
            rgb = image.convert("RGB")
            rgb.thumbnail((160, 160), Image.Resampling.LANCZOS)
            buffer = io.BytesIO()
            rgb.save(buffer, "JPEG", quality=70)
            data = buffer.getvalue()
    except Exception as exc:  # noqa: BLE001
        raise NotFoundError(f"无法生成缩略图：{exc}", code="thumb_unavailable") from exc
    tmp = cached.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(cached)
    return data


class TriageHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], store: TriageStore, token: str):
        super().__init__(address, TriageRequestHandler)
        self.store = store
        self.token = token
        self.port = self.server_address[1]


class TriageRequestHandler(BaseHTTPRequestHandler):
    server: TriageHTTPServer
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    # --------------------------------------------------------------- plumbing
    def _send(self, status: int, body: bytes, content_type: str = "application/json; charset=utf-8", extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in SHARED_HEADERS.items():
            self.send_header(key, value)
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, status: int, payload: Any, extra: dict[str, str] | None = None) -> None:
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), extra=extra)

    def _error(self, exc: Exception) -> None:
        if isinstance(exc, TriageError):
            self._json(exc.status, {"ok": False, "code": exc.code, "message": str(exc)})
        else:
            self._json(500, {"ok": False, "code": "internal_error", "message": str(exc)})

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        return host in ("127.0.0.1", "localhost")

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

    def _authorized(self, query: dict[str, list[str]] | None = None) -> bool:
        if query and query.get("token") and secrets.compare_digest(query["token"][0], self.server.token):
            return True
        token = self._token_from_request()
        return bool(token) and secrets.compare_digest(token, self.server.token)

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

    # ------------------------------------------------------------------- GET
    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(parsed.query)
        if not self._host_ok():
            self._json(403, {"ok": False, "code": "bad_host", "message": "Host 不被允许"})
            return
        path = parsed.path
        try:
            if path == "/":
                if not self._authorized(query):
                    self._json(401, {"ok": False, "code": "unauthorized", "message": "需要 token"})
                    return
                extra = {}
                if query.get("token"):
                    extra["Set-Cookie"] = f"sieve_session={self.server.token}; HttpOnly; SameSite=Strict; Path=/"
                self._send(200, _html_page(self.server.token).encode("utf-8"), "text/html; charset=utf-8", extra=extra)
                return
            if not self._authorized(query):
                self._json(401, {"ok": False, "code": "unauthorized", "message": "需要 token"})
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
                result = _list_items(
                    self.server.store,
                    query=(params.get("query") or [""])[0],
                    filter_name=(params.get("filter") or ["all"])[0],
                    sort=(params.get("sort") or ["filename"])[0],
                    page=int((params.get("page") or ["1"])[0]),
                    page_size=int((params.get("page_size") or ["200"])[0]),
                )
                result["ok"] = True
                self._json(200, result)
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
                data = _make_thumb(image, self.server.store.thumb_dir, key)
                self._send(200, data, "image/jpeg")
                return
            if path == "/api/conflicts":
                self._json(200, {"ok": True, "conflicts": self.server.store.conflicts()})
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
        origin = self.headers.get("Origin")
        if origin and not (origin.startswith("http://127.0.0.1:") or origin.startswith("http://localhost:")):
            self._json(403, {"ok": False, "code": "bad_origin", "message": "Origin 不被允许"})
            return
        content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if content_type != "application/json":
            self._json(415, {"ok": False, "code": "bad_content_type", "message": "需要 application/json"})
            return
        auth = self.headers.get("Authorization", "").lower().startswith("bearer ")
        if not auth and self.headers.get("X-CSRF-Token") != self.server.token:
            self._json(403, {"ok": False, "code": "bad_csrf", "message": "缺少 X-CSRF-Token"})
            return
        try:
            payload = self._read_json()
            path = parsed.path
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
            if path == "/api/collect/preview":
                result = collect_candidates(
                    store,
                    payload.get("report", ""),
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
                result = collect_commit(
                    store,
                    payload.get("report", ""),
                    count=int(payload.get("count", 30)),
                    strategy=str(payload.get("strategy", "boundary")),
                    seed=int(payload.get("seed", 42)),
                    max_per_prompt=int(payload.get("max_per_prompt", 2)),
                    min_per_verdict=int(payload.get("min_per_verdict", 2)),
                    max_bytes=payload.get("max_bytes"),
                    dry_run=False,
                )
                self._json(200, {"ok": True, "result": result})
                return
            if path == "/api/collect/undo":
                if not payload.get("yes"):
                    raise TriageError("collect undo 需要 yes=true 确认", code="confirmation_required")
                result = collect_undo(store, str(payload.get("batch", "")), yes=True)
                self._json(200, {"ok": True, "result": result})
                return
            raise NotFoundError(f"未知路径：{path}", code="not_found")
        except Exception as exc:  # noqa: BLE001
            self._error(exc)


def hashlib_sha(path: Path) -> str:
    import hashlib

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
) -> TriageHTTPServer:
    if host not in ("127.0.0.1", "localhost"):
        raise TriageError("只允许绑定 127.0.0.1 / localhost", code="invalid_host")
    store = TriageStore(root, labels_path=labels_path)
    token = token or secrets.token_urlsafe(24)
    return TriageHTTPServer((host, port), store, token)


def _html_page(token: str) -> str:
    escaped_token = json.dumps(token)
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>pattern-sieve 审阅工作台</title>
<style>
:root {{ --bg:#f5f3ee; --card:#fffdf8; --line:#ddd6c8; --ink:#24211c; --muted:#6d665b; --accent:#355c7d; }}
* {{ box-sizing:border-box; }}
body {{ margin:0; font-family:system-ui,-apple-system,"Segoe UI",sans-serif; background:var(--bg); color:var(--ink); }}
header {{ position:sticky; top:0; z-index:5; display:flex; flex-wrap:wrap; gap:8px; align-items:center; padding:8px 14px; background:var(--card); border-bottom:1px solid var(--line); }}
h1 {{ font-size:15px; margin:0 10px 0 0; }}
button,select,input {{ font:inherit; font-size:13px; padding:4px 7px; border:1px solid var(--line); background:#fff; border-radius:5px; }}
button {{ cursor:pointer; }}
button.good {{ border-color:#3f6b3a; color:#2f5a2a; }}
button.bad {{ border-color:#a32a1f; color:#8d2218; }}
button.pending {{ border-color:#9a6a12; color:#80560c; }}
button.danger {{ color:#8d2218; }}
.tabs {{ display:flex; gap:6px; }}
.tabs button.active {{ background:var(--accent); color:#fff; border-color:var(--accent); }}
.panel {{ display:none; padding:12px 14px; }}
.panel.active {{ display:block; }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(230px,1fr)); gap:12px; }}
.card {{ background:var(--card); border:1px solid var(--line); border-radius:8px; overflow:hidden; display:flex; flex-direction:column; }}
.card img {{ width:100%; aspect-ratio:1; object-fit:contain; background:#e8e3d8; display:block; }}
.card .body {{ padding:8px; display:flex; flex-direction:column; gap:5px; font-size:12px; }}
.name {{ font-weight:600; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
.row {{ display:flex; gap:5px; flex-wrap:wrap; align-items:center; }}
.badge {{ font-size:11px; padding:1px 5px; border-radius:4px; border:1px solid var(--line); }}
.badge.good {{ color:#2f5a2a; border-color:#9bbf8f; }}
.badge.bad {{ color:#8d2218; border-color:#d59a91; }}
.badge.review {{ color:#80560c; border-color:#d8bc7b; }}
.badge.info {{ color:#455b70; border-color:#a9bccd; }}
.note {{ width:100%; }}
.flags {{ color:var(--muted); font-size:11px; line-height:1.4; overflow-wrap:anywhere; }}
.toast {{ position:fixed; right:14px; bottom:14px; background:#222; color:#fff; padding:8px 12px; border-radius:6px; font-size:13px; display:none; }}
.muted {{ color:var(--muted); font-size:12px; }}
.list {{ display:flex; flex-direction:column; gap:6px; }}
.list-item {{ background:var(--card); border:1px solid var(--line); padding:8px; border-radius:6px; font-size:12px; }}
pre {{ white-space:pre-wrap; font-size:12px; }}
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
  <div id="items" class="grid"></div>
  <div id="pager" class="row" style="margin-top:10px"></div>
</section>
<section id="panel-collect" class="panel">
  <div class="row">
    <input id="report-path" placeholder="report.json 路径" style="min-width:420px">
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
  <button id="conflicts-btn">刷新冲突</button>
  <div id="conflicts-list" class="list" style="margin-top:8px"></div>
</section>
<div id="toast" class="toast"></div>
<script>
const TOKEN = {escaped_token};
let REVISION = "";
let ITEMS = [];
let PAGE = 1;
let FROZEN = false;
const $ = (id) => document.getElementById(id);
async function api(path, opts = {{}}) {{
  const headers = Object.assign({{"Content-Type":"application/json", "X-CSRF-Token": TOKEN}}, opts.headers || {{}});
  const res = await fetch(path, Object.assign({{}}, opts, {{headers}}));
  const data = await res.json().catch(() => ({{}}));
  if (!res.ok || data.ok === false) throw new Error(data.message || (res.status + " " + res.statusText));
  return data;
}}
function toast(msg) {{ const t=$("toast"); t.textContent=msg; t.style.display="block"; setTimeout(()=>t.style.display="none", 2500); }}
async function refreshState() {{
  const s = await api("/api/state");
  FROZEN = !!s.frozen;
  REVISION = s.revision || "";
  $("state-info").textContent = `${{s.total}} 张 · good ${{s.counts.good||0}} · bad ${{s.counts.bad||0}} · review ${{s.counts.review||0}} · 未标注 ${{s.counts.unlabeled||0}} · 冲突 ${{s.conflicts}}${{FROZEN ? " · 冻结只读" : ""}}`;
  const mode = $("mode");
  if (FROZEN) {{ mode.value = "label"; mode.disabled = true; }} else {{ mode.disabled = false; }}
  return s;
}}
async function loadItems() {{
  await refreshState();
  const filter = $("filter").value || "all";
  const q = $("query").value.trim();
  const sort = $("sort").value;
  const data = await api(`/api/items?query=${{encodeURIComponent(q)}}&filter=${{encodeURIComponent(filter)}}&sort=${{encodeURIComponent(sort)}}&page=${{PAGE}}&page_size=48`);
  REVISION = data.revision || REVISION;
  ITEMS = data.items || [];
  renderItems(data);
}}
function renderItems(data) {{
  const box = $("items"); box.innerHTML = "";
  for (const item of ITEMS) {{
    const card = document.createElement("article"); card.className="card"; card.dataset.filename=item.filename;
    const label = item.label || "unlabeled";
    const flags = (item.flags || []).join(", ");
    const measures = Object.entries(item.measures || {{}}).map(([k,v]) => `${{k}}=${{Number(v).toFixed(3)}}`).join(" ");
    const canMove = !FROZEN;
    card.innerHTML = `
      <img loading="lazy" src="${{item.thumb_url}}" alt="">
      <div class="body">
        <div class="name" title="${{item.filename}}">${{item.filename}}</div>
        <div class="row"><span class="badge ${{label==='good'?'good':label==='bad'?'bad':label==='review'?'review':'info'}}">${{label}}</span>
        <span class="badge">${{item.sieve_verdict || "?"}}</span><span class="badge">${{item.split || ""}}</span><span class="badge">${{item.bucket}}</span></div>
        <div class="flags">${{flags}}${{measures ? " · " + measures : ""}}</div>
        <input class="note" placeholder="备注" value="${{(item.note || "").replace(/"/g, "&quot;")}}">
        <div class="row">
          <button class="good" data-act="good">G good</button>
          <button class="pending" data-act="review">U review</button>
          <button class="bad" data-act="bad">B bad</button>
        </div>
        ${{canMove ? `<div class="row">
          <button data-move="keep">→ keep</button><button data-move="review">→ review</button><button data-move="reject">→ reject</button>
        </div>` : ""}}
      </div>`;
    box.appendChild(card);
  }}
  const pager = $("pager"); pager.innerHTML = "";
  const pages = Math.max(1, Math.ceil((data.total || 0) / (data.page_size || 48)));
  const info = document.createElement("span"); info.className="muted"; info.textContent=`第 ${{data.page}} / ${{pages}} 页，共 ${{data.total}} 条`; pager.appendChild(info);
  if (data.page > 1) {{ const b=document.createElement("button"); b.textContent="上一页"; b.onclick=()=>{{ PAGE--; loadItems(); }}; pager.appendChild(b); }}
  if (data.page < pages) {{ const b=document.createElement("button"); b.textContent="下一页"; b.onclick=()=>{{ PAGE++; loadItems(); }}; pager.appendChild(b); }}
  if (!ITEMS.length) pager.appendChild(Object.assign(document.createElement("div"), {{className:"muted", textContent:"没有符合条件的图片"}}));
}}
async function doLabel(filename, label, note) {{
  const item = ITEMS.find(x => x.filename === filename);
  const mode = $("mode").value;
  const payload = {{filenames:[filename], label, note: note === undefined ? (item ? item.note : "") : note, revision: REVISION}};
  if (mode === "label_and_move") {{ payload.action = "label_and_move"; payload.to = label === "good" ? "keep" : label === "bad" ? "reject" : "review"; payload.label = label; }}
  else if (mode === "move") {{ payload.action = "move"; payload.to = label === "good" ? "keep" : label === "bad" ? "reject" : "review"; }}
  else {{ payload.action = "label"; }}
  await api("/api/action", {{method:"POST", body: JSON.stringify(payload)}});
  await loadItems();
}}
document.addEventListener("click", async (e) => {{
  const t = e.target;
  if (!(t instanceof HTMLElement)) return;
  const card = t.closest(".card");
  if (card) {{
    const filename = card.dataset.filename;
    if (t.dataset.act) {{
      try {{ await doLabel(filename, t.dataset.act); toast("已更新 " + filename); }} catch (err) {{ alert(err.message); }}
    }} else if (t.dataset.move) {{
      try {{ await api("/api/action", {{method:"POST", body: JSON.stringify({{action:"move", filenames:[filename], to:t.dataset.move, revision:REVISION}})}}); await loadItems(); toast("已移动 "+filename); }} catch (err) {{ alert(err.message); }}
    }}
  }}
  if (t.dataset.tab) {{
    document.querySelectorAll(".tabs button").forEach(b=>b.classList.remove("active")); t.classList.add("active");
    document.querySelectorAll(".panel").forEach(p=>p.classList.remove("active"));
    $("panel-" + t.dataset.tab).classList.add("active");
  }}
}});
document.addEventListener("change", async (e) => {{
  const t = e.target;
  if (t.classList && t.classList.contains("note")) {{
    const card = t.closest(".card"); const filename = card.dataset.filename; const item = ITEMS.find(x=>x.filename===filename);
    if (!item) return;
    try {{ await doLabel(filename, item.label || "", t.value); toast("备注已保存"); }} catch (err) {{ alert(err.message); }}
  }}
}});
document.addEventListener("keydown", async (e) => {{
  if (e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement) return;
  if (["g","b","u","z"].includes(e.key.toLowerCase())) {{
    if (!ITEMS.length) return;
    const first = ITEMS[0];
    if (e.key.toLowerCase() === "z") {{ try {{ await api("/api/undo", {{method:"POST", body: JSON.stringify({{}})}}); await loadItems(); toast("已撤销"); }} catch(err) {{ alert(err.message); }} return; }}
    const map = {{g:"good", b:"bad", u:"review"}};
    try {{ await doLabel(first.filename, map[e.key.toLowerCase()]); toast("已标注 " + first.filename); }} catch(err) {{ alert(err.message); }}
  }}
}});
$("filter").innerHTML = `<option value="all">全部</option><option value="unlabeled">未标注</option><option value="pool">pool</option><option value="baseline">baseline-161</option><option value="has_note">有备注</option><option value="conflicts">有冲突</option><option value="flag:aesthetic_too_low">aesthetic_too_low</option><option value="flag:aesthetic_low">aesthetic_low</option><option value="flag:ocr_text_detected">ocr_text_detected</option><option value="flag:density_mismatch">density_mismatch</option>`;
$("reload").onclick = () => loadItems();
$("filter").onchange = () => {{ PAGE = 1; loadItems(); }};
$("query").onkeydown = (e) => {{ if (e.key === "Enter") {{ PAGE = 1; loadItems(); }} }};
$("undo").onclick = async () => {{ try {{ await api("/api/undo", {{method:"POST", body: JSON.stringify({{}})}}); await loadItems(); toast("已撤销"); }} catch(err) {{ alert(err.message); }} }};
function collectPayload() {{
  return {{report: $("report-path").value.trim(), strategy: $("strategy").value, count: Number($("count").value), seed: Number($("seed").value)}};
}}
$("preview-btn").onclick = async () => {{
  try {{
    const data = await api("/api/collect/preview", {{method:"POST", body: JSON.stringify(collectPayload())}});
    renderCollect(data.result);
  }} catch (err) {{ alert(err.message); }}
}};
function renderCollect(result) {{
  const box = $("collect-result"); box.innerHTML = "";
  const summary = document.createElement("div"); summary.className="muted";
  summary.textContent = `候选 ${{result.total_candidates}}，选中 ${{(result.selected || []).length}}，跳过重复 ${{result.skipped_duplicate || 0}}，警告：${{(result.warnings || []).join("；") || "无"}}`;
  box.appendChild(summary);
  for (const c of (result.selected || [])) {{
    const el = document.createElement("div"); el.className="list-item";
    el.textContent = `${{c.filename}} | ${{c.verdict}} | ${{c.reason || ""}}`;
    box.appendChild(el);
  }}
  if (result.batch) {{ $("undo-batch").value = result.batch; const b=document.createElement("div"); b.className="muted"; b.textContent = "已复制批次 " + result.batch; box.appendChild(b); }}
}}
$("commit-btn").onclick = async () => {{
  if (!confirm("确认复制候选图片到 annotation/images 并追加空白标签？")) return;
  try {{
    const p = collectPayload(); p.yes = true;
    const data = await api("/api/collect/commit", {{method:"POST", body: JSON.stringify(p)}});
    renderCollect(data.result); toast("采集完成"); await loadItems();
  }} catch (err) {{ alert(err.message); }}
}};
$("collect-undo-btn").onclick = async () => {{
  const batch = $("undo-batch").value.trim(); if (!batch) return;
  if (!confirm("确认撤销批次 " + batch + "？文件会移动到 meta/collect-undo，不删除。")) return;
  try {{ const data = await api("/api/collect/undo", {{method:"POST", body: JSON.stringify({{batch, yes:true}})}}); $("collect-result").textContent = JSON.stringify(data.result, null, 2); await loadItems(); toast("已撤销批次"); }} catch(err) {{ alert(err.message); }}
}};
$("conflicts-btn").onclick = loadConflicts;
async function loadConflicts() {{
  try {{
    const data = await api("/api/conflicts");
    const box = $("conflicts-list"); box.innerHTML = "";
    for (const c of data.conflicts) {{ const el=document.createElement("div"); el.className="list-item"; el.textContent = JSON.stringify(c); box.appendChild(el); }}
    if (!data.conflicts.length) box.textContent = "没有冲突";
  }} catch (err) {{ alert(err.message); }}
}}
loadItems().catch(err => {{ document.body.insertAdjacentHTML("afterbegin", `<pre style="color:#a32a1f">${{err.message}}</pre>`); }});
</script>
</body>
</html>
"""
