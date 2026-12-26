from __future__ import annotations

from pathlib import Path

import pytest

from pattern_sieve.config import ConfigError, config_hash, load_config


def test_default_config_has_all_dimensions_enabled():
    cfg = load_config()
    assert set(cfg) == {"technical", "layout", "palette", "metadata", "duplicates", "semantic"}
    assert all(cfg[name]["enabled"] is True for name in cfg if name != "semantic")
    assert cfg["semantic"]["enabled"] is False
    assert cfg["semantic"]["ocr_enabled"] is True
    assert cfg["semantic"]["clip_affects_verdict"] is False


def test_override_changes_value_and_hash(tmp_path: Path):
    base = load_config()
    path = tmp_path / "sieve.toml"
    path.write_text("[technical]\nluma_std_fail = 9.5\n\n[duplicates]\ndhash_max = 7\n", encoding="utf-8")
    cfg = load_config(path)
    assert cfg["technical"]["luma_std_fail"] == 9.5
    assert cfg["duplicates"]["dhash_max"] == 7
    assert config_hash(cfg) != config_hash(base)
    assert config_hash(load_config(path)) == config_hash(cfg)


def test_unknown_dimension_and_key_rejected(tmp_path: Path):
    path = tmp_path / "bad.toml"
    path.write_text("[unknown]\nx = 1\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)
    path.write_text("[technical]\nnot_a_key = 1\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)


def test_type_mismatch_rejected(tmp_path: Path):
    path = tmp_path / "badtype.toml"
    path.write_text("[technical]\nenabled = \"yes\"\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)
    path.write_text("[duplicates]\ndhash_max = 1.5\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)


def test_missing_config_file_raises():
    with pytest.raises(ConfigError):
        load_config(Path("/nonexistent/sieve.toml"))
