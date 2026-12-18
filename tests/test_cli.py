"""Tests for the argparse CLI without starting a terminal UI."""

from __future__ import annotations

import pytest

from vol3_tui.cli import _split_symbol_args, build_parser, main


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


def test_help_and_missing_image_are_handled_by_argparse(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--help"])
    assert exit_info.value.code == 0
    assert "vol3-tui" in capsys.readouterr().out

    with pytest.raises(SystemExit) as exit_info:
        main([])
    assert exit_info.value.code == 2
    assert "必须提供内存镜像路径" in capsys.readouterr().err
