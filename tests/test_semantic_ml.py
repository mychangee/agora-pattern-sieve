from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from pattern_sieve.dimensions.semantic import SemanticDimension
from pattern_sieve.model import aggregate_verdict
from pattern_sieve.models import ModelError, verify_models
from pattern_sieve.scanner import build_prompt_meta, read_metadata

from . import fixtures as fx

pytestmark = pytest.mark.ml


def _meta(prompt: str, tmp_path: Path) -> tuple[Path, object]:
    meta = fx.metadata(prompt=prompt, seed="111", content_sha256="abcdef1234567890")
    path = fx.save_png(fx.patterned_with_two_colors(), tmp_path / "sd-portrait_111_abcdef12.png", meta)
    return path, build_prompt_meta(read_metadata(path))


def test_models_verify_all_required():
    assert verify_models() == []


def test_semantic_clip_aesthetic_and_batch_consistency(tmp_path: Path):
    path, meta = _meta("flat print, no shadow, sparse composition, dusty blue base", tmp_path)
    dim = SemanticDimension()
    cfg = dict(dim.DEFAULT_CONFIG)
    cfg.update({"enabled": True, "clip_enabled": True, "aesthetic_enabled": True, "ocr_enabled": False})
    image = Image.open(path).convert("RGB")
    single = dim.measure_batch([(path, image, meta)], cfg)[path]
    assert -1.0 <= single.measures["clip_similarity"] <= 1.0
    assert isinstance(single.measures["aesthetic_score"], float)
    batch = dim.measure_batch([(path, image, meta), (path, image, meta)], cfg)[path]
    for key in ("clip_similarity", "aesthetic_score"):
        assert abs(single.measures[key] - batch.measures[key]) < 1e-4


def test_semantic_clip_threshold_and_info_level(tmp_path: Path):
    path, meta = _meta("flat print, dusty blue base", tmp_path)
    dim = SemanticDimension()
    cfg = dict(dim.DEFAULT_CONFIG)
    cfg.update(
        {
            "enabled": True,
            "clip_enabled": True,
            "aesthetic_enabled": False,
            "ocr_enabled": False,
            "clip_threshold": 1.1,
            "clip_affects_verdict": False,
        }
    )
    result = dim.measure_batch([(path, Image.open(path).convert("RGB"), meta)], cfg)[path]
    codes = {f.code for f in result.flags}
    assert "clip_similarity_low" in codes
    assert all(f.level == "info" for f in result.flags)
    assert aggregate_verdict([result]) == "keep"
    cfg["clip_affects_verdict"] = True
    result2 = dim.measure_batch([(path, Image.open(path).convert("RGB"), meta)], cfg)[path]
    assert any(f.code == "clip_similarity_low" and f.level == "warn" for f in result2.flags)


def test_semantic_ocr_detects_text(tmp_path: Path):
    image = Image.new("RGB", (512, 512), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 96)
    draw.text((60, 180), "HELLO SALE", fill="black", font=font)
    path = tmp_path / "text.png"
    image.save(path)
    meta = build_prompt_meta(read_metadata(path))
    dim = SemanticDimension()
    cfg = dict(dim.DEFAULT_CONFIG)
    cfg.update(
        {
            "enabled": True,
            "clip_enabled": False,
            "aesthetic_enabled": False,
            "ocr_enabled": True,
            "ocr_affects_verdict": False,
        }
    )
    result = dim.measure_batch([(path, image, meta)], cfg)[path]
    assert result.measures.get("ocr_text_count", 0) >= 1
    flag = next(f for f in result.flags if f.code == "ocr_text_detected")
    assert flag.level == "info"
    assert "HELLO" in flag.evidence["snippets"][0]["text"].upper()


def test_missing_model_file_raises(tmp_path: Path, monkeypatch):
    dim = SemanticDimension()
    cfg = dict(dim.DEFAULT_CONFIG)
    cfg.update({"enabled": True, "clip_enabled": True, "ocr_enabled": False, "aesthetic_enabled": False, "clip_model": "missing_model"})
    with pytest.raises(ModelError):
        dim.measure_batch([(tmp_path / "x.png", Image.new("RGB", (16, 16)), None)], cfg)


def test_long_prompt_truncation_and_alpha_nonsquare_preprocess(tmp_path: Path):
    dim = SemanticDimension()
    cfg = dict(dim.DEFAULT_CONFIG)
    dim._load_clip(cfg)
    long_text = "pattern " * 200
    embs, lengths, truncated = dim._embed_texts([long_text], cfg)
    assert embs.shape == (1, 512)
    assert truncated == [True]
    assert lengths[0] > 77
    image = Image.new("RGBA", (320, 160), (200, 100, 50, 128))
    batch = dim._preprocess_images([image], cfg)
    assert batch.shape == (1, 3, 224, 224)


def test_aesthetic_family_mismatch_raises():
    dim = SemanticDimension()
    dim._clip_model = "fake"
    dim._clip_entry = {"embedding_dim": 512, "clip_family": "clip-vit-base-patch16"}
    cfg = dict(dim.DEFAULT_CONFIG)
    cfg["aesthetic_model"] = "aesthetic_laion_vit_b_32"
    with pytest.raises(ModelError):
        dim._load_aesthetic(cfg)


def test_aesthetic_low_rejects_and_warn_reviews(tmp_path: Path):
    path, meta = _meta("flat print, no shadow, dusty blue base", tmp_path)
    image = Image.open(path).convert("RGB")
    dim = SemanticDimension()
    cfg = dict(dim.DEFAULT_CONFIG)
    cfg.update(
        {
            "enabled": True,
            "clip_enabled": False,
            "aesthetic_enabled": True,
            "ocr_enabled": False,
            "aesthetic_fail_threshold": 99.0,
            "aesthetic_threshold": 99.0,
        }
    )
    result = dim.measure_batch([(path, image, meta)], cfg)[path]
    too_low = next(f for f in result.flags if f.code == "aesthetic_too_low")
    assert too_low.level == "fail"
    assert aggregate_verdict([result]) == "reject"
    cfg["aesthetic_fail_threshold"] = -99.0
    result2 = dim.measure_batch([(path, image, meta)], cfg)[path]
    low = next(f for f in result2.flags if f.code == "aesthetic_low")
    assert low.level == "warn"
    assert aggregate_verdict([result2]) == "review"
    cfg["aesthetic_affects_verdict"] = False
    result3 = dim.measure_batch([(path, image, meta)], cfg)[path]
    assert all(f.level == "info" for f in result3.flags)
    assert aggregate_verdict([result3]) == "keep"
