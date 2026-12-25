from __future__ import annotations

import json
from pathlib import Path

from pattern_sieve.config import load_config
from pattern_sieve.model import DimensionResult, Flag, ImageRecord, PromptFields, PromptMeta
from pattern_sieve.report import build_report, write_report

from . import fixtures as fx


def meta():
    return PromptMeta(
        prompt_base="flat print, no shadow, dust blue base",
        prompt_full=None,
        prompt_source="png",
        fields=PromptFields(base="dust blue"),
        seed="1",
        style="sd-portrait",
        timestamp="2026-01-01T00:00:00Z",
        content_sha256="abcdef1234567890",
    )


def make_record(tmp_path: Path, name: str, verdict: str, flags: list[Flag]) -> ImageRecord:
    path = fx.save_png(fx.patterned_with_two_colors(), tmp_path / name)
    result = DimensionResult(
        dimension="technical",
        measures={"luma_std": 50.0},
        flags=flags,
    )
    return ImageRecord(
        path=path,
        rel_path=Path(name),
        sha256="abc",
        width=128,
        height=128,
        meta=meta(),
        results=[result],
        verdict=verdict,
    )


def test_write_report_outputs_and_schema(tmp_path: Path):
    records = [
        make_record(
            tmp_path,
            "c.png",
            "keep",
            [],
        ),
        make_record(
            tmp_path,
            "a.png",
            "reject",
            [Flag("technical", "near_uniform", "fail", "近纯色", {"luma_std": 3.0})],
        ),
        make_record(
            tmp_path,
            "b.png",
            "review",
            [Flag("layout", "density_mismatch", "warn", "密度偏高", {"content_coverage": 0.9})],
        ),
    ]
    cfg = load_config()
    out = tmp_path / "out"
    paths = write_report(out, records, tmp_path, cfg)
    assert all(p.exists() for p in paths.values())
    report = json.loads(paths["json"].read_text(encoding="utf-8"))
    assert report["schema_version"] == 1
    assert report["tool_version"]
    assert report["root"] == str(tmp_path.resolve())
    assert report["config_hash"]
    assert [img["rel_path"] for img in report["images"]] == ["a.png", "b.png", "c.png"]
    reject = report["images"][0]
    assert reject["verdict"] == "reject"
    assert reject["flags"][0]["code"] == "near_uniform"
    assert reject["flags"][0]["evidence"]["luma_std"] == 3.0
    assert reject["meta"]["fields"]["base"] == "dust blue"

    tsv = paths["tsv"].read_text(encoding="utf-8").splitlines()
    assert tsv[0].startswith("rel_path\tverdict")
    assert len(tsv) == 4
    assert tsv[1].split("\t")[:2] == ["a.png", "reject"]

    html_text = paths["html"].read_text(encoding="utf-8")
    assert "data:image/jpeg;base64" in html_text
    pos_reject = html_text.index('data-verdict="reject"')
    pos_review = html_text.index('data-verdict="review"')
    pos_keep = html_text.index('data-verdict="keep"')
    assert pos_reject < pos_review < pos_keep


def test_build_report_is_deterministic_in_images(tmp_path: Path):
    records = [make_record(tmp_path, "a.png", "keep", [])]
    cfg = load_config()
    first = build_report(records, tmp_path, cfg)
    second = build_report(records, tmp_path, cfg)
    assert first["images"] == second["images"]
    assert first["config_hash"] == second["config_hash"]


def test_tsv_escapes_tabs_in_prompt_field(tmp_path: Path):
    records = [make_record(tmp_path, "a.png", "keep", [])]
    records[0].meta = PromptMeta(
        prompt_base="x\ty",
        prompt_full=None,
        prompt_source="png",
        fields=PromptFields(base="cream"),
    )
    out = write_report(tmp_path / "out", records, tmp_path, load_config())
    lines = out["tsv"].read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
