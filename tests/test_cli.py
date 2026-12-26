from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from . import fixtures as fx


def run_cli(*args: str, cwd: Path | None = None):
    return subprocess.run(
        [sys.executable, "-m", "pattern_sieve", *args],
        cwd=cwd,
        text=True,
        capture_output=True,
    )


def make_keep_png(directory: Path, name: str = "sd-portrait_111_abcdef12.png") -> Path:
    meta = fx.metadata(
        prompt="flat print, no shadow, no gradients",
        seed="111",
        content_sha256="abcdef1234567890",
    )
    return fx.save_png(fx.patterned_with_two_colors(), directory / name, meta)


def test_scan_writes_outputs_and_source_unchanged(tmp_path: Path):
    src = tmp_path / "images"
    make_keep_png(src)
    fx.save_png(fx.solid(), src / "solid.png")
    before = {p.name: p.read_bytes() for p in src.iterdir()}
    out = tmp_path / "out"
    proc = run_cli("scan", str(src), "-o", str(out))
    assert proc.returncode == 0, proc.stderr
    assert (out / "report.json").is_file()
    assert (out / "report.tsv").is_file()
    assert (out / "review.html").is_file()
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert len(report["images"]) == 2
    verdicts = {img["rel_path"]: img["verdict"] for img in report["images"]}
    assert verdicts["sd-portrait_111_abcdef12.png"] == "keep"
    assert verdicts["solid.png"] == "reject"
    after = {p.name: p.read_bytes() for p in src.iterdir()}
    assert before == after
    assert "扫描 2 张" in proc.stdout


def test_scan_refuses_output_inside_source(tmp_path: Path):
    src = tmp_path / "images"
    make_keep_png(src)
    proc = run_cli("scan", str(src), "-o", str(src / "out"))
    assert proc.returncode == 2
    assert "内部" in proc.stderr


def test_scan_unknown_config_key_exit_2(tmp_path: Path):
    src = tmp_path / "images"
    make_keep_png(src)
    bad = tmp_path / "bad.toml"
    bad.write_text("[technical]\nnope = 1\n", encoding="utf-8")
    proc = run_cli("scan", str(src), "-o", str(tmp_path / "out"), "--config", str(bad))
    assert proc.returncode == 2
    assert "未知配置项" in proc.stderr


def test_print_config_does_not_write_report(tmp_path: Path):
    src = tmp_path / "images"
    make_keep_png(src)
    out = tmp_path / "out"
    proc = run_cli("scan", str(src), "-o", str(out), "--print-config")
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert "config_hash" in data and "config" in data
    assert not out.exists()


def test_only_failed_filters_keep(tmp_path: Path):
    src = tmp_path / "images"
    make_keep_png(src)
    fx.save_png(fx.solid(), src / "solid.png")
    out = tmp_path / "out"
    proc = run_cli("scan", str(src), "-o", str(out), "--only-failed")
    assert proc.returncode == 0, proc.stderr
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["images"]
    assert all(img["verdict"] != "keep" for img in report["images"])


def test_corrupt_image_is_recorded_as_reject(tmp_path: Path):
    src = tmp_path / "images"
    make_keep_png(src)
    (src / "broken.png").write_bytes(b"not an image")
    out = tmp_path / "out"
    proc = run_cli("scan", str(src), "-o", str(out))
    assert proc.returncode == 0, proc.stderr
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    by_name = {img["rel_path"]: img for img in report["images"]}
    assert by_name["broken.png"]["verdict"] == "reject"
    assert any(f["code"] == "decode_failed" for f in by_name["broken.png"]["flags"])


def test_duplicate_batch_flag_in_report(tmp_path: Path):
    src = tmp_path / "images"
    a = make_keep_png(src)
    (src / "copy.png").write_bytes(a.read_bytes())
    out = tmp_path / "out"
    proc = run_cli("scan", str(src), "-o", str(out))
    assert proc.returncode == 0, proc.stderr
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    codes = {f["code"] for img in report["images"] for f in img["flags"]}
    assert "exact_duplicate" in codes


def test_apply_dry_run_and_yes(tmp_path: Path):
    src = tmp_path / "images"
    make_keep_png(src)  # keep file
    review = fx.save_png(fx.checkerboard(), src / "review.png", fx.metadata(prompt="flat print, sparse composition"))
    solid = fx.save_png(fx.solid(), src / "solid.png")
    out = tmp_path / "out"
    proc = run_cli("scan", str(src), "-o", str(out))
    assert proc.returncode == 0, proc.stderr
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    by_name = {img["rel_path"]: img["verdict"] for img in report["images"]}
    assert by_name["solid.png"] == "reject"
    assert by_name["review.png"] == "review"

    dest = tmp_path / "dest"
    dry = run_cli("apply", str(out / "report.json"), "--dest", str(dest))
    assert dry.returncode == 0, dry.stderr
    assert "[dry-run]" in dry.stdout
    assert not dest.exists()
    assert review.exists() and solid.exists()

    proc = run_cli("apply", str(out / "report.json"), "--dest", str(dest), "--yes")
    assert proc.returncode == 0, proc.stderr
    batches = list(dest.glob("待筛选_*"))
    assert len(batches) == 1
    batch = batches[0]
    assert (batch / "reject" / "solid.png").is_file()
    assert (batch / "review" / "review.png").is_file()
    assert not solid.exists() and not review.exists()
    assert (src / "sd-portrait_111_abcdef12.png").exists()
    mapping = (batch / "mapping.tsv").read_text(encoding="utf-8").splitlines()
    assert len(mapping) == 3  # header + 2 moved files


def test_apply_drift_skips_changed_file(tmp_path: Path):
    src = tmp_path / "images"
    img = fx.save_png(fx.solid(), src / "solid.png")
    out = tmp_path / "out"
    proc = run_cli("scan", str(src), "-o", str(out))
    assert proc.returncode == 0, proc.stderr
    # Change file after report
    fx.save_png(fx.patterned_with_two_colors(), img)
    dest = tmp_path / "dest"
    proc = run_cli("apply", str(out / "report.json"), "--dest", str(dest), "--yes")
    assert proc.returncode == 0
    assert "哈希与报告不一致" in proc.stderr
    assert img.exists()
    assert not dest.exists()


def test_scan_bad_semantic_model_exit_2(tmp_path: Path):
    src = tmp_path / "images"
    make_keep_png(src)
    cfg = tmp_path / "semantic.toml"
    cfg.write_text('[semantic]\nenabled = true\nclip_model = "does_not_exist"\n', encoding="utf-8")
    proc = run_cli("scan", str(src), "-o", str(tmp_path / "out"), "--config", str(cfg))
    assert proc.returncode == 2
    assert "未知 CLIP 模型" in proc.stderr


def test_apply_unknown_verdict_exit_2(tmp_path: Path):
    out = tmp_path / "report.json"
    out.write_text(json.dumps({"images": []}), encoding="utf-8")
    proc = run_cli("apply", str(out), "--dest", str(tmp_path / "dest"), "--verdict", "nope")
    assert proc.returncode == 2
