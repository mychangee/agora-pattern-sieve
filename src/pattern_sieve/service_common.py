from __future__ import annotations

import dataclasses
import types
from pathlib import Path
from typing import Any, Union, get_args, get_origin, get_type_hints

from .errors import ServiceError

MISSING = dataclasses.MISSING


def opt(
    default: Any = MISSING,
    *,
    cli: str | tuple[str, ...] | None = None,
    api: str | None = None,
    help: str = "",
    advanced: bool = False,
    danger: bool = False,
    path: bool = False,
    write: bool = False,
    choices: tuple[str, ...] | None = None,
):
    metadata = {
        "cli": cli,
        "api": api,
        "help": help,
        "advanced": advanced,
        "danger": danger,
        "path": path,
        "write": write,
        "choices": choices,
    }
    if default is MISSING:
        return dataclasses.field(metadata=metadata)
    return dataclasses.field(default=default, metadata=metadata)


def _coerce(value: Any, annotation: Any, field_name: str) -> Any:
    origin = get_origin(annotation)
    args = get_args(annotation)
    if origin in (Union, types.UnionType):
        if value is None and type(None) in args:
            return None
        non_none = [item for item in args if item is not type(None)]
        if len(non_none) == 1:
            return _coerce(value, non_none[0], field_name)
        return value
    if origin in (list, tuple):
        if isinstance(value, str):
            value = [part.strip() for part in value.split(",") if part.strip()]
        if not isinstance(value, (list, tuple)):
            raise ValueError(f"{field_name} 必须是数组")
        item_type = args[0] if args else str
        return [_coerce(item, item_type, field_name) for item in value]
    if annotation is bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in ("1", "true", "yes", "on"):
                return True
            if lowered in ("0", "false", "no", "off", ""):
                return False
        if isinstance(value, (int, float)) and value in (0, 1):
            return bool(value)
        raise ValueError(f"{field_name} 必须是布尔值")
    if annotation is int:
        if isinstance(value, bool):
            raise ValueError(f"{field_name} 必须是整数")
        try:
            return int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{field_name} 必须是整数") from exc
    if annotation is float:
        if isinstance(value, bool):
            raise ValueError(f"{field_name} 必须是数字")
        try:
            return float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{field_name} 必须是数字") from exc
    if annotation is str:
        if value is None:
            return ""
        if isinstance(value, (dict, list)):
            raise ValueError(f"{field_name} 必须是字符串")
        return str(value)
    if annotation is Path:
        if not isinstance(value, (str, Path)) or str(value).strip() == "":
            raise ValueError(f"{field_name} 路径不能为空")
        return Path(str(value)).expanduser()
    if annotation is Any:
        return value
    return value


def parse_request(cls, payload: dict[str, Any]):
    if not isinstance(payload, dict):
        raise ServiceError("请求体必须是对象", code="invalid_request")
    hints = get_type_hints(cls)
    field_errors: dict[str, list[str]] = {}
    values: dict[str, Any] = {}
    fields = {field.name: field for field in dataclasses.fields(cls)}
    api_to_name = {}
    for name, field in fields.items():
        api_name = field.metadata.get("api") or name
        api_to_name[api_name] = name
    for key in payload:
        if key not in fields and key not in api_to_name:
            field_errors.setdefault(key, []).append("未知字段")
    for name, field in fields.items():
        api_name = field.metadata.get("api") or name
        if api_name in payload:
            raw = payload[api_name]
        elif name in payload:
            raw = payload[name]
        elif field.default is not MISSING:
            values[name] = field.default
            continue
        elif field.default_factory is not MISSING:  # type: ignore[comparison-overlap]
            values[name] = field.default_factory()  # type: ignore[misc]
            continue
        else:
            field_errors.setdefault(name, []).append("必填字段")
            continue
        try:
            coerced = _coerce(raw, hints.get(name, field.type), name)
        except ValueError as exc:
            field_errors.setdefault(name, []).append(str(exc))
            continue
        choices = field.metadata.get("choices")
        if choices and coerced not in ("", None) and coerced not in choices:
            field_errors.setdefault(name, []).append(f"只能取：{', '.join(choices)}")
            continue
        values[name] = coerced
    if field_errors:
        first = next(iter(field_errors.items()))
        raise ServiceError(
            f"参数校验失败：{first[0]} {first[1][0]}",
            code="validation_error",
            field_errors=field_errors,
        )
    return cls(**values)


def known_payload(cls, payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    allowed: set[str] = set()
    for field in dataclasses.fields(cls):
        allowed.add(field.name)
        if field.metadata.get("api"):
            allowed.add(field.metadata["api"])
    return {key: value for key, value in payload.items() if key in allowed}


def ensure_within(path: Path | str, allow_roots: list[Path] | tuple[Path, ...] | None, *, label: str = "路径") -> Path:
    resolved = Path(path).expanduser().resolve()
    if allow_roots is None:
        return resolved
    roots = [Path(root).resolve() for root in allow_roots]
    for root in roots:
        if resolved == root or root in resolved.parents:
            return resolved
    raise ServiceError(f"{label} 不在允许的根目录内：{path}", code="path_not_allowed")


def require_confirm(value: Any, *, code: str = "confirmation_required", message: str = "需要确认") -> None:
    if value is not True:
        raise ServiceError(message, code=code)
