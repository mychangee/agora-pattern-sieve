from __future__ import annotations

import http.client
import json
import os
import threading
import time
import urllib.parse
from pathlib import Path
from types import SimpleNamespace

import pytest

from pattern_sieve.triage import ConflictError, TriageError, TriageStore
from pattern_sieve.triage_jobs import JobManager
from pattern_sieve.triage_server import create_server

from . import fixtures as fx


def make_annotation(tmp_path: Path, root_name: str = "annotation"):
    root = tmp_path / root_name
    (root / "images").mkdir(parents=True)
    (root / "reports").mkdir()
    lines = ["filename\tlabel\tnote\tsource\tlocation\tsieve_verdict"]
    fx.save_png(fx.solid(size=(64, 64)), root / "images" / "a.png")
    lines.append("a.png\t\t\tphase1-97\tpattern-sieve/annotation/images/a.png\treview")
    (root / "labels.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    store = TriageStore(root)
    store.migrate_annotation()
    return root, store


def start_server(root: Path, allow_roots: list[Path], token: str = "tok"):
    server = create_server(root, token=token, allow_roots=allow_roots)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def stop_server(server, thread):
    server.shutdown()
    server.server_close()
    thread.join(timeout=2)


def req(server, method, path, body=None, headers=None, auth=True):
    conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=10)
    hdrs = dict(headers or {})
    if auth:
        hdrs.setdefault("Authorization", "Bearer " + server.token)
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    conn.request(method, path, body=data, headers=hdrs)
    resp = conn.getresponse()
    raw = resp.read()
    status = resp.status
    out = {k.lower(): v for k, v in resp.getheaders()}
    conn.close()
    payload = json.loads(raw) if raw else {}
    return status, payload, out, raw


def test_fs_list_auth_queries_listing_and_hidden(tmp_path: Path):
    root, _ = make_annotation(tmp_path)
    allowed = tmp_path / "allowed"
    for name in ("a_dir", "dir2", "dir10", "Z dir", ".secret"):
        (allowed / name).mkdir(parents=True)
    (allowed / "b.JSON").write_text("{}", encoding="utf-8")
    (allowed / "a.toml").write_text("", encoding="utf-8")
    (allowed / "c.txt").write_text("", encoding="utf-8")
    (allowed / ".hidden.json").write_text("{}", encoding="utf-8")
    server, thread = start_server(root, [allowed])
    try:
        status, _, _, _ = req(server, "GET", "/api/fs/list", auth=False)
        assert status == 401
        status, payload, _, _ = req(server, "GET", "/api/fs/list", headers={"Host": "127.0.0.1:9"})
        assert status == 403 and payload["code"] == "bad_host"
        status, payload, _, _ = req(server, "GET", "/api/fs/list?mode=any")
        assert status == 400 and payload["code"] == "invalid_query"
        status, payload, _, _ = req(server, "GET", "/api/fs/list?hidden=maybe")
        assert status == 400 and payload["code"] == "invalid_query"

        status, payload, headers, _ = req(server, "GET", "/api/fs/list")
        assert status == 200
        assert payload["root"] == str(allowed.resolve())
        assert payload["path"] == str(allowed.resolve())
        assert payload["parent"] is None
        assert payload["roots"] == [str(allowed.resolve())]
        names = [item["name"] for item in payload["entries"]]
        assert names == ["a_dir", "dir2", "dir10", "Z dir"]
        assert all(item["type"] == "dir" for item in payload["entries"])
        assert payload["truncated"] is False
        assert headers["x-content-type-options"] == "nosniff"

        status, payload, _, _ = req(server, "GET", "/api/fs/list?hidden=1")
        assert ".secret" in [item["name"] for item in payload["entries"]]
        status, payload, _, _ = req(server, "GET", "/api/fs/list?mode=file&ext=JSON")
        file_names = [item["name"] for item in payload["entries"] if item["type"] == "file"]
        assert file_names == ["b.JSON"]
        assert any(item["type"] == "dir" for item in payload["entries"])
        status, payload, _, _ = req(server, "GET", "/api/fs/list?mode=file")
        file_names = {item["name"] for item in payload["entries"] if item["type"] == "file"}
        assert {"b.JSON", "a.toml", "c.txt"} <= file_names
        status, payload, _, _ = req(server, "GET", "/api/fs/list?mode=file&ext=toml&hidden=1&path=" + urllib.parse.quote(str(allowed)))
        file_names = [item["name"] for item in payload["entries"] if item["type"] == "file"]
        assert file_names == ["a.toml"]

        status, payload, _, _ = req(server, "GET", "/api/fs/list?path=" + urllib.parse.quote(str(allowed / "a.toml")))
        assert status == 400 and payload["code"] == "not_a_directory"
        status, payload, _, _ = req(server, "GET", "/api/fs/list?path=" + urllib.parse.quote(str(allowed / "missing")))
        assert status == 404 and payload["code"] == "dir_not_found"
        assert "entries" not in payload
    finally:
        stop_server(server, thread)


