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
            "离线分析内存镜像的 Volatility 终端界面。默认使用 Volatility 3 Python API；"
            "Linux x86_64 发行包内置 Volatility 2 standalone（含 Python 2 运行时和依赖），"
            "可用 --engine vol2 切换，也可外接自定义 Vol2 CLI。默认强制离线，只读取本地符号；"
            "V3 可用 --download-symbols 显式允许 Volatility 下载其支持的符号。"
        ),
        epilog=(
            "示例:\n"
            "  vol3-tui memory.raw\n"
            "  vol3-tui memory.lime --symbol-dirs ~/symbols --symbol-dirs /data/isf\n"
            "  vol3-tui memory.lime --symbol-dirs '~/symbols;/data/isf'\n"
            "  vol3-tui windows.raw --download-symbols\n"
            "  vol3-tui windows.raw --engine vol2 --vol2-profile Win7SP1x64\n"
            "  vol3-tui windows.raw --engine vol2 --vol2-command /path/to/volatility \\\n"
            "    --vol2-profile Win7SP1x64\n"
            "  vol3-tui windows.raw --engine vol2 --vol2-python python2.7 \\\n"
            "    --vol2-path /opt/volatility2 --vol2-profile Win7SP1x64\n\n"
            "符号表: V3 的 Windows 默认使用本地 ISF；Linux/macOS 需要与 banner 精确匹配的 ISF。"
            "Volatility 3 的自动下载目前主要支持 Windows PDB。\n"
            "网络默认关闭；--download-symbols 仅影响本次运行，不会写入配置。\n"
            "Vol2: Linux x86_64 发行包内置官方 Vol2 standalone（含 Python 2 与依赖），"
            "未配置路径时自动使用内置运行时；也可用 --vol2-command 或 "
            "--vol2-python + --vol2-path 覆盖。引擎选择、配置的 Vol2 路径和 profile "
            "会写入配置文件；命令行 --vol2-* 覆盖配置，引擎与 profile 也可在界面内切换/编辑。"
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
    network_group = parser.add_mutually_exclusive_group()
    network_group.add_argument(
        "--download-symbols",
        dest="download_symbols",
        action="store_true",
        default=None,
        help=(
            "显式允许本次运行联网下载 Volatility 支持的符号（主要是 Windows PDB）。"
            "默认关闭；该选项不会写入配置。"
        ),
    )
    network_group.add_argument(
        "--no-download-symbols",
        dest="download_symbols",
        action="store_false",
        default=None,
        help="本次运行强制离线，即使配置中开启了 [network].download_symbols。",
    )
    parser.set_defaults(download_symbols=None)
    parser.add_argument(
        "--engine",
        choices=("vol3", "vol2"),
        help=(
            "选择 Volatility 引擎（默认读取配置，初始为 vol3）。"
            "vol3 使用 Python API；vol2 使用内置或配置的 Volatility 2 CLI。"
        ),
    )
    parser.add_argument(
        "--vol2-command",
        metavar="PATH",
        help=(
            "Volatility 2 可执行文件路径（覆盖内置运行时与 PATH 自动探测，"
            "例如 volatility 或打包版本）。优先于 --vol2-python/--vol2-path。"
        ),
    )
    parser.add_argument(
        "--vol2-python",
        metavar="PATH",
        help="自定义 Vol2 源码模式的 Python 2 解释器路径；与 --vol2-path 一起使用；留空使用内置运行时。",
    )
    parser.add_argument(
        "--vol2-path",
        metavar="PATH",
        help="自定义 Volatility 2 的 vol.py 或源码目录路径；与 --vol2-python 一起使用。",
    )
    parser.add_argument(
        "--vol2-profile",
        metavar="PROFILE",
        help="Volatility 2 profile，例如 Win7SP1x64；可在界面内继续修改。",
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


def _resolve_download_symbols(configured: bool, override: bool | None) -> bool:
    return bool(configured) if override is None else bool(override)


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
    if args.engine is not None:
        config.engine = args.engine
    if args.vol2_command is not None:
        config.vol2_command = args.vol2_command.strip()
    if args.vol2_python is not None:
        config.vol2_python = args.vol2_python.strip()
    if args.vol2_path is not None:
        config.vol2_path = args.vol2_path.strip()
    if args.vol2_profile is not None:
        config.vol2_profile = args.vol2_profile.strip()
    download_symbols = _resolve_download_symbols(
        config.download_symbols, args.download_symbols
    )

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
        download_symbols=download_symbols,
    )
    app.run()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
