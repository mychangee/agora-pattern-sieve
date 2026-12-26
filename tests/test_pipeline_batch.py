from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from pattern_sieve import pipeline
from pattern_sieve.model import DimensionResult, Flag

from . import fixtures as fx


class SingleDim:
    name = "single"
    DEFAULT_CONFIG = {"enabled": True}

    def measure(self, path, image, meta, config):
        return DimensionResult(dimension="single", measures={"ok": 1.0})


class BatchDim:
    name = "batch"
    DEFAULT_CONFIG = {"enabled": True, "batch_size": 2}

    def __init__(self):
        self.calls = []

    def measure(self, path, image, meta, config):
        return DimensionResult(dimension="batch")

    def measure_batch(self, items, config):
        self.calls.append([path.name for path, _, _ in items])
        out = {}
        for path, image, meta in items:
            out[path] = DimensionResult(
                dimension="batch",
                flags=[] if image is not None else [Flag("batch", "decode_failed", "warn", "bad")],
            )
        return out


def test_pipeline_uses_batch_hook_and_chunks(tmp_path: Path, monkeypatch):
    for name in ("a.png", "b.png", "c.png"):
        fx.save_png(fx.solid(), tmp_path / name)
    batch = BatchDim()
    monkeypatch.setattr(pipeline, "discover_dimensions", lambda: {"single": SingleDim(), "batch": batch})
    cfg = {"single": {"enabled": True}, "batch": {"enabled": True, "batch_size": 2}}
    updates = []
    records = pipeline.run_pipeline(tmp_path, cfg, progress=lambda done, total, label: updates.append((done, total, label)))
    assert [r.verdict for r in records] == ["keep", "keep", "keep"]
    assert [len(r.results) for r in records] == [2, 2, 2]
    assert batch.calls == [["a.png", "b.png"], ["c.png"]]
    assert updates[0] == (0, 3, "")
    assert [u[0] for u in updates] == [0, 1, 2, 3]
    assert updates[-1] == (3, 3, "c.png")


def test_pipeline_batch_dim_skips_corrupt_image(tmp_path: Path, monkeypatch):
    fx.save_png(fx.solid(), tmp_path / "ok.png")
    (tmp_path / "broken.png").write_bytes(b"bad")
    batch = BatchDim()
    monkeypatch.setattr(pipeline, "discover_dimensions", lambda: {"batch": batch})
    cfg = {"batch": {"enabled": True, "batch_size": 4}}
    records = pipeline.run_pipeline(tmp_path, cfg)
    by_name = {r.path.name: r for r in records}
    assert len(records) == 2
    assert by_name["broken.png"].verdict == "review"
