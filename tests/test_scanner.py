from __future__ import annotations

from pathlib import Path

from PIL import Image

from pattern_sieve.scanner import build_prompt_meta, read_metadata, scan_images
from pattern_sieve.prompt_meta import parse_prompt

from . import fixtures as fx


def test_scan_images_filters_extensions_and_sorts(tmp_path: Path):
    fx.save_png(fx.solid(), tmp_path / "b.png")
    fx.save_png(fx.solid(), tmp_path / "sub" / "a.png")
    (tmp_path / "note.txt").write_text("not an image", encoding="utf-8")
    found = scan_images(tmp_path)
    assert [p.relative_to(tmp_path).as_posix() for p in found] == ["b.png", "sub/a.png"]
    flat = scan_images(tmp_path, recursive=False)
    assert [p.name for p in flat] == ["b.png"]


def test_scan_images_skips_symlinks(tmp_path: Path):
    real = fx.save_png(fx.solid(), tmp_path / "real.png")
    link = tmp_path / "link.png"
    link.symlink_to(real)
    assert scan_images(tmp_path) == [real]


def test_read_metadata_from_png(tmp_path: Path):
    path = fx.save_png(fx.solid(), tmp_path / "img.png", fx.metadata())
    raw = read_metadata(path)
    assert raw.decode_ok
    assert raw.prompt_source == "png"
    assert raw.prompt and raw.prompt.startswith("flat print")
    assert raw.seed == "12345"
    assert raw.style == "sd-portrait"
    assert raw.content_sha256 == "abcdef1234567890"
    assert raw.width == 128 and raw.height == 128
    assert len(raw.file_sha256) == 64


def test_read_metadata_log_fallback_and_per_directory(tmp_path: Path):
    img_dir = tmp_path / "4"
    img = fx.save_png(fx.solid(), img_dir / "pic.png")
    fx.write_log(
        img_dir,
        [("pic.png", "full prompt, dusty blue base", "999", "sd-portrait", "2026-01-01T00:00:00Z")],
    )
    raw = read_metadata(img)
    assert raw.prompt_source == "log"
    assert raw.prompt_full == "full prompt, dusty blue base"
    assert raw.seed == "999"
    meta = build_prompt_meta(raw)
    assert meta.prompt_effective == "full prompt, dusty blue base"
    assert meta.fields == parse_prompt("full prompt, dusty blue base")


def test_read_metadata_missing_prompt_is_none(tmp_path: Path):
    path = fx.save_png(fx.solid(), tmp_path / "plain.png")
    raw = read_metadata(path)
    assert raw.prompt is None
    assert raw.prompt_source == "none"
    meta = build_prompt_meta(raw)
    assert meta.prompt_effective is None


def test_read_metadata_corrupt_file_does_not_raise(tmp_path: Path):
    path = tmp_path / "broken.png"
    path.write_bytes(b"not a png")
    raw = read_metadata(path)
    assert not raw.decode_ok
    assert raw.width == 0 and raw.height == 0
    assert len(raw.file_sha256) == 64


def test_read_metadata_alpha_image(tmp_path: Path):
    image = Image.new("RGBA", (32, 32), (255, 0, 0, 128))
    path = fx.save_png(image, tmp_path / "alpha.png")
    raw = read_metadata(path)
    assert raw.decode_ok
    assert raw.width == 32
