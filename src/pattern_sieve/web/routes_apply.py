from __future__ import annotations

from ..service_apply import ApplyRequest, ApplyUndoRequest, apply_undo, execute_apply, preview_apply
from ..errors import ServiceError
from ..service_common import known_payload, parse_request, require_confirm
from .middleware import WebContext, WebResponse, route


@route("POST", "/api/apply/preview", name="apply-preview", path_fields=("report", "dest"))
def apply_preview(ctx: WebContext) -> WebResponse:
    payload = ctx.payload or {}
    request = parse_request(ApplyRequest, known_payload(ApplyRequest, payload))
    result = preview_apply(
        request,
        allow_roots=ctx.server.allow_roots,
        forbidden_roots=[ctx.server.store.images_dir] if ctx.server.store.frozen else None,
    )
    return WebResponse(payload={"ok": True, **result})


@route(
    "POST",
    "/api/jobs/apply",
    name="apply-job",
    dangerous=True,
    confirm_field="yes",
    path_fields=("report", "dest"),
)
def apply_job(ctx: WebContext) -> WebResponse:
    payload = ctx.payload or {}
    require_confirm(payload.get("yes"))
    if not payload.get("plan_hash") or not payload.get("timestamp"):
        raise ServiceError("apply 需要预览返回的 plan_hash 与 timestamp", code="validation_error", field_errors={"plan_hash": ["必填字段"]})
    request = parse_request(ApplyRequest, known_payload(ApplyRequest, payload))
    if request.report is None or request.dest is None:
        raise ServiceError("apply 需要 report 与 --dest", code="validation_error", field_errors={"report": ["必填字段"], "dest": ["必填字段"]})
    job = ctx.server.jobs.submit_apply(
        report=request.report,
        dest=request.dest,
        verdict=request.verdict,
        plan_hash=request.plan_hash,
        timestamp=request.timestamp,
        confirm=payload.get("yes") is True,
    )
    return WebResponse(payload={"ok": True, "job": job})


@route(
    "POST",
    "/api/apply/commit",
    name="apply-commit",
    dangerous=True,
    confirm_field="yes",
    path_fields=("report", "dest"),
)
def apply_commit(ctx: WebContext) -> WebResponse:
    payload = ctx.payload or {}
    require_confirm(payload.get("yes"))
    if not payload.get("plan_hash") or not payload.get("timestamp"):
        raise ServiceError("apply commit 必须提供预览返回的 plan_hash 与 timestamp", code="validation_error", field_errors={"plan_hash": ["必填字段"]})
    request = parse_request(ApplyRequest, known_payload(ApplyRequest, payload))
    result = execute_apply(
        request,
        allow_roots=ctx.server.allow_roots,
        forbidden_roots=[ctx.server.store.images_dir] if ctx.server.store.frozen else None,
        artifacts=ctx.server.artifacts,
        register_artifacts=True,
    )
    return WebResponse(payload={"ok": True, **result})


@route("POST", "/api/apply/undo", name="apply-undo", dangerous=True, path_fields=("mapping",))
def apply_undo_route(ctx: WebContext) -> WebResponse:
    payload = ctx.payload or {}
    request = parse_request(ApplyUndoRequest, known_payload(ApplyUndoRequest, payload))
    result = apply_undo(
        request,
        allow_roots=ctx.server.allow_roots,
        forbidden_roots=[ctx.server.store.images_dir] if ctx.server.store.frozen else None,
    )
    return WebResponse(payload={"ok": True, **result})
