from __future__ import annotations

import copy
import hashlib
import inspect
import json
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .config import ConfigError, load_config
from .errors import ServiceError
from .models import ModelCancelled, ModelError
from .pipeline import PipelineCancelled, run_pipeline
from .report import write_report
from .scan_cache import ScanCache
from .scanner import file_sha256
from .service_apply import ApplyCancelled, ApplyRequest, execute_apply
from .service_models import ModelsFetchRequest, fetch_models_service, validate_mirror
from .service_prompt import PromptReportRequest, run_prompt_report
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
        artifact_registry=None,
        max_jobs: int = 50,
    ):
        self.store = store
        self.allow_roots = [Path(root).resolve() for root in allow_roots]
        self.jobs_dir = store.jobs_dir
        self.pipeline = pipeline
        self.writer = writer
        self.config_loader = config_loader
        self.artifacts = artifact_registry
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
            job.setdefault("schema_version", 1)
            job.setdefault("kind", "scan")
            job.setdefault("progress_unit", "images")
            job.setdefault("artifacts", [])
            job.setdefault("partial", False)
            job.setdefault("exit_code", 0)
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
        self._worker = threading.Thread(target=self._worker_loop, name="sieve-jobs", daemon=True)
        self._worker.start()

    def _base_job(self, job_id: str, kind: str, unit: str) -> dict[str, Any]:
        return {
            "schema_version": 2,
            "id": job_id,
            "kind": kind,
            "status": "queued",
            "created_at": _now(),
            "started_at": "",
            "finished_at": "",
            "done": 0,
            "total": 0,
            "current": "",
            "progress_unit": unit,
            "error_code": "",
            "error_message": "",
            "cancel_requested": False,
            "exit_code": 0,
            "artifacts": [],
            "partial": False,
        }

    def _enqueue(self, job: dict[str, Any]) -> dict[str, Any]:
        self._jobs[job["id"]] = job
        self._write_job(job)
        self._queue.append(job["id"])
        self._ensure_worker()
        self._cond.notify_all()
        return copy.deepcopy(job)

    def _find_idempotent(self, key: str) -> dict[str, Any] | None:
        for existing in self._jobs.values():
            if existing.get("status") in ("queued", "running") and existing.get("idempotency_key") == key:
                result = copy.deepcopy(existing)
                result["idempotent"] = True
                return result
        return None

    def submit_scan(
        self,
        root: Path | str,
        *,
        out: Path | str | None = None,
        config: Path | str | None = None,
        overwrite_out: bool = False,
        only_failed: bool = False,
        quiet: bool = False,
        cache_dir: Path | str | None = None,
        no_cache: bool = False,
        refresh: bool = False,
        cache_max_mb: int = 512,
    ) -> dict[str, Any]:
        root_path = self._resolve_allowed(root, label="扫描目录")
        if not root_path.is_dir():
            raise TriageError(f"扫描目录不存在：{root_path}", code="scan_root_missing")
        config_path: Path | None = None
        config_sha = ""
        if config:
            config_path = self._resolve_allowed(config, label="配置文件")
            if not config_path.is_file():
                raise TriageError(f"配置文件不存在：{config_path}", code="config_missing")
            config_sha = file_sha256(config_path)
        cache_path: Path | None = None
        if cache_dir:
            cache_path = self._resolve_allowed(Path(cache_dir), label="缓存目录")
            if _is_within(cache_path, root_path) or (self.store.frozen and _is_within(cache_path, self.store.root.resolve())):
                raise TriageError(f"缓存目录不能位于扫描源或冻结目录内部：{cache_dir}", code="path_not_allowed", status=403)
        with self._lock:
            if out is None:
                job_id = uuid.uuid4().hex
                out_path = self._validate_out(self._default_out(job_id), root_path)
            else:
                out_path = self._validate_out(self._resolve_allowed(out, label="输出目录"), root_path)
                job_id = uuid.uuid4().hex
            idem_material = {
                "kind": "scan",
                "root": str(root_path),
                "out": str(out_path),
                "config": str(config_path) if config_path else "",
                "config_sha": config_sha,
                "only_failed": bool(only_failed),
                "quiet": bool(quiet),
                "cache_dir": str(cache_path) if cache_path else "",
                "no_cache": bool(no_cache),
                "refresh": bool(refresh),
                "cache_max_mb": int(cache_max_mb),
            }
            idem_key = hashlib.sha256(json.dumps(idem_material, sort_keys=True).encode("utf-8")).hexdigest()
            existing = self._find_idempotent(idem_key)
            if existing is not None:
                return existing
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
            job = self._base_job(job_id, "scan", "images")
            job.update(
                {
                    "root": str(root_path),
                    "out": str(out_path),
                    "config": str(config_path) if config_path else "",
                    "config_sha": config_sha,
                    "only_failed": bool(only_failed),
                    "quiet": bool(quiet),
                    "cache_dir": str(cache_path) if cache_path else "",
                    "no_cache": bool(no_cache),
                    "refresh": bool(refresh),
                    "cache_max_mb": int(cache_max_mb),
                    "out_dir": str(out_path),
                    "report_path": "",
                    "counts": {},
                    "idempotency_key": idem_key,
                }
            )
            return self._enqueue(job)

    def submit_models_fetch(
        self,
        *,
        only: str | None = None,
        mirror: str | None = None,
        model_dir: Path | str | None = None,
        force: bool = False,
        quiet: bool = False,
        confirm: bool = False,
    ) -> dict[str, Any]:
        if not confirm:
            raise ConflictError("模型下载需要确认", code="confirmation_required")
        mirror_norm = validate_mirror(mirror)
        model_path: Path | None = None
        if model_dir:
            model_path = self._resolve_allowed(model_dir, label="模型目录")
        with self._lock:
            idem_material = {
                "kind": "models-fetch",
                "only": only or "",
                "mirror": mirror_norm or "",
                "model_dir": str(model_path) if model_path else "",
                "force": bool(force),
                "quiet": bool(quiet),
            }
            idem_key = hashlib.sha256(json.dumps(idem_material, sort_keys=True).encode("utf-8")).hexdigest()
            existing = self._find_idempotent(idem_key)
            if existing is not None:
                return existing
            job_id = uuid.uuid4().hex
            job = self._base_job(job_id, "models-fetch", "bytes")
            job.update(
                {
                    "only": only or "",
                    "mirror": mirror_norm or "",
                    "model_dir": str(model_path) if model_path else "",
                    "force": bool(force),
                    "quiet": bool(quiet),
                    "results": {},
                    "idempotency_key": idem_key,
                }
            )
            return self._enqueue(job)

    def submit_prompt_report(
        self,
        reports: list[Path | str],
        *,
        labels: Path | str = "annotation/labels.tsv",
        out: Path | str = "sieve-prompt-out",
        min_support: int = 5,
        splits: str | None = None,
    ) -> dict[str, Any]:
        if not reports:
            raise TriageError("至少需要一个 report.json", code="invalid_report")
        report_paths = [self._resolve_allowed(path, label="报告路径") for path in reports]
        for path in report_paths:
            if not path.is_file():
                raise TriageError(f"找不到报告：{path}", code="missing_report")
        labels_path = self._resolve_allowed(labels, label="标签路径")
        if not labels_path.is_file():
            raise TriageError(f"找不到标签文件：{labels_path}", code="missing_labels")
        out_path = self._resolve_allowed(out, label="输出目录")
        if self.store.frozen and not _is_within(out_path, self.store.root) and not any(_is_within(out_path, root) for root in self.allow_roots):
            raise TriageError("输出目录不在允许范围内", code="path_not_allowed", status=403)
        with self._lock:
            report_shas = [file_sha256(path) for path in report_paths]
            labels_sha = file_sha256(labels_path)
            idem_material = {
                "kind": "prompt-report",
                "reports": [str(path) for path in report_paths],
                "report_shas": report_shas,
                "labels": str(labels_path),
                "labels_sha": labels_sha,
                "out": str(out_path),
                "min_support": int(min_support),
                "splits": splits or "",
            }
            idem_key = hashlib.sha256(json.dumps(idem_material, sort_keys=True).encode("utf-8")).hexdigest()
            existing = self._find_idempotent(idem_key)
            if existing is not None:
                return existing
            job_id = uuid.uuid4().hex
            job = self._base_job(job_id, "prompt-report", "tasks")
            job.update(
                {
                    "reports": [str(path) for path in report_paths],
                    "labels": str(labels_path),
                    "out": str(out_path),
                    "min_support": int(min_support),
                    "splits": splits or "",
                    "files": {},
                    "summary": {},
                    "idempotency_key": idem_key,
                }
            )
            return self._enqueue(job)

    def submit_apply(
        self,
        *,
        report: Path | str,
        dest: Path | str,
        verdict: str = "both",
        plan_hash: str | None = None,
        timestamp: str | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        if not confirm:
            raise ConflictError("apply 需要确认", code="confirmation_required")
        if not plan_hash or not timestamp:
            raise TriageError("apply 需要 plan_hash 与 timestamp", code="validation_error")
        report_path = self._resolve_allowed(report, label="报告路径")
        if not report_path.is_file():
            raise TriageError(f"找不到报告：{report_path}", code="missing_report")
        dest_path = self._resolve_allowed(dest, label="搬运目标目录")
        if dest_path.exists() and not dest_path.is_dir():
            raise TriageError(f"目标路径不是目录：{dest_path}", code="invalid_path")
        if self.store.frozen and _is_within(dest_path, self.store.root.resolve()):
            raise TriageError("搬运目标不能在冻结 annotation 目录内", code="path_not_allowed", status=403)
        with self._lock:
            idem_material = {
                "kind": "apply",
                "report": str(report_path),
                "report_sha": file_sha256(report_path),
                "dest": str(dest_path),
                "verdict": verdict,
                "plan_hash": plan_hash,
                "timestamp": timestamp,
            }
            idem_key = hashlib.sha256(json.dumps(idem_material, sort_keys=True).encode("utf-8")).hexdigest()
            existing = self._find_idempotent(idem_key)
            if existing is not None:
                return existing
            job_id = uuid.uuid4().hex
            job = self._base_job(job_id, "apply", "files")
            job.update(
                {
                    "report": str(report_path),
                    "dest": str(dest_path),
                    "verdict": verdict,
                    "plan_hash": plan_hash,
                    "timestamp": timestamp,
                    "mapping": "",
                    "moved": 0,
                    "idempotency_key": idem_key,
                }
            )
            return self._enqueue(job)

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
                job["exit_code"] = 130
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
            kind = job.get("kind", "scan")
            try:
                if kind == "models-fetch":
                    self._execute_models_fetch(job_id, event)
                elif kind == "prompt-report":
                    self._execute_prompt_report(job_id, event)
                elif kind == "apply":
                    self._execute_apply(job_id, event)
                else:
                    self._execute_scan(job_id, event)
            except Exception as exc:  # noqa: BLE001
                self._finish_failed(job_id, exc)
            finally:
                with self._lock:
                    self._events.pop(job_id, None)
                    self._prune_jobs()
                    self._cond.notify_all()

    def _publish(self, job: dict[str, Any], event: threading.Event, last_write: list[float], force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - last_write[0] < 0.25:
            return
        last_write[0] = now
        with self._lock:
            job["cancel_requested"] = event.is_set()
            self._write_job(job)

    def _mark_cancelled(self, job_id: str, event: threading.Event, last_write: list[float]) -> None:
        with self._lock:
            job = self._jobs[job_id]
            job["status"] = "cancelled"
            job["finished_at"] = _now()
            job["current"] = ""
            job["error_code"] = "cancelled"
            job["error_message"] = "已取消"
            job["exit_code"] = 130
            self._publish(job, event, last_write, force=True)

    def _finish_failed(self, job_id: str, exc: Exception) -> None:
        details = getattr(exc, "details", {}) or {}
        artifacts = []
        mapping = details.get("mapping", "") or ""
        partial = bool(details.get("partial", False))
        if partial and mapping and self.artifacts is not None:
            try:
                artifacts = self.artifacts.register_files(
                    [mapping], kind="apply-mapping", job_id=job_id, command="apply", partial=True
                )
            except Exception:  # noqa: BLE001
                artifacts = []
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            job["status"] = "failed"
            job["finished_at"] = _now()
            job["current"] = ""
            job["error_code"] = getattr(exc, "code", "scan_failed")
            job["error_message"] = str(exc)
            status_code = getattr(exc, "exit_code", None) or getattr(exc, "status", 2)
            job["exit_code"] = status_code if isinstance(status_code, int) and 0 < status_code < 125 else 2
            if partial:
                job["partial"] = True
                job["moved"] = details.get("moved", job.get("moved", 0))
                job["mapping"] = mapping
                job["artifacts"] = artifacts
            self._write_job(job)

    def _execute_scan(self, job_id: str, event: threading.Event) -> None:
        with self._lock:
            job = self._jobs[job_id]
            root = Path(job["root"])
            out = Path(job["out"])
            config_path = Path(job["config"]) if job.get("config") else None
            only_failed = bool(job.get("only_failed"))
            cache_dir_value = job.get("cache_dir") or ""
            no_cache = bool(job.get("no_cache"))
            refresh = bool(job.get("refresh"))
            cache_max_mb = int(job.get("cache_max_mb") or 512)
        last_write = [0.0]

        def progress(done: int, total: int, label: str) -> None:
            with self._lock:
                job["done"] = done
                job["total"] = total
                job["current"] = label
            self._publish(job, event, last_write)

        try:
            try:
                cfg = self.config_loader(config_path)
            except ConfigError as exc:
                raise TriageError(f"配置错误：{exc}", code="invalid_config", status=2) from exc
            if event.is_set():
                raise PipelineCancelled("扫描已取消")
            scan_cache = ScanCache(
                cfg,
                enabled=not no_cache,
                refresh=refresh,
                cache_dir=Path(cache_dir_value) if cache_dir_value else None,
                max_bytes=max(0, cache_max_mb) * 1024 * 1024,
            )
            pipeline_kwargs: dict[str, Any] = {"progress": progress, "should_cancel": event.is_set}
            try:
                if "cache" in inspect.signature(self.pipeline).parameters:
                    pipeline_kwargs["cache"] = scan_cache
            except (TypeError, ValueError):
                pass
            try:
                records = self.pipeline(root, cfg, **pipeline_kwargs)
            finally:
                try:
                    scan_cache.cleanup_if_due()
                except OSError:
                    pass
            if event.is_set():
                raise PipelineCancelled("扫描已取消")
            report_records = [record for record in records if record.verdict != "keep"] if only_failed else records
            paths = self.writer(out, report_records, root, cfg)
            counts = {"keep": 0, "review": 0, "reject": 0}
            for record in records:
                counts[record.verdict] = counts.get(record.verdict, 0) + 1
            artifacts = []
            if self.artifacts is not None:
                artifacts = self.artifacts.register_files(
                    [paths["json"], paths["tsv"], paths["html"], paths.get("duplicates", paths["html"])],
                    kind="scan-report",
                    job_id=job_id,
                    command="scan",
                )
            with self._lock:
                job["status"] = "done"
                job["finished_at"] = _now()
                job["exit_code"] = 0
                job["total"] = len(records)
                job["done"] = len(records)
                job["current"] = ""
                job["report_path"] = str(paths["json"])
                job["counts"] = counts
                job["artifacts"] = artifacts
                job["cancel_requested"] = False
                self._publish(job, event, last_write, force=True)
        except (PipelineCancelled, ModelCancelled):
            self._mark_cancelled(job_id, event, last_write)

    def _execute_models_fetch(self, job_id: str, event: threading.Event) -> None:
        with self._lock:
            job = self._jobs[job_id]
            params = {
                "only": job.get("only") or None,
                "mirror": job.get("mirror") or None,
                "model_dir": Path(job["model_dir"]) if job.get("model_dir") else None,
                "force": bool(job.get("force")),
                "quiet": True,
            }
        last_write = [0.0]

        def progress(done: int, total: int, label: str) -> None:
            with self._lock:
                job["done"] = done
                job["total"] = total
                job["current"] = label
            self._publish(job, event, last_write)

        try:
            if event.is_set():
                raise ModelCancelled("模型下载已取消")
            request = ModelsFetchRequest(**params)
            result = fetch_models_service(
                request,
                progress=progress,
                should_cancel=event.is_set,
                allow_roots=self.allow_roots,
                confirm=True,
                require_confirm=False,
            )
            if event.is_set():
                raise ModelCancelled("模型下载已取消")
            with self._lock:
                job["status"] = "done"
                job["finished_at"] = _now()
                job["exit_code"] = 0
                job["results"] = result["results"]
                job["done"] = job.get("total") or job.get("done") or 0
                job["current"] = ""
                self._publish(job, event, last_write, force=True)
        except (ModelCancelled, PipelineCancelled):
            self._mark_cancelled(job_id, event, last_write)

    def _execute_prompt_report(self, job_id: str, event: threading.Event) -> None:
        with self._lock:
            job = self._jobs[job_id]
            reports = [Path(item) for item in job.get("reports", [])]
            labels = Path(job.get("labels", ""))
            out = Path(job.get("out", ""))
            min_support = int(job.get("min_support", 5))
            splits = job.get("splits") or None
        last_write = [0.0]
        try:
            if event.is_set():
                raise PipelineCancelled("分析已取消")
            with self._lock:
                job["total"] = max(1, len(reports))
                job["done"] = 0
                job["current"] = "分析中"
            self._publish(job, event, last_write, force=True)
            def report_progress(done: int, total: int, label: str) -> None:
                with self._lock:
                    job["done"] = done
                    job["total"] = total
                    job["current"] = label
                self._publish(job, event, last_write)

            request = PromptReportRequest(
                reports=reports,
                labels=labels,
                out=out,
                min_support=min_support,
                splits=splits,
            )
            result = run_prompt_report(
                request,
                allow_roots=self.allow_roots,
                artifacts=self.artifacts,
                register_artifacts=True,
                job_id=job_id,
                progress=report_progress,
                should_cancel=event.is_set,
            )
            if event.is_set():
                raise PipelineCancelled("分析已取消")
            with self._lock:
                job["status"] = "done"
                job["finished_at"] = _now()
                job["exit_code"] = result.get("exit_code", 0)
                job["done"] = job["total"]
                job["total"] = job["total"]
                job["current"] = ""
                job["files"] = result.get("files", {})
                job["summary"] = result.get("summary", {})
                job["artifacts"] = result.get("artifacts", [])
                job["report"] = {
                    "baseline": result.get("baseline", {}),
                    "summary": result.get("summary", {}),
                }
                self._publish(job, event, last_write, force=True)
        except PipelineCancelled:
            self._mark_cancelled(job_id, event, last_write)

    def _execute_apply(self, job_id: str, event: threading.Event) -> None:
        with self._lock:
            job = self._jobs[job_id]
            request = ApplyRequest(
                report=Path(job["report"]),
                dest=Path(job["dest"]),
                verdict=job.get("verdict", "both"),
                yes=True,
                plan_hash=job.get("plan_hash"),
                timestamp=job.get("timestamp"),
            )
        last_write = [0.0]

        def progress(done: int, total: int, label: str) -> None:
            with self._lock:
                job["done"] = done
                job["total"] = total
                job["current"] = label
            self._publish(job, event, last_write)

        forbidden = [self.store.images_dir] if self.store.frozen else None
        try:
            result = execute_apply(
                request,
                allow_roots=self.allow_roots,
                forbidden_roots=forbidden,
                artifacts=self.artifacts,
                register_artifacts=True,
                job_id=job_id,
                progress=progress,
                should_cancel=event.is_set,
            )
            with self._lock:
                job["status"] = "done"
                job["finished_at"] = _now()
                job["exit_code"] = 0
                job["mapping"] = result.get("mapping") or ""
                job["moved"] = result.get("moved", 0)
                job["skipped"] = result.get("skipped", [])
                job["artifacts"] = result.get("artifacts", [])
                job["partial"] = bool(result.get("partial", False))
                job["current"] = ""
                self._publish(job, event, last_write, force=True)
        except ApplyCancelled as exc:
            artifacts = []
            if exc.partial_mapping and self.artifacts is not None:
                artifacts = self.artifacts.register_files(
                    [exc.partial_mapping],
                    kind="apply-mapping",
                    job_id=job_id,
                    command="apply",
                    partial=True,
                )
            with self._lock:
                job["status"] = "cancelled"
                job["finished_at"] = _now()
                job["current"] = ""
                job["error_code"] = "cancelled"
                job["error_message"] = "已取消"
                job["exit_code"] = 130
                job["partial"] = exc.moved > 0
                job["moved"] = exc.moved
                job["mapping"] = exc.partial_mapping
                job["artifacts"] = artifacts
                self._publish(job, event, last_write, force=True)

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
                    job["exit_code"] = 130
                    self._write_job(job)
            self._queue.clear()
            self._cond.notify_all()
            worker = self._worker
        if worker is not None and worker.is_alive():
            worker.join(timeout=timeout)
