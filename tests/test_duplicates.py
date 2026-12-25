from __future__ import annotations

from pathlib import Path

from PIL import Image

from pattern_sieve.dimensions.duplicates import DuplicatesDimension
from pattern_sieve.model import ImageRecord
from pattern_sieve.scanner import file_sha256

from . import fixtures as fx


def make_record(path: Path):
    dim = DuplicatesDimension()
    with Image.open(path) as image:
        img = image.convert("RGB")
    result = dim.measure(path, img, None, dict(dim.DEFAULT_CONFIG))
    record = ImageRecord(path=path, rel_path=Path(path.name), sha256=file_sha256(path), results=[result])
    return record


def run_batch(paths, config=None):
    dim = DuplicatesDimension()
    cfg = dict(dim.DEFAULT_CONFIG)
    if config:
        cfg.update(config)
    records = []
    for path in paths:
        with Image.open(path) as image:
            img = image.convert("RGB")
        result = dim.measure(path, img, None, cfg)
        records.append(ImageRecord(path=path, rel_path=Path(path.name), sha256=file_sha256(path), results=[result]))
    flags = dim.finish_batch(records, cfg)
    return records, flags


def test_exact_duplicates_cluster(tmp_path: Path):
    a = fx.save_png(fx.patterned_with_two_colors(), tmp_path / "a.png")
    b = tmp_path / "b.png"
    b.write_bytes(a.read_bytes())
    _, flags = run_batch([a, b])
    assert any(f.code == "exact_duplicate" for f in flags.get(a, []))
    assert any(f.code == "exact_duplicate" for f in flags.get(b, []))


def test_resized_and_jpeg_near_duplicates_cluster(tmp_path: Path):
    original = fx.patterned_with_two_colors((256, 256))
    a = fx.save_png(original, tmp_path / "a.png")
    b = fx.save_png(original.resize((128, 128), Image.Resampling.LANCZOS), tmp_path / "b.png")
    c = tmp_path / "c.jpg"
    original.save(c, "JPEG", quality=80)
    records, flags = run_batch([a, b, c])
    assert any(f.code == "near_duplicate" for f in flags.get(a, []))
    assert any(f.code == "near_duplicate" for f in flags.get(b, []))
    assert any(f.code == "near_duplicate" for f in flags.get(c, []))


def test_unrelated_images_no_cluster(tmp_path: Path):
    a = fx.save_png(fx.checkerboard(), tmp_path / "a.png")
    b = fx.save_png(fx.gradient(), tmp_path / "b.png")
    _, flags = run_batch([a, b])
    assert flags == {}


def test_dhash_collision_rejected_by_color_gate(tmp_path: Path):
    a = fx.save_png(fx.solid(color=(230, 220, 200)), tmp_path / "a.png")
    b = fx.save_png(fx.solid(color=(30, 80, 200)), tmp_path / "b.png")
    _, flags = run_batch([a, b])
    assert flags == {}


def test_threshold_config_change(tmp_path: Path):
    original = fx.patterned_with_two_colors((256, 256))
    a = fx.save_png(original, tmp_path / "a.png")
    b = fx.save_png(original.resize((128, 128), Image.Resampling.LANCZOS), tmp_path / "b.png")
    _, flags = run_batch([a, b], config={"zmad_max": -1.0})
    assert flags == {}
