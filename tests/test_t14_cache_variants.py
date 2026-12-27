from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

from pattern_sieve.config import load_config
from pattern_sieve.model import DimensionResult, Flag
from pattern_sieve.pipeline import run_pipeline
from pattern_sieve.prompt_analysis import compare_reports
from pattern_sieve.prompt_variants import generate_variants
from pattern_sieve.scan_cache import ScanCache, decode_result, encode_result
from pattern_sieve.service_triage import TriageImportLabelsRequest, triage_import_labels
from pattern_sieve.triage import TriageStore
from pattern_sieve.variant_tracking import load_variant_map

from . import fixtures as fx


def _report(path: Path, images: list[dict]) -> Path:
    path.write_text(json.dumps({"schema_version": 1, "images": images}, ensure_ascii=False), encoding="utf-8")
    return path


def _report_image(path: Path, sha: str, verdict: str) -> dict:
    return {"path": str(path), "rel_path": path.name, "sha256": sha, "verdict": verdict, "flags": [], "results": []}


def test_cache_serializes_numpy_artifacts_and_invalidates(tmp_path: Path):
    cfg = load_config()
    cache = ScanCache(cfg, cache_dir=tmp_path / "cache", max_bytes=1024 * 1024)
    image = fx.save_png(fx.solid(), tmp_path / "a.png")
    result = DimensionResult(dimension="duplicates")
    result.measures = {"dhash_value": 0.0}
    result.artifacts = {"zsig": np.linspace(0, 1, 16), "mean_rgb": np.array([1.0, 2.0, 3.0]), "dhash_bits": 5}
    result.flags.append(Flag(dimension="duplicates", code="exact_duplicate", level="warn", reason="x", evidence={"cluster": ["a.png"]}))
    stat = image.stat()
    sha = hashlib.sha256(image.read_bytes()).hexdigest()
    cache.store("duplicates", cfg["duplicates"], image, stat, sha, result)
    loaded = cache.load("duplicates", cfg["duplicates"], image, stat, sha)
    assert loaded is not None
    assert isinstance(loaded.artifacts["zsig"], np.ndarray)
    assert np.allclose(loaded.artifacts["zsig"], result.artifacts["zsig"])
    assert loaded.artifacts["dhash_bits"] == 5
    assert cache.stats["hits"] == 1
    # config change invalidates
    other = load_config()
    other["duplicates"]["dhash_max"] = 11
    assert cache.load("duplicates", other["duplicates"], image, stat, sha) is None
    # mtime/sha change invalidates
    stat2 = image.stat()
    assert cache.load("duplicates", cfg["duplicates"], image, stat2, "other-sha") is None
    # corrupt entry ignored
    entry = cache._entry_path(cache._key("duplicates", cfg["duplicates"], image, stat, sha))
    entry.write_text("{bad", encoding="utf-8")
    with_uncached = ScanCache(cfg, cache_dir=tmp_path / "cache", max_bytes=1024 * 1024)
    assert with_uncached.load("duplicates", cfg["duplicates"], image, stat, sha) is None


def test_cache_cleanup_removes_old_entries_only(tmp_path: Path):
    cfg = load_config()
    cache = ScanCache(cfg, cache_dir=tmp_path / "cache", max_bytes=1)
    for index in range(3):
        path = fx.save_png(fx.solid(), tmp_path / f"i{index}.png")
        result = DimensionResult(dimension="technical")
        result.measures = {"luma_std": 1.0}
        stat = path.stat()
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        cache.store("technical", cfg["technical"], path, stat, sha, result)
        entry = cache._entry_path(cache._key("technical", cfg["technical"], path, stat, sha))
        # ensure distinct mtimes for deterministic LRU
        entry.touch()
    removed = cache.cleanup()
    assert removed >= 1
    assert all(path.suffix == ".json" or path.name == ".lock" for path in (tmp_path / "cache").rglob("*") if path.is_file())


