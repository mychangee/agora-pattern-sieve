from __future__ import annotations

from ..service_common import known_payload, parse_request
from ..service_triage import (
    ExportLabelsRequest,
    ExportValidationRequest,
    MigrateRequest,
    TriageImportLabelsRequest,
    TriageImportRequest,
    TriageMoveRequest,
    VerifyValidationRequest,
    export_labels,
    export_validation_service,
    migrate_annotation_service,
    move_service,
    triage_import,
    triage_import_labels,
    undo_service,
    verify_validation_service,
)
from .middleware import WebContext, WebResponse, route


@route("POST", "/api/triage/import", name="triage-import", path_fields=("report", "source_buckets"))
def triage_import_route(ctx: WebContext) -> WebResponse:
    request = parse_request(TriageImportRequest, known_payload(TriageImportRequest, ctx.payload or {}))
    result = triage_import(ctx.server.store.root, request, allow_roots=ctx.server.allow_roots)
    return WebResponse(payload={"ok": True, **result})


@route("POST", "/api/triage/import-labels", name="triage-import-labels", path_fields=("source",))
def triage_import_labels_route(ctx: WebContext) -> WebResponse:
    request = parse_request(TriageImportLabelsRequest, known_payload(TriageImportLabelsRequest, ctx.payload or {}))
    result = triage_import_labels(ctx.server.store.root, request, allow_roots=ctx.server.allow_roots)
    return WebResponse(payload={"ok": True, **result})


@route("POST", "/api/triage/export-labels", name="triage-export-labels", path_fields=("out",))
def triage_export_labels_route(ctx: WebContext) -> WebResponse:
    request = parse_request(ExportLabelsRequest, known_payload(ExportLabelsRequest, ctx.payload or {}))
    result = export_labels(
        ctx.server.store.root,
        request,
        allow_roots=ctx.server.allow_roots,
        artifacts=ctx.server.artifacts,
        register_artifacts=True,
    )
    return WebResponse(payload={"ok": True, **result})


@route("POST", "/api/triage/export-validation", name="triage-export-validation", path_fields=("labels",))
def triage_export_validation_route(ctx: WebContext) -> WebResponse:
    request = parse_request(ExportValidationRequest, known_payload(ExportValidationRequest, ctx.payload or {}))
    result = export_validation_service(
        ctx.server.store.root,
        request,
        allow_roots=ctx.server.allow_roots,
        artifacts=ctx.server.artifacts,
        register_artifacts=True,
    )
    return WebResponse(payload={"ok": True, **result})


@route("POST", "/api/triage/verify-validation", name="triage-verify-validation", path_fields=("version_dir",))
def triage_verify_validation_route(ctx: WebContext) -> WebResponse:
    request = parse_request(VerifyValidationRequest, known_payload(VerifyValidationRequest, ctx.payload or {}))
    result = verify_validation_service(request, allow_roots=ctx.server.allow_roots)
    return WebResponse(payload={"ok": True, **result})


@route("POST", "/api/triage/migrate-annotation", name="triage-migrate")
def triage_migrate_route(ctx: WebContext) -> WebResponse:
    request = parse_request(MigrateRequest, known_payload(MigrateRequest, ctx.payload or {}))
    result = migrate_annotation_service(ctx.server.store.root, request, allow_roots=ctx.server.allow_roots)
    return WebResponse(payload={"ok": True, **result})


@route("POST", "/api/triage/move", name="triage-move")
def triage_move_route(ctx: WebContext) -> WebResponse:
    request = parse_request(TriageMoveRequest, known_payload(TriageMoveRequest, ctx.payload or {}))
    result = move_service(ctx.server.store.root, request, allow_roots=ctx.server.allow_roots)
    return WebResponse(payload={"ok": True, **result})


@route("POST", "/api/triage/undo", name="triage-undo")
def triage_undo_route(ctx: WebContext) -> WebResponse:
    payload = ctx.payload or {}
    action_id = payload.get("action_id") or payload.get("action")
    result = undo_service(ctx.server.store.root, action_id=action_id, allow_roots=ctx.server.allow_roots)
    return WebResponse(payload={"ok": True, **result})
