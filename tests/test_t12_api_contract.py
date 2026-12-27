from __future__ import annotations

import hashlib
import http.client
import json
import threading
from pathlib import Path

from pattern_sieve.triage import TriageStore
from pattern_sieve.triage_server import create_server

from . import fixtures as fx


def _setup(tmp_path: Path):
    root = tmp_path / "annotation"
    (root / "images").mkdir(parents=True)
    (root / "reports").mkdir()
    lines = ["filename\tlabel\tnote\tsource\tlocation\tsieve_verdict"]
    for index, name in enumerate(["a.png", "b.png"]):
        fx.save_png(fx.patterned_with_two_colors((64 + 16 * index, 64 + 16 * index)), root / "images" / name)
        lines.append(f"{name}\t\t\tphase1-97\tpattern-sieve/annotation/images/{name}\treview")
    (root / "labels.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    TriageStore(root).migrate_annotation()
    return root


def _req(server, method, path, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=15)
    headers = {"Authorization": "Bearer " + server.token}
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


def test_t12_core_api_response_contracts(tmp_path: Path):
    root = _setup(tmp_path)
    server = create_server(root, token="tok", allow_roots=[tmp_path])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        status, state = _req(server, "GET", "/api/state")
        assert status == 200
        assert set(state) == {"ok", "root", "frozen", "revision", "counts", "total", "conflicts"}
        status, items = _req(server, "GET", "/api/items?page=1&page_size=10")
        assert status == 200
        assert set(items) == {"ok", "items", "total", "page", "page_size", "revision"}
        item = items["items"][0]
        assert {"filename", "label", "note", "source", "location", "split", "sieve_verdict", "sha256", "bucket", "missing", "flags", "measures", "prompt", "meta", "conflicts", "thumb_url"} <= set(item)
        status, listing = _req(server, "GET", "/api/fs/list?path=" + str(root))
        assert status == 200
        assert set(listing) == {"ok", "root", "path", "parent", "roots", "entries", "truncated"}
        status, conflict_payload = _req(server, "GET", "/api/conflicts?show_ignored=0")
        assert status == 200 and set(conflict_payload) == {"ok", "conflicts"}
        status, action = _req(server, "POST", "/api/action", {"action": "label", "filenames": ["a.png"], "label": "good", "note": "ok", "revision": state["revision"]})
        assert status == 200
        assert set(action) == {"ok", "result"}
        assert action["result"]["type"] == "label" and action["result"]["status"] == "committed"
        status, undo = _req(server, "POST", "/api/undo", {})
        assert status == 200 and undo["ok"] is True
        status, errors = _req(server, "POST", "/api/action", {"action": "label", "filenames": ["missing.png"], "label": "good"})
        assert status == 404 and errors["code"] == "unknown_file"
        assert {"ok", "code", "message", "exit_code"} <= set(errors)
        status, scan = _req(server, "POST", "/api/jobs/scan", {"root": str(root / "images"), "out": str(tmp_path / "scan-out")})
        assert status == 200
        assert set(scan) == {"ok", "job"}
        assert {"id", "status", "kind", "schema_version", "progress_unit", "artifacts", "partial", "exit_code"} <= set(scan["job"])
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
