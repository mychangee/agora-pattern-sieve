from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pattern_sieve.triage import TriageStore
from pattern_sieve.triage_server import create_server

from . import fixtures as fx
from .test_t13_api import req, start_server, stop_server


def test_sort_workspace_select_move_undo_and_annotation_guard(tmp_path: Path):
    root, _ = fx_annotation(tmp_path)
    src = tmp_path / "arbitrary-source"
    src.mkdir()
    a = fx.save_png(fx.solid(color=(30, 70, 110), size=(64, 64)), src / "a.png")
    b = fx.save_png(fx.patterned_with_two_colors((64, 64)), src / "b.png")
    server, thread = start_server(root, [tmp_path])
    try:
        status, raw, _ = req(server, "GET", "/api/sort/workspace")
        assert status == 200 and json.loads(raw)["configured"] is False
        status, raw, _ = req(server, "POST", "/api/sort/workspace", {"path": str(root)})
        assert status == 409 and json.loads(raw)["code"] == "sort_workspace_annotation"
        status, raw, _ = req(server, "POST", "/api/sort/workspace", {"path": str(src)})
        assert status == 200 and json.loads(raw)["configured"] is True
        assert (src / "labels.tsv").is_file()
        status, raw, _ = req(server, "GET", "/api/sort/state")
        state = json.loads(raw)
        assert status == 200 and state["total"] == 2 and state["frozen"] is False
        status, raw, _ = req(server, "GET", "/api/sort/items")
        items = json.loads(raw)["items"]
        assert status == 200 and {item["filename"] for item in items} == {"a.png", "b.png"}
        assert all(item["thumb_url"].startswith("/api/sort/thumb/") for item in items)
        status, raw, _ = req(server, "POST", "/api/sort/action", {"action": "move", "filenames": ["a.png"], "to": "reject", "revision": state["revision"]})
        assert status == 200
        assert (src / "reject" / "a.png").is_file() and not a.exists()
        assert (src / "labels.tsv").is_file()
        status, raw, _ = req(server, "GET", "/api/sort/items?filters=bucket:reject")
        assert status == 200 and [item["filename"] for item in json.loads(raw)["items"]] == ["a.png"]
        status, raw, _ = req(server, "POST", "/api/sort/undo", {})
        assert status == 200 and a.is_file() and not (src / "reject" / "a.png").exists()
        assert (src / "b.png").is_file()
    finally:
        stop_server(server, thread)


def test_sort_workspace_existing_triage_and_server_sort_root(tmp_path: Path):
    root, _ = fx_annotation(tmp_path)
    triage = tmp_path / "triage-sort"
    for bucket in ("keep", "review", "reject"):
        (triage / bucket).mkdir(parents=True)
    img = fx.save_png(fx.solid(color=(20, 20, 20), size=(64, 64)), triage / "review" / "x.png")
    sha = hashlib.sha256(img.read_bytes()).hexdigest()
    (triage / "labels.tsv").write_text(
        "filename\tlabel\tnote\tsource\tlocation\tsplit\tsieve_verdict\tsha256\n"
        f"x.png\t\t\tsrc\treview/x.png\twork\treview\t{sha}\n",
        encoding="utf-8",
    )
    server = create_server(root, token="tok", allow_roots=[tmp_path], sort_root=triage)
    import http.client
    import threading

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=10)
        conn.request("GET", "/api/sort/workspace", headers={"Authorization": "Bearer tok"})
        resp = conn.getresponse()
        payload = json.loads(resp.read())
        conn.close()
        assert resp.status == 200 and payload["configured"] is True and payload["root"] == str(triage.resolve())
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def fx_annotation(tmp_path: Path):
    root = tmp_path / "annotation"
    (root / "images").mkdir(parents=True)
    img = fx.save_png(fx.solid(), root / "images" / "a.png")
    sha = hashlib.sha256(img.read_bytes()).hexdigest()
    (root / "labels.tsv").write_text(
        "filename\tlabel\tnote\tsource\tlocation\tsplit\tsieve_verdict\tsha256\n"
        f"a.png\tgood\t\tsrc\timages/a.png\tbaseline\tkeep\t{sha}\n",
        encoding="utf-8",
    )
    TriageStore(root).migrate_annotation()
    return root, TriageStore(root)
