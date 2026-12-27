from __future__ import annotations

import hashlib
import json
import tomllib
from pathlib import Path
from typing import Any

from .dimensions import discover_dimensions


class ConfigError(ValueError):
    pass


def _check_value(dim: str, key: str, default: Any, value: Any) -> Any:
    if isinstance(default, bool):
        if not isinstance(value, bool):
            raise ConfigError(f"配置类型错误：{dim}.{key} 需要布尔值")
        return value
    if isinstance(default, int):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ConfigError(f"配置类型错误：{dim}.{key} 需要整数")
        return value
    if isinstance(default, float):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ConfigError(f"配置类型错误：{dim}.{key} 需要数字")
        return float(value)
    if isinstance(default, str):
        if not isinstance(value, str):
            raise ConfigError(f"配置类型错误：{dim}.{key} 需要字符串")
        return value
    return value


def _merge_config(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    config: dict[str, dict[str, Any]] = {
        name: dict(dim.DEFAULT_CONFIG) for name, dim in discover_dimensions().items()
    }
    for dim_name, overrides in data.items():
        if dim_name not in config:
            raise ConfigError(f"未知维度：{dim_name}")
        if not isinstance(overrides, dict):
            raise ConfigError(f"配置段必须是表：{dim_name}")
        for key, value in overrides.items():
            if key not in config[dim_name]:
                raise ConfigError(f"未知配置项：{dim_name}.{key}")
            default = config[dim_name][key]
            config[dim_name][key] = _check_value(dim_name, key, default, value)
    return config


def load_config_text(text: str) -> dict[str, dict[str, Any]]:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"配置文件不是合法 TOML：{exc}") from exc
    return _merge_config(data)


def load_config(path: Path | None = None) -> dict[str, dict[str, Any]]:
    if path is None:
        return _merge_config({})
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ConfigError(f"找不到配置文件：{path}") from exc
    return load_config_text(text)


def config_hash(config: dict[str, Any]) -> str:
    canonical = json.dumps(config, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
