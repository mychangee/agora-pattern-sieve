from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from pattern_sieve.labels import LabelError, read_labels
from pattern_sieve.prompt_analysis import (
    PromptAnalysisError,
    build_prompt_report,
    compare_reports,
    newcombe_diff_ci,
    wilson_ci,
    write_compare_outputs,
    write_prompt_report_outputs,
)
from pattern_sieve.prompt_variants import apply_transform, generate_variants
from pattern_sieve.triage import TriageError, TriageStore, export_validation

from . import fixtures as fx


def make_labels(path: Path, rows: list[dict[str, str]]) -> None:
    columns = ["filename", "label", "note", "source", "location", "split", "sieve_verdict", "sha256"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            full = {column: "" for column in columns}
            full.update(row)
            writer.writerow(full)


def label_row(name: str, label: str, *, sha: str = "", source: str = "s1", split: str = "baseline-161", note: str = "") -> dict[str, str]:
    return {
        "filename": name,
        "label": label,
        "note": note,
        "source": source,
        "location": f"images/{name}",
        "split": split,
        "sieve_verdict": "keep",
        "sha256": sha or hashlib.sha1(name.encode()).hexdigest(),
    }


def report_image(
    name: str,
    *,
    sha: str | None = None,
    verdict: str = "keep",
    prompt: str | None = None,
    fields: dict | None = None,
    flags: list[dict] | None = None,
    measures: dict[str, float] | None = None,
    dimension: str | None = None,
) -> dict:
    meta = {
        "prompt_full": prompt,
        "prompt_base": None,
        "prompt_source": "log" if prompt else "none",
        "fields": fields or {},
    }
    results = []
    if flags is not None or measures is not None:
        results.append(
            {
                "dimension": dimension or ("layout" if measures else "semantic"),
                "measures": measures or {},
                "flags": flags or [],
            }
        )
    return {
        "path": f"/tmp/report/{name}",
        "rel_path": name,
        "sha256": sha if sha is not None else hashlib.sha1(name.encode()).hexdigest(),
        "verdict": verdict,
        "width": 64,
        "height": 64,
        "meta": meta,
        "results": results,
    }


def write_report(path: Path, images: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema_version": 1, "images": images}, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def run_cli(*args: str):
    return subprocess.run(
        [sys.executable, "-m", "pattern_sieve", *args],
        text=True,
        capture_output=True,
    )


def test_labels_module_shared_reader_and_encodings(tmp_path: Path):
    path = tmp_path / "labels3.tsv"
    raw = "filename\tlabel\tnote\r\na.png\treviwe\t待定\r\na.png:Zone.Identifier\tgood\tx\r\nb.png\tGOOD\tok\r\n"
    path.write_bytes(raw.encode("gb18030"))
    table = read_labels(path)
    assert table.encoding == "gb18030"
    assert [row["filename"] for row in table.rows] == ["a.png", "b.png"]
    assert [row["label"] for row in table.rows] == ["review", "good"]
    assert table.rows[0]["sha256"] == ""
    bom = tmp_path / "bom.tsv"
    bom.write_bytes(b"\xef\xbb\xbf" + b"filename\tlabel\nc.png\tgood\n")
    assert read_labels(bom).encoding == "utf-8-sig"
    bad = tmp_path / "bad.tsv"
    bad.write_text("filename\tlabel\na.png\tweird\n", encoding="utf-8")
    with pytest.raises(LabelError) as info:
        read_labels(bad)
    assert info.value.code == "invalid_label"
    with pytest.raises(TriageError) as tinfo:
        TriageStore(tmp_path / "ann").load_labels(bad)
    assert tinfo.value.code == "invalid_label"


def test_wilson_and_newcombe_known_values():
    low, high = wilson_ci(8, 10)
    assert low == pytest.approx(0.4901568467, abs=1e-6)
    assert high == pytest.approx(0.9433190520, abs=1e-6)
    assert wilson_ci(0, 0) == (None, None)
    assert wilson_ci(0, 5)[0] == 0.0
    dlow, dhigh, diff = newcombe_diff_ci(5, 10, 8, 10)
    assert diff == pytest.approx(0.3)
    assert dlow == pytest.approx(-0.1066790157, abs=1e-6)
    assert dhigh == pytest.approx(0.5998756290, abs=1e-6)
    assert newcombe_diff_ci(0, 0, 5, 5) == (None, None, None)


def test_multi_report_merge_join_counts_and_exclusions(tmp_path: Path):
    labels = tmp_path / "labels.tsv"
    make_labels(
        labels,
        [
            label_row("a.png", "good", sha="sha-a"),
            label_row("b.png", "bad", sha="sha-b"),
            label_row("c.png", "review", sha="sha-c"),
            label_row("d.png", "", sha="sha-d"),
            label_row("e.png", "good", sha="sha-e-label"),
            label_row("f.png", "good", sha="sha-f"),
        ],
    )
    prompt_a = "flat print, sparse layout, sunflower"
    report1 = write_report(
        tmp_path / "r1.json",
        [
            report_image("a.png", sha="sha-a", prompt=prompt_a, verdict="keep"),
            report_image("b.png", sha="sha-b", prompt=None, verdict="reject"),
            report_image("c.png", sha="sha-c", prompt="flat print", verdict="review"),
            report_image("d.png", sha="sha-d", prompt="empty label prompt", verdict="keep"),
            report_image("x.png", sha="sha-x", prompt="unlabeled", verdict="review"),
        ],
    )
    report2 = write_report(
        tmp_path / "r2.json",
        [
            report_image("a.png", sha="sha-a", prompt=prompt_a, verdict="keep"),
            report_image("e.png", sha="sha-e-report", prompt="sha mismatch prompt", verdict="keep"),
            report_image("g.png", sha="sha-g1", prompt="g1"),
            report_image("g.png", sha="sha-g2", prompt="g2"),
        ],
    )
    result = build_prompt_report([report1, report2], labels, min_support=1)
    summary = result["summary"]
    assert summary["labels_total"] == 6
    assert summary["labels_good"] == 3 and summary["labels_bad"] == 1 and summary["labels_review"] == 1 and summary["labels_unlabeled"] == 1
    assert summary["joined"] == 4
    assert summary["joined_good"] == 1 and summary["joined_bad"] == 1 and summary["joined_review"] == 1
    assert summary["duplicate_report_images"] == 1
    assert summary["unlabeled_report_images"] == 1
    assert summary["labels_without_report"] == 1
    assert summary["sha_mismatch"] == 1
    assert summary["ambiguous"] == 1
    assert summary["no_prompt"] == 1
    assert result["baseline"] == {
        "good": 1,
        "bad": 1,
        "n": 2,
        "good_rate": 0.5,
        "wilson_low": result["baseline"]["wilson_low"],
        "wilson_high": result["baseline"]["wilson_high"],
    }
    assert result["excluded"]["labels_without_report"][0]["filename"] == "f.png"
    assert result["excluded"]["sha_mismatch"][0]["filename"] == "e.png"
    assert result["excluded"]["ambiguous"] == ["g.png"]


def test_prompt_groups_sources_flags_features_and_rules(tmp_path: Path):
    labels = tmp_path / "labels.tsv"
    rows = [
        label_row("a.png", "good", sha="sa", source="s1", note=""),
        label_row("b.png", "good", sha="sb", source="s1"),
        label_row("c.png", "bad", sha="sc", source="s2"),
        label_row("d.png", "bad", sha="sd", source="s2"),
        label_row("e.png", "good", sha="se", source="s1"),
        label_row("f.png", "review", sha="sf", source="s1"),
    ]
    make_labels(labels, rows)
    report = write_report(
        tmp_path / "report.json",
        [
            report_image(
                "a.png", sha="sa", verdict="keep",
                prompt="flat print, sparse layout, sunflower, sunflower, no shadow, bold oversized motifs",
                flags=[{"code": "density_mismatch", "dimension": "layout", "level": "warn", "reason": "x"}],
                measures={"edge_density": 1.0, "content_coverage": 0.9},
            ),
            report_image(
                "b.png", sha="sb", verdict="keep",
                prompt="flat print, sparse layout, sunflower",
                flags=[{"code": "density_mismatch", "dimension": "layout", "level": "warn", "reason": "x"}],
                measures={"edge_density": 1.2, "content_coverage": 0.9},
            ),
            report_image(
                "c.png", sha="sc", verdict="reject",
                prompt="flat print, sparse layout, dense texture, low bad phrase",
                flags=[{"code": "density_mismatch", "dimension": "layout", "level": "warn", "reason": "x"}],
                measures={"edge_density": 10.0, "content_coverage": 0.9},
            ),
            report_image(
                "d.png", sha="sd", verdict="reject",
                prompt="flat print, sparse layout, dense texture, low bad phrase",
                flags=[{"code": "other", "dimension": "layout", "level": "warn", "reason": "x"}],
                measures={"edge_density": 12.0, "content_coverage": 0.9},
            ),
            report_image(
                "e.png", sha="se", verdict="keep",
                prompt="flat print, sparse layout, sunflower, low bad phrase",
                measures={"edge_density": 1.1, "content_coverage": 0.9},
            ),
            report_image("f.png", sha="sf", verdict="review", prompt="flat print, sparse layout, sunflower"),
        ],
    )
    result = build_prompt_report([report], labels, min_support=2)
    fields = {item["key"]: item for item in result["groups"]["fields"]}
    phrases = {item["key"]: item for item in result["groups"]["phrases"]}
    templates = {item["key"]: item for item in result["groups"]["templates"]}
    assert fields["motif:sunflower"]["n"] == 3
    assert fields["motif:sunflower"]["good"] == 3
    assert fields["motif:sunflower"]["source_confounded"] is True
    assert fields["layout:sparse layout"]["n"] == 5
    assert fields["layout:sparse layout"]["good"] == 3
    assert fields["layout:sparse layout"]["source_inconsistent"] is True
    assert fields["layout:sparse layout"]["review"] == 1
    assert phrases["sunflower"]["good"] == 3 and phrases["sunflower"]["source_confounded"] is True
    assert phrases["sunflower"]["n"] == 3
    assert phrases["sunflower"]["review"] == 1
    assert templates["style=[flat print];layout=[sparse layout]"]["n"] == 4

    flags = {item["code"]: item for item in result["flag_diagnostics"]}
    assert flags["density_mismatch"]["good_hits"] == 2 and flags["density_mismatch"]["bad_hits"] == 1
    assert flags["density_mismatch"]["flag_conflict"] is True
    assert flags["other"]["flag_conflict"] is False

    features = {item["measure"]: item for item in result["feature_profiles"]}
    assert features["content_coverage"]["low_separation"] is True
    assert features["edge_density"]["good"]["median"] == pytest.approx(1.1)
    assert features["edge_density"]["bad"]["median"] == pytest.approx(11.0)
    assert features["edge_density"]["low_separation"] is False
    assert features["edge_density"]["good"]["q1"] <= features["edge_density"]["good"]["median"] <= features["edge_density"]["good"]["q3"]

    rules = {item["rule_id"]: item for item in result["conflict_rules"]}
    assert "negative_in_positive" in rules and rules["negative_in_positive"]["affected_n"] == 1
    assert "bold_vs_micro" not in rules
    assert "duplicate_segment" in rules and rules["duplicate_segment"]["affected_n"] == 1
    suggestion_kinds = {item["kind"] for item in result["rewrite_suggestions"]}
    assert {"move_negative", "dedupe_prompt"} <= suggestion_kinds
    assert any(item["kind"] == "remove_phrase" and item["target"] == "low bad phrase" for item in result["rewrite_suggestions"])
    assert any(item["kind"] == "keep_phrase" and item["target"] == "sunflower" for item in result["rewrite_suggestions"])
    assert result["base_prompt_candidates"]


def test_prompt_report_outputs_and_cli(tmp_path: Path):
    labels = tmp_path / "labels.tsv"
    make_labels(labels, [label_row("a.png", "good", sha="sa"), label_row("b.png", "bad", sha="sb")])
    report = write_report(
        tmp_path / "report.json",
        [
            report_image(
                "a.png", sha="sa", prompt="flat print, spacious layout, sunflower",
                measures={"edge_density": 2.0},
                flags=[{"code": "density_mismatch", "dimension": "layout", "level": "warn", "reason": "x"}],
            ),
            report_image("b.png", sha="sb", prompt="flat print, spacious layout", measures={"edge_density": 8.0}, flags=[]),
        ],
    )
    result = build_prompt_report([report], labels, min_support=1)
    out = tmp_path / "out"
    paths = write_prompt_report_outputs(result, out)
    payload = json.loads(Path(paths["json"]).read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1 and payload["inputs"]["min_support"] == 1
    tsv = Path(paths["tsv"]).read_text(encoding="utf-8").splitlines()
    assert tsv[0] == "kind\tkey\tn\treview\tgood\tbad\tgood_rate\twilson_low\twilson_high\tsupport_ok\tsource_confounded\tsource_inconsistent\tsources_json"
    assert any(line.startswith("phrase\tsunflower\t") for line in tsv)
    phrase_line = next(line for line in tsv if line.startswith("phrase\tsunflower\t"))
    cols = phrase_line.split("\t")
    assert cols[6] == "1.0000" and cols[7].startswith("0.2")
    md = Path(paths["md"]).read_text(encoding="utf-8")
    for heading in ("## 概要", "## 字段分组", "## 短语分组", "## flag 诊断", "## 图像特征画像", "## 冲突规则与改写建议", "## 方法说明"):
        assert heading in md
    assert "探索性分析" in md

    cli_out = tmp_path / "cli-out"
    proc = run_cli("prompt-report", str(report), "--labels", str(labels), "-o", str(cli_out), "--min-support", "1")
    assert proc.returncode == 0, proc.stderr
    assert (cli_out / "prompt-report.json").is_file()
    assert "二分类 good 1 / bad 1" in proc.stdout
    proc_bad = run_cli("prompt-report", str(tmp_path / "missing.json"), "--labels", str(labels), "-o", str(tmp_path / "bad-out"))
    assert proc_bad.returncode == 2 and "错误" in proc_bad.stderr


def test_manifest_version_labels_and_splits_filter(tmp_path: Path):
    root = tmp_path / "annotation"
    images = root / "images"
    images.mkdir(parents=True)
    rows = []
    images_meta = []
    for index, (name, label, split) in enumerate([("a.png", "good", "baseline-161"), ("b.png", "bad", "pool"), ("c.png", "review", "pool")], start=1):
        path = images / name
        fx.save_png(fx.patterned_with_two_colors((64 + 16 * index, 64 + 16 * index)), path)
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        rows.append(label_row(name, label, sha=sha, split=split))
        images_meta.append(report_image(name, sha=sha, prompt=f"flat print, phrase{index}"))
    make_labels(root / "labels.tsv", rows)
    report = write_report(tmp_path / "report.json", images_meta)
    version = export_validation(root, "v1", splits="baseline-161,pool", dry_run=False)
    version_labels = Path(version["labels"])
    result = build_prompt_report([report], version_labels, min_support=1)
    assert result["inputs"]["manifest_verified"] is True
    assert result["summary"]["joined"] == 3
    pool = build_prompt_report([report], version_labels, min_support=1, splits="pool")
    assert pool["summary"]["joined"] == 2
    assert pool["summary"]["excluded_by_split"] == 1
    assert pool["baseline"]["good"] == 0 and pool["baseline"]["bad"] == 1
    paths = write_prompt_report_outputs(pool, tmp_path / "pool-out")
    assert (Path(paths["json"])).is_file()
    version_labels.write_text(version_labels.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(PromptAnalysisError) as info:
        build_prompt_report([report], version_labels, min_support=1)
    assert info.value.code == "invalid_manifest"


def test_variants_transforms_layout_and_overwrite(tmp_path: Path):
    base = "flat print, repeating graphic pattern, sparse layout, bold oversized motifs, tiny dots, no shadow, low bad phrase, sunflower"
    report = {
        "schema_version": 1,
        "baseline": {"good": 5, "bad": 5, "n": 10, "good_rate": 0.5},
        "inputs": {"min_support": 2},
        "groups": {
            "fields": [],
            "phrases": [
                {"key": "low bad phrase", "n": 5, "good": 0, "bad": 5, "good_rate": 0.0, "support_ok": True},
                {"key": "sunflower", "n": 5, "good": 5, "bad": 0, "good_rate": 1.0, "support_ok": True},
            ],
            "templates": [],
        },
        "rewrite_suggestions": [
            {"kind": "remove_phrase", "target": "low bad phrase"},
            {"kind": "keep_phrase", "target": "sunflower"},
        ],
        "base_prompt_candidates": [{"prompt": base, "count": 1}],
    }
    report_path = tmp_path / "prompt-report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "variants"
    result = generate_variants(report_path, out, max_base=1)
    assert result["bases"] == 1 and result["written"] == 5 and result["skipped"] == 0
    manifest = [json.loads(line) for line in (out / "variants.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [item["variant"] for item in manifest] == ["baseline", "drop_repeat_pattern", "negatives_to_negative", "drop_dense_motifs", "keep_good_fields"]
    by_variant = {item["variant"]: item for item in manifest}
    assert "repeating graphic pattern" not in by_variant["drop_repeat_pattern"]["positive"]
    assert by_variant["negatives_to_negative"]["negative"] == "no shadow"
    assert "no shadow" not in by_variant["negatives_to_negative"]["positive"]
    assert "tiny dots" not in by_variant["drop_dense_motifs"]["positive"]
    assert "low bad phrase" not in by_variant["keep_good_fields"]["positive"]
    assert "sunflower" in by_variant["keep_good_fields"]["positive"]
    for item in manifest:
        content = (out / item["output_file"]).read_text(encoding="utf-8").rstrip("\n")
        assert " || " in content
        assert content == f"{item['positive']} || {item['negative']}"
    assert (out / "variants.tsv").is_file() and (out / "README.md").is_file()
    commands = (out / "suggested-commands.txt").read_text(encoding="utf-8")
    assert "image-creator --prompt-file" in commands and "01_baseline.txt" in commands
    with pytest.raises(PromptAnalysisError) as info:
        generate_variants(report_path, out, max_base=1)
    assert info.value.code == "output_not_empty"
    (out / "keep-me.txt").write_text("keep", encoding="utf-8")
    generate_variants(report_path, out, max_base=1, overwrite=True)
    assert (out / "keep-me.txt").read_text(encoding="utf-8") == "keep"

    # negative suffix preserved, no-op and duplicate skipping
    base_file = tmp_path / "bases.txt"
    base_file.write_text(
        "# comment\nflat print, no shadow || existing negative\nflat print\nflat print\nseamless repeat\n",
        encoding="utf-8",
    )
    out2 = tmp_path / "variants2"
    result2 = generate_variants(report_path, out2, base_file=base_file)
    manifest2 = [json.loads(line) for line in (out2 / "variants.jsonl").read_text(encoding="utf-8").splitlines()]
    assert result2["bases"] == 4
    first_neg = next(item for item in manifest2 if item["base_id"] == "01" and item["variant"] == "negatives_to_negative")
    assert first_neg["negative"] == "no shadow, existing negative"
    assert any(item["status"] == "skipped" and item["reason"] == "no_matching_segments" for item in manifest2)
    assert any(item["status"] == "skipped" and item["reason"] == "empty_positive" for item in manifest2)
    assert any(item["status"] == "skipped" and item["reason"].startswith("duplicate_of:") for item in manifest2)

    # direct transform behavior
    pos, neg, edits, reason = apply_transform(
        "drop_dense_motifs", ["flat print", "tiny dots"], [], low_targets=set(), baseline_rate=0.5
    )
    assert pos == ["flat print"] and reason is None and edits[0]["action"] == "remove"
    _, _, _, reason = apply_transform("drop_repeat_pattern", ["flat print"], [], low_targets=set(), baseline_rate=0.5)
    assert reason == "no_matching_segments"
    _, _, _, reason = apply_transform("keep_good_fields", ["flat print"], [], low_targets=set(), baseline_rate=None)
    assert reason == "no_baseline_rate"

    cli_out = tmp_path / "cli-variants"
    proc = run_cli(
        "prompt-variants", "--prompt-report", str(report_path), "--base-prompt", base, "-o", str(cli_out)
    )
    assert proc.returncode == 0, proc.stderr
    assert "变体生成" in proc.stdout
    assert proc.returncode == 0
    proc_bad = run_cli("prompt-variants", "--prompt-report", str(report_path), "--base-prompt", base, "-o", str(cli_out))
    assert proc_bad.returncode == 2 and "错误" in proc_bad.stderr


def test_compare_reports_labels_ci_outputs_and_errors(tmp_path: Path):
    before_report = write_report(
        tmp_path / "before.json",
        [
            report_image("a.png", sha="sa", verdict="keep", measures={"edge_density": 1.0}, flags=[{"code": "density_mismatch", "dimension": "layout", "level": "warn", "reason": "x"}]),
            report_image("b.png", sha="sb", verdict="reject", measures={"edge_density": 9.0}, flags=[]),
        ],
    )
    after_report = write_report(
        tmp_path / "after.json",
        [
            report_image("c.png", sha="sc", verdict="keep", measures={"edge_density": 2.0}, flags=[]),
            report_image("d.png", sha="sd", verdict="keep", measures={"edge_density": 3.0}, flags=[{"code": "border_missing", "dimension": "layout", "level": "warn", "reason": "x"}]),
            report_image("e.png", sha="se", verdict="review", measures={"edge_density": 4.0}, flags=[], ),
        ],
    )
    before_labels = tmp_path / "before-labels.tsv"
    after_labels = tmp_path / "after-labels.tsv"
    make_labels(before_labels, [label_row("a.png", "good", sha="sa"), label_row("b.png", "bad", sha="sb")])
    make_labels(after_labels, [label_row("c.png", "good", sha="sc"), label_row("d.png", "good", sha="sd"), label_row("e.png", "bad", sha="se")])
    result = compare_reports(before_report, after_report, before_labels=before_labels, after_labels=after_labels)
    before = result["reports"]["before"]
    after = result["reports"]["after"]
    assert before["total"] == 2 and after["total"] == 3
    assert before["verdicts"]["keep"]["count"] == 1 and after["verdicts"]["keep"]["count"] == 2
    flags = {item["code"]: item for item in result["reports"]["delta"]["flags"]}
    assert flags["density_mismatch"]["before_hits"] == 1 and flags["density_mismatch"]["after_hits"] == 0
    assert flags["border_missing"]["after_rate"] == pytest.approx(1 / 3)
    measures = {item["measure"]: item for item in result["reports"]["delta"]["measures"]}
    assert measures["edge_density"]["before_median"] == pytest.approx(5.0)
    assert measures["edge_density"]["after_median"] == pytest.approx(3.0)
    assert measures["edge_density"]["delta_median"] == pytest.approx(-2.0)
    labels = result["labels"]
    assert labels["before"]["good_rate"] == pytest.approx(0.5)
    assert labels["after"]["good_rate"] == pytest.approx(2 / 3)
    expected_low, expected_high, expected_diff = newcombe_diff_ci(1, 2, 2, 3)
    assert labels["delta"]["good_rate"] == pytest.approx(expected_diff)
    assert labels["delta"]["wilson_low"] == pytest.approx(expected_low)
    assert labels["delta"]["wilson_high"] == pytest.approx(expected_high)
    out = tmp_path / "compare-out"
    paths = write_compare_outputs(result, out)
    tsv = Path(paths["tsv"]).read_text(encoding="utf-8").splitlines()
    assert tsv[0] == "section\tmetric\tbefore_n\tbefore_value\tafter_n\tafter_value\tdelta\tdelta_ci_low\tdelta_ci_high\tnote"
    assert any(line.startswith("label\tgood_rate_delta\t") for line in tsv)
    md = Path(paths["md"]).read_text(encoding="utf-8")
    assert "## Verdict 对比" in md and "## 标签对比" in md and "Newcombe" in md

    single = compare_reports(before_report, after_report, before_labels=before_labels)
    assert single["labels"]["after"] is None and any("只提供了一边标签" in item for item in single["warnings"])
    # dimension mismatch warning
    mismatch = write_report(
        tmp_path / "mismatch.json",
        [report_image("z.png", verdict="keep", measures={"other": 1.0}, dimension="semantic")],
    )
    mismatched = compare_reports(before_report, mismatch)
    assert any("维度集合不一致" in item for item in mismatched["warnings"])
    empty = write_report(tmp_path / "empty.json", [])
    with pytest.raises(PromptAnalysisError) as info:
        compare_reports(before_report, empty)
    assert info.value.code == "empty_report"

    cli_out = tmp_path / "cli-compare"
    proc = run_cli(
        "compare", str(before_report), str(after_report),
        "--before-labels", str(before_labels), "--after-labels", str(after_labels),
        "-o", str(cli_out),
    )
    assert proc.returncode == 0, proc.stderr
    assert (cli_out / "compare.json").is_file()
    assert "对比：before 2 张，after 3 张" in proc.stdout
