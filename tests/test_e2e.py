from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from pattern_sieve.mover import execute_moves, plan_moves, unique_path

from . import fixtures as fx


def run_cli(*args: str):
    return subprocess.run(
        [sys.executable, "-m", "pattern_sieve", *args],
        text=True,
        capture_output=True,
    )


def build_corpus(tmp_path: Path) -> Path:
    src = tmp_path / "images"
    keep_meta = fx.metadata(
        prompt="flat print, no shadow, no gradients",
        seed="111",
        content_sha256="abcdef1234567890",
    )
    fx.save_png(fx.patterned_with_two_colors(), src / "sd-portrait_111_abcdef12.png", keep_meta)
    review_meta = fx.metadata(
        prompt="flat print, no shadow, no gradients, sparse composition, ample empty negative space",
        seed="222",
        content_sha256="1234567890abcdef",
    )
    fx.save_png(fx.checkerboard(), src / "sd-portrait_222_12345678.png", review_meta)
    fx.save_png(fx.solid(), src / "solid.png")
    (src / "broken.png").write_bytes(b"broken")
    return src


def test_full_pipeline_scan_apply_and_rollback_checks(tmp_path: Path):
    src = build_corpus(tmp_path)
    before = {p.name: p.read_bytes() for p in src.iterdir()}
    out = tmp_path / "out"
    proc = run_cli("scan", str(src), "-o", str(out))
    assert proc.returncode == 0, proc.stderr
    assert {p.name: p.read_bytes() for p in src.iterdir()} == before
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    verdicts = {img["rel_path"]: img["verdict"] for img in report["images"]}
    assert verdicts["sd-portrait_111_abcdef12.png"] == "keep"
    assert verdicts["sd-portrait_222_12345678.png"] == "review"
    assert verdicts["solid.png"] == "reject"
    assert verdicts["broken.png"] == "reject"

    dest = tmp_path / "dest"
    dry = run_cli("apply", str(out / "report.json"), "--dest", str(dest))
    assert dry.returncode == 0
    assert {p.name: p.read_bytes() for p in src.iterdir()} == before

    proc = run_cli("apply", str(out / "report.json"), "--dest", str(dest), "--yes")
    assert proc.returncode == 0, proc.stderr
    batch = next(dest.glob("待筛选_*"))
    assert (src / "sd-portrait_111_abcdef12.png").exists()
    assert not (src / "solid.png").exists()
    assert not (src / "broken.png").exists()
    assert not (src / "sd-portrait_222_12345678.png").exists()
    assert (batch / "reject" / "solid.png").is_file()
    assert (batch / "reject" / "broken.png").is_file()
    assert (batch / "review" / "sd-portrait_222_12345678.png").is_file()
    assert (batch / "reject" / "solid.png").read_bytes() == before["solid.png"]
    mapping = (batch / "mapping.tsv").read_text(encoding="utf-8").splitlines()
    assert len(mapping) == 4  # header + 3 moved images


def test_apply_single_bucket_only(tmp_path: Path):
    src = build_corpus(tmp_path)
    out = tmp_path / "out"
    assert run_cli("scan", str(src), "-o", str(out)).returncode == 0
    dest = tmp_path / "dest"
    proc = run_cli("apply", str(out / "report.json"), "--dest", str(dest), "--verdict", "review", "--yes")
    assert proc.returncode == 0, proc.stderr
    batch = next(dest.glob("待筛选_*"))
    assert (batch / "review" / "sd-portrait_222_12345678.png").is_file()
    assert not (batch / "reject").exists()
    assert (src / "solid.png").exists()


def test_move_conflict_gets_suffix_within_batch(tmp_path: Path):
    src = tmp_path / "images"
    a = fx.save_png(fx.solid(), src / "a" / "solid.png")
    b = fx.save_png(fx.solid(), src / "b" / "solid.png")
    dest = tmp_path / "dest"
    report = {
        "images": [
            {
                "path": str(a),
                "sha256": __import__("hashlib").sha256(a.read_bytes()).hexdigest(),
                "verdict": "reject",
                "flags": [
                    {"dimension": "technical", "code": "near_uniform", "reason": "near uniform"}
                ],
            },
            {
                "path": str(b),
                "sha256": __import__("hashlib").sha256(b.read_bytes()).hexdigest(),
                "verdict": "reject",
                "flags": [
                    {"dimension": "technical", "code": "near_uniform", "reason": "near uniform"}
                ],
            },
        ]
    }
    moves, skipped = plan_moves(report, dest, "both", "fixed")
    assert skipped == []
    assert [m["target"].name for m in moves] == ["solid.png", "solid-1.png"]
    assert not (dest / "待筛选_fixed").exists()
    mapping = execute_moves(moves, dest / "待筛选_fixed")
    assert moves[0]["target"].is_file() and moves[1]["target"].is_file()
    assert mapping and mapping.name == "mapping.tsv"
    assert len(mapping.read_text(encoding="utf-8").splitlines()) == 3
