from __future__ import annotations

import hashlib
import http.client
import json
import threading
import time
from pathlib import Path

import pytest

from pattern_sieve.triage import TriageStore
from pattern_sieve.triage_server import create_server
from pattern_sieve.web import ROUTES

from . import fixtures as fx


def make_annotation(tmp_path: Path):
    root = tmp_path / "annotation"
    (root / "images").mkdir(parents=True)
    (root / "reports").mkdir()
    rows = ["filename\tlabel\tnote\tsource\tlocation\tsieve_verdict"]
    images = []
    for index, (name, label, verdict) in enumerate(
        [("a.png", "good", "keep"), ("b.png", "bad", "reject"), ("c.png", "review", "review")]
    ):
        path = root / "images" / name
        fx.save_png(fx.patterned_with_two_colors((64 + 16 * index, 64 + 16 * index)), path)
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        rows.append(f"{name}\t{label}\t\tphase1-97\tpattern-sieve/annotation/images/{name}\t{verdict}")
        images.append(
            {
                "path": str(path),
                "rel_path": name,
                "sha256": sha,
                "verdict": verdict,
                "meta": {"prompt_full": f"flat print, sparse layout, {name}", "prompt_base": None, "fields": {}},
                "results": [{"dimension": "layout", "measures": {"edge_density": 2.0}, "flags": []}],
            }
        )
    (root / "labels.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    TriageStore(root).migrate_annotation()
    report = tmp_path / "report.json"
    report.write_text(json.dumps({"schema_version": 1, "images": images}, ensure_ascii=False), encoding="utf-8")
    return root, report


def start_server(root: Path, allow_roots: list[Path], token: str = "tok"):
    server = create_server(root, token=token, allow_roots=allow_roots)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def stop_server(server, thread):
    server.shutdown()
    server.server_close()
    thread.join(timeout=2)


def req(server, method, path, body=None, headers=None, auth=True, raw_body=None):
    conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=20)
    hdrs = dict(headers or {})
    if auth:
        hdrs.setdefault("Authorization", "Bearer " + server.token)
    data = raw_body
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    conn.request(method, path, body=data, headers=hdrs)
    resp = conn.getresponse()
    raw = resp.read()
    result = resp.status, raw, {k.lower(): v for k, v in resp.getheaders()}
    conn.close()
    return result


def test_app_shell_static_bootstrap_and_auth(tmp_path: Path):
    root, _ = make_annotation(tmp_path)
    server, thread = start_server(root, [tmp_path])
    try:
        status, _, _ = req(server, "GET", "/app", auth=False)
        assert status == 401
        status, _, headers = req(server, "GET", "/app?token=tok", auth=False)
        assert status == 303 and headers["location"] == "/app"
        assert "sieve_session=tok" in headers["set-cookie"]
        status, _, headers = req(server, "GET", "/", auth=False, headers={"Cookie": "sieve_session=tok"})
        assert status == 303 and headers["location"] == "/app"
        status, _, _ = req(server, "GET", "/review", auth=False, headers={"Cookie": "sieve_session=tok"})
        assert status == 404
        status, _, _ = req(server, "GET", "/review?token=tok", auth=False)
        assert status == 401
        status, _, _ = req(server, "GET", "/legacy", auth=False, headers={"Cookie": "sieve_session=tok"})
        assert status == 404
        status, _, _ = req(server, "GET", "/static/legacy-workbench.html", auth=False, headers={"Cookie": "sieve_session=tok"})
        assert status == 404
        status, _, _ = req(server, "GET", "/static/workbench.html", auth=False, headers={"Cookie": "sieve_session=tok"})
        assert status == 404
        status, raw, headers = req(server, "GET", "/app", auth=False, headers={"Cookie": "sieve_session=tok"})
        assert status == 200
        assert b'name="csrf-token"' in raw and b'/static/app.js' in raw
        csp = headers["content-security-policy"]
        assert "script-src 'self'" in csp and "style-src 'self'" in csp
        assert "unsafe-inline" not in csp
        status, raw, headers = req(server, "GET", "/static/app.js", auth=False, headers={"Cookie": "sieve_session=tok"})
        assert status == 200 and b"registerRoute" in raw
        assert headers["content-type"].startswith("text/javascript")
        status, raw, headers = req(server, "GET", "/static/pages/review-core.js", auth=False, headers={"Cookie": "sieve_session=tok"})
        assert status == 200 and b"mountReviewCore" in raw
        assert headers["content-type"].startswith("text/javascript")
        status, raw, _ = req(server, "GET", "/static/pages/sort.js", auth=False, headers={"Cookie": "sieve_session=tok"})
        assert status == 200 and b"mountReviewCore" in raw
        status, raw, _ = req(server, "GET", "/static/workbench.css", auth=False, headers={"Cookie": "sieve_session=tok"})
        assert status == 200 and b".workbench" in raw
        status, _, _ = req(server, "GET", "/static/review-workbench.css", auth=False, headers={"Cookie": "sieve_session=tok"})
        assert status == 404
        status, _, _ = req(server, "GET", "/static/pages/review-workbench.js", auth=False, headers={"Cookie": "sieve_session=tok"})
        assert status == 404
        status, _, _ = req(server, "GET", "/static/workbench.js", auth=False, headers={"Cookie": "sieve_session=tok"})
        assert status == 404
        status, _, _ = req(server, "GET", "/static/app.js", auth=False)
        assert status == 401
        status, _, _ = req(server, "GET", "/static/..%2F..%2F__init__.py")
        assert status == 404
        status, _, _ = req(server, "GET", "/api/about", auth=False)
        assert status == 401
    finally:
        stop_server(server, thread)


