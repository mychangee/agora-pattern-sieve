from __future__ import annotations

from ..service_common import known_payload, parse_request
from ..service_models import (
    ModelsFetchRequest,
    ModelsRequest,
    fetch_models_service,
    list_models_service,
    verify_models_service,
)
from .middleware import WebContext, WebResponse, route


@route("POST", "/api/models/list", name="models-list", path_fields=("model_dir",))
def models_list(ctx: WebContext) -> WebResponse:
    request = parse_request(ModelsRequest, known_payload(ModelsRequest, ctx.payload or {}))
    result = list_models_service(request, allow_roots=ctx.server.allow_roots)
    return WebResponse(payload={"ok": True, **result})


@route("POST", "/api/models/verify", name="models-verify", path_fields=("model_dir",))
def models_verify(ctx: WebContext) -> WebResponse:
    request = parse_request(ModelsRequest, known_payload(ModelsRequest, ctx.payload or {}))
    result = verify_models_service(request, allow_roots=ctx.server.allow_roots)
    return WebResponse(payload={"ok": True, **result})


@route(
    "POST",
    "/api/jobs/models-fetch",
    name="models-fetch-job",
    dangerous=True,
    confirm_field="confirm",
    path_fields=("model_dir",),
)
def models_fetch(ctx: WebContext) -> WebResponse:
    payload = ctx.payload or {}
    request = parse_request(ModelsFetchRequest, known_payload(ModelsFetchRequest, payload))
    job = ctx.server.jobs.submit_models_fetch(
        only=request.only,
        mirror=request.mirror,
        model_dir=request.model_dir,
        force=request.force,
        quiet=request.quiet,
        confirm=payload.get("confirm") is True,
    )
    return WebResponse(payload={"ok": True, "job": job})
