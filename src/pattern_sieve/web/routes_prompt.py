from __future__ import annotations

from ..service_common import known_payload, parse_request, require_confirm
from ..service_prompt import (
    CompareRequest,
    PromptReportRequest,
    PromptVariantsRequest,
    run_compare,
    run_prompt_report,
    run_prompt_variants,
)
from .middleware import WebContext, WebResponse, route


@route("POST", "/api/jobs/prompt-report", name="prompt-report-job", path_fields=("reports", "labels", "out"))
def prompt_report_job(ctx: WebContext) -> WebResponse:
    payload = ctx.payload or {}
    request = parse_request(PromptReportRequest, known_payload(PromptReportRequest, payload))
    job = ctx.server.jobs.submit_prompt_report(
        request.reports,
        labels=request.labels,
        out=request.out,
        min_support=request.min_support,
        splits=request.splits,
    )
    return WebResponse(payload={"ok": True, "job": job})


@route("POST", "/api/prompt/report", name="prompt-report-sync", path_fields=("reports", "labels", "out"))
def prompt_report_sync(ctx: WebContext) -> WebResponse:
    payload = ctx.payload or {}
    request = parse_request(PromptReportRequest, known_payload(PromptReportRequest, payload))
    result = run_prompt_report(
        request,
        allow_roots=ctx.server.allow_roots,
        artifacts=ctx.server.artifacts,
        register_artifacts=True,
    )
    return WebResponse(payload={"ok": True, **result})


@route(
    "POST",
    "/api/prompt/variants",
    name="prompt-variants",
    dangerous=True,
    path_fields=("prompt_report", "out", "base_file"),
)
def prompt_variants(ctx: WebContext) -> WebResponse:
    payload = ctx.payload or {}
    request = parse_request(PromptVariantsRequest, known_payload(PromptVariantsRequest, payload))
    if request.overwrite and payload.get("confirm") is not True:
        require_confirm(False, message="overwrite 需要 confirm=true 确认")
    result = run_prompt_variants(
        request,
        allow_roots=ctx.server.allow_roots,
        artifacts=ctx.server.artifacts,
        register_artifacts=True,
    )
    return WebResponse(payload={"ok": True, **result})


@route("POST", "/api/prompt/compare", name="prompt-compare", path_fields=("before", "after", "before_labels", "after_labels", "out"))
def prompt_compare(ctx: WebContext) -> WebResponse:
    payload = ctx.payload or {}
    request = parse_request(CompareRequest, known_payload(CompareRequest, payload))
    result = run_compare(
        request,
        allow_roots=ctx.server.allow_roots,
        artifacts=ctx.server.artifacts,
        register_artifacts=True,
    )
    return WebResponse(payload={"ok": True, **result})
