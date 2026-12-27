from __future__ import annotations

import fcntl
import hashlib
import json
import os
import time
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np

from .model import DimensionResult, Flag

CACHE_SCHEMA_VERSION = "scan-cache.v1"


def default_cache_dir() -> Path:
    base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return base / "pattern-sieve" / "scan-cache"


def model_fingerprint(config: dict[str, dict[str, Any]]) -> str:
    from .models import cached_sha256, manifest_hash, model_status

    parts = [manifest_hash()]
    if (config.get("semantic") or {}).get("enabled"):
        try:
            for row in model_status():
                if row.get("status") not in ("ok", "bundled"):
                    continue
                path = Path(str(row.get("path") or ""))
                if path.is_file():
                    parts.append(f"{row.get('model')}/{row.get('role')}/{row.get('filename')}:{cached_sha256(path)}")
        except Exception:
            pass
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


def _encode(value: Any) -> Any:
    if isinstance(value, np.ndarray):
        return {"__ndarray__": value.tolist(), "dtype": str(value.dtype)}
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _encode(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_encode(v) for v in value]
    return value


def _decode(value: Any) -> Any:
    if isinstance(value, dict):
        if "__ndarray__" in value:
            return np.asarray(value["__ndarray__"], dtype=value.get("dtype", "float64"))
        return {k: _decode(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_decode(v) for v in value]
    return value


def encode_result(result: DimensionResult) -> dict[str, Any]:
    return {
        "dimension": result.dimension,
        "measures": {str(k): float(v) for k, v in result.measures.items()},
        "flags": [
            {
                "dimension": flag.dimension,
                "code": flag.code,
                "level": flag.level,
                "reason": flag.reason,
                "evidence": _encode(flag.evidence),
            }
            for flag in result.flags
        ],
        "artifacts": _encode(result.artifacts),
    }


def decode_result(payload: dict[str, Any]) -> DimensionResult:
    result = DimensionResult(dimension=str(payload.get("dimension", "")))
    result.measures = {str(k): float(v) for k, v in (payload.get("measures") or {}).items()}
    for item in payload.get("flags") or []:
        result.flags.append(
            Flag(
                dimension=str(item.get("dimension", result.dimension)),
                code=str(item.get("code", "")),
                level=item.get("level", "warn"),
                reason=str(item.get("reason", "")),
                evidence=_decode(item.get("evidence") or {}),
            )
        )
    result.artifacts = _decode(payload.get("artifacts") or {})
    return result


class ScanCache:
    def __init__(
        self,
        config: dict[str, dict[str, Any]],
        *,
        enabled: bool = True,
        refresh: bool = False,
        cache_dir: Path | None = None,
        max_bytes: int = 512 * 1024 * 1024,
    ) -> None:
        self.config = config
        self.enabled = enabled
        self.refresh = refresh
        self.cache_dir = Path(cache_dir) if cache_dir else default_cache_dir()
        self.max_bytes = max(0, int(max_bytes))
        self.model_fp = model_fingerprint(config) if enabled else ""
        self.config_hash = hashlib.sha256(json.dumps(config, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        self.stats = {"hits": 0, "misses": 0, "stores": 0}
        self._lock_path = self.cache_dir / ".lock"

    def _dim_hash(self, dimension: str, dim_config: dict[str, Any]) -> str:
        material = {
            "schema": CACHE_SCHEMA_VERSION,
            "path": str(dimension),
            "config": dim_config,
        }
        return hashlib.sha256(json.dumps(material, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()

    def _key(self, dimension: str, dim_config: dict[str, Any], path: Path, stat: os.stat_result, sha256: str) -> str:
        material = {
            "schema": CACHE_SCHEMA_VERSION,
            "dimension": dimension,
            "dim_hash": self._dim_hash(dimension, dim_config),
            "path": str(Path(path).resolve()),
            "size": stat.st_size,
            "mtime_ns": stat.st_mtime_ns,
            "sha256": sha256,
            "config_hash": self.config_hash,
            "model_fp": self.model_fp,
        }
        return hashlib.sha256(json.dumps(material, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()

    def _entry_path(self, key: str) -> Path:
        return self.cache_dir / key[:2] / f"{key}.json"

    def load(self, dimension: str, dim_config: dict[str, Any], path: Path, stat: os.stat_result, sha256: str) -> DimensionResult | None:
        if not self.enabled or self.refresh:
            return None
        entry = self._entry_path(self._key(dimension, dim_config, path, stat, sha256))
        if not entry.is_file():
            self.stats["misses"] += 1
            return None
        try:
            payload = json.loads(entry.read_text(encoding="utf-8"))
            if payload.get("schema") != CACHE_SCHEMA_VERSION:
                self.stats["misses"] += 1
                return None
            result = decode_result(payload.get("result") or {})
            if result.dimension != dimension:
                self.stats["misses"] += 1
                return None
            self.stats["hits"] += 1
            return result
        except Exception:
            self.stats["misses"] += 1
            return None

    def store(self, dimension: str, dim_config: dict[str, Any], path: Path, stat: os.stat_result, sha256: str, result: DimensionResult) -> None:
        if not self.enabled:
            return
        entry = self._entry_path(self._key(dimension, dim_config, path, stat, sha256))
        try:
            entry.parent.mkdir(parents=True, exist_ok=True)
            payload = {"schema": CACHE_SCHEMA_VERSION, "result": encode_result(result)}
            temp = entry.with_name(f".{entry.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
            temp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            os.replace(temp, entry)
            self.stats["stores"] += 1
        except OSError:
            pass

    def _locked(self):
        cache = self

        class _Lock:
            def __enter__(self_inner):
                cache.cache_dir.mkdir(parents=True, exist_ok=True)
                self_inner.handle = cache._lock_path.open("a+", encoding="utf-8")
                fcntl.flock(self_inner.handle.fileno(), fcntl.LOCK_EX)
                return self_inner

            def __exit__(self_inner, *_exc):
                fcntl.flock(self_inner.handle.fileno(), fcntl.LOCK_UN)
                self_inner.handle.close()

        return _Lock()

    def cleanup_if_due(self, interval_s: int = 300, force_after_stores: int = 50) -> int:
        if not self.enabled or self.max_bytes <= 0 or not self.cache_dir.exists():
            return 0
        marker = self.cache_dir / ".last-cleanup"
        try:
            if self.stats.get("stores", 0) < force_after_stores and marker.is_file() and time.time() - marker.stat().st_mtime < interval_s:
                return 0
        except OSError:
            pass
        removed = self.cleanup()
        try:
            marker.write_text(str(int(time.time())), encoding="utf-8")
        except OSError:
            pass
        return removed

    def cleanup(self) -> int:
        if not self.enabled or self.max_bytes <= 0 or not self.cache_dir.exists():
            return 0
        removed = 0
        with self._locked():
            files = [path for path in self.cache_dir.rglob("*.json") if path.is_file()]
            total = 0
            infos = []
            for path in files:
                try:
                    stat = path.stat()
                except OSError:
                    continue
                total += stat.st_size
                infos.append((stat.st_mtime_ns, path, stat.st_size))
            if total <= self.max_bytes:
                return 0
            for _mtime, path, size in sorted(infos):
                if total <= self.max_bytes:
                    break
                try:
                    path.unlink()
                    total -= size
                    removed += 1
                except OSError:
                    pass
            for directory in sorted(self.cache_dir.rglob("*"), reverse=True):
                if directory.is_dir():
                    try:
                        directory.rmdir()
                    except OSError:
                        pass
        return removed
