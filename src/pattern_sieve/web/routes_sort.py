from __future__ import annotations

import json
import mimetypes
import urllib.parse
from pathlib import Path
from typing import Any

from ..errors import ServiceError
from ..service_common import ensure_within
from ..sort_workspace import ensure_sort_workspace, sort_workspace_payload
from ..workspace import record_operation
from .middleware import WebContext, WebResponse, route


def _store(ctx: WebContext):
    store = getattr(ctx.server, "sort_store", None)
    if store is None:
        raise ServiceError("尚未选择分拣工作区；请先指定一个普通目录", code="sort_workspace_missing", http_status=409)
    return store


@route("GET", "/api/sort/workspace", name="sort-workspace-info")
def sort_workspace_info(ctx: WebContext) -> WebResponse:
    store = getattr(ctx.server, "sort_store", None)
    if store is None:
        return WebResponse(payload={"ok": True, "configured": False, "root": ""})
    payload = sort_workspace_payload(store)
    return WebResponse(payload=payload)


@route("POST", "/api/sort/workspace", name="sort-workspace-select", path_fields=("path",))
def sort_workspace_select(ctx: WebContext) -> WebResponse:
    payload = ctx.payload or {}
    raw = str(payload.get("path") or "").strip()
    if not raw:
        raise ServiceError("请选择分拣工作区目录", code="validation_error", field_errors={"path": ["必填字段"]})
    target = ensure_within(raw, ctx.server.allow_roots, label="分拣工作区")
    forbidden = [ctx.server.store.root] if ctx.server.store.frozen else None
    store = ensure_sort_workspace(target, forbidden_roots=forbidden)
    ctx.server.sort_store = store
    try:
        record_operation(store.root, "sort-workspace", {"path": str(store.root)}, exit_code=0)
    except OSError:
        pass
    return WebResponse(payload=sort_workspace_payload(store))


@route("GET", "/api/sort/state", name="sort-state")
def sort_state(ctx: WebContext) -> WebResponse:
    store = _store(ctx)
    table = store.load_labels()
    counts: dict[str, int] = {}
    for row in table.rows:
        key = row.get("label") or "unlabeled"
        counts[key] = counts.get(key, 0) + 1
    return WebResponse(payload={
        "ok": True,
        "root": str(store.root.resolve()),
        "frozen": bool(store.frozen),
        "revision": table.revision,
        "counts": counts,
        "total": len(table.rows),
        "conflicts": len(store.conflicts()),
    })


@route("GET", "/api/sort/items", name="sort-items")
def sort_items(ctx: WebContext) -> WebResponse:
    from ..triage_server import _list_items

    store = _store(ctx)
    params = ctx.query
    try:
        page = int((params.get("page") or ["1"])[0])
        page_size = int((params.get("page_size") or ["200"])[0])
    except ValueError as exc:
        raise ServiceError("分页参数必须是整数", code="invalid_query") from exc
    result = _list_items(
        store,
        conflicts=store.conflicts(),
        query=(params.get("query") or [""])[0],
        filter_name=(params.get("filter") or ["all"])[0],
        filters=params.get("filters") or [],
        sort=(params.get("sort") or ["filename"])[0],
        page=page,
        page_size=page_size,
        ids_only=bool(params.get("ids_only")),
    )
    for item in result.get("items", []):
        item["thumb_url"] = "/api/sort/thumb/" + urllib.parse.quote(item["filename"])
    result["ok"] = True
    return WebResponse(payload=result)


@route("GET", "/api/sort/facets", name="sort-facets")
def sort_facets(ctx: WebContext) -> WebResponse:
    store = _store(ctx)
    table = store.load_labels()
    flags: set[str] = set()
    verdicts: set[str] = set()
    buckets: set[str] = set()
    for row in table.rows:
        if row.get("sieve_verdict"):
            verdicts.add(str(row["sieve_verdict"]))
        image = store.find_image(row["filename"], row.get("location", ""))
        buckets.add(store.bucket_of(image) if image else "missing")
    conflicts = sorted({str(c.get("type", "")) for c in store.conflicts(show_ignored=True) if c.get("type")})
    return WebResponse(payload={
        "ok": True,
        "flags": sorted(flags),
        "verdicts": sorted(verdicts),
        "splits": sorted({row.get("split", "") for row in table.rows if row.get("split")}),
        "sources": sorted({row.get("source", "") for row in table.rows if row.get("source")}),
        "buckets": sorted(buckets),
        "conflicts": conflicts,
    })


