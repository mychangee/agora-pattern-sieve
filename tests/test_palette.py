from __future__ import annotations

from pathlib import Path

from PIL import Image

from pattern_sieve.dimensions.palette import PaletteDimension
from pattern_sieve.model import PromptMeta
from pattern_sieve.prompt_meta import parse_prompt

from . import fixtures as fx


def meta(prompt: str) -> PromptMeta:
    return PromptMeta(
        prompt_base=prompt,
        prompt_full=None,
        prompt_source="png",
        fields=parse_prompt(prompt),
    )


def run(image, prompt: str | None = None, config=None):
    dim = PaletteDimension()
    cfg = dict(dim.DEFAULT_CONFIG)
    if config:
        cfg.update(config)
    return dim.measure(Path("x.png"), image, meta(prompt) if prompt else None, cfg)


def test_base_match_and_mismatch():
    beige = fx.solid(color=(245, 235, 215))
    blue = fx.solid(color=(40, 90, 190))
    match = run(beige, "flat print, cream base")
    assert "base_mismatch" not in {f.code for f in match.flags}
    mismatch = run(blue, "flat print, cream base")
    assert "base_mismatch" in {f.code for f in mismatch.flags}


def test_black_and_white_violation_fails():
    colored = run(fx.saturated_image(), "flat print, black and white, cream base")
    assert any(f.code == "bw_violation" and f.level == "fail" for f in colored.flags)
    gray = run(fx.solid(color=(128, 128, 128)), "flat print, black and white")
    assert "bw_violation" not in {f.code for f in gray.flags}


def test_muted_prompt_high_saturation_warns():
    result = run(fx.saturated_image(), "muted peach cream, pastel illustration, cream base")
    assert "saturation_high" in {f.code for f in result.flags}


def test_colors_absent_warns():
    blue = fx.solid(color=(20, 60, 190))
    result = run(blue, "flat print, warm rust, cream base")
    assert "colors_absent" in {f.code for f in result.flags}


def test_unknown_color_phrase_skipped():
    blue = fx.solid(color=(20, 60, 190))
    result = run(blue, "flat print, zqx unknown color, dusty blue base")
    assert "colors_absent" not in {f.code for f in result.flags}


def test_no_prompt_no_flags():
    result = run(fx.solid(), prompt=None)
    assert result.flags == []
    assert "top" in result.artifacts