def test_fs_list_boundaries_nested_roots_symlinks_and_unreadable(tmp_path: Path):
    root, _ = make_annotation(tmp_path)
    outer = tmp_path / "outer"
    inner = outer / "inner"
    sub = inner / "sub"
    other = outer / "other"
    outside = tmp_path / "outside"
    real = outer / "real"
    for directory in (inner, sub, other, outside, real):
        directory.mkdir(parents=True)
    (outer / "escape").symlink_to(outside)
    (outer / "link").symlink_to(real)
    (outer / "图 目录").mkdir()
    (outer / "case").mkdir()
    (outer / "Case").mkdir()
    server, thread = start_server(root, [outer, inner])
    try:
        status, payload, _, _ = req(server, "GET", "/api/fs/list?path=" + urllib.parse.quote(str(inner)))
        assert status == 200
        assert payload["root"] == str(inner.resolve())
        assert payload["path"] == str(inner.resolve())
        assert payload["parent"] is None
        assert set(payload["roots"]) == {str(outer.resolve()), str(inner.resolve())}
        status, payload, _, _ = req(server, "GET", "/api/fs/list?path=" + urllib.parse.quote(str(sub)))
        assert payload["root"] == str(inner.resolve())
        assert payload["parent"] == str(inner.resolve())
        status, payload, _, _ = req(server, "GET", "/api/fs/list?path=" + urllib.parse.quote(str(other)))
        assert payload["root"] == str(outer.resolve())
        assert payload["parent"] == str(outer.resolve())
        status, payload, _, _ = req(server, "GET", "/api/fs/list?path=" + urllib.parse.quote(str(outer)))
        assert payload["parent"] is None

        status, payload, _, _ = req(server, "GET", "/api/fs/list?path=" + urllib.parse.quote(str(outside)))
        assert status == 403 and payload["code"] == "path_not_allowed"
        traversal = str(outer) + "/../outside"
        status, payload, _, _ = req(server, "GET", "/api/fs/list?path=" + urllib.parse.quote(traversal))
        assert status == 403 and payload["code"] == "path_not_allowed"
        status, payload, _, _ = req(server, "GET", "/api/fs/list?path=" + urllib.parse.quote(str(outer / "escape")))
        assert status == 403 and payload["code"] == "path_not_allowed"

        status, payload, _, _ = req(server, "GET", "/api/fs/list?path=" + urllib.parse.quote(str(outer)))
        names = {item["name"]: item for item in payload["entries"]}
        assert "escape" not in names
        assert names["link"]["path"] == str(real.resolve())
        assert names["link"]["type"] == "dir"
        assert {"图 目录", "case", "Case"} <= set(names)
        status, payload, _, _ = req(server, "GET", "/api/fs/list?path=" + urllib.parse.quote(str(outer / "图 目录")))
        assert status == 200 and payload["path"] == str((outer / "图 目录").resolve())

        locked = outer / "locked"
        locked.mkdir()
        if os.geteuid() != 0:
            locked.chmod(0o000)
            try:
                status, payload, _, _ = req(server, "GET", "/api/fs/list?path=" + urllib.parse.quote(str(locked)))
                assert status == 403 and payload["code"] == "unreadable_dir"
            finally:
                locked.chmod(0o755)
    finally:
        stop_server(server, thread)


def test_fs_list_truncation(tmp_path: Path, monkeypatch):
    import pattern_sieve.triage_server as server_module

    root, _ = make_annotation(tmp_path)
    allowed = tmp_path / "allowed"
    for index in range(1, 6):
        (allowed / f"dir{index:02d}").mkdir(parents=True)
    monkeypatch.setattr(server_module, "MAX_FS_ENTRIES", 3)
    server, thread = start_server(root, [allowed])
    try:
        status, payload, _, _ = req(server, "GET", "/api/fs/list")
        assert status == 200 and payload["truncated"] is True
        assert [item["name"] for item in payload["entries"]] == ["dir01", "dir02", "dir03"]
    finally:
        stop_server(server, thread)