@route("GET", "/api/sort/duplicates", name="sort-duplicates")
def sort_duplicates(ctx: WebContext) -> WebResponse:
    store = _store(ctx)
    clusters: list[dict[str, Any]] = []
    seen: set[str] = set()
    for report_dir in (store.root / "reports", store.root):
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
    return WebResponse(payload={"ok": True, "clusters": clusters})


@route("GET", "/api/sort/thumb/{filename}", name="sort-thumb")
def sort_thumb(ctx: WebContext) -> WebResponse:
    from ..triage_server import _make_thumb

    store = _store(ctx)
    name = ctx.params.get("filename", "")
    if not name or "/" in name or "\\" in name or name.startswith("."):
        raise ServiceError("非法文件名", code="invalid_filename")
    table = store.load_labels()
    row = next((r for r in table.rows if r["filename"] == name), None)
    image = store.find_image(name, row.get("location", "") if row else "")
    if image is None:
        raise ServiceError(f"找不到图片：{name}", code="missing_file", http_status=404)
    key = (row.get("sha256") if row else "") or image.stat().st_size.to_bytes(8, "big").hex()
    data = _make_thumb(image, store.thumb_dir, key, max_cache_bytes=ctx.server.thumb_cache_max_bytes, cache_lock=ctx.server.thumb_cache_lock)
    return WebResponse(body=data, content_type="image/jpeg")


@route("GET", "/api/sort/image/{filename}", name="sort-image")
def sort_image(ctx: WebContext) -> WebResponse:
    from ..triage_server import MAX_IMAGE_BYTES

    store = _store(ctx)
    name = ctx.params.get("filename", "")
    if not name or "/" in name or "\\" in name or name.startswith("."):
        raise ServiceError("非法文件名", code="invalid_filename")
    table = store.load_labels()
    row = next((r for r in table.rows if r["filename"] == name), None)
    image = store.find_image(name, row.get("location", "") if row else "")
    if image is None or not image.is_file():
        raise ServiceError(f"找不到图片：{name}", code="missing_file", http_status=404)
    if image.stat().st_size > MAX_IMAGE_BYTES:
        raise ServiceError("图片过大", code="payload_too_large", http_status=413)
    ctype = mimetypes.guess_type(image.name)[0] or "application/octet-stream"
    return WebResponse(body=image.read_bytes(), content_type=ctype, headers={"Cache-Control": "private, max-age=60"})


@route("POST", "/api/sort/action", name="sort-action")
def sort_action(ctx: WebContext) -> WebResponse:
    store = _store(ctx)
    payload = ctx.payload or {}
    action = str(payload.get("action") or "move")
    if action != "move":
        raise ServiceError("分拣页只支持 move 动作", code="invalid_action", field_errors={"action": ["只支持 move"]})
    filenames = payload.get("filenames")
    if not isinstance(filenames, list) or not filenames:
        raise ServiceError("缺少 filenames", code="validation_error", field_errors={"filenames": ["至少需要一个文件名"]})
    to = str(payload.get("to") or "")
    result = store.move_items(
        [str(name) for name in filenames],
        to,
        label_mode="move",
        expected_revision=payload.get("revision"),
    )
    try:
        record_operation(store.root, "sort-move", payload, exit_code=0)
    except OSError:
        pass
    return WebResponse(payload={"ok": True, "result": result, "exit_code": 0})


@route("POST", "/api/sort/undo", name="sort-undo")
def sort_undo(ctx: WebContext) -> WebResponse:
    store = _store(ctx)
    payload = ctx.payload or {}
    action_id = payload.get("action_id") or payload.get("action")
    result = store.undo_last(action_id)
    try:
        record_operation(store.root, "sort-undo", payload, exit_code=0)
    except OSError:
        pass
    return WebResponse(payload={"ok": True, "result": result, "exit_code": 0})
