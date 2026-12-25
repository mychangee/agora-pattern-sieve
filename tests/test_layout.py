from __future__ import annotations

from pathlib import Path

from pattern_sieve.dimensions.layout import LayoutDimension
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
    dim = LayoutDimension()
    cfg = dict(dim.DEFAULT_CONFIG)
    if config:
        cfg.update(config)
    return dim.measure(Path("x.png"), image, meta(prompt) if prompt else None, cfg)


def test_border_unexpected_when_prompt_border_free_but_framed():
    framed = fx.framed(fx.checkerboard((96, 96), 8))
    result = run(framed, "flat print, sparse composition, border free seamless repeat")
    assert "border_unexpected" in {f.code for f in result.flags}
    assert all(f.level == "warn" for f in result.flags)


def test_border_missing_when_prompt_wants_border_but_unframed():
    result = run(fx.checkerboard(), "flat print, neat solid border, sparse composition")
    assert "border_missing" in {f.code for f in result.flags}


def test_framed_image_has_border_measure():
    framed = run(fx.framed(fx.checkerboard((96, 96), 8)))
    plain = run(fx.checkerboard())
    assert framed.measures["has_border"] == 1.0
    assert plain.measures["has_border"] == 0.0


def test_seam_metric_and_flag():
    seamless = run(fx.seamless_stripes(), "border free seamless repeat")
    broken = run(fx.broken_seam(), "border free seamless repeat")
    assert seamless.measures["seam_lr"] < broken.measures["seam_lr"]
    assert "seam_broken" in {f.code for f in broken.flags}
    assert "seam_broken" not in {f.code for f in seamless.flags}


def test_sparse_vs_dense_coverage_and_flag():
    sparse = run(fx.sparse_motif(), "sparse composition, ample empty negative space")
    dense = run(fx.dense_texture(), "sparse composition, ample empty negative space")
    assert sparse.measures["content_coverage"] < dense.measures["content_coverage"]
    assert "density_mismatch" in {f.code for f in dense.flags}
    assert "density_mismatch" not in {f.code for f in sparse.flags}


def test_gradient_energy_and_flag():
    grad = run(fx.gradient(), "flat print, no gradients, no shadow")
    check = run(fx.checkerboard(), "flat print, no gradients, no shadow")
    assert grad.measures["gradient_energy"] > check.measures["gradient_energy"]
    assert "gradient_unexpected" in {f.code for f in grad.flags}


def test_centered_and_four_corner_flags():
    center = run(fx.sparse_motif(), "centered composition")
    assert "center_weak" not in {f.code for f in center.flags}
    corners = run(fx.corners_motif(), "four corner layout")
    assert "corners_weak" not in {f.code for f in corners.flags}


def test_no_prompt_skips_prompt_rules():
    result = run(fx.framed(fx.checkerboard((96, 96), 8)), prompt=None)
    assert result.flags == []