def test_pipeline_cache_hits_on_second_scan(tmp_path: Path):
    src = tmp_path / "images"
    fx.save_png(fx.solid(), src / "a.png")
    fx.save_png(fx.patterned_with_two_colors(), src / "b.png")
    cfg = load_config()
    cache_dir = tmp_path / "cache"
    first = ScanCache(cfg, cache_dir=cache_dir)
    records1 = run_pipeline(src, cfg, cache=first)
    assert first.stats["stores"] > 0
    second = ScanCache(cfg, cache_dir=cache_dir)
    records2 = run_pipeline(src, cfg, cache=second)
    assert second.stats["hits"] > 0
    assert [r.verdict for r in records1] == [r.verdict for r in records2]
    assert [r.sha256 for r in records1] == [r.sha256 for r in records2]


def test_prompt_variants_writes_stable_variant_map_and_compare_groups(tmp_path: Path):
    base = "flat print, repeating graphic pattern, no shadow"
    report = {
        "schema_version": 1,
        "baseline": {"good": 2, "bad": 0, "good_rate": 1.0, "n": 2},
        "groups": {"fields": [], "phrases": [], "templates": []},
        "base_prompt_candidates": [{"prompt": base, "count": 1}],
    }
    prompt_report = tmp_path / "prompt-report.json"
    prompt_report.write_text(json.dumps(report), encoding="utf-8")
    out = tmp_path / "variants"
    result = generate_variants(prompt_report, out, max_base=1)
    assert Path(result["variant_map"]).is_file()
    entries = load_variant_map(result["variant_map"])
    assert entries and all(item.get("variant_id") and item.get("prompt_file_sha256") for item in entries)
    before_report = _report(tmp_path / "before.json", [_report_image(tmp_path / "a.png", "sa", "keep")])
    after_report = _report(tmp_path / "after.json", [_report_image(tmp_path / "b.png", "sb", "reject")])
    before_labels = tmp_path / "before-labels.tsv"
    after_labels = tmp_path / "after-labels.tsv"
    before_labels.write_text("filename\tlabel\tnote\tsource\tlocation\tsplit\tsieve_verdict\tsha256\na.png\tgood\t\ts\timages/a.png\tpool\tkeep\tsa\n", encoding="utf-8")
    after_labels.write_text("filename\tlabel\tnote\tsource\tlocation\tsplit\tsieve_verdict\tsha256\nb.png\tbad\t\ts\timages/b.png\tpool\treject\tsb\n", encoding="utf-8")
    before_map = tmp_path / "before-variant-map.jsonl"
    after_map = tmp_path / "after-variant-map.jsonl"
    variant_id = entries[0]["variant_id"]
    before_map.write_text(json.dumps({"variant_id": variant_id, "filename": "a.png", "sha256": "sa"}) + "\n", encoding="utf-8")
    after_map.write_text(json.dumps({"variant_id": variant_id, "filename": "b.png", "sha256": "sb"}) + "\n", encoding="utf-8")
    compared = compare_reports(before_report, after_report, before_labels=before_labels, after_labels=after_labels, before_variants=before_map, after_variants=after_map)
    assert compared["labels"]["before"]["variants"][variant_id]["good_rate"] == 1.0
    assert compared["labels"]["after"]["variants"][variant_id]["good_rate"] == 0.0


def test_triage_import_labels_writes_variant_map_under_meta(tmp_path: Path):
    root = tmp_path / "annotation"
    root.mkdir()
    (root / "labels.tsv").write_text("filename\tlabel\tnote\tsource\tlocation\tsieve_verdict\n", encoding="utf-8")
    TriageStore(root).migrate_annotation()
    source = tmp_path / "source.tsv"
    source.write_text(
        "filename\tlabel\tnote\tsource\tlocation\tsplit\tsieve_verdict\tsha256\n"
        "a.png\tgood\t\tvariant-batch\timages/a.png\tpool\tkeep\tsa\n",
        encoding="utf-8",
    )
    template = tmp_path / "template.jsonl"
    template.write_text(json.dumps({"variant_id": "v1-abc-baseline", "prompt_file": "prompts/01_baseline.txt", "prompt_file_sha256": "hash"}) + "\n", encoding="utf-8")
    result = triage_import_labels(root, TriageImportLabelsRequest(source=source, variant_map=template, variant_id="v1-abc-baseline"), allow_roots=[tmp_path])
    mapping = root / "meta" / "variant-map.jsonl"
    assert mapping.is_file()
    entries = load_variant_map(mapping)
    assert entries and entries[0]["variant_id"] == "v1-abc-baseline"
    assert entries[0]["filename"] == "a.png"
    assert result.get("variant_map") == str(mapping)
