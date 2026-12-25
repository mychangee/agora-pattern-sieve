from __future__ import annotations

import importlib
import pkgutil
from typing import Any

from pattern_sieve.model import Dimension

_REGISTRY: dict[str, type] = {}


def register(name: str):
    def decorator(cls: type) -> type:
        cls.name = name
        _REGISTRY[name] = cls
        return cls

    return decorator


def discover_dimensions() -> dict[str, Dimension]:
    for module in pkgutil.iter_modules(__path__):
        if module.name.startswith("_") or module.name == "__init__":
            continue
        importlib.import_module(f"{__name__}.{module.name}")
    return {name: cls() for name, cls in _REGISTRY.items()}


def default_configs() -> dict[str, dict[str, Any]]:
    return {name: dict(dim.DEFAULT_CONFIG) for name, dim in discover_dimensions().items()}
