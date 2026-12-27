from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from .errors import ServiceError
from .scanner import file_sha256

CACHE_LOCK_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "pattern-sieve" / "locks"
SENSITIVE_KEYS = ("token", "password", "secret", "cookie", "authorization")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _lock_path_for(root: Path) -> Path:
    root = Path(root).resolve()
    if root.is_dir() and (root / "meta").is_dir():
        return root / "meta" / ".triage-op.lock"
    if root.is_file():
        root = root.parent
    digest = hashlib.sha256(str(root).encode("utf-8")).hexdigest()[:24]
    return CACHE_LOCK_DIR / f"{digest}.lock"


@contextlib.contextmanager
def _file_lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+")
    try:
        try:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        except (ImportError, OSError):
            pass
        yield
    finally:
        try:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except (ImportError, OSError):
            pass
        handle.close()


def _sanitize(value: Any, key: str = "") -> Any:
    lower = key.lower()
    if any(secret in lower for secret in SENSITIVE_KEYS):
        return "REDACTED"
    if lower in ("config_text", "base_prompt", "prompt"):
        text = str(value or "")
        return f"len={len(text)},sha256={hashlib.sha256(text.encode('utf-8')).hexdigest()[:12]}"
    if isinstance(value, dict):
        return {str(k): _sanitize(v, str(k)) for k, v in list(value.items())[:50]}
    if isinstance(value, (list, tuple)):
        return [_sanitize(item) for item in list(value)[:50]]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, str):
        return value[:300]
    return value


def record_operation(
    root: Path | str,
    kind: str,
    params: dict[str, Any] | None = None,
    *,
    exit_code: int = 0,
    artifact_ids: list[str] | None = None,
    max_entries: int = 500,
) -> None:
    meta = Path(root) / "meta"
    meta.mkdir(parents=True, exist_ok=True)
    path = meta / "operations.jsonl"
    entry = {
        "ts": _now(),
        "kind": kind,
        "params": _sanitize(params or {}),
        "exit_code": int(exit_code),
        "artifact_ids": list(artifact_ids or []),
    }
    line = json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
    with _file_lock(meta / ".operations.lock"):
        lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
        lines.append(line)
        if len(lines) > max_entries:
            lines = lines[-max_entries:]
        from .prompt_analysis import atomic_write_text

        atomic_write_text(path, "\n".join(lines) + "\n")


class OperationLock:
    def __init__(self, root: Path | str, *, mode: str = "exclusive", blocking: bool = False):
        if mode not in ("shared", "exclusive"):
            raise ValueError(mode)
        self.root = Path(root)
        self.mode = mode
        self.blocking = blocking
        self.path = _lock_path_for(self.root)
        self._handle = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.path.open("a+")
        try:
            import fcntl

            flags = fcntl.LOCK_SH if self.mode == "shared" else fcntl.LOCK_EX
            if not self.blocking:
                flags |= fcntl.LOCK_NB
            try:
                fcntl.flock(handle.fileno(), flags)
            except OSError as exc:
                if exc.errno in (errno.EACCES, errno.EAGAIN):
                    raise ServiceError(
                        f"工作区正被其他操作占用：{self.root}", code="workspace_busy", details={"root": str(self.root)}
                    ) from exc
                raise
            self._handle = handle
            return self
        except Exception:
            handle.close()
            raise

    def __exit__(self, *exc_info):
        handle = self._handle
        self._handle = None
        if handle is not None:
            try:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except (ImportError, OSError):
                pass
            finally:
                handle.close()


class ArtifactRegistry:
    def __init__(self, root: Path | str, *, allow_roots: list[Path] | None = None, max_entries: int = 500, max_jobs: int = 50):
        self.root = Path(root)
        self.meta_dir = self.root / "meta"
        self.path = self.meta_dir / "artifacts.json"
        self.allow_roots = [Path(item).resolve() for item in allow_roots] if allow_roots else None
        self.max_entries = max_entries
        self.max_jobs = max_jobs
        self._rlock = threading.RLock()

    def _load(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {"schema_version": 1, "artifacts": []}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"schema_version": 1, "artifacts": []}
        if not isinstance(payload, dict) or not isinstance(payload.get("artifacts"), list):
            return {"schema_version": 1, "artifacts": []}
        entries = []
        for item in payload["artifacts"]:
            if isinstance(item, dict) and item.get("id") and item.get("path"):
                entries.append(item)
        return {"schema_version": 1, "artifacts": entries}

    def _within_allowed(self, path: Path) -> bool:
        if self.allow_roots is None:
            return True
        resolved = path.resolve()
        return any(resolved == root or root in resolved.parents for root in self.allow_roots)

    def _write(self, payload: dict[str, Any]) -> None:
        from .prompt_analysis import atomic_write_text

        atomic_write_text(self.path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")

    def _prune(self, artifacts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        artifacts = sorted(artifacts, key=lambda item: item.get("created_at", ""), reverse=True)
        if self.max_jobs > 0:
            kept_jobs: list[str] = []
            for item in artifacts:
                job = item.get("job_id") or ""
                if job and job not in kept_jobs:
                    kept_jobs.append(job)
            allowed_jobs = set(kept_jobs[: self.max_jobs])
            artifacts = [item for item in artifacts if not item.get("job_id") or item["job_id"] in allowed_jobs]
        return artifacts[: self.max_entries]

    def register_files(
        self,
        paths: Iterable[Path | str],
        *,
        kind: str,
        job_id: str = "",
        command: str = "",
        name_resolver: Callable[[Path], str] | None = None,
        partial: bool = False,
        artifacts: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        for raw in paths:
            path = Path(raw).resolve()
            if not path.is_file():
                continue
            try:
                sha = file_sha256(path)
                stat = path.stat()
            except OSError:
                continue
            name = name_resolver(path) if name_resolver else path.name
            entry = {
                "id": uuid.uuid4().hex,
                "path": str(path),
                "kind": kind,
                "job_id": job_id,
                "command": command,
                "name": name,
                "size": stat.st_size,
                "sha256": sha,
                "created_at": _now(),
                "status": "partial" if partial else "ready",
                "partial": bool(partial),
            }
            entries.append(entry)
            if artifacts is not None:
                artifacts.append(entry)
        if entries:
            with self._rlock:
                with _file_lock(self.meta_dir / ".artifacts.lock"):
                    payload = self._load()
                    payload["artifacts"].extend(entries)
                    payload["artifacts"] = self._prune(payload["artifacts"])
                    self._write(payload)
        return entries

    def get(self, artifact_id: str, name: str | None = None) -> dict[str, Any]:
        with self._rlock:
            with _file_lock(self.meta_dir / ".artifacts.lock"):
                payload = self._load()
        entry = next((item for item in payload["artifacts"] if item.get("id") == artifact_id), None)
        if entry is None:
            raise ServiceError("找不到产物", code="artifact_missing")
        path = Path(entry["path"])
        if name is not None and name != entry.get("name"):
            raise ServiceError("产物名称不匹配", code="artifact_missing")
        if not path.is_file():
            raise ServiceError(f"产物已被删除：{entry.get('name')}", code="artifact_missing")
        if not self._within_allowed(path):
            raise ServiceError("产物路径不在允许根目录内", code="artifact_missing")
        try:
            if path.stat().st_size != entry.get("size") or file_sha256(path) != entry.get("sha256"):
                raise ServiceError(f"产物内容已变化：{entry.get('name')}", code="artifact_missing")
        except OSError as exc:
            raise ServiceError(f"产物无法读取：{exc}", code="artifact_missing") from exc
        return {**entry, "path_obj": path}