def fake_job_components():
    def pipeline(root, cfg, progress=None, should_cancel=None):
        if progress:
            progress(1, 1, "a.png")
        return [SimpleNamespace(verdict="keep")]

    def writer(out, records, root, cfg):
        out = Path(out)
        out.mkdir(parents=True, exist_ok=True)
        report = out / "report.json"
        report.write_text("{}", encoding="utf-8")
        return {"json": report, "tsv": out / "report.tsv", "html": out / "review.html"}

    return pipeline, writer


def test_scan_out_not_empty_guard_direct_and_api(tmp_path: Path):
    root, store = make_annotation(tmp_path)
    allowed = tmp_path / "allowed"
    scan = allowed / "scan"
    scan.mkdir(parents=True)
    occupied = allowed / "occupied"
    occupied.mkdir()
    (occupied / "old.txt").write_text("keep", encoding="utf-8")
    pipeline, writer = fake_job_components()
    manager = JobManager(store, [allowed, root], pipeline=pipeline, writer=writer, config_loader=lambda path: {})
    try:
        with pytest.raises(ConflictError) as info:
            manager.submit_scan(scan, out=occupied)
        assert info.value.code == "out_not_empty"
        job = manager.submit_scan(scan, out=occupied, overwrite_out=True)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            current = manager.get(job["id"])
            if current["status"] in ("done", "failed", "cancelled"):
                break
            time.sleep(0.01)
        assert manager.get(job["id"])["status"] == "done"
        assert (occupied / "old.txt").read_text(encoding="utf-8") == "keep"
        file_out = allowed / "not-a-dir"
        file_out.write_text("x", encoding="utf-8")
        with pytest.raises(ConflictError) as info:
            manager.submit_scan(scan, out=file_out)
        assert info.value.code == "out_not_directory"
    finally:
        manager.shutdown()

    server, thread = start_server(root, [allowed, root])
    server.jobs.pipeline = pipeline
    server.jobs.writer = writer
    server.jobs.config_loader = lambda path: {}
    try:
        status, payload, _, _ = req(server, "POST", "/api/jobs/scan", {"root": str(scan), "out": str(occupied)})
        assert status == 409 and payload["code"] == "out_not_empty"
        status, payload, _, _ = req(server, "POST", "/api/jobs/scan", {"root": str(scan), "out": str(occupied), "overwrite_out": True})
        assert status == 200
        job_id = payload["job"]["id"]
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            status, payload, _, _ = req(server, "GET", f"/api/jobs/{job_id}")
            if payload["job"]["status"] in ("done", "failed", "cancelled"):
                break
            time.sleep(0.01)
        assert payload["job"]["status"] == "done"
    finally:
        stop_server(server, thread)


def test_page_has_picker_fields_and_dialog():
    static = Path(__file__).resolve().parents[1] / "src" / "pattern_sieve" / "static"
    html = (static / "index.html").read_text(encoding="utf-8")
    picker = (static / "picker.js").read_text(encoding="utf-8")
    scan = (static / "pages" / "scan.js").read_text(encoding="utf-8")
    collect = (static / "pages" / "collect.js").read_text(encoding="utf-8")
    assert 'id="picker-dialog"' in html
    assert 'id="picker-list"' in html
    assert 'id="picker-crumbs"' in html
    assert 'id="picker-truncated"' in html
    assert 'id="picker-hint"' in html
    assert "sievePicker:" in picker
    assert 'data-pick="scan-out"' in scan and 'data-pick-clear="scan-out"' in scan
    assert 'id="scan-config"' in scan and 'id="scan-root"' in scan
    assert 'data-pick="col-report"' in collect and 'data-pick-clear="col-report"' in collect
    for name in ("workbench.html", "workbench.js", "legacy-workbench.html", "review-workbench.css"):
        assert not (static / name).exists()
    assert (static / "workbench.css").is_file()
    assert ".workbench" in (static / "workbench.css").read_text(encoding="utf-8")
    review = (static / "pages" / "review-core.js").read_text(encoding="utf-8")
    assert "mountReviewCore" in review
    assert not (static / "review-workbench.css").exists()
    assert not (static / "pages" / "review-workbench.js").exists()
