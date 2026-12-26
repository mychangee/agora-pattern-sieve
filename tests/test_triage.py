from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import pytest

from pattern_sieve.triage import (
    ConflictError,
    NotFoundError,
    ReadOnlyError,
    TriageError,
    TriageStore,
    collect_candidates,
    collect_commit,
    collect_undo,
    import_report_to_triage,
)

from . import fixtures as fx


def make_annotation(tmp_path: Path, names_labels):
    root = tmp_path / "annotation"
    (root / "images").mkdir(parents=True)
    (root / "reports").mkdir()
    lines = ["filename\tlabel\tnote\tsource\tlocation\tsieve_verdict"]
    for name, label, note in names_labels:
        fx.save_png(fx.patterned_with_two_colors((64 + 8 * len(name), 64 + 8 * len(name))), root / "images" / name)
        lines.append(f"{name}\t{label}\t{note}\tphase1-97\tpattern-sieve/annotation/images/{name}\treview")
    (root / "labels.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return root


def make_triage(tmp_path: Path, items):
    root = tmp_path / "triage"
    for bucket in ("keep", "review", "reject"):
        (root / bucket).mkdir(parents=True)
    rows = ["filename\tlabel\tnote\tsource\tlocation\tsplit\tsieve_verdict\tsha256"]
    for name, bucket, label in items:
        img = fx.patterned_with_two_colors((64 + 8 * len(name), 64 + 8 * len(name)))
        fx.save_png(img, root / bucket / name)
        sha = hashlib.sha256((root / bucket / name).read_bytes()).hexdigest()
        rows.append(f"{name}\t{label}\t\tsrc\t{bucket}/{name}\twork\t{bucket}\t{sha}")
    (root / "labels.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    return root


def test_annotation_detection_and_migration_idempotent(tmp_path: Path):
    root = make_annotation(tmp_path, [("a.png", "good", "ok"), ("b.png", "bad", "密集")])
    store = TriageStore(root)
    assert store.frozen is True
    first = store.migrate_annotation()
    assert first["rows"] == 2 and first["changed"] > 0
    assert (root / "meta" / "schema.json").is_file()
    assert list((root / "meta" / "backups").glob("labels-*.tsv"))
    rows = store.load_labels().rows
    assert all(row["split"] == "baseline-161" and len(row["sha256"]) == 64 for row in rows)
    second = store.migrate_annotation()
    assert second["changed"] == 0


def test_label_undo_and_external_edit_conflict(tmp_path: Path):
    root = make_annotation(tmp_path, [("a.png", "", ""), ("b.png", "bad", "")])
    store = TriageStore(root)
    store.migrate_annotation()
    revision = store.load_labels().revision
    result = store.label_items(["a.png"], "good", note="nice")
    assert result["status"] == "committed"
    rows = {r["filename"]: r for r in store.load_labels().rows}
    assert rows["a.png"]["label"] == "good" and rows["a.png"]["note"] == "nice"
    assert rows["b.png"]["label"] == "bad"
    store.undo_last()
    rows = {r["filename"]: r for r in store.load_labels().rows}
    assert rows["a.png"]["label"] == "" and rows["a.png"]["note"] == ""
    # stale revision after external modification -> 409
    (root / "labels.tsv").write_text((root / "labels.tsv").read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(ConflictError) as info:
        store.label_items(["a.png"], "good", expected_revision=revision)
    assert info.value.status == 409
    assert info.value.code == "external_edit"


def test_conflicts_detection(tmp_path: Path):
    root = make_annotation(tmp_path, [("a.png", "good", ""), ("b.png", "bad", ""), ("c.png", "review", "")])
    store = TriageStore(root)
    store.migrate_annotation()
    (root / "images" / "a.png").unlink()  # missing
    (root / "images" / "b.png").write_bytes(b"tampered")  # sha changed
    fx.save_png(fx.solid(), root / "images" / "new.png")  # unknown
    types = {c["type"] for c in store.conflicts()}
    assert {"missing_file", "sha_changed", "unknown_file"} <= types


def test_frozen_annotation_rejects_move(tmp_path: Path):
    root = make_annotation(tmp_path, [("a.png", "good", "")])
    store = TriageStore(root)
    store.migrate_annotation()
    with pytest.raises(ReadOnlyError):
        store.move_items(["a.png"], "reject")


def test_triage_move_label_and_move_undo(tmp_path: Path):
    root = make_triage(tmp_path, [("a.png", "review", ""), ("b.png", "review", "bad"), ("c.png", "review", "")])
    store = TriageStore(root)
    result = store.move_items(["a.png"], "reject")
    assert result["status"] == "committed"
    assert (root / "reject" / "a.png").is_file() and not (root / "review" / "a.png").exists()
    store.undo_last()
    assert (root / "review" / "a.png").is_file()
    store.move_items(["c.png"], "keep", label_mode="label_and_move")
    rows = {r["filename"]: r for r in store.load_labels().rows}
    assert rows["c.png"]["label"] == "good"
    assert (root / "keep" / "c.png").is_file()
    store.undo_last()
    rows = {r["filename"]: r for r in store.load_labels().rows}
    assert rows["c.png"]["label"] == "" and (root / "review" / "c.png").is_file()


def test_undo_refuses_after_external_change(tmp_path: Path):
    root = make_triage(tmp_path, [("a.png", "review", "")])
    store = TriageStore(root)
    store.move_items(["a.png"], "reject")
    (root / "reject" / "a.png").write_bytes(b"changed")
    with pytest.raises(ConflictError):
        store.undo_last()


def make_report(tmp_path: Path, entries):
    images = []
    patterns = [fx.checkerboard, fx.gradient, fx.patterned_with_two_colors, fx.sparse_motif, fx.dense_texture]
    for index, (name, verdict, aesthetic, flags) in enumerate(entries):
        path = tmp_path / "candidates" / name
        path.parent.mkdir(exist_ok=True)
        image = patterns[index % len(patterns)](size=(96, 96)) if index % len(patterns) != 3 else fx.sparse_motif()
        fx.save_png(image, path)
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        images.append(
            {
                "path": str(path),
                "sha256": sha,
                "verdict": verdict,
                "width": 96,
                "height": 96,
                "meta": {"prompt_base": f"prompt for {name}"},
                "results": [
                    {
                        "dimension": "semantic",
                        "measures": {"aesthetic_score": aesthetic, "clip_similarity": 0.21},
                        "flags": [{"code": code} for code in flags],
                    }
                ],
            }
        )
    report = tmp_path / "report.json"
    report.write_text(json.dumps({"images": images}), encoding="utf-8")
    return report


def test_collect_preview_commit_duplicate_and_undo(tmp_path: Path):
    root = make_annotation(tmp_path, [("base.png", "good", "")])
    store = TriageStore(root)
    store.migrate_annotation()
    # duplicate sha already in annotation, plus three fresh candidates
    dup = root / "images" / "base.png"
    report = make_report(
        tmp_path,
        [("c1.png", "review", 3.6, ["aesthetic_low"]), ("c2.png", "reject", 3.4, ["aesthetic_too_low"]), ("c3.png", "keep", 4.4, [])],
    )
    payload = json.loads(report.read_text(encoding="utf-8"))
    payload["images"].append({"path": str(dup), "sha256": hashlib.sha256(dup.read_bytes()).hexdigest(), "verdict": "keep", "results": []})
    report.write_text(json.dumps(payload), encoding="utf-8")
    preview = collect_candidates(store, report, count=5, strategy="boundary", seed=1, dry_run=True)
    assert preview["dry_run"] is True
    assert preview["skipped_duplicate"] == 1
    assert all(item["filename"] != "base.png" for item in preview["selected"])
    assert len(preview["selected"]) == 3
    assert any(item["reason"] for item in preview["selected"])
    before = sorted(p.name for p in (root / "images").iterdir())
    committed = collect_commit(store, report, count=5, strategy="boundary", seed=1, dry_run=False)
    assert committed["dry_run"] is False
    assert len(committed["copied"]) == 3
    assert (root / "reports" / f"pool-{committed['batch']}.json").is_file()
    assert (root / "collect-log.jsonl").is_file()
    rows = {r["filename"]: r for r in store.load_labels().rows}
    for item in committed["copied"]:
        row = rows[item["filename"]]
        assert row["label"] == "" and row["split"] == "pool"
        assert row["source"] == f"pool-{committed['batch']}"
        assert (root / "images" / item["filename"]).is_file()
    assert (root / "images" / "base.png").is_file()
    preview_undo = collect_undo(store, committed["batch"], yes=False)
    assert preview_undo["count"] == 3
    undone = collect_undo(store, committed["batch"], yes=True)
    assert len(undone["moved"]) == 3
    assert all((root / "meta" / "collect-undo" / committed["batch"] / p.name).is_file() for p in [Path(x["filename"]) for x in undone["moved"]])
    assert sorted(p.name for p in (root / "images").iterdir()) == before
    assert [r["filename"] for r in store.load_labels().rows] == ["base.png"]


def test_collect_strategies_and_limits(tmp_path: Path):
    root = make_annotation(tmp_path, [("base.png", "good", "")])
    store = TriageStore(root)
    store.migrate_annotation()
    report = make_report(tmp_path, [("c1.png", "review", 3.6, []), ("c2.png", "review", 4.0, []), ("c3.png", "keep", 5.0, [])])
    a = collect_candidates(store, report, count=2, strategy="random", seed=7, dry_run=True)
    b = collect_candidates(store, report, count=2, strategy="random", seed=7, dry_run=True)
    assert [x["filename"] for x in a["selected"]] == [x["filename"] for x in b["selected"]]
    limited = collect_candidates(store, report, count=3, strategy="stratified", seed=1, max_bytes=1, dry_run=True)
    assert limited["selected"] == [] and limited["warnings"]


def test_import_report_into_triage_and_export_import_labels(tmp_path: Path):
    report = make_report(tmp_path, [("a.png", "review", 4.0, []), ("b.png", "reject", 2.5, [])])
    workdir = tmp_path / "triage"
    dry = import_report_to_triage(report, workdir, mode="copy", dry_run=True)
    assert dry["dry_run"] and len(dry["planned"]) == 2 and not workdir.exists()
    result = import_report_to_triage(report, workdir, mode="copy", dry_run=False)
    assert result["imported"] == 2
    assert (workdir / "review" / "a.png").is_file() and (workdir / "reject" / "b.png").is_file()
    store = TriageStore(workdir)
    rows = {r["filename"]: r for r in store.load_labels().rows}
    assert rows["a.png"]["split"] == f"work-{workdir.name}"
    exported = store.export_labels_text()
    assert exported.splitlines()[0].startswith("filename\tlabel")
    assert "\ufeff" in store.export_labels_text(bom=True)
    incoming = tmp_path / "incoming.tsv"
    incoming.write_text("filename\tlabel\tnote\na.png\tgood\tok\n", encoding="utf-8")
    merged = store.import_labels(incoming)
    assert merged["updated"] == 1
    assert {r["filename"]: r["label"] for r in store.load_labels().rows}["a.png"] == "good"


def test_or_simple_prefix_triage_validation(tmp_path: Path):
    root = make_triage(tmp_path, [("a.png", "review", "")])
    store = TriageStore(root)
    with pytest.raises(NotFoundError):
        store.label_items(["missing.png"], "good")
    with pytest.raises(TriageError):
        store.label_items(["a.png"], "not-a-label")
