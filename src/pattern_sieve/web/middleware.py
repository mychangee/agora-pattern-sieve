from __future__ import annotations

import html
import json
import re
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from ..errors import ServiceError


@dataclass
class WebResponse:
    status: int = 200
    payload: Any = None
    body: bytes | None = None
    content_type: str = "application/json; charset=utf-8"
    headers: dict[str, str] = field(default_factory=dict)
    csp_nonce: str | None = None


@dataclass
class WebContext:
    server: Any
    handler: Any
    method: str
    path: str
    query: dict[str, list[str]]
    params: dict[str, str]
    payload: dict[str, Any] | None = None


@dataclass
class Route:
    method: str
    pattern: str
    handler: Callable[[WebContext], WebResponse]
    name: str = ""
    auth: bool = True
    csrf: bool = False
    dangerous: bool = False
    confirm_field: str | None = None
    path_fields: tuple[str, ...] = ()
    body_limit: int | None = None
    regex: re.Pattern[str] = field(init=False)

    def __post_init__(self) -> None:
        pattern = re.escape(self.pattern)
        pattern = pattern.replace(r"\{rest\}", r"(?P<rest>.+)")
        pattern = re.sub(r"\\\{([a-zA-Z0-9_]+)\\\}", r"(?P<\1>[^/]+)", pattern)
        self.regex = re.compile("^" + pattern + "$")

    def match(self, method: str, path: str) -> dict[str, str] | None:
        if method != self.method:
            return None
        match = self.regex.match(path)
        if match is None:
            return None
        return {key: urllib.parse.unquote(value) for key, value in match.groupdict().items()}


ROUTES: list[Route] = []


def route(
    method: str,
    pattern: str,
    *,
    name: str = "",
    auth: bool = True,
    csrf: bool | None = None,
    dangerous: bool = False,
    confirm_field: str | None = None,
    path_fields: tuple[str, ...] = (),
) -> Callable[[Callable[[WebContext], WebResponse]], Callable[[WebContext], WebResponse]]:
    def decorator(func: Callable[[WebContext], WebResponse]):
        ROUTES.append(
            Route(
                method=method.upper(),
                pattern=pattern,
                handler=func,
                name=name or func.__name__,
                auth=auth,
                csrf=bool(csrf) if csrf is not None else method.upper() != "GET",
                dangerous=dangerous,
                confirm_field=confirm_field,
                path_fields=path_fields,
            )
        )
        return func

    return decorator


def dispatch_route(ctx: WebContext) -> bool:
    for entry in ROUTES:
        params = entry.match(ctx.method, ctx.path)
        if params is None:
            continue
        ctx.params = params
        if entry.confirm_field and ctx.payload is not None:
            if ctx.payload.get(entry.confirm_field) is not True:
                raise ServiceError(
                    f"需要 {entry.confirm_field}=true 确认",
                    code="confirmation_required",
                    field_errors={entry.confirm_field: ["必须为 true"]},
                )
        response = entry.handler(ctx)
        if not isinstance(response, WebResponse):
            response = WebResponse(payload=response)
        if response.payload is not None:
            body = json.dumps(response.payload, ensure_ascii=False).encode("utf-8")
            ctx.handler._send(
                response.status,
                body,
                response.content_type,
                extra=response.headers,
                csp_nonce=response.csp_nonce,
            )
        else:
            ctx.handler._send(
                response.status,
                response.body or b"",
                response.content_type,
                extra=response.headers,
                csp_nonce=response.csp_nonce,
            )
        return True
    return False


def html_escape(value: str) -> str:
    return html.escape(value, quote=True)


def redact_path(value: str) -> str:
    return str(Path(value))
