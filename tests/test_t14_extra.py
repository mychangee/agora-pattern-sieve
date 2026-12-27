from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pattern_sieve.dimensions.duplicates import build_duplicate_clusters
from pattern_sieve.model import DimensionResult, ImageRecord, PromptMeta, PromptFields
from pattern_sieve.report import write_report, build_report
from pattern_sieve.config import load_config
from pattern_sieve.service_doctor import DoctorRequest, run_doctor
import numpy as np

from . import fixtures as fx


def _record(path: Path, rel: str, sha: str, *, zsig=None, bits: int = 1):
    record = ImageRecord(path=path, rel_path=Path(rel), sha256=sha, meta=PromptMeta(prompt_base=None, prompt_full=None, prompt_source="none", fields=PromptFields()))
    result = DimensionResult(dimension="duplicates")
    result.artifacts = {
        "dhash_bits": bits,
        "dhash_hex": f"{bits:016x}",
        "zsig": np.zeros(16) if zsig is None else zsig,
        "mean_rgb": np.array([1.0, 1.0, 1.0]),
    }
    result.measures = {"dhash_value": 0.0}
    record.results.append(result)
    return record


def test_duplicate_clusters_builder_and_report_outputs(tmp_path: Path):
    a = fx.save_png(fx.solid(), tmp_path / "a.png")
    b = fx.save_png(fx.solid(), tmp_path / "b.png")
    records = [_record(a, "a.png", "same-sha"), _record(b, "b.png", "same-sha")]
    clusters = build_duplicate_clusters(records, {"dhash_max": 10, "color_delta_max": 10.0, "zmad_max": 0.15})
    assert len(clusters) == 1
    cluster = clusters[0]
    assert cluster["exact"] is True and cluster["members"] == ["a.png", "b.png"]
    assert cluster["representative"] in ("a.png", "b.png")
    assert cluster["cluster_id"].startswith("dup-")
    out = tmp_path / "out"
    paths = write_report(out, records, tmp_path, load_config())
    assert paths["duplicates"].is_file()
    payload = json.loads(paths["json"].read_text(encoding="utf-8"))
    assert payload["duplicate_clusters"] == clusters
    tsv = paths["duplicates"].read_text(encoding="utf-8").splitlines()
    assert tsv[0] == "cluster_id\texact\trepresentative\tmembers\tedges_json"
    assert len(tsv) == 2


def test_doctor_checks_and_exit_codes(tmp_path: Path):
    root = tmp_path / "workspace"
    root.mkdir()
    result = run_doctor(DoctorRequest(root=root, strict=False))
    names = {item["name"] for item in result["checks"]}
    assert {"python", "config", "disk", "models", "annotation"} <= names
    assert result["status"] in ("ok", "warn", "error")
    assert result["exit_code"] in (0, 1)
    # strict makes warnings non-zero
    warning = run_doctor(DoctorRequest(root=root, strict=True))
    if any(item["status"] == "warn" for item in warning["checks"]):
        assert warning["exit_code"] == 1


def test_facets_image_duplicates_and_doctor_http(tmp_path: Path):
    import http.client
    import threading
    from pattern_sieve.triage import TriageStore
    from pattern_sieve.triage_server import create_server

    root = tmp_path / "annotation"
    (root / "images").mkdir(parents=True)
    img = fx.save_png(fx.solid(), root / "images" / "a.png")
    sha = hashlib.sha256(img.read_bytes()).hexdigest()
    (root / "labels.tsv").write_text(
        "filename\tlabel\tnote\tsource\tlocation\tsplit\tsieve_verdict\tsha256\n"
        f"a.png\tgood\t\tsrc\timages/a.png\tpool\tkeep\t{sha}\n",
        encoding="utf-8",
    )
    TriageStore(root).migrate_annotation()
    (root / "report.json").write_text(json.dumps({"duplicate_clusters": [{"cluster_id": "dup-x", "exact": True, "representative": "a.png", "members": ["a.png"], "edges": []}]}), encoding="utf-8")
    server = create_server(root, token="tok", allow_roots=[tmp_path])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        def get(path):
            conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=10)
            conn.request("GET", path, headers={"Authorization": "Bearer tok"})
            resp = conn.getresponse()
            body = resp.read()
            status = resp.status
            ctype = resp.getheader("Content-Type") or ""
            conn.close()
            return status, body, ctype

        status, body, _ = get("/api/facets")
        facets = json.loads(body)
        assert status == 200 and facets["sources"] == ["src"] and facets["splits"] == ["pool"]
        status, body, _ = get("/api/duplicates")
        assert status == 200 and json.loads(body)["clusters"][0]["cluster_id"] == "dup-x"
        status, body, ctype = get("/api/image/a.png")
        assert status == 200 and body == img.read_bytes() and ctype == "image/png"
        status, _, _ = get("/api/image/..%2Fsecret.png")
        assert status in (400, 404)
        status, body, _ = get("/api/doctor")
        assert status == 200 and json.loads(body)["ok"] is True
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
