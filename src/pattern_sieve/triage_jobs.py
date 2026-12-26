from __future__ import annotations

import copy
import json
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .config import ConfigError, load_config
from .pipeline import PipelineCancelled, run_pipeline
from .report import write_report
from .triage import ConflictError, NotFoundError, TriageError, TriageStore, _atomic_write

TERMINAL_STATUSES = {"done", "failed", "cancelled", "interrupted"}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _is_within(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


class JobManager:
    def __init__(
        self,
        store: TriageStore,
        allow_roots: list[Path] | tuple[Path, ...],
        *,
        pipeline: Callable[..., Any] = run_pipeline,
        writer: Callable[..., Any] = write_report,
        config_loader: Callable[..., Any] = load_config,
        max_jobs: int = 50,
    ):
        self.store = store
        self.allow_roots = [Path(root).resolve() for root in allow_roots]
        self.jobs_dir = store.jobs_dir
        self.pipeline = pipeline
        self.writer = writer
        self.config_loader = config_loader
        self.max_jobs = max_jobs
        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self._jobs: dict[str, dict[str, Any]] = {}
        self._queue: deque[str] = deque()
        self._events: dict[str, threading.Event] = {}
        self._worker: threading.Thread | None = None
        self._closing = False
        self._load_existing()

    def _write_job(self, job: dict[str, Any]) -> None:
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        payload = {k: copy.deepcopy(v) for k, v in job.items() if not k.startswith("_")}
        _atomic_write(
            self.jobs_dir / f"{job['id']}.json",
            (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        )

    def _load_existing(self) -> None:
        if not self.jobs_dir.is_dir():
            return
        for path in sorted(self.jobs_dir.glob("*.json")):
            try:
                job = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(job, dict) or not job.get("id"):
                continue
            if job.get("status") in ("queued", "running"):
                job["status"] = "interrupted"
                job["error_code"] = "interrupted"
                job["error_message"] = "服务重启，任务已中断"
                job["finished_at"] = _now()
                job["cancel_requested"] = False
                self._write_job(job)
            self._jobs[job["id"]] = job
        self._prune_jobs()

    def _prune_jobs(self) -> None:
        terminal = sorted(
            (job for job in self._jobs.values() if job.get("status") in TERMINAL_STATUSES),
            key=lambda job: job.get("created_at", ""),
        )
        while len(terminal) > self.max_jobs:
            old = terminal.pop(0)
            self._jobs.pop(old["id"], None)
            (self.jobs_dir / f"{old['id']}.json").unlink(missing_ok=True)

    def _resolve_allowed(self, raw: Path | str, *, label: str) -> Path:
        path = Path(raw).expanduser().resolve()
        for root in self.allow_roots:
            if _is_within(path, root):
                return path
        raise TriageError(f"{label} 不在允许的根目录内：{raw}", code="path_not_allowed", status=403)

    def _validate_out(self, out: Path, root: Path) -> Path:
        if _is_within(out, root):
            raise TriageError("输出目录不能位于被扫描目录内部", code="path_not_allowed", status=403)
        if self.store.frozen and _is_within(out, self.store.root.resolve()):
            raise TriageError("输出目录不能位于冻结的 annotation 目录内", code="path_not_allowed", status=403)
        return out

    def _default_out(self, job_id: str) -> Path:
        cwd = Path.cwd().resolve()
        candidate = cwd / "triage-out" / job_id
        if any(_is_within(candidate, root) for root in self.allow_roots):
            return candidate
        return self.allow_roots[0] / "triage-out" / job_id

    def _ensure_worker(self) -> None:
        if self._worker is not None and self._worker.is_alive():
            return
        self._closing = False
        self._worker = threading.Thread(target=self._worker_loop, name="sieve-scan-jobs", daemon=True)
        self._worker.start()

    def submit_scan(
        self,
        root: Path | str,
        *,
        out: Path | str | None = None,
        config: Path | str | None = None,
        overwrite_out: bool = False,
    ) -> dict[str, Any]:
        root_path = self._resolve_allowed(root, label="扫描目录")
        if not root_path.is_dir():
            raise TriageError(f"扫描目录不存在：{root_path}", code="scan_root_missing")
        config_path: Path | None = None
        if config:
            config_path = self._resolve_allowed(config, label="配置文件")
            if not config_path.is_file():
                raise TriageError(f"配置文件不存在：{config_path}", code="config_missing")
        with self._lock:
            if out is None:
                job_id = uuid.uuid4().hex
                out_path = self._validate_out(self._default_out(job_id), root_path)
            else:
                out_path = self._validate_out(self._resolve_allowed(out, label="输出目录"), root_path)
                job_id = uuid.uuid4().hex
            for existing in self._jobs.values():
                if (
                    existing.get("status") in ("queued", "running")
                    and existing.get("root") == str(root_path)
                    and existing.get("out") == str(out_path)
                    and existing.get("config") == (str(config_path) if config_path else "")
                ):
                    result = copy.deepcopy(existing)
                    result["idempotent"] = True
                    return result
            if out_path.exists():
                if not out_path.is_dir():
                    raise ConflictError(f"输出路径不是目录：{out_path}", code="out_not_directory")
                try:
                    non_empty = any(out_path.iterdir())
                except OSError as exc:
                    raise TriageError(f"输出目录不可读：{exc}", code="unreadable_out", status=403) from exc
                if non_empty and not overwrite_out:
                    raise ConflictError(
                        f"输出目录已存在且非空：{out_path}；需要 overwrite_out=true 确认",
                        code="out_not_empty",
                        details={"out": str(out_path)},
                    )
            job = {
                "id": job_id,
                "status": "queued",
                "created_at": _now(),
                "started_at": "",
                "finished_at": "",
                "root": str(root_path),
                "out": str(out_path),
                "config": str(config_path) if config_path else "",
                "done": 0,
                "total": 0,
                "current": "",
                "out_dir": str(out_path),
                "report_path": "",
                "error_code": "",
                "error_message": "",
                "cancel_requested": False,
                "counts": {},
                "exit_code": 0,
            }
            self._jobs[job_id] = job
            self._write_job(job)
            self._queue.append(job_id)
            self._ensure_worker()
            self._cond.notify_all()
            return copy.deepcopy(job)

    def get(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise NotFoundError(f"找不到任务：{job_id}", code="unknown_job")
            return copy.deepcopy(job)

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            jobs = sorted(self._jobs.values(), key=lambda job: job.get("created_at", ""), reverse=True)
            return [copy.deepcopy(job) for job in jobs]

    def cancel(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise NotFoundError(f"找不到任务：{job_id}", code="unknown_job")
            status = job.get("status")
            if status in TERMINAL_STATUSES:
                raise ConflictError(f"任务已结束：{status}", code="job_finished")
            job["cancel_requested"] = True
            if status == "queued":
                job["status"] = "cancelled"
                job["finished_at"] = _now()
                job["error_code"] = "cancelled"
                job["error_message"] = "已取消"
                self._write_job(job)
            else:
                event = self._events.get(job_id)
                if event is not None:
                    event.set()
                self._write_job(job)
            return copy.deepcopy(job)

    def _worker_loop(self) -> None:
        while True:
            with self._cond:
                while not self._queue and not self._closing:
                    self._cond.wait(timeout=0.5)
                if self._closing and not self._queue:
                    return
                if not self._queue:
                    continue
                job_id = self._queue.popleft()
                job = self._jobs.get(job_id)
                if job is None or job.get("status") != "queued":
                    continue
                event = threading.Event()
                self._events[job_id] = event
                job["status"] = "running"
                job["started_at"] = _now()
                job["cancel_requested"] = False
                self._write_job(job)
            self._execute(job_id, event)

    def _execute(self, job_id: str, event: threading.Event) -> None:
        with self._lock:
            job = self._jobs[job_id]
            root = Path(job["root"])
            out = Path(job["out"])
            config_path = Path(job["config"]) if job.get("config") else None
        last_write = [0.0]

        def publish(force: bool = False) -> None:
            now = time.monotonic()
            if not force and now - last_write[0] < 0.25:
                return
            last_write[0] = now
            with self._lock:
                job["cancel_requested"] = event.is_set()
                self._write_job(job)

        def progress(done: int, total: int, label: str) -> None:
            with self._lock:
                job["done"] = done
                job["total"] = total
                job["current"] = label
            publish()

        try:
            try:
                cfg = self.config_loader(config_path)
            except ConfigError as exc:
                raise TriageError(f"配置错误：{exc}", code="invalid_config", status=2) from exc
            if event.is_set():
                raise PipelineCancelled("扫描已取消")
            records = self.pipeline(root, cfg, progress=progress, should_cancel=event.is_set)
            if event.is_set():
                raise PipelineCancelled("扫描已取消")
            paths = self.writer(out, records, root, cfg)
            counts = {"keep": 0, "review": 0, "reject": 0}
            for record in records:
                counts[record.verdict] = counts.get(record.verdict, 0) + 1
            with self._lock:
                job["status"] = "done"
                job["finished_at"] = _now()
                job["exit_code"] = 0
                job["total"] = len(records)
                job["done"] = len(records)
                job["current"] = ""
                job["report_path"] = str(paths["json"])
                job["counts"] = counts
                job["cancel_requested"] = False
                publish(force=True)
        except PipelineCancelled:
            with self._lock:
                job["status"] = "cancelled"
                job["finished_at"] = _now()
                job["current"] = ""
                job["error_code"] = "cancelled"
                job["error_message"] = "已取消"
                job["exit_code"] = 130
                publish(force=True)
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                job["status"] = "failed"
                job["finished_at"] = _now()
                job["current"] = ""
                job["error_code"] = getattr(exc, "code", "scan_failed")
                job["error_message"] = str(exc)
                status_code = getattr(exc, "status", 2)
                job["exit_code"] = status_code if 0 < status_code < 125 else 2
                publish(force=True)
        finally:
            with self._lock:
                self._events.pop(job_id, None)
                self._prune_jobs()
                self._cond.notify_all()

    def shutdown(self, timeout: float = 2.0) -> None:
        with self._lock:
            self._closing = True
            for event in self._events.values():
                event.set()
            for job_id in list(self._queue):
                job = self._jobs.get(job_id)
                if job and job.get("status") == "queued":
                    job["status"] = "cancelled"
                    job["finished_at"] = _now()
                    self._write_job(job)
            self._queue.clear()
            self._cond.notify_all()
            worker = self._worker
        if worker is not None and worker.is_alive():
            worker.join(timeout=timeout)
