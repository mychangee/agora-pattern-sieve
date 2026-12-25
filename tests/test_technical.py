from __future__ import annotations

from pathlib import Path

from PIL import Image

from pattern_sieve.dimensions.technical import TechnicalDimension

from . import fixtures as fx


def run(image, path=Path("x.png"), config=None):
    dim = TechnicalDimension()
    cfg = dict(dim.DEFAULT_CONFIG)
    if config:
        cfg.update(config)
    return dim.measure(path, image, None, cfg)


def test_decode_failure_flags_fail():
    result = run(None)
    assert result.flags[0].code == "decode_failed"
    assert result.flags[0].level == "fail"


def test_solid_image_is_near_uniform_fail():
    result = run(fx.solid())
    codes = {f.code for f in result.flags}
    assert "near_uniform" in codes
    assert any(f.code == "near_uniform" and f.level == "fail" for f in result.flags)


def test_blurred_checkerboard_has_lower_sharpness_than_sharp():
    sharp = run(fx.checkerboard())
    blurred = run(fx.blurred(fx.checkerboard(), 5))
    assert sharp.measures["laplacian_var"] > blurred.measures["laplacian_var"] * 2


def test_sparse_motif_not_near_uniform():
    result = run(fx.sparse_motif())
    assert "near_uniform" not in {f.code for f in result.flags}
    assert result.measures["luma_std"] > 20


def test_white_and_black_trigger_exposure_warnings():
    white = run(fx.solid(color=(255, 255, 255)))
    black = run(fx.solid(color=(0, 0, 0)))
    assert "bright_clipped" in {f.code for f in white.flags}
    assert "dark_clipped" in {f.code for f in black.flags}


def test_alpha_image_is_composited():
    image = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    result = run(image)
    assert result.measures["luma_mean"] == 255.0
    assert "near_uniform" in {f.code for f in result.flags}


def test_too_small_image_fails():
    result = run(fx.solid(size=(32, 32)))
    assert "too_small" in {f.code for f in result.flags}
    assert any(f.code == "too_small" and f.level == "fail" for f in result.flags)


def test_normal_pattern_has_no_fail():
    result = run(fx.patterned_with_two_colors())
    assert not [f for f in result.flags if f.level == "fail"]
