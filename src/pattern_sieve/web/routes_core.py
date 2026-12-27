from __future__ import annotations

import json
import secrets
import urllib.parse
from pathlib import Path

from .. import __version__
from ..config import config_hash, load_config
from ..errors import ServiceError
from ..models import manifest_hash
from ..service_scan import scan_config_preview
from ..service_triage import list_actions
from .middleware import WebContext, WebResponse, html_escape, route

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
WORKBENCH_CSP = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'self'"
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
}


@route("GET", "/app", name="app-shell")
def app_shell(ctx: WebContext) -> WebResponse:
    index = STATIC_DIR / "index.html"
    if not index.is_file():
        raise ServiceError("静态页面缺失", code="not_found")
    text = index.read_text(encoding="utf-8").replace("__CSRF_TOKEN__", html_escape(ctx.server.token))
    return WebResponse(
        body=text.encode("utf-8"),
        content_type="text/html; charset=utf-8",
        headers={"Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'"},
    )


def workbench_document(token: str) -> str:
    page = STATIC_DIR / "workbench.html"
    if not page.is_file():
        raise ServiceError("审阅工作台页面缺失", code="not_found")
    return page.read_text(encoding="utf-8").replace("__CSRF_TOKEN__", html_escape(token))


@route("GET", "/review", name="legacy-workbench")
def review_workbench(ctx: WebContext) -> WebResponse:
    return WebResponse(
        body=workbench_document(ctx.server.token).encode("utf-8"),
        content_type="text/html; charset=utf-8",
        headers={"Content-Security-Policy": WORKBENCH_CSP},
    )


@route("GET", "/legacy", name="legacy-workbench-fallback")
def legacy_workbench(ctx: WebContext) -> WebResponse:
    page = STATIC_DIR / "legacy-workbench.html"
    if not page.is_file():
        raise ServiceError("legacy 工作台页面缺失", code="not_found")
    nonce = secrets.token_urlsafe(16)
    text = (
        page.read_text(encoding="utf-8")
        .replace("__NONCE__", nonce)
        .replace('"__TOKEN__"', json.dumps(ctx.server.token))
    )
    return WebResponse(
        body=text.encode("utf-8"),
        content_type="text/html; charset=utf-8",
        csp_nonce=nonce,
    )


@route("GET", "/static/{rest}", name="static-file")
def static_file(ctx: WebContext) -> WebResponse:
    relative = ctx.params.get("rest", "")
    if not relative or relative.startswith(".") or ".." in Path(relative).parts:
        raise ServiceError("非法静态路径", code="not_found")
    root = STATIC_DIR.resolve()
    path = (root / relative).resolve()
    if path != root and root not in path.parents:
        raise ServiceError("非法静态路径", code="not_found")
    if not path.is_file() or path.name.startswith("."):
        raise ServiceError("静态文件不存在", code="not_found")
    content_type = CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream")
    return WebResponse(
        body=path.read_bytes(),
        content_type=content_type,
        headers={"Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'"},
    )


def _about_payload(server) -> dict:
    from ..ui_coverage import command_schema_summary

    return {
        "ok": True,
        "version": __version__,
        "config_hash": config_hash(load_config(None)),
        "model_manifest_hash": manifest_hash(),
        "allowed_roots": [str(path) for path in server.allow_roots],
        "commands": command_schema_summary(),
        "frozen": server.store.frozen,
        "root": str(server.store.root.resolve()),
    }


@route("GET", "/api/about", name="about")
def about(ctx: WebContext) -> WebResponse:
    return WebResponse(payload=_about_payload(ctx.server))


@route("POST", "/api/config/preview", name="config-preview", path_fields=("config_path",))
def config_preview(ctx: WebContext) -> WebResponse:
    payload = ctx.payload or {}
    result = scan_config_preview(
        config_path=payload.get("config_path") or payload.get("config"),
        config_text=payload.get("config_text"),
        allow_roots=ctx.server.allow_roots,
    )
    return WebResponse(payload={"ok": True, **result})


@route("POST", "/api/scan/config-preview", name="scan-config-preview", path_fields=("config",))
def scan_config_preview_route(ctx: WebContext) -> WebResponse:
    payload = ctx.payload or {}
    result = scan_config_preview(
        config_path=payload.get("config") or payload.get("config_path"),
        config_text=payload.get("config_text"),
        allow_roots=ctx.server.allow_roots,
    )
    return WebResponse(payload={"ok": True, **result})


@route("GET", "/api/actions", name="list-actions")
def actions(ctx: WebContext) -> WebResponse:
    try:
        limit = int((ctx.query.get("limit") or ["50"])[0])
    except ValueError as exc:
        raise ServiceError("limit 必须是整数", code="invalid_query") from exc
    result = list_actions(ctx.server.store.root, limit=limit, allow_roots=ctx.server.allow_roots)
    return WebResponse(payload={"ok": True, "actions": result["actions"]})


@route("GET", "/api/artifacts/{artifact_id}/{rest}", name="artifact-download-named")
def artifact_named(ctx: WebContext) -> WebResponse:
    return _artifact_response(ctx, ctx.params.get("rest"))


@route("GET", "/api/artifacts/{artifact_id}", name="artifact-download")
def artifact_plain(ctx: WebContext) -> WebResponse:
    return _artifact_response(ctx, None)


def _artifact_response(ctx: WebContext, name: str | None) -> WebResponse:
    registry = ctx.server.artifacts
    if registry is None:
        raise ServiceError("产物注册表不可用", code="artifact_missing")
    entry = registry.get(ctx.params.get("artifact_id", ""), name)
    path = entry["path_obj"]
    data = path.read_bytes()
    filename = Path(entry.get("name", path.name)).name or path.name
    quoted = urllib.parse.quote(filename)
    headers = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{quoted}",
        "X-Content-Type-Options": "nosniff",
    }
    return WebResponse(body=data, content_type="application/octet-stream", headers=headers)
