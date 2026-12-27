from __future__ import annotations

import concurrent.futures
import csv
import hashlib
import http.client
import json
import shutil
import threading
import time
from pathlib import Path

import pytest

from pattern_sieve.triage import (
    ConflictError,
    NotFoundError,
    ReadOnlyError,
    TriageError,
    TriageStore,
    export_validation,
    import_report_to_triage,
    import_source_buckets,
    verify_validation_version,
)
from pattern_sieve.triage_server import _make_thumb, create_server

from . import fixtures as fx


def make_annotation(tmp_path: Path, entries):
    root = tmp_path / "annotation"
    (root / "images").mkdir(parents=True)
    (root / "reports").mkdir()
    lines = ["filename\tlabel\tnote\tsource\tlocation\tsieve_verdict"]
    patterns = [fx.patterned_with_two_colors, fx.checkerboard, fx.gradient, fx.sparse_motif, fx.dense_texture]
    for index, (name, label, note) in enumerate(entries):
        image = patterns[index % len(patterns)](size=(64, 64)) if index % len(patterns) != 3 else fx.sparse_motif()
        fx.save_png(image, root / "images" / name)
        lines.append(f"{name}\t{label}\t{note}\tphase1-97\tpattern-sieve/annotation/images/{name}\treview")
    (root / "labels.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    store = TriageStore(root)
    store.migrate_annotation()
    return root, store


def make_triage(tmp_path: Path, entries):
    root = tmp_path / "triage"
    for bucket in ("keep", "review", "reject"):
        (root / bucket).mkdir(parents=True, exist_ok=True)
    rows = ["filename\tlabel\tnote\tsource\tlocation\tsplit\tsieve_verdict\tsha256"]
    patterns = [fx.patterned_with_two_colors, fx.checkerboard, fx.gradient, fx.sparse_motif, fx.dense_texture]
    for index, (name, bucket, label) in enumerate(entries):
        image = patterns[index % len(patterns)](size=(64, 64)) if index % len(patterns) != 3 else fx.sparse_motif()
        fx.save_png(image, root / bucket / name)
        sha = hashlib.sha256((root / bucket / name).read_bytes()).hexdigest()
        rows.append(f"{name}\t{label}\t\tsrc\t{bucket}/{name}\twork\t{bucket}\t{sha}")
    (root / "labels.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    return root, TriageStore(root)


def test_concurrent_label_same_revision_only_one_wins(tmp_path: Path):
    root, store = make_annotation(tmp_path, [("a.png", "", ""), ("b.png", "", "")])
    revision = store.load_labels().revision
    barrier = threading.Barrier(2)

    def worker(label: str) -> str:
        local = TriageStore(root)
        barrier.wait(timeout=5)
        try:
            local.label_items(["a.png"], label, expected_revision=revision)
            return "ok:" + label
        except ConflictError as exc:
            return "conflict:" + exc.code

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, ["good", "bad"]))
    assert sum(1 for item in results if item.startswith("ok:")) == 1
    assert sum(1 for item in results if item == "conflict:external_edit") == 1
    row = next(r for r in store.load_labels().rows if r["filename"] == "a.png")
    assert row["label"] in ("good", "bad")


def test_double_undo_and_nothing_to_undo(tmp_path: Path):
    root, store = make_annotation(tmp_path, [("a.png", "", "")])
    store.label_items(["a.png"], "good")
    store.undo_last()
    with pytest.raises(TriageError) as info:
        store.undo_last()
    assert info.value.code == "nothing_to_undo"
    assert info.value.status == 400


def test_backup_retention(tmp_path: Path):
    root, store = make_annotation(tmp_path, [("a.png", "", "")])
    store.max_backups = 3
    for label in ("good", "bad", "review", "good", "bad"):
        store.label_items(["a.png"], label)
    backups = list((root / "meta" / "backups").glob("labels-*.tsv"))
    assert len(backups) == 3


def test_thumb_cache_eviction(tmp_path: Path):
    root, _ = make_annotation(tmp_path, [("a.png", "", "")])
    images = []
    for index, pattern in enumerate([fx.checkerboard, fx.gradient, fx.patterned_with_two_colors]):
        path = tmp_path / f"img{index}.png"
        fx.save_png(pattern(size=(64, 64)), path)
        images.append(path)
    cache_dir = root / ".triage-cache" / "thumbs"
    first = _make_thumb(images[0], cache_dir, "k0")
    max_bytes = len(first) * 2 + 100
    _make_thumb(images[1], cache_dir, "k1", max_cache_bytes=max_bytes)
    _make_thumb(images[2], cache_dir, "k2", max_cache_bytes=max_bytes)
    files = list(cache_dir.glob("*.jpg"))
    assert len(files) <= 3
    total = sum(path.stat().st_size for path in files)
    assert total <= max_bytes


