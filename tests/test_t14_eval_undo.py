from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from pattern_sieve.errors import ServiceError
from pattern_sieve.mover import plan_moves, write_mapping
from pattern_sieve.service_apply import ApplyRequest, ApplyUndoRequest, apply_report, apply_undo
from pattern_sieve.service_eval import EvalRequest, run_eval

from . import fixtures as fx


def _report(path: Path, images: list[dict]) -> Path:
    path.write_text(json.dumps({"schema_version": 1, "images": images}, ensure_ascii=False), encoding="utf-8")
    return path


def _image(path: Path, verdict: str, label: str, *, measures: dict | None = None, flags: list | None = None, sha: str | None = None) -> dict:
    return {
        "path": str(path),
        "rel_path": path.name,
        "sha256": sha or hashlib.sha256(path.read_bytes()).hexdigest(),
        "verdict": verdict,
        "meta": {"prompt_full": label},
        "results": [{"dimension": "semantic", "measures": measures or {"aesthetic_score": 4.0}, "flags": flags or []}],
        "flags": flags or [],
    }


def test_eval_metrics_confusion_flags_and_threshold_sweep(tmp_path: Path):
    src = tmp_path / "images"
    a = fx.save_png(fx.solid(), src / "a.png")
    b = fx.save_png(fx.patterned_with_two_colors(), src / "b.png")
    report = _report(tmp_path / "report.json", [
        _image(a, "keep", "good", measures={"aesthetic_score": 4.8}),
        _image(b, "reject", "bad", measures={"aesthetic_score": 3.0}, flags=[{"dimension": "semantic", "code": "aesthetic_too_low", "level": "fail", "reason": "low"}]),
    ])
    labels = tmp_path / "labels.tsv"
    labels.write_text(
        "filename\tlabel\tnote\tsource\tlocation\tsplit\tsieve_verdict\tsha256\n"
        f"a.png\tgood\t\tsrc\timages/a.png\tbaseline\treview\t{hashlib.sha256(a.read_bytes()).hexdigest()}\n"
        f"b.png\tbad\t\tsrc\timages/b.png\tbaseline\treview\t{hashlib.sha256(b.read_bytes()).hexdigest()}\n",
        encoding="utf-8",
    )
    request = EvalRequest(reports=[report], labels=labels, out=tmp_path / "eval-out", min_support=1)
    result = run_eval(request)
    payload = result["result"]
    assert payload["summary"]["human_good"] == 1 and payload["summary"]["human_bad"] == 1
    assert payload["confusion"]["human_good"]["keep"] == 1
    assert payload["confusion"]["human_bad"]["reject"] == 1
    assert payload["metrics"]["bad_detection_reject"]["bad_recall"] == 1.0
    assert payload["metrics"]["bad_detection_reject"]["good_retention"] == 1.0
    assert any(row["code"] == "aesthetic_too_low" and row["conflict"] is False for row in payload["flags"])
    sweep = {row["threshold"]: row for row in payload["threshold_sweep"]}
    assert sweep["aesthetic_threshold"]["supported"] is True
    assert sweep["aesthetic_threshold"]["candidates"]
    for key in ("json", "tsv", "md"):
        assert Path(result["files"][key]).is_file()


def test_eval_excludes_review_and_unlabeled_and_handles_multi_report(tmp_path: Path):
    src = tmp_path / "images"
    a = fx.save_png(fx.solid(), src / "a.png")
    b = fx.save_png(fx.patterned_with_two_colors(), src / "b.png")
    r1 = _report(tmp_path / "r1.json", [_image(a, "keep", "good")])
    r2 = _report(tmp_path / "r2.json", [_image(a, "keep", "good"), _image(b, "reject", "bad")])
    labels = tmp_path / "labels.tsv"
    labels.write_text(
        "filename\tlabel\tnote\tsource\tlocation\tsplit\tsieve_verdict\tsha256\n"
        f"a.png\tgood\t\tsrc\timages/a.png\tbaseline\treview\t{hashlib.sha256(a.read_bytes()).hexdigest()}\n"
        f"b.png\treview\t\tsrc\timages/b.png\tbaseline\treview\t{hashlib.sha256(b.read_bytes()).hexdigest()}\n",
        encoding="utf-8",
    )
    result = run_eval(EvalRequest(reports=[r1, r2], labels=labels, out=tmp_path / "out", min_support=1))
    payload = result["result"]
    assert payload["summary"]["records"] == 2
    assert payload["summary"]["human_good"] == 1 and payload["summary"]["human_review"] == 1
    assert payload["metrics"]["bad_detection_reject"]["n"] == 1