def test_about_config_preview_models_and_actions(tmp_path: Path):
    root, _ = make_annotation(tmp_path)
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    server, thread = start_server(root, [tmp_path])
    try:
        status, raw, _ = req(server, "GET", "/api/about")
        about = json.loads(raw)
        assert status == 200 and about["ok"] is True
        assert about["version"] and about["config_hash"] and about["allowed_roots"]
        assert isinstance(about["commands"], list) and any(item["command"] == "scan" for item in about["commands"])
        status, raw, _ = req(server, "POST", "/api/config/preview", {"config_text": "[semantic]\nenabled = true\n"})
        payload = json.loads(raw)
        assert status == 200 and payload["config_hash"] and payload["config"]["semantic"]["enabled"] is True
        status, raw, _ = req(server, "POST", "/api/config/preview", {"config_text": "[bad]\nx=1"})
        assert status == 400 and json.loads(raw)["code"] == "invalid_config"
        status, raw, _ = req(server, "POST", "/api/scan/config-preview", {"config": "/etc/hosts"})
        assert status == 403 and json.loads(raw)["code"] == "path_not_allowed"
        status, raw, _ = req(server, "POST", "/api/models/list", {"only": "clip_vit_b32_quantized", "model_dir": str(models_dir)})
        listing = json.loads(raw)
        assert status == 200 and listing["models"] and all(row["status"] == "missing" for row in listing["models"])
        status, raw, _ = req(server, "POST", "/api/models/verify", {"only": "clip_vit_b32_quantized", "model_dir": str(models_dir)})
        verify = json.loads(raw)
        assert status == 200 and verify["exit_code"] == 1 and verify["errors"]
        status, raw, _ = req(server, "POST", "/api/jobs/models-fetch", {"confirm": True, "mirror": "http://169.254.169.254/x"})
        assert status == 400 and json.loads(raw)["code"] == "invalid_request"
        status, raw, _ = req(server, "GET", "/api/actions?limit=5")
        assert status == 200 and json.loads(raw)["actions"] == []
    finally:
        stop_server(server, thread)


