from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from pattern_sieve import models


def test_manifest_schema_and_hashes():
    manifest = models.load_manifest()
    assert manifest["manifest_version"] >= 1
    assert len(models.manifest_hash()) == 64
    required = {"clip_vit_b32_quantized", "clip_vit_b16_quantized", "aesthetic_laion_vit_b_32", "ocr_rapidocr"}
    assert required <= set(manifest["models"])
    for name, entry in manifest["models"].items():
        assert entry["kind"] in ("clip", "aesthetic_linear", "ocr_bundled")
        assert entry["files"]
        for spec in entry["files"]:
            assert len(spec["sha256"]) == 64
            assert spec["filename"]
            if entry.get("kind", "").startswith("ocr"):
                assert spec.get("package_path") is True
            else:
                assert spec.get("url") or spec.get("mirror_url")


def test_select_models_by_kind():
    manifest = models.load_manifest()
    clip = models._select_models(manifest, "clip")
    assert clip and all(entry["kind"] == "clip" for entry in clip.values())
    ocr = models._select_models(manifest, "ocr")
    assert ocr and all(entry["kind"] == "ocr_bundled" for entry in ocr.values())
    with pytest.raises(models.ModelError):
        models._select_models(manifest, "does-not-exist")


def test_fetch_and_verify_from_local_dir(tmp_path: Path, monkeypatch):
    payload = b"fake-onnx-model-bytes"
    digest = hashlib.sha256(payload).hexdigest()
    manifest = {
        "manifest_version": 1,
        "models": {
            "toy_model": {
                "kind": "clip",
                "embedding_dim": 512,
                "files": [
                    {
                        "role": "vision",
                        "filename": "toy.onnx",
                        "url": "https://example.invalid/toy.onnx",
                        "sha256": digest,
                        "size": len(payload),
                    }
                ],
            }
        },
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    local_dir = tmp_path / "local"
    local_dir.mkdir()
    (local_dir / "toy.onnx").write_bytes(payload)
    cache = tmp_path / "cache"
    monkeypatch.setattr(models, "MANIFEST_PATH", manifest_path)
    monkeypatch.setattr(models, "cache_dir", lambda: cache)
    updates = []
    results = models.fetch_models(
        model_dir=str(local_dir),
        quiet=True,
        progress=lambda done, total, label: updates.append((done, total, label)),
    )
    assert results == {"toy.onnx": "copied"}
    assert updates[0] == (0, len(payload), "")
    assert updates[-1] == (len(payload), len(payload), "toy.onnx")
    assert (cache / "toy.onnx").read_bytes() == payload
    assert models.verify_models() == []
    (cache / "toy.onnx").write_bytes(b"tampered")
    assert models.verify_models()


def test_verify_reports_missing(tmp_path: Path, monkeypatch):
    manifest = {
        "manifest_version": 1,
        "models": {
            "toy": {
                "kind": "clip",
                "files": [
                    {
                        "role": "text",
                        "filename": "missing.onnx",
                        "url": "https://example.invalid/missing.onnx",
                        "sha256": "0" * 64,
                        "size": 1,
                    }
                ],
            }
        },
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(models, "MANIFEST_PATH", manifest_path)
    monkeypatch.setattr(models, "cache_dir", lambda: tmp_path / "empty-cache")
    errors = models.verify_models()
    assert errors and "missing" in errors[0]


def test_ocr_bundled_status_uses_package():
    rows = models.model_status(only="ocr")
    assert rows
    if all(row["status"] == "missing_extra" for row in rows):
        pytest.skip("rapidocr extra not installed")
    assert all(row["status"] == "bundled" for row in rows)