def test_apply_undo_roundtrip_and_mapping_hash(tmp_path: Path):
    src = tmp_path / "src"
    a = fx.save_png(fx.solid(), src / "a.png")
    sha = hashlib.sha256(a.read_bytes()).hexdigest()
    report = _report(tmp_path / "report.json", [{
        "path": str(a), "rel_path": "a.png", "sha256": sha,
        "verdict": "reject", "flags": [{"dimension": "technical", "code": "near_uniform", "reason": "x"}],
    }])
    dest = tmp_path / "dest"
    plan = apply_report(ApplyRequest(report=report, dest=dest, yes=True))
    mapping = Path(plan["mapping"])
    assert "sha256" in mapping.read_text(encoding="utf-8").splitlines()[0]
    moved = dest / "待筛选_" / "a.png"
    assert list(dest.rglob("a.png")) and not a.exists()
    dry = apply_undo(ApplyUndoRequest(mapping=mapping, yes=False))
    assert dry["dry_run"] is True and len(dry["moves"]) == 1
    done = apply_undo(ApplyUndoRequest(mapping=mapping, yes=True))
    assert done["moved"] == 1 and a.is_file()
    assert not list(dest.rglob("a.png"))
    again = apply_undo(ApplyUndoRequest(mapping=mapping, yes=False))
    assert again["moves"] == [] and len(again["already_done"]) == 1


def test_apply_undo_rejects_conflict_old_mapping_and_partial(tmp_path: Path):
    src = tmp_path / "src"
    a = fx.save_png(fx.solid(), src / "a.png")
    b = fx.save_png(fx.patterned_with_two_colors(), src / "b.png")
    dest = tmp_path / "dest"
    report = _report(tmp_path / "report.json", [
        {"path": str(a), "rel_path": "a.png", "sha256": hashlib.sha256(a.read_bytes()).hexdigest(), "verdict": "reject", "flags": []},
        {"path": str(b), "rel_path": "b.png", "sha256": hashlib.sha256(b.read_bytes()).hexdigest(), "verdict": "reject", "flags": []},
    ])
    result = apply_report(ApplyRequest(report=report, dest=dest, yes=True))
    mapping = Path(result["mapping"])
    rows = mapping.read_text(encoding="utf-8").splitlines()
    # corrupt target content
    target = Path(rows[1].split("\t")[1])
    target.write_bytes(b"changed")
    with pytest.raises(ServiceError) as info:
        apply_undo(ApplyUndoRequest(mapping=mapping, yes=True))
    assert info.value.code == "undo_conflict"
    assert info.value.details["conflicts"]
    # old mapping without sha is rejected unless allow-unverified
    old = tmp_path / "old-mapping.tsv"
    old.write_text("source\ttarget\tverdict\tdimensions\tcodes\treasons\n" + "\n".join(
        "\t".join(line.split("\t")[:6]) for line in rows[1:]
    ) + "\n", encoding="utf-8")
    with pytest.raises(ServiceError) as info:
        apply_undo(ApplyUndoRequest(mapping=old, yes=False))
    assert info.value.code == "undo_conflict"
    partial = mapping.with_name("mapping.partial.tsv")
    partial.write_text(mapping.read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(ServiceError) as info:
        apply_undo(ApplyUndoRequest(mapping=partial, yes=False))
    assert info.value.code == "partial_mapping"
