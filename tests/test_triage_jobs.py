from __future__ import annotations

import http.client
import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from pattern_sieve.pipeline import PipelineCancelled, run_pipeline
from pattern_sieve.triage import ConflictError, TriageError, TriageStore
from pattern_sieve.triage_jobs import JobManager
from pattern_sieve.triage_server import create_server

from . import fixtures as fx


def make_annotation(tmp_path: Path):
    root = tmp_path / "annotation"
    (root / "images").mkdir(parents=True)
    (root / "reports").mkdir()
    lines = ["filename\tlabel\tnote\tsource\tlocation\tsieve_verdict"]
    for index, name in enumerate(["a.png", "b.png"]):
        fx.save_png(fx.patterned_with_two_colors((64 + 16 * index, 64 + 16 * index)), root / "images" / name)
        lines.append(f"{name}\t\t\tphase1-97\tpattern-sieve/annotation/images/{name}\treview")
    (root / "labels.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    store = TriageStore(root)
    store.migrate_annotation()
    return root, store


def wait_terminal(manager: JobManager, job_id: str, timeout: float = 5.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = manager.get(job_id)
        if job["status"] in ("done", "failed", "cancelled", "interrupted"):
            return job
        time.sleep(0.01)
    raise AssertionError(f"job did not finish: {manager.get(job_id)}")


def fake_components(release: threading.Event, started: threading.Event, calls: list):
    def pipeline(root, cfg, progress=None, should_cancel=None):
        calls.append(str(root))
        started.set()
        if progress:
            progress(0, 3, "")
        for index in range(3):
            if should_cancel and should_cancel():
                raise PipelineCancelled("cancelled")
            release.wait(timeout=5)
            if should_cancel and should_cancel():
                raise PipelineCancelled("cancelled")
            if progress:
                progress(index + 1, 3, f"img{index}.png")
        return [SimpleNamespace(verdict="keep"), SimpleNamespace(verdict="review"), SimpleNamespace(verdict="reject")]

    def writer(out, records, root, cfg):
        out = Path(out)
        out.mkdir(parents=True, exist_ok=True)
        report = out / "report.json"
        report.write_text(json.dumps({"images": []}), encoding="utf-8")
        return {"json": report, "tsv": out / "report.tsv", "html": out / "review.html"}

    return pipeline, writer


def test_job_lifecycle_progress_idempotent_persistence(tmp_path: Path):
    root, store = make_annotation(tmp_path)
    allowed = tmp_path / "allowed"
    scan = allowed / "scan"
    scan.mkdir(parents=True)
    out = allowed / "out1"
    release = threading.Event()
    release.set()
    started = threading.Event()
    calls: list[str] = []
    pipeline, writer = fake_components(release, started, calls)
    manager = JobManager(store, [allowed], pipeline=pipeline, writer=writer, config_loader=lambda path: {"cfg": str(path)})
    try:
        job = manager.submit_scan(scan, out=out)
        assert job["status"] in ("queued", "running")
        assert started.wait(timeout=3)
        again = manager.submit_scan(scan, out=out)
        if again.get("idempotent"):
            assert again["id"] == job["id"]
        done = wait_terminal(manager, job["id"])
        assert done["status"] == "done"
        assert done["done"] == 3 and done["total"] == 3
        assert done["report_path"] == str(out / "report.json")
        assert done["counts"] == {"keep": 1, "review": 1, "reject": 1}
        persisted = json.loads((store.jobs_dir / f"{job['id']}.json").read_text(encoding="utf-8"))
        assert persisted["status"] == "done" and persisted["report_path"] == done["report_path"]
        assert len(manager.list_jobs()) >= 1
    finally:
        manager.shutdown()


def test_job_queue_cancel_and_restart_interrupted(tmp_path: Path):
    root, store = make_annotation(tmp_path)
    allowed = tmp_path / "allowed"
    scan = allowed / "scan"
    scan.mkdir(parents=True)
    first_out = allowed / "first"
    second_out = allowed / "second"
    release = threading.Event()
    started = threading.Event()
    calls: list[str] = []
    pipeline, writer = fake_components(release, started, calls)
    manager = JobManager(store, [allowed], pipeline=pipeline, writer=writer, config_loader=lambda path: {})
    try:
        first = manager.submit_scan(scan, out=first_out)
        assert started.wait(timeout=3)
        second = manager.submit_scan(scan, out=second_out)
        assert second["status"] == "queued"
        cancelled = manager.cancel(second["id"])
        assert cancelled["status"] == "cancelled"
        release.set()
        done = wait_terminal(manager, first["id"])
        assert done["status"] == "done"
        assert len(calls) == 1
        assert manager.get(second["id"])["status"] == "cancelled"
        with pytest.raises(ConflictError):
            manager.cancel(second["id"])
    finally:
        manager.shutdown()

    # Running job cancellation
    release2 = threading.Event()
    started2 = threading.Event()
    calls2: list[str] = []
    pipeline2, writer2 = fake_components(release2, started2, calls2)
    manager2 = JobManager(store, [allowed], pipeline=pipeline2, writer=writer2, config_loader=lambda path: {})
    try:
        running = manager2.submit_scan(scan, out=allowed / "third")
        assert started2.wait(timeout=3)
        manager2.cancel(running["id"])
        release2.set()
        result = wait_terminal(manager2, running["id"])
        assert result["status"] == "cancelled"
        assert result["error_code"] == "cancelled"
    finally:
        manager2.shutdown()

    # Restart marks stale running jobs interrupted
    stale = {
        "id": "stale0001",
        "status": "running",
        "created_at": "2026-01-01T00:00:00Z",
        "root": str(scan),
        "out": str(allowed / "stale"),
        "config": "",
    }
    store.jobs_dir.mkdir(parents=True, exist_ok=True)
    (store.jobs_dir / "stale0001.json").write_text(json.dumps(stale), encoding="utf-8")
    manager3 = JobManager(store, [allowed], pipeline=pipeline, writer=writer, config_loader=lambda path: {})
    try:
        interrupted = manager3.get("stale0001")
        assert interrupted["status"] == "interrupted"
        assert interrupted["error_code"] == "interrupted"
    finally:
        manager3.shutdown()


def test_job_path_validation(tmp_path: Path):
    root, store = make_annotation(tmp_path)
    allowed = tmp_path / "allowed"
    scan = allowed / "scan"
    scan.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    config = allowed / "cfg.toml"
    config.write_text("[layout]\n", encoding="utf-8")
    bad_config = outside / "cfg.toml"
    bad_config.write_text("[layout]\n", encoding="utf-8")
    manager = JobManager(store, [allowed, root], config_loader=lambda path: {})
    try:
        with pytest.raises(TriageError) as info:
            manager.submit_scan(outside, out=allowed / "x")
        assert info.value.status == 403
        with pytest.raises(TriageError) as info:
            manager.submit_scan(scan, out=scan / "inside")
        assert info.value.status == 403 and info.value.code == "path_not_allowed"
        with pytest.raises(TriageError) as info:
            manager.submit_scan(scan, out=root / "out-inside-annotation")
        assert info.value.status == 403 and info.value.code == "path_not_allowed"
        with pytest.raises(TriageError) as info:
            manager.submit_scan(scan, out=allowed / "ok", config=bad_config)
        assert info.value.status == 403
        with pytest.raises(TriageError):
            manager.submit_scan(allowed / "missing", out=allowed / "ok2")
        # default out resolves under allowed root
        release = threading.Event()
        release.set()
        started = threading.Event()
        calls: list[str] = []
        pipeline, writer = fake_components(release, started, calls)
        manager.pipeline = pipeline
        manager.writer = writer
        job = manager.submit_scan(scan, config=config)
        assert Path(job["out"]).is_relative_to(allowed.resolve())
        wait_terminal(manager, job["id"])
    finally:
        manager.shutdown()


def test_job_manager_prunes_old_jobs(tmp_path: Path):
    root, store = make_annotation(tmp_path)
    store.jobs_dir.mkdir(parents=True, exist_ok=True)
    for index in range(4):
        job = {
            "id": f"old{index}",
            "status": "done",
            "created_at": f"2026-01-0{index + 1}T00:00:00Z",
            "root": str(tmp_path),
            "out": str(tmp_path / f"out{index}"),
            "config": "",
        }
        (store.jobs_dir / f"old{index}.json").write_text(json.dumps(job), encoding="utf-8")
    manager = JobManager(store, [tmp_path], max_jobs=2)
    try:
        jobs = manager.list_jobs()
        assert len(jobs) == 2
        assert {job["id"] for job in jobs} == {"old2", "old3"}
    finally:
        manager.shutdown()


def test_jobs_http_api(tmp_path: Path):
    root, store = make_annotation(tmp_path)
    allowed = tmp_path / "allowed"
    scan = allowed / "scan"
    scan.mkdir(parents=True)
    out = allowed / "api-out"
    release = threading.Event()
    release.set()
    started = threading.Event()
    calls: list[str] = []
    pipeline, writer = fake_components(release, started, calls)
    server = create_server(root, token="tok", allow_roots=[allowed, root])
    server.jobs.pipeline = pipeline
    server.jobs.writer = writer
    server.jobs.config_loader = lambda path: {}
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def req(method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=10)
        headers = {"Authorization": "Bearer tok"}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=headers)
        resp = conn.getresponse()
        raw = resp.read()
        status = resp.status
        conn.close()
        return status, json.loads(raw) if raw else {}

    try:
        status, payload = req("POST", "/api/jobs/scan", {"root": str(scan), "out": str(out)})
        assert status == 200
        job_id = payload["job"]["id"]
        deadline = time.monotonic() + 5
        job = {}
        while time.monotonic() < deadline:
            status, payload = req("GET", f"/api/jobs/{job_id}")
            assert status == 200
            job = payload["job"]
            if job["status"] in ("done", "failed", "cancelled"):
                break
            time.sleep(0.01)
        assert job["status"] == "done" and job["report_path"] == str(out / "report.json")
        status, payload = req("GET", "/api/jobs")
        assert status == 200 and any(item["id"] == job_id for item in payload["jobs"])
        status, payload = req("POST", "/api/jobs/scan", {"root": str(tmp_path / "outside")})
        assert status == 403
        status, payload = req("POST", f"/api/jobs/{job_id}/cancel", {})
        assert status == 409 and payload["code"] == "job_finished"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_pipeline_cancellation_hook(tmp_path: Path):
    scan = tmp_path / "scan"
    scan.mkdir()
    fx.save_png(fx.solid(), scan / "a.png")
    with pytest.raises(PipelineCancelled):
        run_pipeline(scan, {}, should_cancel=lambda: True)
