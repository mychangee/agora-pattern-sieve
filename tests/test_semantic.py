from __future__ import annotations

from pathlib import Path

from PIL import Image

from pattern_sieve.dimensions.semantic import SemanticDimension, _stripped_prompt
from pattern_sieve.model import DimensionResult, Flag, PromptMeta, aggregate_verdict
from pattern_sieve.prompt_meta import parse_prompt


def make_meta(prompt: str) -> PromptMeta:
    return PromptMeta(
        prompt_base=prompt,
        prompt_full=None,
        prompt_source="png",
        fields=parse_prompt(prompt),
    )


def test_stripped_prompt_removes_negative_constraints():
    meta = make_meta("flat print, no shadow, no gradients, border-free seamless repeat, sparse composition, clouds, cream base")
    stripped = _stripped_prompt(meta)
    assert "no shadow" not in stripped
    assert "no gradients" not in stripped
    assert "border-free" not in stripped
    assert "clouds" in stripped
    assert "cream base" in stripped


def test_text_modes_full_stripped_structured():
    dim = SemanticDimension()
    meta = make_meta("flat print, no shadow, no gradients, sparse composition, clouds, dusty blue base")
    cfg = dict(dim.DEFAULT_CONFIG)
    full, mode_full = dim._text_query(meta, cfg)
    assert full == meta.prompt_effective and mode_full == "full"
    cfg["clip_text_mode"] = "stripped"
    stripped, mode_stripped = dim._text_query(meta, cfg)
    assert "no shadow" not in stripped and mode_stripped == "stripped"
    cfg["clip_text_mode"] = "structured"
    structured, mode_structured = dim._text_query(meta, cfg)
    assert "clouds" in structured and "dusty blue" in structured
    assert mode_structured.startswith("structured:")


def test_text_query_missing_prompt():
    dim = SemanticDimension()
    cfg = dict(dim.DEFAULT_CONFIG)
    text, mode = dim._text_query(None, cfg)
    assert text == ""


def test_ocr_filter_thresholds():
    dim = SemanticDimension()
    cfg = dict(dim.DEFAULT_CONFIG)
    image = Image.new("RGB", (100, 100), "white")
    hits = dim._ocr_filter(
        [
            ([[0, 0], [40, 0], [40, 40], [0, 40]], "hello", 0.95),
            ([[0, 0], [4, 0], [4, 4], [0, 4]], "x", 0.95),
            ([[0, 0], [40, 0], [40, 40], [0, 40]], "noise", 0.2),
        ],
        image,
        cfg,
    )
    assert len(hits) == 1
    assert hits[0]["text"] == "hello"


def test_info_flag_does_not_change_verdict():
    result = DimensionResult(dimension="semantic", flags=[Flag("semantic", "clip_similarity_low", "info", "low")])
    assert aggregate_verdict([result]) == "keep"
    result.flags.append(Flag("semantic", "ocr_text_detected", "warn", "text"))
    assert aggregate_verdict([result]) == "review"


def test_affects_verdict_flag_levels_are_config_driven():
    dim = SemanticDimension()
    assert dim.DEFAULT_CONFIG["clip_affects_verdict"] is False
    assert dim.DEFAULT_CONFIG["aesthetic_affects_verdict"] is True
    assert dim.DEFAULT_CONFIG["ocr_affects_verdict"] is False
    assert dim.DEFAULT_CONFIG["aesthetic_threshold"] == 4.5
    assert dim.DEFAULT_CONFIG["aesthetic_fail_threshold"] == 3.5
