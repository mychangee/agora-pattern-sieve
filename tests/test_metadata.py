from __future__ import annotations

from pathlib import Path

from pattern_sieve.dimensions.metadata import MetadataDimension
from pattern_sieve.scanner import build_prompt_meta, read_metadata

from . import fixtures as fx


def run(path: Path, meta=None):
    dim = MetadataDimension()
    if meta is None:
        meta = build_prompt_meta(read_metadata(path))
    return dim.measure(path, None, meta, dict(dim.DEFAULT_CONFIG))


def test_normal_metadata_consistent(tmp_path: Path):
    meta = fx.metadata(content_sha256="abcdef1234567890")
    path = fx.save_png(fx.solid(), tmp_path / "sd-portrait_12345_abcdef12.png", meta)
    result = run(path)
    assert result.flags == []


def test_renamed_file_warns(tmp_path: Path):
    path = fx.save_png(fx.solid(), tmp_path / "renamed.png", fx.metadata(content_sha256="abcdef1234567890"))
    result = run(path)
    assert "filename_mismatch" in {f.code for f in result.flags}


def test_changed_seed_warns(tmp_path: Path):
    meta = fx.metadata(seed="99999", content_sha256="abcdef1234567890")
    path = fx.save_png(fx.solid(), tmp_path / "sd-portrait_12345_abcdef12.png", meta)
    result = run(path)
    assert "filename_mismatch" in {f.code for f in result.flags}


def test_missing_prompt_warns(tmp_path: Path):
    path = fx.save_png(fx.solid(), tmp_path / "x.png")
    result = run(path)
    codes = {f.code for f in result.flags}
    assert "missing_prompt" in codes
    assert "missing_metadata" in codes


def test_content_sha_not_compared_to_file_hash(tmp_path: Path):
    meta = fx.metadata(content_sha256="00000000deadbeef")
    path = fx.save_png(fx.solid(), tmp_path / "sd-portrait_12345_00000000.png", meta)
    result = run(path)
    assert result.flags == []


def test_no_fail_flags(tmp_path: Path):
    path = fx.save_png(fx.solid(), tmp_path / "x.png")
    result = run(path)
    assert all(f.level == "warn" for f in result.flags)
