from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from .errors import ServiceError
from .models import ModelCancelled, ModelError, fetch_models, model_status, verify_models
from .service_common import ensure_within, opt

METADATA_HOSTS = {"metadata.google.internal", "metadata", "instance-data"}


@dataclass
class ModelsRequest:
    only: str | None = opt(None, cli="--only", help="clip | ocr | 模型名 / 前缀")
    model_dir: Path | None = opt(None, cli="--model-dir", help="本地模型目录", path=True)


@dataclass
class ModelsFetchRequest(ModelsRequest):
    mirror: str | None = opt(None, cli="--mirror", help="镜像基址，如 https://hf-mirror.com")
    force: bool = opt(False, cli="--force", help="强制重新获取", danger=True)
    quiet: bool = opt(False, cli="--quiet", help="不打印下载进度")


def validate_mirror(mirror: str | None) -> str | None:
    if not mirror:
        return None
    text = str(mirror).strip()
    parsed = urlsplit(text)
    if parsed.scheme not in ("http", "https"):
        raise ServiceError("镜像只支持 http/https", code="invalid_request", field_errors={"mirror": ["只支持 http/https"]})
    if parsed.username or parsed.password:
        raise ServiceError("镜像 URL 不能包含用户名或密码", code="invalid_request", field_errors={"mirror": ["不允许 URL 凭证"]})
    host = parsed.hostname or ""
    if not host:
        raise ServiceError("镜像 URL 缺少主机", code="invalid_request", field_errors={"mirror": ["缺少主机"]})
    if host.lower() in METADATA_HOSTS:
        raise ServiceError("镜像不能指向云元数据服务", code="invalid_request", field_errors={"mirror": ["禁止云元数据地址"]})
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        infos = []
    for info in infos:
        address = info[4][0].split("%", 1)[0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            continue
        if ip.is_link_local or ip.is_unspecified:
            raise ServiceError("镜像不能指向 link-local/未指定地址", code="invalid_request", field_errors={"mirror": ["禁止 link-local 地址"]})
    return text.rstrip("/")


def _validate_model_dir(model_dir: Path | None, allow_roots: list[Path] | None) -> None:
    if model_dir is not None:
        ensure_within(model_dir, allow_roots, label="模型目录")


def list_models_service(
    request: ModelsRequest,
    *,
    allow_roots: list[Path] | None = None,
) -> dict[str, Any]:
    _validate_model_dir(request.model_dir, allow_roots)
    try:
        rows = model_status(only=request.only, model_dir=str(request.model_dir) if request.model_dir else None)
    except ModelError as exc:
        raise ServiceError(str(exc), code="model_error") from exc
    return {"exit_code": 0, "models": rows}


def verify_models_service(
    request: ModelsRequest,
    *,
    allow_roots: list[Path] | None = None,
) -> dict[str, Any]:
    _validate_model_dir(request.model_dir, allow_roots)
    try:
        rows = model_status(only=request.only, model_dir=str(request.model_dir) if request.model_dir else None)
        errors = verify_models(only=request.only, model_dir=str(request.model_dir) if request.model_dir else None)
    except ModelError as exc:
        raise ServiceError(str(exc), code="model_error") from exc
    return {"exit_code": 1 if errors else 0, "ok": True, "models": rows, "errors": errors}


def fetch_models_service(
    request: ModelsFetchRequest,
    *,
    progress: Callable[[int, int, str], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
    allow_roots: list[Path] | None = None,
    confirm: bool = False,
    require_confirm: bool = False,
) -> dict[str, Any]:
    mirror = validate_mirror(request.mirror)
    _validate_model_dir(request.model_dir, allow_roots)
    if require_confirm and not confirm:
        raise ServiceError("模型下载需要确认", code="confirmation_required")
    try:
        results = fetch_models(
            only=request.only,
            mirror=mirror,
            model_dir=str(request.model_dir) if request.model_dir else None,
            force=request.force,
            quiet=request.quiet,
            progress=progress,
            should_cancel=should_cancel,
        )
    except ModelCancelled:
        raise
    except ModelError as exc:
        raise ServiceError(str(exc), code="model_error") from exc
    return {"exit_code": 0, "results": results, "mirror": mirror or ""}
