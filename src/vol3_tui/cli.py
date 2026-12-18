"""Command-line entry point for vol3-tui."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .config import (
    AppConfig,
    ConfigError,
    default_config_path,
    load_config,
    normalize_symbol_dirs,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vol3-tui",
        description=(
            "离线分析内存镜像的 Volatility 3 终端界面。"
            "插件通过 Volatility Python API 调用，符号表只从本地读取。"
        ),
        epilog=(
            "示例:\n"
            "  vol3-tui memory.raw\n"
            "  vol3-tui memory.lime --symbol-dirs ~/symbols --symbol-dirs /data/isf\n"
            "  vol3-tui memory.lime --symbol-dirs '~/symbols;/data/isf'\n\n"
            "符号表: Windows 使用本地 ISF（PDB 转换结果）；Linux/macOS 使用与 "
            "banner 精确匹配的 ISF。vol3-tui 不会自动联网下载。"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "image",
        nargs="?",
        help="内存镜像路径（raw/dd、LiME、AVML、ELF core 等）",
    )
    parser.add_argument(
        "--symbol-dirs",
        action="append",
        metavar="DIR",
        help=(
            "额外的本地 ISF 符号目录；可重复传入，一次传多个时用分号分隔。"
            "该列表会替换配置中的符号目录，并在退出时记住。"
            "默认仅使用 Volatility 自带的目录和缓存目录。"
        ),
    )
    parser.add_argument(
        "--config",
        metavar="PATH",
        help=f"配置文件路径（默认 {default_config_path()}）",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"vol3-tui {__version__}",
    )
    return parser


def _split_symbol_args(values: list[str] | None) -> list[str]:
    if not values:
        return []
    entries: list[str] = []
    for value in values:
        entries.extend(part for part in value.split(";") if part.strip())
    return entries


def _validate_image(parser: argparse.ArgumentParser, raw: str) -> Path:
    image = Path(raw).expanduser()
    if not image.exists():
        parser.error(f"镜像不存在: {image}")
    if not image.is_file():
        parser.error(f"镜像不是普通文件: {image}")
    if not os.access(image, os.R_OK):
        parser.error(f"镜像不可读: {image}")
    try:
        size = image.stat().st_size
    except OSError as exc:
        parser.error(f"无法读取镜像信息 {image}: {exc}")
    if size == 0:
        parser.error(f"镜像为空: {image}")
    return image.absolute()


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.image is None:
        parser.error("必须提供内存镜像路径；使用 --help 查看用法。")

    image_path = _validate_image(parser, args.image)
    config_path = (
        Path(args.config).expanduser().absolute()
        if args.config
        else default_config_path()
    )
    warnings: list[str] = []

    try:
        config: AppConfig = load_config(config_path)
    except ConfigError as exc:
        warnings.append(f"{exc} 将使用默认配置。")
        config = AppConfig()

    requested_symbols = normalize_symbol_dirs(_split_symbol_args(args.symbol_dirs))
    if requested_symbols:
        config.symbol_dirs = requested_symbols
    for directory in config.symbol_dirs:
        if not Path(directory).is_dir():
            warnings.append(f"符号目录不存在，将在界面中显示但不会被扫描: {directory}")

    config.last_image = str(image_path)
    config.export_dir = str(config.export_dir or "~/vol3-tui-exports")

    # Defer importing Textual/Volatility until the CLI has validated its input so
    # that --help and --version stay fast.
    try:
        from .app import Vol3TuiApp
    except ImportError as exc:  # pragma: no cover - depends on installed environment
        print(
            "无法导入 vol3-tui 依赖（Textual / Volatility 3）。"
            f"请重新安装: {exc}",
            file=sys.stderr,
        )
        return 1

    app = Vol3TuiApp(
        image_path=image_path,
        config=config,
        config_path=config_path,
        startup_warnings=warnings,
    )
    app.run()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