def test_apply_api_plan_hash_confirm_artifact_and_drift(tmp_path: Path):
    root, _annotation_report = make_annotation(tmp_path)
    src = tmp_path / "apply-src"
    src.mkdir()
    apply_images = []
    for index, verdict in enumerate(["reject", "review"]):
        path = src / f"move-{index}.png"
        fx.save_png(fx.solid(color=(20 + index * 50, 60, 90), size=(64, 64)), path)
        apply_images.append(
            {
                "path": str(path),
                "rel_path": path.name,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "verdict": verdict,
                "meta": {},
                "results": [],
            }
        )
    report = tmp_path / "apply-report.json"
    report.write_text(json.dumps({"schema_version": 1, "images": apply_images}), encoding="utf-8")
    dest = tmp_path / "dest"
    server, thread = start_server(root, [tmp_path])
    try:
        status, raw, _ = req(server, "POST", "/api/apply/preview", {"report": str(report), "dest": str(dest), "verdict": "both"})
        preview = json.loads(raw)
        assert status == 200 and preview["dry_run"] is True and len(preview["moves"]) == 2
        assert preview["plan_hash"] and preview["timestamp"]
        status, raw, _ = req(
            server,
            "POST",
            "/api/apply/commit",
            {"report": str(report), "dest": str(dest), "verdict": "both", "plan_hash": preview["plan_hash"], "timestamp": preview["timestamp"]},
        )
        assert status == 409 and json.loads(raw)["code"] == "confirmation_required"
        status, raw, _ = req(
            server,
            "POST",
            "/api/apply/commit",
            {"report": str(report), "dest": str(dest), "verdict": "both", "yes": True},
        )
        assert status == 400 and json.loads(raw)["code"] == "validation_error"
        status, raw, _ = req(
            server,
            "POST",
            "/api/apply/commit",
            {"report": str(report), "dest": str(dest), "verdict": "both", "yes": True, "plan_hash": preview["plan_hash"], "timestamp": preview["timestamp"]},
        )
        committed = json.loads(raw)
        assert status == 200 and committed["moved"] == 2 and committed["artifacts"]
        artifact = committed["artifacts"][0]
        url = f"/api/artifacts/{artifact['id']}/{artifact['name']}"
        status, data, headers = req(server, "GET", url)
        assert status == 200 and data and "attachment" in headers["content-disposition"]
        Path(artifact["path"]).unlink()
        status, raw, _ = req(server, "GET", url)
        assert status == 410 and json.loads(raw)["code"] == "artifact_missing"
        # drift
        report.write_text(report.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        dest2 = tmp_path / "dest2"
        status, raw, _ = req(server, "POST", "/api/apply/preview", {"report": str(report), "dest": str(dest2), "verdict": "both"})
        preview2 = json.loads(raw)
        report.write_text(report.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        status, raw, _ = req(
            server,
            "POST",
            "/api/apply/commit",
            {"report": str(report), "dest": str(dest2), "verdict": "both", "yes": True, "plan_hash": preview2["plan_hash"], "timestamp": preview2["timestamp"]},
        )
        assert status == 409 and json.loads(raw)["code"] == "plan_drift"
    finally:
        stop_server(server, thread)


def test_prompt_job_variants_compare_and_triage_endpoints(tmp_path: Path):
    root, report = make_annotation(tmp_path)
    server, thread = start_server(root, [tmp_path])
    try:
        out = tmp_path / "prompt-out"
        status, raw, _ = req(
            server,
            "POST",
            "/api/jobs/prompt-report",
            {"reports": [str(report)], "labels": str(root / "labels.tsv"), "out": str(out), "min_support": 1},
        )
        job = json.loads(raw)["job"]
        assert status == 200 and job["kind"] == "prompt-report"
        deadline = time.monotonic() + 15
        current = job
        while time.monotonic() < deadline:
            status, raw, _ = req(server, "GET", f"/api/jobs/{job['id']}")
            current = json.loads(raw)["job"]
            if current["status"] in ("done", "failed", "cancelled"):
                break
            time.sleep(0.02)
        assert current["status"] == "done", current
        assert (out / "prompt-report.json").is_file() and len(current["artifacts"]) == 3
        variants_out = tmp_path / "variants"
        status, raw, _ = req(
            server,
            "POST",
            "/api/prompt/variants",
            {"prompt_report": str(out / "prompt-report.json"), "out": str(variants_out), "base_prompt": "flat print, no shadow"},
        )
        variants = json.loads(raw)
        assert status == 200 and variants["written"] >= 2 and variants["artifacts"]
        status, raw, _ = req(
            server,
            "POST",
            "/api/prompt/compare",
            {"before": str(report), "after": str(report), "out": str(tmp_path / "compare-out")},
        )
        assert status == 200 and json.loads(raw)["result"]["reports"]["before"]["total"] == 3
        # T12 endpoints
        status, raw, _ = req(server, "POST", "/api/triage/export-labels", {"bom": True})
        exported = json.loads(raw)
        assert status == 200 and exported["text"].startswith("\ufeff")
        out_labels = tmp_path / "exported.tsv"
        status, raw, _ = req(server, "POST", "/api/triage/export-labels", {"out": str(out_labels)})
        assert status == 200 and out_labels.is_file()
        status, raw, _ = req(server, "POST", "/api/triage/migrate-annotation", {"yes": False})
        assert status == 200 and json.loads(raw)["rows"] == 3
        status, raw, _ = req(server, "POST", "/api/triage/export-validation", {"name": "v1", "yes": False})
        preview = json.loads(raw)
        assert status == 200 and preview["dry_run"] is True
        status, raw, _ = req(server, "POST", "/api/triage/export-validation", {"name": "v1", "yes": True})
        assert status == 200 and (root / "versions" / "v1" / "labels.tsv").is_file()
        status, raw, _ = req(server, "POST", "/api/triage/verify-validation", {"version_dir": str(root / "versions" / "v1")})
        assert status == 200 and json.loads(raw)["ok"] is True
    finally:
        stop_server(server, thread)


def test_route_metadata_auth_csrf_and_dangerous_confirm(tmp_path: Path):
    root, _ = make_annotation(tmp_path)
    server, thread = start_server(root, [tmp_path])
    try:
        for entry in ROUTES:
            path = entry.pattern.replace("{artifact_id}", "x").replace("{rest}", "x")
            status, _, _ = req(server, entry.method, path, body={} if entry.method == "POST" else None, auth=False)
            assert status == 401, f"{entry.method} {entry.pattern} expected 401 got {status}"
            status, _, _ = req(server, entry.method, path, body={} if entry.method == "POST" else None, headers={"Host": "evil.example"})
            assert status == 403, f"{entry.method} {entry.pattern} bad host"
            if entry.method == "POST":
                status, raw, _ = req(server, "POST", path, body={}, auth=False, headers={"Cookie": "sieve_session=tok", "Content-Type": "application/json"})
                assert status == 403 and json.loads(raw)["code"] == "bad_csrf", f"{entry.method} {entry.pattern} csrf"
                if entry.confirm_field:
                    status, raw, _ = req(server, "POST", path, body={})
                    assert status == 409 and json.loads(raw)["code"] == "confirmation_required", f"{entry.method} {entry.pattern} confirm"
    finally:
        stop_server(server, thread)


def test_apply_job_api_and_operations_log(tmp_path: Path):
    root, _ = make_annotation(tmp_path)
    src = tmp_path / "apply-src"
    src.mkdir()
    images = []
    for index, verdict in enumerate(["reject", "review"]):
        path = src / f"move-{index}.png"
        fx.save_png(fx.solid(color=(30 + index * 40, 60, 90), size=(64, 64)), path)
        images.append(
            {
                "path": str(path),
                "rel_path": path.name,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "verdict": verdict,
                "meta": {},
                "results": [],
            }
        )
    report = tmp_path / "apply-report.json"
    report.write_text(json.dumps({"schema_version": 1, "images": images}), encoding="utf-8")
    dest = tmp_path / "dest-job"
    server, thread = start_server(root, [tmp_path])
    try:
        status, raw, _ = req(server, "POST", "/api/apply/preview", {"report": str(report), "dest": str(dest), "verdict": "both"})
        preview = json.loads(raw)
        status, raw, _ = req(
            server,
            "POST",
            "/api/jobs/apply",
            {"report": str(report), "dest": str(dest), "verdict": "both", "yes": True, "plan_hash": preview["plan_hash"], "timestamp": preview["timestamp"]},
        )
        job = json.loads(raw)["job"]
        assert status == 200 and job["kind"] == "apply" and job["progress_unit"] == "files"
        deadline = time.monotonic() + 10
        current = job
        while time.monotonic() < deadline:
            status, raw, _ = req(server, "GET", f"/api/jobs/{job['id']}")
            current = json.loads(raw)["job"]
            if current["status"] in ("done", "failed", "cancelled"):
                break
            time.sleep(0.02)
        assert current["status"] == "done" and current["moved"] == 2 and current["artifacts"]
        assert not (src / "move-0.png").exists()
        ops = root / "meta" / "operations.jsonl"
        assert ops.is_file()
        entries = [json.loads(line) for line in ops.read_text(encoding="utf-8").splitlines()]
        assert any(item["kind"] == "apply-job" for item in entries)
        assert all("token" not in json.dumps(item["params"]) for item in entries)
    finally:
        stop_server(server, thread)
