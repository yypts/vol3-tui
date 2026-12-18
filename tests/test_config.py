"""Tests for configuration persistence and path normalization."""

from __future__ import annotations

import os

import pytest

from vol3_tui.config import (
    AppConfig,
    ConfigError,
    load_config,
    normalize_symbol_dirs,
    render_config,
    save_config,
)


def test_missing_file_returns_defaults(tmp_path):
    config = load_config(tmp_path / "missing.toml")
    assert config.symbol_dirs == []
    assert config.export_dir == "~/vol3-tui-exports"
    assert config.show_logs is True
    assert config.download_symbols is False
    assert config.engine == "vol3"
    assert config.vol2_command == ""
    assert config.vol2_python == ""
    assert config.vol2_path == ""
    assert config.vol2_profile == ""


def test_config_round_trip(tmp_path):
    path = tmp_path / "nested" / "config.toml"
    original = AppConfig(
        symbol_dirs=["/tmp/symbols", "/data/isf"],
        export_dir="/tmp/exports",
        last_image="/tmp/image.raw",
        show_logs=False,
        download_symbols=True,
    )
    written = save_config(path, original)
    assert written == path
    loaded = load_config(path)
    assert loaded == original
    # The writer is atomic and leaves no temporary files behind.
    assert sorted(item.name for item in path.parent.iterdir()) == ["config.toml"]


def test_symbol_dirs_are_normalized_and_deduplicated(tmp_path):
    directory = tmp_path / "symbols"
    directory.mkdir()
    result = normalize_symbol_dirs(
        [str(directory), f"{directory}/", str(directory / "missing"), "", "  "]
    )
    assert result == [os.path.abspath(directory), os.path.abspath(directory / "missing")]
    assert len(result) == 2


def test_engine_and_vol2_settings_round_trip(tmp_path):
    path = tmp_path / "config.toml"
    original = AppConfig(
        engine="vol2",
        vol2_command="/opt/volatility2/volatility",
        vol2_python="/usr/bin/python2.7",
        vol2_path="/opt/volatility2",
        vol2_profile="Win7SP1x64",
    )
    save_config(path, original)
    loaded = load_config(path)
    assert loaded.engine == "vol2"
    assert loaded.vol2_command == "/opt/volatility2/volatility"
    assert loaded.vol2_python == "/usr/bin/python2.7"
    assert loaded.vol2_path == "/opt/volatility2"
    assert loaded.vol2_profile == "Win7SP1x64"
    text = path.read_text(encoding="utf-8")
    assert "[engine]" in text
    assert 'name = "vol2"' in text
    assert "[vol2]" in text
    assert 'profile = "Win7SP1x64"' in text


def test_invalid_engine_and_vol2_values_raise_config_error(tmp_path):
    path = tmp_path / "bad.toml"
    path.write_text('[engine]\nname = "vol1"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="engine"):
        load_config(path)
    path.write_text('[vol2]\nprofile = 42\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="vol2"):
        load_config(path)
    path.write_text('[vol2]\ncommand = ["volatility"]\n', encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)


def test_invalid_toml_raises_config_error(tmp_path):
    path = tmp_path / "broken.toml"
    path.write_text("[general\nsymbol_dirs = [", encoding="utf-8")
    with pytest.raises(ConfigError, match="无法读取配置"):
        load_config(path)


def test_invalid_value_types_raise_config_error(tmp_path):
    path = tmp_path / "bad.toml"
    path.write_text('[general]\nsymbol_dirs = "not-a-list"\n', encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)
    path.write_text('[ui]\nshow_logs = "yes"\n', encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)
    path.write_text("[network]\ndownload_symbols = 1\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)


def test_rendered_config_is_valid_toml(tmp_path):
    config = AppConfig(
        symbol_dirs=["/tmp/one", '/tmp/two "quoted"'],
        export_dir="/tmp/exports",
        last_image="/tmp/a\\b",
        show_logs=True,
    )
    text = render_config(config)
    path = tmp_path / "config.toml"
    path.write_text(text, encoding="utf-8")
    loaded = load_config(path)
    assert loaded.symbol_dirs == ["/tmp/one", '/tmp/two "quoted"']
    assert loaded.last_image == "/tmp/a\\b"
    assert "[network]" in text
    assert "download_symbols = false" in text


def test_save_config_creates_parent_and_does_not_leave_temp(tmp_path):
    path = tmp_path / "a" / "b" / "config.toml"
    save_config(path, AppConfig())
    assert path.is_file()
    assert [item.name for item in path.parent.iterdir()] == ["config.toml"]
