from __future__ import annotations

from ..service_common import known_payload, parse_request
from ..service_eval import EvalRequest, run_eval
from .middleware import WebContext, WebResponse, route


@route("POST", "/api/eval", name="eval", path_fields=("reports", "labels", "config", "out"))
def eval_route(ctx: WebContext) -> WebResponse:
    payload = ctx.payload or {}
    request = parse_request(EvalRequest, known_payload(EvalRequest, payload))
    result = run_eval(
        request,
        allow_roots=ctx.server.allow_roots,
        artifacts=ctx.server.artifacts,
        register_artifacts=True,
    )
    return WebResponse(payload={"ok": True, **result})
