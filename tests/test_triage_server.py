from __future__ import annotations

import contextlib
import hashlib
import http.client
import json
import threading
from pathlib import Path

from pattern_sieve.triage import TriageStore
from pattern_sieve.triage_server import create_server

from . import fixtures as fx


@contextlib.contextmanager
def running_server(root: Path, token: str = "tok"):
    server = create_server(root, token=token, allow_roots=[root.parent])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def request(server, method, path, body=None, headers=None, auth=True):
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
    headers_out = {k.lower(): v for k, v in resp.getheaders()}
    status = resp.status
    conn.close()
    return status, raw, headers_out


def make_annotation(tmp_path: Path):
    root = tmp_path / "annotation"
    (root / "images").mkdir(parents=True)
    (root / "reports").mkdir()
    rows = ["filename\tlabel\tnote\tsource\tlocation\tsieve_verdict"]
    for i, (name, label) in enumerate([("a.png", "good"), ("b.png", "bad"), ("c.png", ""), ("d.png", "")]):
        fx.save_png(fx.patterned_with_two_colors((64 + 16 * i, 64 + 16 * i)), root / "images" / name)
        rows.append(f"{name}\t{label}\t\tphase1-97\tpattern-sieve/annotation/images/{name}\treview")
    (root / "labels.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    store = TriageStore(root)
    store.migrate_annotation()
    return root, store


def make_triage(tmp_path: Path):
    root = tmp_path / "triage"
    for bucket in ("keep", "review", "reject"):
        (root / bucket).mkdir(parents=True)
    rows = ["filename\tlabel\tnote\tsource\tlocation\tsplit\tsieve_verdict\tsha256"]
    for name, bucket in [("a.png", "review"), ("b.png", "review")]:
        fx.save_png(fx.patterned_with_two_colors((64 + 16 * len(name), 64 + 16 * len(name))), root / bucket / name)
        sha = hashlib.sha256((root / bucket / name).read_bytes()).hexdigest()
        rows.append(f"{name}\t\t\tsrc\t{bucket}/{name}\twork\treview\t{sha}")
    (root / "labels.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    return root, TriageStore(root)


def test_auth_host_headers_and_page(tmp_path: Path):
    root, _ = make_annotation(tmp_path)
    with running_server(root) as server:
        status, raw, _ = request(server, "GET", "/api/state", auth=False)
        assert status == 401
        status, raw, headers = request(server, "GET", "/api/state")
        assert status == 200
        assert "default-src 'self'" in headers["content-security-policy"]
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["referrer-policy"] == "no-referrer"
        status, _, _ = request(server, "GET", "/api/state", headers={"Host": "evil.example"})
        assert status == 403
        status, raw, headers = request(server, "GET", "/?token=tok", auth=False)
        assert status == 303 and headers.get("location") == "/app"
        assert "sieve_session=tok" in headers.get("set-cookie", "")
        status, _, _ = request(server, "GET", "/?token=tok", auth=False)
        assert status == 401
        status, raw, headers = request(server, "GET", "/", auth=False, headers={"Cookie": "sieve_session=tok"})
        assert status == 303 and headers.get("location") == "/app"
        status, raw, headers = request(server, "GET", "/app", auth=False, headers={"Cookie": "sieve_session=tok"})
        assert status == 200 and b"/static/app.js" in raw and b'name="csrf-token"' in raw
        csp = headers.get("content-security-policy", "")
        assert "script-src 'self'" in csp and "nonce-" not in csp
        status, _, _ = request(server, "GET", "/review", auth=False, headers={"Cookie": "sieve_session=tok"})
        assert status == 404
        status, _, _ = request(server, "GET", "/api/state", auth=False, headers={"Cookie": "sieve_session=tok"})
        assert status == 200


def test_items_pagination_filter_search_sort_and_thumb(tmp_path: Path):
    root, _ = make_annotation(tmp_path)
    with running_server(root) as server:
        status, raw, _ = request(server, "GET", "/api/items?page=1&page_size=2")
        payload = json.loads(raw)
        assert status == 200 and len(payload["items"]) == 2 and payload["total"] == 4
        status, raw, _ = request(server, "GET", "/api/items?filter=unlabeled")
        payload = json.loads(raw)
        assert [item["filename"] for item in payload["items"]] == ["c.png", "d.png"]
        status, raw, _ = request(server, "GET", "/api/items?query=d.png")
        assert [item["filename"] for item in json.loads(raw)["items"]] == ["d.png"]
        status, raw, _ = request(server, "GET", "/api/items?sort=-filename")
        assert json.loads(raw)["items"][0]["filename"] == "d.png"
        status, raw, headers = request(server, "GET", "/api/thumb/a.png")
        assert status == 200 and headers["content-type"] == "image/jpeg" and raw[:2] == b"\xff\xd8"
        assert list((root / ".triage-cache" / "thumbs").glob("*.jpg"))
        status, _, _ = request(server, "GET", "/api/thumb/missing.png")
        assert status == 404
        status, _, _ = request(server, "GET", "/api/thumb/..%2Fa.png")
        assert status == 400


def test_action_label_conflict_and_undo(tmp_path: Path):
    root, store = make_annotation(tmp_path)
    with running_server(root) as server:
        base_payload = {"action": "label", "filenames": ["c.png"], "label": "good", "note": "nice"}
        status, raw, _ = request(server, "POST", "/api/action", base_payload, headers={"Origin": "http://evil.example"})
        assert status == 403
        status, raw, _ = request(server, "POST", "/api/action", base_payload, headers={"Content-Type": "text/plain"})
        assert status == 415
        status, raw, _ = request(server, "POST", "/api/action", base_payload)
        assert status == 200 and json.loads(raw)["ok"] is True
        rows = {r["filename"]: r for r in store.load_labels().rows}
        assert rows["c.png"]["label"] == "good" and rows["c.png"]["note"] == "nice"
        revision = json.loads(raw)["result"]["result"]["revision"]
        # stale revision rejected
        (root / "labels.tsv").write_text((root / "labels.tsv").read_text(encoding="utf-8") + "\n", encoding="utf-8")
        status, raw, _ = request(server, "POST", "/api/action", {**base_payload, "revision": revision})
        assert status == 409 and json.loads(raw)["code"] == "external_edit"
        # recovery: reload latest revision then undo through API
        status, raw, _ = request(server, "GET", "/api/state")
        rev = json.loads(raw)["revision"]
        # external edit cleared by rewriting label to good? just test undo of the first committed action
        status, raw, _ = request(server, "POST", "/api/undo", {})
        assert status == 200
        # frozen move rejected
        status, raw, _ = request(server, "POST", "/api/action", {"action": "move", "filenames": ["a.png"], "to": "reject"})
        assert status == 403 and json.loads(raw)["code"] == "read_only"


def test_move_and_undo_on_triage_workspace(tmp_path: Path):
    root, store = make_triage(tmp_path)
    with running_server(root) as server:
        status, raw, _ = request(server, "POST", "/api/action", {"action": "move", "filenames": ["a.png"], "to": "reject"})
        assert status == 200
        assert (root / "reject" / "a.png").is_file() and not (root / "review" / "a.png").exists()
        status, raw, _ = request(server, "POST", "/api/action", {"action": "label_and_move", "filenames": ["b.png"], "label": "bad", "to": "reject"})
        assert status == 200
        rows = {r["filename"]: r for r in store.load_labels().rows}
        assert rows["b.png"]["label"] == "bad" and (root / "reject" / "b.png").is_file()
        status, raw, _ = request(server, "POST", "/api/undo", {})
        assert status == 200
        rows = {r["filename"]: r for r in store.load_labels().rows}
        assert rows["b.png"]["label"] == "" and (root / "review" / "b.png").is_file()


def test_collect_api_preview_commit_undo_and_export_conflicts(tmp_path: Path):
    root, store = make_annotation(tmp_path)
    candidates = tmp_path / "candidates"
    candidates.mkdir()
    images = []
    for i, (name, verdict) in enumerate([("x1.png", "review"), ("x2.png", "reject")]):
        img = [fx.checkerboard, fx.gradient][i](size=(64, 64))
        p = candidates / name
        fx.save_png(img, p)
        images.append({
            "path": str(p), "sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "verdict": verdict,
            "width": 64, "height": 64, "meta": {"prompt_base": f"prompt {i}"},
            "results": [{"dimension": "semantic", "measures": {"aesthetic_score": 3.6, "clip_similarity": 0.21}, "flags": [{"code": "aesthetic_low"}]}],
        })
    report = tmp_path / "report.json"
    report.write_text(json.dumps({"images": images}), encoding="utf-8")
    with running_server(root) as server:
        payload = {"report": str(report), "count": 2, "strategy": "random", "seed": 1}
        status, raw, _ = request(server, "POST", "/api/collect/preview", payload)
        result = json.loads(raw)["result"]
        assert status == 200 and len(result["selected"]) == 2
        payload["yes"] = False
        status, raw, _ = request(server, "POST", "/api/collect/commit", payload)
        assert status == 400 and json.loads(raw)["code"] == "confirmation_required"
        payload["yes"] = True
        status, raw, _ = request(server, "POST", "/api/collect/commit", payload)
        result = json.loads(raw)["result"]
        assert status == 200 and len(result["copied"]) == 2
        batch = result["batch"]
        status, raw, _ = request(server, "POST", "/api/collect/undo", {"batch": batch, "yes": True})
        assert status == 200 and len(json.loads(raw)["result"]["moved"]) == 2
        assert (root / "images" / "a.png").is_file()
        status, raw, headers = request(server, "GET", "/api/labels/export")
        assert status == 200 and headers["content-type"].startswith("text/tab-separated-values")
        status, raw, _ = request(server, "GET", "/api/conflicts")
        assert status == 200 and "conflicts" in json.loads(raw)
