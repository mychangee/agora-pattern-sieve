from __future__ import annotations

from ..service_common import known_payload, parse_request
from ..service_eval import EvalRequest, run_eval
from ..service_doctor import DoctorRequest, run_doctor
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


_DOCTOR_CACHE: dict[tuple[str, str, bool], tuple[float, dict]] = {}


@route("GET", "/api/doctor", name="doctor", path_fields=("root", "config"))
def doctor_route(ctx: WebContext) -> WebResponse:
    import time
    from pathlib import Path
    from ..service_common import ensure_within

    root_raw = (ctx.query.get("root") or [""])[0].strip()
    config_raw = (ctx.query.get("config") or [""])[0].strip()
    strict = (ctx.query.get("strict") or ["0"])[0].strip().lower() in ("1", "true", "yes")
    refresh = (ctx.query.get("refresh") or ["0"])[0].strip().lower() in ("1", "true", "yes")
    root = ensure_within(root_raw, ctx.server.allow_roots, label="检查目录") if root_raw else ctx.server.store.root
    config = ensure_within(config_raw, ctx.server.allow_roots, label="配置文件") if config_raw else None
    key = (str(Path(root).resolve()), str(Path(config).resolve()) if config else "", strict)
    cached = _DOCTOR_CACHE.get(key)
    if cached and not refresh and time.time() - cached[0] < 30:
        result = cached[1]
    else:
        result = run_doctor(DoctorRequest(root=root, config=config, strict=strict), allow_roots=ctx.server.allow_roots)
        _DOCTOR_CACHE[key] = (time.time(), result)
    return WebResponse(payload={"ok": True, **result})