def _server(tmp_path: Path, root: Path, allow_roots=None, token="tok"):
    return create_server(root, token=token, allow_roots=allow_roots or [root.parent])


def _req(server, method, path, body=None, headers=None, auth=True, raw_body=None):
    conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=10)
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
    headers_out = {k.lower(): v for k, v in resp.getheaders()}
    status = resp.status
    conn.close()
    return status, raw, headers_out


def test_server_origin_csrf_bootstrap_csp_and_limits(tmp_path: Path):
    root, store = make_annotation(tmp_path, [("a.png", "good", ""), ("b.png", "", "")])
    server = _server(tmp_path, root)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        status, _, _ = _req(server, "POST", "/api/undo", {}, headers={"Origin": "http://127.0.0.1:9"})
        assert status == 403
        status, _, _ = _req(server, "GET", "/api/state", headers={"Host": "127.0.0.1:9"})
        assert status == 403
        status, _, _ = _req(
            server,
            "POST",
            "/api/action",
            {"action": "label", "filenames": ["b.png"], "label": "good", "revision": store.load_labels().revision},
            auth=False,
            headers={"Cookie": "sieve_session=tok"},
        )
        assert status == 403
        status, raw, _ = _req(
            server,
            "POST",
            "/api/action",
            {"action": "label", "filenames": ["b.png"], "label": "good", "revision": store.load_labels().revision},
            auth=False,
            headers={"Cookie": "sieve_session=tok", "X-CSRF-Token": "tok"},
        )
        assert status == 200
        status, _, _ = _req(server, "POST", "/api/action", raw_body=b"{not json", headers={"Content-Type": "application/json"})
        assert status == 400
        import socket

        sock = socket.create_connection(("127.0.0.1", server.port), timeout=10)
        sock.sendall(
            (
                "POST /api/action HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{server.port}\r\n"
                "Authorization: Bearer tok\r\n"
                "Content-Type: application/json\r\n"
                f"Content-Length: {2 * 1024 * 1024 + 10}\r\n\r\n"
            ).encode("ascii")
        )
        response = sock.recv(4096)
        sock.close()
        assert b" 413 " in response.split(b"\r\n", 1)[0]
        server.bootstrap_expires = time.monotonic() - 1
        status, _, _ = _req(server, "GET", "/?token=tok", auth=False)
        assert status == 401
        cookie = "sieve_session=tok"
        status, _, headers = _req(server, "GET", "/", auth=False, headers={"Cookie": cookie})
        assert status == 303 and headers["location"] == "/app"
        status, raw, headers = _req(server, "GET", "/app", auth=False, headers={"Cookie": cookie})
        assert status == 200
        csp = headers["content-security-policy"]
        assert "script-src 'self'" in csp and "unsafe-inline" not in csp.split("script-src")[1]
        assert b"/static/app.js" in raw
        status, raw, headers = _req(server, "GET", "/static/pages/review-core.js", auth=False, headers={"Cookie": cookie})
        assert status == 200 and b"mountReviewCore" in raw
        assert "unsafe-inline" not in headers["content-security-policy"].split("script-src")[1]
        status, raw, _ = _req(server, "GET", "/static/pages/sort.js", auth=False, headers={"Cookie": cookie})
        assert status == 200 and "批量移动".encode("utf-8") in raw or "triage move".encode("utf-8") in raw
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_collect_allow_root_symlink_and_report_size(tmp_path: Path):
    root, store = make_annotation(tmp_path, [("a.png", "good", "")])
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    candidate = outside / "c.png"
    fx.save_png(fx.checkerboard(size=(64, 64)), candidate)
    report = allowed / "report.json"
    report.write_text(
        json.dumps(
            {
                "images": [
                    {
                        "path": str(candidate),
                        "sha256": hashlib.sha256(candidate.read_bytes()).hexdigest(),
                        "verdict": "review",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    server = _server(tmp_path, root, allow_roots=[root, allowed])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        payload = {"report": str(outside / "report.json"), "count": 1}
        status, raw, _ = _req(server, "POST", "/api/collect/preview", payload)
        assert status == 403
        status, raw, _ = _req(server, "POST", "/api/collect/preview", {"report": str(report), "count": 1})
        assert status == 403
        link = allowed / "link.json"
        link.symlink_to(outside / "report.json")
        status, raw, _ = _req(server, "POST", "/api/collect/preview", {"report": str(link), "count": 1})
        assert status == 403
        inside_report = allowed / "inside.json"
        payload_inside = json.loads(report.read_text(encoding="utf-8"))
        payload_inside["images"][0]["path"] = str(root / "images" / "a.png")
        inside_report.write_text(json.dumps(payload_inside), encoding="utf-8")
        status, raw, _ = _req(server, "POST", "/api/collect/preview", {"report": str(inside_report), "count": 1})
        assert status == 403 and json.loads(raw)["code"] == "path_not_allowed"
        ok_candidate = allowed / "ok.png"
        fx.save_png(fx.gradient(size=(64, 64)), ok_candidate)
        payload_inside["images"][0]["path"] = str(ok_candidate)
        payload_inside["images"][0]["sha256"] = hashlib.sha256(ok_candidate.read_bytes()).hexdigest()
        inside_report.write_text(json.dumps(payload_inside), encoding="utf-8")
        status, raw, _ = _req(server, "POST", "/api/collect/preview", {"report": str(inside_report), "count": 1})
        assert status == 200
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_import_source_buckets_encoding_mapping_dedup_and_undo(tmp_path: Path):
    workdir = tmp_path / "triage-absorb"
    for bucket in ("review", "reject"):
        (workdir / bucket).mkdir(parents=True)
    existing = workdir / "review" / "a.png"
    fx.save_png(fx.solid(color=(10, 20, 30), size=(64, 64)), existing)
    existing_sha = hashlib.sha256(existing.read_bytes()).hexdigest()
    (workdir / "labels.tsv").write_text(
        "filename\tlabel\tnote\tsource\tlocation\tsplit\tsieve_verdict\tsha256\n"
        f"a.png\t\t\tsrc\treview/a.png\twork\treview\t{existing_sha}\n",
        encoding="utf-8",
    )
    old = tmp_path / "待筛选_20261226_010000"
    (old / "review").mkdir(parents=True)
    (old / "reject").mkdir(parents=True)
    fx.save_png(fx.checkerboard(size=(64, 64)), old / "review" / "a.png")
    fx.save_png(fx.gradient(size=(64, 64)), old / "review" / "b.png")
    fx.save_png(fx.sparse_motif(), old / "reject" / "c.png")
    shutil.copy2(old / "review" / "a.png", old / "review" / "same-sha.png")
    (old / "review" / "bad.png").write_bytes(b"not an image")
    zone_file = old / "review" / "a.png:Zone.Identifier"
    zone_file.write_text("[ZoneTransfer]\n", encoding="utf-8")
    mapping_text = (
        "source\ttarget\tverdict\tdimensions\tcodes\treasons\r\n"
        "x\treview/a.png\treview\tlayout\tlow_density\t构图空\r\n"
        "y\treview/a.png\treview\tpalette\tlow_contrast\t配色弱\r\n"
        "z\treject/c.png\treject\ttechnical\tcorrupt\treject reason\r\n"
    )
    (old / "mapping.tsv").write_bytes(mapping_text.encode("gb18030"))

    dry = import_source_buckets(old, workdir, mode="copy", dry_run=True)
    assert dry["dry_run"] is True
    assert not (workdir / "reject" / "c.png").exists()
    planned_by_original = {item["original"]: item for item in dry["planned"]}
    assert planned_by_original["a.png"]["filename"] != "a.png"
    assert planned_by_original["a.png"]["filename"].startswith("a-")
    assert planned_by_original["a.png"]["dimensions"] == ["layout", "palette"]
    assert planned_by_original["a.png"]["codes"] == ["low_contrast", "low_density"]
    assert set(planned_by_original["a.png"]["reasons"]) == {"构图空", "配色弱"}
    assert planned_by_original["b.png"]["verdict"] == "review"
    assert planned_by_original["c.png"]["verdict"] == "reject"
    skipped_reasons = {item["reason"] for item in dry["skipped"]}
    expected_reasons = {"corrupt", "duplicate_sha"}
    if zone_file.exists():
        expected_reasons.add("ignored_file")
    assert expected_reasons <= skipped_reasons
    assert any("mapping" in warning for warning in dry["warnings"])

    result = import_source_buckets(old, workdir, mode="copy", dry_run=False)
    assert result["imported"] == 3
    assert result["failed"] == []
    label_rows = {row["filename"]: row for row in TriageStore(workdir).load_labels().rows}
    assert label_rows["a.png"]["sha256"] == existing_sha
    imported_a = planned_by_original["a.png"]["filename"]
    assert label_rows[imported_a]["source"] == "absorb-review"
    assert label_rows[imported_a]["split"] == "work-triage-absorb"
    assert label_rows[imported_a]["sieve_verdict"] == "review"
    assert label_rows["c.png"]["sieve_verdict"] == "reject"
    log_lines = [json.loads(line) for line in (workdir / "import-log.jsonl").read_text(encoding="utf-8").splitlines()]
    log_a = next(item for item in log_lines if item["filename"] == imported_a)
    assert log_a["dimensions"] == ["layout", "palette"]
    assert log_a["reasons"] == ["构图空", "配色弱"]
    assert (workdir / "review" / imported_a).is_file()
    assert (workdir / "review" / "a.png").read_bytes() == existing.read_bytes()
    assert (old / "review" / "a.png").is_file()

    undo = TriageStore(workdir).undo_last()
    assert undo["result"]["undone_type"] == "import"
    remaining = {row["filename"] for row in TriageStore(workdir).load_labels().rows}
    assert remaining == {"a.png"}
    quarantined = list((workdir / ".triage-undo" / result["batch"]).glob("*.png"))
    assert len(quarantined) == 3
    assert (workdir / "review" / "a.png").is_file()


def test_import_source_buckets_move_mode_undo_restores_source(tmp_path: Path):
    workdir = tmp_path / "triage-move"
    old = tmp_path / "待筛选_20261226_020000"
    (old / "review").mkdir(parents=True)
    source = old / "review" / "m.png"
    fx.save_png(fx.gradient(size=(64, 64)), source)
    result = import_source_buckets(old, workdir, mode="move", dry_run=False)
    assert result["imported"] == 1
    assert not source.exists()
    assert (workdir / "review" / "m.png").is_file()
    TriageStore(workdir).undo_last()
    assert source.is_file()
    assert not (workdir / "review" / "m.png").exists()
    assert TriageStore(workdir).load_labels().rows == []


def test_export_validation_versions_manifest_and_failures(tmp_path: Path):
    root, store = make_annotation(
        tmp_path,
        [("a.png", "good", ""), ("b.png", "bad", "bad one"), ("c.png", "review", ""), ("d.png", "", "")],
    )
    dry = export_validation(root, "v1", dry_run=True)
    assert dry["dry_run"] is True
    assert dry["total"] == 4
    assert not (root / "versions").exists()
    with pytest.raises(TriageError):
        export_validation(root, "../bad", dry_run=True)
    binary_plan = export_validation(root, "vbin", require_binary=True, dry_run=True)
    assert binary_plan["total"] == 2 and binary_plan["counts"]["good"] == 1 and binary_plan["counts"]["bad"] == 1

    reference = export_validation(root, "vref", dry_run=False)
    assert reference["dry_run"] is False
    version_dir = root / "versions" / "vref"
    assert (version_dir / "labels.tsv").is_file()
    assert (version_dir / "manifest.json").is_file()
    assert (version_dir / "README.md").is_file()
    assert (root / "versions" / "index.tsv").is_file()
    manifest = json.loads((version_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["total"] == 4 and manifest["copy_images"] is False
    assert manifest["files"]["a.png"]["path"].endswith("images/a.png")
    verified = verify_validation_version(version_dir)
    assert verified["ok"] is True
    with pytest.raises(ConflictError) as info:
        export_validation(root, "vref", dry_run=False)
    assert info.value.code == "version_exists"

    copied = export_validation(root, "vcopy", copy_images=True, dry_run=False)
    copy_dir = root / "versions" / "vcopy"
    assert copied["copy_images"] is True
    assert (copy_dir / "images" / "a.png").is_file()
    rows = list(csv.DictReader((copy_dir / "labels.tsv").open(encoding="utf-8"), delimiter="\t"))
    assert rows[0]["location"] == "images/a.png"
    assert verify_validation_version(copy_dir)["ok"] is True

    labels_path = copy_dir / "labels.tsv"
    labels_path.write_text(labels_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(ConflictError) as info:
        verify_validation_version(copy_dir)
    assert info.value.code == "labels_mismatch"

    copy_dir2 = root / "versions" / "vtamper"
    export_validation(root, "vtamper", copy_images=True, dry_run=False)
    (root / "versions" / "vtamper" / "images" / "a.png").write_bytes(b"changed")
    with pytest.raises(ConflictError) as info:
        verify_validation_version(root / "versions" / "vtamper")
    assert info.value.code == "validation_failed"

    (root / "images" / "a.png").write_bytes(b"tampered")
    with pytest.raises(ConflictError) as info:
        export_validation(root, "vbad", dry_run=True)
    assert info.value.code == "validation_failed"


def test_conflict_ids_ignore_and_row_resolutions(tmp_path: Path):
    root, store = make_annotation(
        tmp_path,
        [("a.png", "good", ""), ("b.png", "bad", ""), ("c.png", "review", "")],
    )
    (root / "images" / "b.png").unlink()
    (root / "images" / "a.png").write_bytes((root / "images" / "a.png").read_bytes() + b"x")
    fx.save_png(fx.sparse_motif(), root / "images" / "extra.png")
    with (root / "labels.tsv").open("a", encoding="utf-8") as handle:
        handle.write("c.png\treview\t\td\tpattern-sieve/annotation/images/c.png\tbaseline-161\treview\t\n")
    conflicts = store.conflicts()
    by_type = {}
    for item in conflicts:
        by_type.setdefault(item["type"], []).append(item)
    assert {"missing_file", "sha_changed", "unknown_file", "duplicate_filename"} <= set(by_type)
    missing = by_type["missing_file"][0]
    sha_conflict = by_type["sha_changed"][0]
    unknown = by_type["unknown_file"][0]
    duplicate = by_type["duplicate_filename"][0]
    ids_before = {item["type"]: item["id"] for item in conflicts}

    ignored = store.resolve_conflict(missing["id"], "ignore", dry_run=False)
    assert ignored["resolution"] == "ignore"
    assert all(item["id"] != missing["id"] for item in store.conflicts())
    store.label_items(["b.png"], "bad") if False else None
    # unrelated edit on another row does not invalidate ignore; missing b cannot be labelled, use c
    store.label_items(["c.png"], "good")
    still_ignored = {item["id"] for item in store.conflicts()}
    assert missing["id"] not in still_ignored
    shown = store.conflicts(show_ignored=True)
    shown_missing = next(item for item in shown if item["id"] == missing["id"])
    assert shown_missing["ignored"] is True
    # unrelated edit changed c's duplicate facts, other ids stay stable
    assert next(item for item in store.conflicts() if item["type"] == "sha_changed")["id"] == ids_before["sha_changed"]
    store.undo_last()  # undo label c
    store.undo_last()  # undo ignore
    assert any(item["id"] == missing["id"] for item in store.conflicts())

    resolved_missing = store.resolve_conflict(missing["id"], "remove_label_to_backup", dry_run=False)
    assert resolved_missing["resolution"] == "remove_label_to_backup"
    rows = store.load_labels().rows
    assert "b.png" not in {row["filename"] for row in rows}
    orphan_rows = (root / "meta" / "orphan-rows.tsv").read_text(encoding="utf-8")
    assert "b.png" in orphan_rows
    undo_missing = store.undo_last()
    assert undo_missing["result"]["undone_type"] == "conflict_resolve"
    assert [row["filename"] for row in store.load_labels().rows][1] == "b.png"

    store.resolve_conflict(sha_conflict["id"], "accept_new_sha", dry_run=False)
    row_a = next(row for row in store.load_labels().rows if row["filename"] == "a.png")
    assert row_a["sha256"] == hashlib.sha256((root / "images" / "a.png").read_bytes()).hexdigest()
    store.undo_last()
    assert next(row for row in store.load_labels().rows if row["filename"] == "a.png")["sha256"] == sha_conflict["expected"]

    current_unknown = next(item for item in store.conflicts() if item["type"] == "unknown_file")
    store.resolve_conflict(current_unknown["id"], "add_blank_label", dry_run=False)
    added = next(row for row in store.load_labels().rows if row["filename"] == "extra.png")
    assert added["split"] == "pool" and added["source"] == "unknown-file" and added["label"] == ""
    store.undo_last()
    assert "extra.png" not in {row["filename"] for row in store.load_labels().rows}

    current_duplicate = next(item for item in store.conflicts() if item["type"] == "duplicate_filename")
    store.resolve_conflict(current_duplicate["id"], "keep_first", dry_run=False)
    assert sum(1 for row in store.load_labels().rows if row["filename"] == "c.png") == 1
    store.undo_last()
    assert sum(1 for row in store.load_labels().rows if row["filename"] == "c.png") == 2


def test_conflict_frozen_has_no_trust_label_and_triage_trust_actions(tmp_path: Path):
    root, store = make_annotation(tmp_path, [("a.png", "", "")])
    (root / "labels.tsv").write_text(
        (root / "labels.tsv").read_text(encoding="utf-8").replace("a.png\t\t", "a.png\tgood\t"),
        encoding="utf-8",
    )
    (root / "images" / "a.png").write_bytes((root / "images" / "a.png").read_bytes() + b"x")
    frozen_sha = next(item for item in store.conflicts() if item["type"] == "sha_changed")
    assert "trust_label" not in frozen_sha["options"]
    with pytest.raises(TriageError):
        store.resolve_conflict(frozen_sha["id"], "trust_label", dry_run=False)

    triage_root, triage_store = make_triage(tmp_path / "wt", [("m.png", "review", "good"), ("n.png", "review", "")])
    mismatch = next(item for item in triage_store.conflicts() if item["type"] == "label_dir_mismatch")
    assert set(mismatch["options"]) == {"trust_dir", "trust_label", "ignore"}
    triage_store.resolve_conflict(mismatch["id"], "trust_dir", dry_run=False)
    row = next(row for row in triage_store.load_labels().rows if row["filename"] == "m.png")
    assert row["label"] == "review" and (triage_root / "review" / "m.png").is_file()
    triage_store.undo_last()
    assert next(row for row in triage_store.load_labels().rows if row["filename"] == "m.png")["label"] == "good"

    mismatch = next(item for item in triage_store.conflicts() if item["type"] == "label_dir_mismatch")
    triage_store.resolve_conflict(mismatch["id"], "trust_label", dry_run=False)
    assert (triage_root / "keep" / "m.png").is_file() and not (triage_root / "review" / "m.png").exists()
    assert next(row for row in triage_store.load_labels().rows if row["filename"] == "m.png")["location"] == "keep/m.png"
    triage_store.undo_last()
    assert (triage_root / "review" / "m.png").is_file()


def test_orphan_action_rollback_and_undo(tmp_path: Path):
    root, store = make_triage(tmp_path, [("a.png", "review", ""), ("b.png", "review", "")])
    table = store.load_labels()
    sha_a = next(row for row in table.rows if row["filename"] == "a.png")["sha256"]
    sha_b = next(row for row in table.rows if row["filename"] == "b.png")["sha256"]
    items = [
        {"filename": "a.png", "sha256": sha_a, "from": str(root / "review" / "a.png"), "to": str(root / "reject" / "a.png"), "bucket": "reject"},
        {"filename": "b.png", "sha256": sha_b, "from": str(root / "review" / "b.png"), "to": str(root / "reject" / "b.png"), "bucket": "reject"},
    ]
    action = store._make_action("move", items, status="intent")
    store.append_action(action)
    shutil.move(str(root / "review" / "a.png"), str(root / "reject" / "a.png"))
    orphan = next(item for item in store.conflicts() if item["type"] == "orphan_action")
    assert "rollback" in orphan["options"]
    store.resolve_conflict(orphan["id"], "rollback", dry_run=False)
    assert (root / "review" / "a.png").is_file() and not (root / "reject" / "a.png").exists()
    assert not any(item["type"] == "orphan_action" for item in store.conflicts())
    store.undo_last()
    assert (root / "reject" / "a.png").is_file()
    assert any(item["type"] == "orphan_action" for item in store.conflicts())


def test_bulk_preflight_note_conflict_and_note_only(tmp_path: Path):
    root, store = make_annotation(tmp_path, [("a.png", "", "same"), ("b.png", "bad", "old"), ("c.png", "good", "shared")])
    table = store.load_labels()
    revision = table.revision
    with pytest.raises(TriageError) as info:
        store.label_items(["a.png", "missing.png"], "good", expected_revision=revision)
    assert info.value.code == "unknown_file"
    (root / "images" / "a.png").write_bytes((root / "images" / "a.png").read_bytes() + b"x")
    with pytest.raises(ConflictError) as info:
        store.label_items(["a.png", "b.png"], "good", expected_revision=revision)
    assert info.value.code == "preflight_failed"
    assert {item["filename"] for item in info.value.details["items"]} == {"a.png"}
    assert next(row for row in store.load_labels().rows if row["filename"] == "b.png")["label"] == "bad"

    store.resolve_conflict(next(item for item in store.conflicts() if item["type"] == "sha_changed")["id"], "accept_new_sha", dry_run=False)
    with pytest.raises(ConflictError) as info:
        store.label_items(["b.png", "c.png"], None, note="new")
    assert info.value.code == "note_conflict"
    assert {item["filename"] for item in info.value.details["items"]} == {"b.png", "c.png"}
    before_labels = {row["filename"]: row["label"] for row in store.load_labels().rows}
    store.label_items(["b.png", "c.png"], None, note="new", overwrite_notes=True)
    rows = {row["filename"]: row for row in store.load_labels().rows}
    assert rows["b.png"]["note"] == "new" and rows["c.png"]["note"] == "new"
    assert {name: rows[name]["label"] for name in ("b.png", "c.png")} == {name: before_labels[name] for name in ("b.png", "c.png")}
    store.undo_last()
    rows = {row["filename"]: row for row in store.load_labels().rows}
    assert rows["b.png"]["note"] == "old" and rows["c.png"]["note"] == "shared"
    # single card note overwrite works with overwrite_notes=True
    store.label_items(["a.png"], None, note="fresh", overwrite_notes=True)
    assert next(row for row in store.load_labels().rows if row["filename"] == "a.png")["note"] == "fresh"


def test_server_etag_ids_only_and_conflicts_resolve_api(tmp_path: Path):
    root, store = make_annotation(tmp_path, [("a.png", "good", ""), ("b.png", "", ""), ("c.png", "", "")])
    (root / "images" / "b.png").unlink()
    server = _server(tmp_path, root)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        status, raw, headers = _req(server, "GET", "/api/items?page=1&page_size=1")
        assert status == 200 and headers.get("etag")
        etag = headers["etag"]
        status, raw, headers = _req(server, "GET", "/api/items?page=1&page_size=1", headers={"If-None-Match": etag})
        assert status == 304 and raw == b""
        status, raw, _ = _req(server, "GET", "/api/items?ids_only=1&filter=unlabeled")
        payload = json.loads(raw)
        assert payload["ids_only"] is True and {item["filename"] for item in payload["items"]} == {"b.png", "c.png"}
        status, raw, _ = _req(server, "GET", "/api/conflicts")
        conflicts = json.loads(raw)["conflicts"]
        missing = next(item for item in conflicts if item["type"] == "missing_file")
        assert missing["id"] and "remove_label_to_backup" in missing["options"]
        status, raw, _ = _req(server, "POST", "/api/conflicts/resolve", {"conflict_id": missing["id"], "resolution": "remove_label_to_backup"})
        assert status == 400 and json.loads(raw)["code"] == "confirmation_required"
        revision = store.load_labels().revision
        status, raw, _ = _req(
            server,
            "POST",
            "/api/conflicts/resolve",
            {"conflict_id": missing["id"], "resolution": "remove_label_to_backup", "revision": revision, "confirm": True},
        )
        assert status == 200 and json.loads(raw)["result"]["resolution"] == "remove_label_to_backup"
        status, raw, headers = _req(server, "GET", "/api/items?page=1&page_size=1")
        assert headers.get("etag") != etag
        status, raw, _ = _req(server, "POST", "/api/undo", {})
        assert status == 200
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_wal_reconcile_auto_and_orphan_mark_failed(tmp_path: Path):
    root, store = make_triage(tmp_path, [("a.png", "review", ""), ("b.png", "review", "")])
    table = store.load_labels()
    sha_a = next(row for row in table.rows if row["filename"] == "a.png")["sha256"]
    sha_b = next(row for row in table.rows if row["filename"] == "b.png")["sha256"]
    items = [
        {"filename": "a.png", "sha256": sha_a, "from": str(root / "review" / "a.png"), "to": str(root / "reject" / "a.png"), "bucket": "reject"},
        {"filename": "b.png", "sha256": sha_b, "from": str(root / "review" / "b.png"), "to": str(root / "reject" / "b.png"), "bucket": "reject"},
    ]
    action = store._make_action("move", items, status="intent")
    store.append_action(action)
    shutil.move(str(root / "review" / "a.png"), str(root / "reject" / "a.png"))
    shutil.move(str(root / "review" / "b.png"), str(root / "reject" / "b.png"))
    assert not any(item["type"] == "orphan_action" for item in store.conflicts())
    records = [entry for entry in store.actions() if entry.get("action_id") == action["action_id"]]
    assert any(entry.get("status") == "committed" for entry in records)

    pending = store._make_action(
        "move",
        [
            {
                "filename": "a.png",
                "sha256": sha_a,
                "from": str(root / "reject" / "a.png"),
                "to": str(root / "review" / "a.png"),
                "bucket": "review",
            }
        ],
        status="intent",
    )
    store.append_action(pending)
    store.conflicts()
    records = [entry for entry in store.actions() if entry.get("action_id") == pending["action_id"]]
    assert any(entry.get("status") == "failed" for entry in records)

    non_move = store._make_action("label", [{"filename": "a.png"}], status="intent")
    store.append_action(non_move)
    orphan = next(item for item in store.conflicts() if item["type"] == "orphan_action" and item.get("action_id") == non_move["action_id"])
    assert "mark_failed" in orphan["options"] and "mark_committed" not in orphan["options"]
    with pytest.raises(TriageError) as info:
        store.resolve_conflict(orphan["id"], "mark_committed", dry_run=False)
    assert info.value.code == "invalid_resolution"
    store.resolve_conflict(orphan["id"], "mark_failed", dry_run=False)
    assert not any(item.get("action_id") == non_move["action_id"] for item in store.conflicts())
    store.undo_last()
    assert any(item.get("action_id") == non_move["action_id"] for item in store.conflicts())


def test_ignore_invalidates_when_conflict_state_changes(tmp_path: Path):
    root, store = make_annotation(tmp_path, [("a.png", "good", "")])
    extra = root / "images" / "extra.png"
    fx.save_png(fx.gradient(size=(64, 64)), extra)
    conflict = next(item for item in store.conflicts() if item["type"] == "unknown_file")
    store.resolve_conflict(conflict["id"], "ignore", dry_run=False)
    assert not any(item["type"] == "unknown_file" for item in store.conflicts())
    fx.save_png(fx.checkerboard(size=(64, 64)), extra)
    show = [item for item in store.conflicts() if item["type"] == "unknown_file"]
    assert len(show) == 1 and show[0]["id"] != conflict["id"] and not show[0]["ignored"]
    assert show[0]["ignored"] is False


def test_paths_with_spaces_chinese_and_case_distinct(tmp_path: Path):
    root = tmp_path / "标注 root"
    (root / "images").mkdir(parents=True)
    (root / "reports").mkdir()
    names = ["图 A.png", "图 a.png"]
    lines = ["filename\tlabel\tnote\tsource\tlocation\tsieve_verdict"]
    for index, name in enumerate(names):
        fx.save_png(fx.patterned_with_two_colors((64 + 16 * index, 64 + 16 * index)), root / "images" / name)
        lines.append(f"{name}\t\t\t源\tpattern-sieve/annotation/images/{name}\treview")
    (root / "labels.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    store = TriageStore(root)
    store.migrate_annotation()
    server = _server(tmp_path, root)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        status, raw, _ = _req(server, "GET", "/api/items?query=" + __import__("urllib.parse").parse.quote("图 a.png"))
        payload = json.loads(raw)
        assert status == 200 and {item["filename"] for item in payload["items"]} == set(names)
        for name in names:
            status, raw, headers = _req(server, "GET", "/api/thumb/" + __import__("urllib.parse").parse.quote(name))
            assert status == 200 and raw[:2] == b"\xff\xd8"
        revision = store.load_labels().revision
        status, raw, _ = _req(
            server,
            "POST",
            "/api/action",
            {"action": "label", "filenames": [names[0]], "label": "good", "note": "空格 路径", "revision": revision},
        )
        assert status == 200
        rows = {row["filename"]: row for row in store.load_labels().rows}
        assert rows[names[0]]["label"] == "good" and rows[names[1]]["label"] == ""
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_labels_encoding_bom_gb18030_crlf_and_zone_identifier(tmp_path: Path):
    root = tmp_path / "annotation"
    (root / "images").mkdir(parents=True)
    fx.save_png(fx.solid(size=(64, 64)), root / "images" / "a.png")
    header = "filename\tlabel\tnote\tsource\tlocation\tsieve_verdict\r\n"
    row = "a.png\treviwe\t待定中文\tsrc\tpattern-sieve/annotation/images/a.png\treview\r\n"
    zone = "a.png:Zone.Identifier\tgood\tbad\tsrc\tpattern-sieve/annotation/images/a.png\treview\r\n"
    (root / "labels.tsv").write_bytes((header + row + zone).encode("gb18030"))
    table = TriageStore(root).load_labels()
    assert table.encoding == "gb18030"
    assert [item["filename"] for item in table.rows] == ["a.png"]
    assert table.rows[0]["label"] == "review" and table.rows[0]["note"] == "待定中文"
    (root / "labels.tsv").write_bytes(b"\xef\xbb\xbf" + (header + row).encode("utf-8"))
    table2 = TriageStore(root).load_labels()
    assert table2.encoding == "utf-8-sig" and table2.rows[0]["label"] == "review"
    incoming = tmp_path / "incoming.tsv"
    incoming.write_text("filename\tlabel\tnote\na.png:Zone.Identifier\tgood\tx\n", encoding="utf-8")
    result = TriageStore(root).import_labels(incoming)
    assert result["skipped"] == 1 and result["updated"] == 0


def test_report_index_cache_invalidates_on_report_change(tmp_path: Path):
    root, store = make_annotation(tmp_path, [("a.png", "good", "")])
    report = root / "reports" / "report.json"
    payload = {
        "images": [
            {
                "path": str(root / "images" / "a.png"),
                "results": [{"dimension": "semantic", "measures": {"aesthetic_score": 3.0}, "flags": [{"code": "aesthetic_too_low"}]}],
            }
        ]
    }
    report.write_text(json.dumps(payload), encoding="utf-8")
    server = _server(tmp_path, root)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        status, raw, _ = _req(server, "GET", "/api/items?query=a.png")
        item = json.loads(raw)["items"][0]
        assert item["flags"] == ["aesthetic_too_low"] and item["measures"]["aesthetic_score"] == 3.0
        payload["images"][0]["results"][0]["measures"]["aesthetic_score"] = 4.2
        payload["images"][0]["results"][0]["flags"] = [{"code": "aesthetic_low"}]
        report.write_text(json.dumps(payload), encoding="utf-8")
        stat = report.stat()
        import os
        os.utime(report, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
        status, raw, _ = _req(server, "GET", "/api/items?query=a.png")
        item = json.loads(raw)["items"][0]
        assert item["flags"] == ["aesthetic_low"] and item["measures"]["aesthetic_score"] == 4.2
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_conflicts_show_ignored_query_parsing(tmp_path: Path):
    root, store = make_annotation(tmp_path, [("a.png", "good", "")])
    fx.save_png(fx.gradient(size=(64, 64)), root / "images" / "extra.png")
    server = _server(tmp_path, root)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        status, raw, _ = _req(server, "GET", "/api/conflicts")
        conflicts = json.loads(raw)["conflicts"]
        unknown = next(item for item in conflicts if item["type"] == "unknown_file")
        revision = store.load_labels().revision
        status, raw, _ = _req(
            server,
            "POST",
            "/api/conflicts/resolve",
            {"conflict_id": unknown["id"], "resolution": "ignore", "revision": revision, "confirm": True},
        )
        assert status == 200
        status, raw, _ = _req(server, "GET", "/api/conflicts?show_ignored=0")
        assert status == 200
        assert all(item["type"] != "unknown_file" for item in json.loads(raw)["conflicts"])
        status, raw, _ = _req(server, "GET", "/api/conflicts?show_ignored=1")
        shown = [item for item in json.loads(raw)["conflicts"] if item["type"] == "unknown_file"]
        assert len(shown) == 1 and shown[0]["ignored"] is True
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
