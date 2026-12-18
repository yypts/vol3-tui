"""Configuration loading and atomic TOML persistence."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10
    import tomli as tomllib  # type: ignore[no-redef]


DEFAULT_EXPORT_DIR = "~/vol3-tui-exports"
ENGINE_VOL3 = "vol3"
ENGINE_VOL2 = "vol2"
VALID_ENGINES = (ENGINE_VOL3, ENGINE_VOL2)


class ConfigError(Exception):
    """Raised when the configuration cannot be read, parsed or written."""


def default_config_path() -> Path:
    """Return the per-user configuration path, respecting XDG_CONFIG_HOME."""

    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return base / "vol3-tui" / "config.toml"


def normalize_symbol_dirs(values: Iterable[str]) -> list[str]:
    """Expand and de-duplicate symbol directories without following symlinks.

    Empty entries are ignored. Paths are made absolute so that the result can be
    persisted and re-used from a different working directory.
    """

    result: list[str] = []
    seen: set[str] = set()
    for raw in values:
        if raw is None:
            continue
        text = str(raw).strip()
        if not text:
            continue
        absolute = os.path.abspath(os.path.expanduser(text))
        if absolute in seen:
            continue
        seen.add(absolute)
        result.append(absolute)
    return result


@dataclass
class AppConfig:
    """Small, user-editable application configuration."""

    symbol_dirs: list[str] = field(default_factory=list)
    export_dir: str = DEFAULT_EXPORT_DIR
    last_image: str = ""
    show_logs: bool = True
    download_symbols: bool = False
    engine: str = ENGINE_VOL3
    vol2_command: str = ""
    vol2_python: str = ""
    vol2_path: str = ""
    vol2_profile: str = ""

    def export_dir_path(self) -> Path:
        value = self.export_dir.strip() if self.export_dir else DEFAULT_EXPORT_DIR
        return Path(value or DEFAULT_EXPORT_DIR).expanduser()

    def to_mapping(self) -> dict[str, Any]:
        return {
            "general": {
                "symbol_dirs": list(self.symbol_dirs),
                "export_dir": self.export_dir,
                "last_image": self.last_image,
            },
            "ui": {
                "show_logs": bool(self.show_logs),
            },
            "network": {
                "download_symbols": bool(self.download_symbols),
            },
            "engine": {
                "name": self.engine,
            },
            "vol2": {
                "command": self.vol2_command,
                "python": self.vol2_python,
                "path": self.vol2_path,
                "profile": self.vol2_profile,
            },
        }

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "AppConfig":
        general = data.get("general", {})
        ui = data.get("ui", {})
        network = data.get("network", {})
        engine_data = data.get("engine", {})
        vol2 = data.get("vol2", {})
        if not isinstance(general, Mapping):
            raise ConfigError("配置中的 [general] 必须是一个表。")
        if not isinstance(ui, Mapping):
            raise ConfigError("配置中的 [ui] 必须是一个表。")
        if not isinstance(network, Mapping):
            raise ConfigError("配置中的 [network] 必须是一个表。")
        if not isinstance(engine_data, Mapping):
            raise ConfigError("配置中的 [engine] 必须是一个表。")
        if not isinstance(vol2, Mapping):
            raise ConfigError("配置中的 [vol2] 必须是一个表。")

        raw_dirs = general.get("symbol_dirs", [])
        if raw_dirs is None:
            raw_dirs = []
        if not isinstance(raw_dirs, list) or not all(
            isinstance(item, str) for item in raw_dirs
        ):
            raise ConfigError("[general].symbol_dirs 必须是字符串数组。")

        export_dir = general.get("export_dir", DEFAULT_EXPORT_DIR)
        if not isinstance(export_dir, str) or not export_dir.strip():
            raise ConfigError("[general].export_dir 必须是非空字符串。")

        last_image = general.get("last_image", "")
        if not isinstance(last_image, str):
            raise ConfigError("[general].last_image 必须是字符串。")

        show_logs = ui.get("show_logs", True)
        if not isinstance(show_logs, bool):
            raise ConfigError("[ui].show_logs 必须是布尔值。")

        download_symbols = network.get("download_symbols", False)
        if not isinstance(download_symbols, bool):
            raise ConfigError("[network].download_symbols 必须是布尔值。")

        engine = engine_data.get("name", ENGINE_VOL3)
        if not isinstance(engine, str) or engine not in VALID_ENGINES:
            raise ConfigError(
                f"[engine].name 必须是 {' 或 '.join(VALID_ENGINES)}。"
            )

        vol2_values: dict[str, str] = {}
        for key in ("command", "python", "path", "profile"):
            value = vol2.get(key, "")
            if not isinstance(value, str):
                raise ConfigError(f"[vol2].{key} 必须是字符串。")
            vol2_values[key] = value.strip()

        return cls(
            symbol_dirs=normalize_symbol_dirs(raw_dirs),
            export_dir=export_dir.strip(),
            last_image=last_image,
            show_logs=show_logs,
            download_symbols=download_symbols,
            engine=engine,
            vol2_command=vol2_values["command"],
            vol2_python=vol2_values["python"],
            vol2_path=vol2_values["path"],
            vol2_profile=vol2_values["profile"],
        )


def load_config(path: Path | str | None = None) -> AppConfig:
    """Load configuration, returning defaults when the file does not exist."""

    config_path = Path(path).expanduser() if path else default_config_path()
    try:
        with config_path.open("rb") as handle:
            data = tomllib.load(handle)
    except FileNotFoundError:
        return AppConfig()
    except (OSError, tomllib.TOMLDecodeError, ValueError) as exc:
        raise ConfigError(f"无法读取配置 {config_path}: {exc}") from exc

    try:
        return AppConfig.from_mapping(data)
    except ConfigError as exc:
        raise ConfigError(f"配置文件 {config_path} 无效: {exc}") from exc


def _toml_string(value: str) -> str:
    # JSON string escaping is valid TOML basic-string escaping for our values.
    return json.dumps(value, ensure_ascii=False)


def render_config(config: AppConfig) -> str:
    """Render the small configuration schema as readable TOML."""

    dirs = ", ".join(_toml_string(item) for item in config.symbol_dirs)
    lines = [
        "# vol3-tui configuration",
        "# 符号目录用于读取本地 ISF；联网下载由 [network] 显式控制。",
        "",
        "[general]",
        f"symbol_dirs = [{dirs}]",
        f"export_dir = {_toml_string(config.export_dir)}",
        f"last_image = {_toml_string(config.last_image)}",
        "",
        "[ui]",
        f"show_logs = {'true' if config.show_logs else 'false'}",
        "",
        "[network]",
        "# 默认关闭。开启后仅允许 Volatility 自动下载其支持的符号（主要是 Windows PDB）。",
        f"download_symbols = {'true' if config.download_symbols else 'false'}",
        "",
        "[engine]",
        "# \"vol3\" 使用 Volatility 3 API；\"vol2\" 使用外部 Volatility 2 CLI。",
        f"name = {_toml_string(config.engine)}",
        "",
        "[vol2]",
        "# command 指向可执行的 Volatility 2（如 volatility 或打包二进制）；",
        "# 或同时设置 python（Python 2 解释器）和 path（vol.py 或源码目录）。",
        f"command = {_toml_string(config.vol2_command)}",
        f"python = {_toml_string(config.vol2_python)}",
        f"path = {_toml_string(config.vol2_path)}",
        "# 例如 Win7SP1x64；Linux 自定义 profile 使用生成后的名字。",
        f"profile = {_toml_string(config.vol2_profile)}",
        "",
    ]
    return "\n".join(lines)


def save_config(path: Path | str, config: AppConfig) -> Path:
    """Atomically write configuration to *path* and return the final path."""

    config_path = Path(path).expanduser()
    try:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(
            prefix=f".{config_path.name}.",
            suffix=".tmp",
            dir=str(config_path.parent),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(render_config(config))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, config_path)
        except BaseException:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise
    except OSError as exc:
        raise ConfigError(f"无法写入配置 {config_path}: {exc}") from exc
    return config_path
