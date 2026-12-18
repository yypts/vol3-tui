"""Tests for the argparse CLI without starting a terminal UI."""

from __future__ import annotations

import pytest

from vol3_tui.cli import (
    _resolve_download_symbols,
    _split_symbol_args,
    build_parser,
    main,
)


def test_symbol_dirs_can_be_repeated_and_semicolon_separated():
    parser = build_parser()
    args = parser.parse_args(
        [
            "--config",
            "custom.toml",
            "--symbol-dirs",
            "one;two",
            "--symbol-dirs",
            "three",
            "memory.raw",
        ]
    )
    assert args.image == "memory.raw"
    assert args.config == "custom.toml"
    assert _split_symbol_args(args.symbol_dirs) == ["one", "two", "three"]


def test_symbol_dirs_before_image_do_not_swallow_positional_argument():
    parser = build_parser()
    args = parser.parse_args(["--symbol-dirs", "symbols-dir", "memory.raw"])
    assert args.image == "memory.raw"
    assert args.symbol_dirs == ["symbols-dir"]


def test_download_flag_overrides_config_only_for_the_run():
    parser = build_parser()
    assert parser.parse_args(["memory.raw"]).download_symbols is None
    assert parser.parse_args(["memory.raw", "--download-symbols"]).download_symbols is True
    assert (
        parser.parse_args(["memory.raw", "--no-download-symbols"]).download_symbols
        is False
    )
    assert _resolve_download_symbols(True, None) is True
    assert _resolve_download_symbols(False, None) is False
    assert _resolve_download_symbols(False, True) is True
    assert _resolve_download_symbols(True, False) is False


def test_vol2_engine_flags_are_parsed():
    parser = build_parser()
    args = parser.parse_args(
        [
            "memory.raw",
            "--engine",
            "vol2",
            "--vol2-command",
            "/opt/volatility2/volatility",
            "--vol2-python",
            "/usr/bin/python2.7",
            "--vol2-path",
            "/opt/volatility2",
            "--vol2-profile",
            "Win7SP1x64",
        ]
    )
    assert args.engine == "vol2"
    assert args.vol2_command == "/opt/volatility2/volatility"
    assert args.vol2_python == "/usr/bin/python2.7"
    assert args.vol2_path == "/opt/volatility2"
    assert args.vol2_profile == "Win7SP1x64"
    defaults = parser.parse_args(["memory.raw"])
    assert defaults.engine is None
    assert defaults.vol2_command is None
    assert defaults.vol2_profile is None


def test_cli_passes_vol2_overrides_to_the_app(tmp_path, monkeypatch):
    import vol3_tui.app as app_module

    captured: dict[str, object] = {}

    class FakeApp:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        def run(self):
            return None

    monkeypatch.setattr(app_module, "Vol3TuiApp", FakeApp)
    image = tmp_path / "memory.raw"
    image.write_bytes(b"x")
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        '[engine]\nname = "vol3"\n[vol2]\nprofile = "Win7SP1x64"\n',
        encoding="utf-8",
    )

    assert (
        main(
            [
                str(image),
                "--config",
                str(config_path),
                "--engine",
                "vol2",
                "--vol2-python",
                " /usr/bin/python2.7 ",
                "--vol2-path",
                "/opt/volatility2",
                "--vol2-profile",
                " Win10x64 ",
            ]
        )
        == 0
    )
    config = captured["config"]
    assert config.engine == "vol2"
    assert config.vol2_python == "/usr/bin/python2.7"
    assert config.vol2_path == "/opt/volatility2"
    assert config.vol2_profile == "Win10x64"
    assert config.vol2_command == ""


def test_cli_passes_run_only_download_override_to_the_app(tmp_path, monkeypatch):
    import vol3_tui.app as app_module

    captured: dict[str, object] = {}

    class FakeApp:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        def run(self):
            return None

    monkeypatch.setattr(app_module, "Vol3TuiApp", FakeApp)
    image = tmp_path / "memory.raw"
    image.write_bytes(b"x")
    config_path = tmp_path / "config.toml"
    config_path.write_text("[network]\ndownload_symbols = true\n", encoding="utf-8")

    assert main([str(image), "--config", str(config_path)]) == 0
    assert captured["download_symbols"] is True
    assert captured["config"].download_symbols is True

    assert (
        main(
            [
                str(image),
                "--config",
                str(config_path),
                "--no-download-symbols",
            ]
        )
        == 0
    )
    assert captured["download_symbols"] is False
    # The persisted setting is a real config value, while the command-line
    # override is only for this run.
    assert captured["config"].download_symbols is True

    assert (
        main(
            [
                str(image),
                "--config",
                str(config_path),
                "--download-symbols",
            ]
        )
        == 0
    )
    assert captured["download_symbols"] is True


def test_help_and_missing_image_are_handled_by_argparse(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--help"])
    assert exit_info.value.code == 0
    assert "vol3-tui" in capsys.readouterr().out

    with pytest.raises(SystemExit) as exit_info:
        main([])
    assert exit_info.value.code == 2
    assert "必须提供内存镜像路径" in capsys.readouterr().err
