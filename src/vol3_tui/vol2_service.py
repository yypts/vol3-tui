"""Volatility 2 integration through its external command-line interface.

Volatility 2 is a Python 2 program.  The TUI runs on Python 3, so this module
treats an installed Volatility 2 command as an external process.  Discovery and
per-plugin option extraction use the CLI's text output; execution uses the JSON
renderer in a temporary file.  No shell is involved, and the global write /
output options are never accepted from a form.
"""

from __future__ import annotations

import json
import logging
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from collections import deque
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .plugin_catalog import CATEGORY_MAC, PluginInfo, categorize
from .volatility_service import ParameterSpec, TableData

VOL2_DISCOVERY_TIMEOUT = 180.0
_BUNDLED_VOL2_EXECUTABLE = "volatility_2.6_lin64_standalone"


def bundled_vol2_command() -> Path | None:
    """Return the bundled official Vol2 standalone when usable on this host."""

    if not sys.platform.startswith("linux"):
        return None
    if platform.machine().lower() not in {"x86_64", "amd64"}:
        return None
    candidate = (
        Path(__file__).resolve().parent
        / "vendor"
        / "volatility2"
        / _BUNDLED_VOL2_EXECUTABLE
    )
    if not candidate.is_file() or not os.access(candidate, os.X_OK):
        return None
    return candidate

VOL2_GLOBAL_OPTIONS = frozenset(
    {
        "cache",
        "cache-directory",
        "conf-file",
        "cookie",
        "debug",
        "dtb",
        "filename",
        "force",
        "help",
        "info",
        "kdbg",
        "kpcr",
        "location",
        "output",
        "output-file",
        "physical_shift",
        "plugins",
        "profile",
        "shift",
        "tz",
        "verbose",
        "virtual_shift",
        "write",
    }
)

# Curated global options that are safe and useful to expose in the UI/worker.
# Everything else in VOL2_GLOBAL_OPTIONS (output paths, write, help, ...) is
# controlled by vol3-tui and never accepted from user forms.
VOL2_ADVANCED_SPECS: tuple[ParameterSpec, ...] = (
    ParameterSpec(
        name="dtb",
        kind="string",
        description="DTB 地址（例如 0x...）；自动检测失败时指定 Windows 页目录基址。",
        optional=True,
        required=False,
    ),
    ParameterSpec(
        name="kdbg",
        kind="string",
        description="Windows KDBG 地址（例如 0x...）。",
        optional=True,
        required=False,
    ),
    ParameterSpec(
        name="kpcr",
        kind="string",
        description="KPCR 地址（例如 0x...）；指定 Windows 内核处理器控制区。",
        optional=True,
        required=False,
    ),
    ParameterSpec(
        name="cookie",
        kind="string",
        description="Windows 10 KDBG cookie（例如 0x...）。",
        optional=True,
        required=False,
    ),
    ParameterSpec(
        name="shift",
        kind="string",
        description="Linux 内核虚拟/物理 shift 地址（例如 0x...）。",
        optional=True,
        required=False,
    ),
    ParameterSpec(
        name="physical_shift",
        kind="string",
        description="Linux 内核物理 shift 地址（例如 0x...）。",
        optional=True,
        required=False,
    ),
    ParameterSpec(
        name="virtual_shift",
        kind="string",
        description="Linux 内核虚拟 shift 地址（例如 0x...）。",
        optional=True,
        required=False,
    ),
    ParameterSpec(
        name="force",
        kind="bool",
        description="强制继续：当自动检测或 profile 校验有疑问时仍尝试运行。",
        optional=True,
        required=False,
    ),
)
VOL2_ADVANCED_OPTION_KINDS: dict[str, str] = {
    spec.name: spec.kind for spec in VOL2_ADVANCED_SPECS
}

# The JSON renderer loses Volatility's Python value types.  These built-in
# output columns are declared as `Bytes` by the Volatility 2 plugins' unified
# output implementations and contain hex-encoded byte strings; each is
# expanded into "<column> (hex)" and "<column> (ASCII)" table columns.
VOL2_BYTES_COLUMNS: dict[str, frozenset[str]] = {
    "apihooks": frozenset({"Data"}),
    "clipboard": frozenset({"Data"}),
    "dumpcerts": frozenset({"Cert"}),
    "dumpfiles": frozenset({"Data"}),
    "lsadump": frozenset({"Data"}),
    "malfind": frozenset({"Data"}),
    "mbrparser": frozenset({"Bootcode"}),
}

_VOL2_QUICK_LABELS: dict[str, str] = {
    # Windows
    "pslist": "进程列表",
    "pstree": "进程树",
    "psscan": "进程池扫描",
    "cmdline": "命令行",
    "netscan": "网络连接",
    "imageinfo": "镜像信息 / Profile 建议",
    "filescan": "文件对象",
    "dlllist": "DLL 列表",
    "handles": "句柄",
    "hivelist": "注册表 hive",
    "lsadump": "LSA 密钥",
    "hashdump": "密码哈希",
    "cachedump": "缓存域哈希",
    "malfind": "可疑内存",
    "psxview": "进程隐藏检测",
    "envars": "环境变量",
    "svcscan": "服务",
    # Linux
    "linux_pslist": "进程列表",
    "linux_psaux": "进程与参数",
    "linux_pstree": "进程树",
    "linux_bash": "Bash 历史",
    "linux_netstat": "网络连接",
    "linux_lsof": "打开文件",
    "linux_mount": "挂载信息",
    "linux_lsmod": "内核模块",
    "linux_check_creds": "凭据检查",
    "linux_malfind": "可疑内存",
    "linux_banner": "内核 Banner",
    "linux_psenv": "环境变量",
    # macOS
    "mac_pslist": "进程列表",
    "mac_psaux": "进程与参数",
    "mac_pstree": "进程树",
    "mac_bash": "Bash 历史",
    "mac_lsof": "打开文件",
    "mac_netstat": "网络连接",
    "mac_malfind": "可疑内存",
    "mac_psenv": "环境变量",
}

_VOL2_QUICK_ORDER: dict[str, tuple[str, ...]] = {
    "windows": (
        "pslist",
        "pstree",
        "psscan",
        "cmdline",
        "netscan",
        "imageinfo",
        "filescan",
        "dlllist",
        "handles",
        "hivelist",
        "lsadump",
        "hashdump",
        "cachedump",
        "malfind",
        "psxview",
    ),
    "linux": (
        "linux_pslist",
        "linux_psaux",
        "linux_pstree",
        "linux_bash",
        "linux_netstat",
        "linux_lsof",
        "linux_mount",
        "linux_lsmod",
        "linux_check_creds",
        "linux_malfind",
        "linux_banner",
        "linux_psenv",
    ),
    "mac": (
        "mac_pslist",
        "mac_psaux",
        "mac_pstree",
        "mac_bash",
        "mac_lsof",
        "mac_netstat",
        "mac_malfind",
        "mac_psenv",
    ),
}


class Volatility2Error(RuntimeError):
    """A readable Volatility 2 configuration, discovery, or execution error."""

    def __init__(self, message: str, *, detail: str = "") -> None:
        super().__init__(message)
        self.detail = detail


class Volatility2NotConfigured(Volatility2Error):
    """Raised when no usable Volatility 2 command can be found."""


def normalize_vol2_global_options(values: Mapping[str, Any] | None) -> dict[str, Any]:
    """Validate and normalize the curated Vol2 global options."""

    source = values or {}
    for raw_name in source:
        name = str(raw_name)
        if name not in VOL2_ADVANCED_OPTION_KINDS:
            raise Volatility2Error(f"不允许的 Vol2 全局选项: {name!r}")
    normalized: dict[str, Any] = {}
    for spec in VOL2_ADVANCED_SPECS:
        if spec.name not in source:
            continue
        value = source[spec.name]
        if spec.kind == "bool":
            if bool(value):
                normalized[spec.name] = True
            continue
        if value is None:
            continue
        text = str(value).strip()
        if text:
            normalized[spec.name] = text
    return normalized


def vol2_advanced_specs(
    current: Mapping[str, Any] | None = None,
) -> list[ParameterSpec]:
    """Build the advanced-options form specs with current values as defaults."""

    values = current or {}
    specs: list[ParameterSpec] = []
    for spec in VOL2_ADVANCED_SPECS:
        value = values.get(spec.name)
        if spec.kind == "bool":
            default: Any = bool(value)
        else:
            default = str(value).strip() if value not in (None, "") else None
        specs.append(replace(spec, default=default))
    return specs


@dataclass(frozen=True)
class Vol2Plugin:
    name: str
    description: str


@dataclass(frozen=True)
class Vol2Catalog:
    version: str
    plugins: tuple[Vol2Plugin, ...]
    profiles: tuple[str, ...]
    failures: tuple[str, ...]


def _clean_text(text: str) -> str:
    """Strip terminal control sequences that must not reach the TUI."""

    return "".join(
        character
        for character in str(text)
        if character in "\n\t" or (ord(character) >= 32 and ord(character) != 127)
    )


def _line_level(line: str) -> int:
    upper = line.upper()
    if "ERROR" in upper or "CRITICAL" in upper:
        return logging.ERROR
    if "WARNING" in upper or "WARN " in upper:
        return logging.WARNING
    return logging.INFO


def _tail(text: str, limit: int = 4000) -> str:
    text = _clean_text(text).strip()
    return text if len(text) <= limit else text[-limit:]


def _failure_from_result(
    result: subprocess.CompletedProcess[str],
    what: str,
) -> Volatility2Error:
    """Create an error from a Volatility 2 metadata/help invocation."""

    stderr = _tail(result.stderr)
    stdout = _tail(result.stdout)
    message = f"Volatility 2 {what}失败"
    if result.returncode not in (0, None):
        message += f"（退出码 {result.returncode}）"
    detail_parts = []
    if stderr:
        detail_parts.append("stderr（末尾）:\n" + stderr)
    if stdout:
        detail_parts.append("stdout（末尾）:\n" + stdout)
    return Volatility2Error(message, detail="\n\n".join(detail_parts))


def _version_from_text(text: str) -> str:
    match = re.search(
        r"Volatility Foundation Volatility Framework\s+([0-9][^\s]*)",
        text,
        re.IGNORECASE,
    )
    return match.group(1) if match else ""


def parse_vol2_info(stdout: str) -> tuple[dict[str, str], list[str]]:
    """Parse the Plugins/Profiles sections emitted by Volatility 2 --info."""

    sections: dict[str, list[str]] = {}
    lines = stdout.splitlines()
    current: str | None = None
    for index, line in enumerate(lines):
        next_line = lines[index + 1] if index + 1 < len(lines) else ""
        is_heading = (
            bool(line.strip())
            and not line.startswith((" ", "\t"))
            and bool(next_line.strip())
            and set(next_line.strip()) == {"-"}
        )
        if is_heading:
            current = line.strip()
            sections[current] = []
            continue
        if current is None:
            continue
        if not line.strip():
            current = None
            continue
        sections[current].append(line)

    def entries(name: str) -> list[tuple[str, str]]:
        found: list[tuple[str, str]] = []
        for line in sections.get(name, []):
            match = re.match(r"^(\S+)\s+-\s*(.*)$", line.strip())
            if match:
                description = _clean_text(match.group(2)).strip()
                found.append((match.group(1), description))
        return found

    plugins: dict[str, str] = {}
    for name, description in entries("Plugins"):
        plugins.setdefault(name, description or "Volatility 2 插件")
    profiles: list[str] = []
    seen_profiles: set[str] = set()
    for name, _description in entries("Profiles"):
        if name not in seen_profiles:
            seen_profiles.add(name)
            profiles.append(name)
    return plugins, profiles


def _parse_option_section(stdout: str) -> list[tuple[str, str, bool]]:
    """Return (long option, help, takes_argument) entries from CLI help."""

    lines = stdout.splitlines()
    try:
        start = next(
            index for index, line in enumerate(lines) if line.strip() == "Options:"
        )
    except StopIteration:
        return []
    section: list[str] = []
    for line in lines[start + 1 :]:
        if not line.strip():
            break
        section.append(line)

    entries: list[tuple[str, str, bool]] = []
    current_name: str | None = None
    current_help: list[str] = []
    current_takes_argument = False

    def flush() -> None:
        nonlocal current_name, current_help, current_takes_argument
        if current_name is not None:
            text = " ".join(part.strip() for part in current_help if part.strip())
            entries.append((current_name, text, current_takes_argument))
        current_name = None
        current_help = []
        current_takes_argument = False

    for line in section:
        if line.startswith("  -"):
            flush()
            content = line[2:]
            parts = re.split(r"\s{2,}", content, maxsplit=1)
            spec = parts[0].strip()
            inline_help = parts[1].strip() if len(parts) > 1 else ""
            match = re.search(r"--([A-Za-z0-9_][A-Za-z0-9_-]*)", spec)
            if match is None:
                current_name = None
                continue
            name = match.group(1).lower()
            suffix = spec[match.end() :]
            takes_argument = suffix.startswith("=") or (
                bool(suffix) and not suffix.startswith((",", " "))
            )
            if suffix.startswith(" "):
                takes_argument = bool(suffix.strip())
            current_name = name
            current_takes_argument = takes_argument
            current_help = [inline_help] if inline_help else []
        elif current_name is not None:
            current_help.append(line)
    flush()
    return entries


def parse_vol2_help_options(stdout: str) -> list[ParameterSpec]:
    """Extract safe plugin-specific options from a plugin's help page."""

    specs: list[ParameterSpec] = []
    seen: set[str] = set()
    for name, help_text, takes_argument in _parse_option_section(stdout):
        if name in VOL2_GLOBAL_OPTIONS or name in seen:
            continue
        seen.add(name)
        specs.append(
            ParameterSpec(
                name=name,
                kind="string" if takes_argument else "bool",
                description=_clean_text(help_text).strip() or f"--{name}",
                optional=True,
                required=False,
            )
        )
    return specs


def vol2_os_for_command(command: str) -> str:
    if command.startswith("linux_"):
        return "linux"
    if command.startswith("mac_"):
        return "mac"
    return "windows"


def vol2_category(command: str) -> str:
    if command.startswith("linux_"):
        return categorize("linux." + command[len("linux_") :])
    if command.startswith("mac_"):
        return CATEGORY_MAC
    return categorize("windows." + command)


def build_plugin_infos(plugins: Mapping[str, str]) -> list[PluginInfo]:
    """Build UI metadata from discovered Volatility 2 commands."""

    result: list[PluginInfo] = []
    for command in sorted(plugins, key=lambda name: name.casefold()):
        os_name = vol2_os_for_command(command)
        result.append(
            PluginInfo(
                key=command,
                shortcut=command,
                os=os_name,
                category=vol2_category(command),
                description=plugins[command] or "Volatility 2 插件",
                quick_label=_VOL2_QUICK_LABELS.get(command, ""),
            )
        )
    return result


def quick_plugins_for_vol2(
    plugins: Sequence[PluginInfo], os_name: str
) -> list[PluginInfo]:
    """Return curated quick entries for a Volatility 2 profile OS."""

    include = os_name if os_name in ("windows", "linux", "mac") else None
    if include is not None:
        order = _VOL2_QUICK_ORDER[include]
    else:
        order = (
            _VOL2_QUICK_ORDER["windows"]
            + _VOL2_QUICK_ORDER["linux"]
            + _VOL2_QUICK_ORDER["mac"]
        )
    order_index = {name: index for index, name in enumerate(order)}
    found = {
        plugin.shortcut: plugin
        for plugin in plugins
        if plugin.quick_label
        and (include is None or plugin.os == include)
        and plugin.shortcut in order_index
    }
    return sorted(found.values(), key=lambda plugin: order_index[plugin.shortcut])


def _resolve_executable(raw: str, label: str) -> str:
    text = str(raw).strip()
    if not text:
        raise Volatility2NotConfigured(f"未配置{label}。")
    path = Path(text).expanduser()
    has_path = (
        text.startswith(("~", "."))
        or os.sep in text
        or (os.altsep is not None and os.altsep in text)
    )
    if has_path or path.is_absolute():
        if not path.is_file():
            raise Volatility2NotConfigured(f"{label}不存在: {path}")
        if not os.access(path, os.X_OK):
            raise Volatility2NotConfigured(f"{label}不可执行: {path}")
        return str(path.absolute())
    found = shutil.which(text)
    if not found:
        raise Volatility2NotConfigured(f"找不到{label}: {text}")
    return found


def _resolve_vol2_script(raw: str) -> str:
    text = str(raw).strip()
    if not text:
        raise Volatility2NotConfigured("未配置 Volatility 2 的 vol.py 路径。")
    path = Path(text).expanduser()
    if path.is_dir():
        path = path / "vol.py"
    if not path.is_file():
        raise Volatility2NotConfigured(f"Volatility 2 脚本不存在: {path}")
    return str(path.absolute())


def _not_configured_message() -> str:
    return (
        "未找到可用的 Volatility 2。Linux x86_64 发行包应已内置运行时；"
        "如果当前平台/安装中不可用，请用以下任一方式配置：\n"
        "  1. --vol2-command /path/to/volatility（可执行的 Vol2，优先）\n"
        "  2. --vol2-python python2.7 --vol2-path /path/to/volatility2\n"
        "  3. 配置文件 [vol2] 下设置 command，或同时设置 python 和 path。\n"
        "如果 PATH 中有名为 volatility 的 Volatility 2 命令，也会自动尝试使用。"
    )


class Volatility2Service:
    """Resolve a Volatility 2 CLI and query its plugins, profiles, and options."""

    def __init__(
        self,
        *,
        command: str = "",
        python: str = "",
        path: str = "",
        profile: str = "",
        timeout: float = VOL2_DISCOVERY_TIMEOUT,
    ) -> None:
        self.command = str(command).strip()
        self.python = str(python).strip()
        self.path = str(path).strip()
        self.profile = str(profile).strip()
        self.timeout = float(timeout)
        self.using_bundled = False
        self.base_argv = self._resolve_base_argv()
        self._specs_cache: dict[str, tuple[ParameterSpec, ...]] = {}

    def _resolve_base_argv(self) -> tuple[str, ...]:
        if self.command:
            return (_resolve_executable(self.command, "Volatility 2 命令"),)
        if self.python or self.path:
            if not (self.python and self.path):
                raise Volatility2NotConfigured(
                    "[vol2].python 和 [vol2].path 必须同时设置；"
                    "或改用单个可执行命令 [vol2].command。"
                )
            interpreter = _resolve_executable(self.python, "Python 2 解释器")
            script = _resolve_vol2_script(self.path)
            return (interpreter, script)
        bundled = bundled_vol2_command()
        if bundled is not None:
            self.using_bundled = True
            return (str(bundled),)
        found = shutil.which("volatility")
        if found:
            return (found,)
        raise Volatility2NotConfigured(_not_configured_message())

    def _run(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
        what: str,
    ) -> subprocess.CompletedProcess[str]:
        argv = [*self.base_argv, *args]
        try:
            return subprocess.run(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout if timeout is None else timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise Volatility2Error(
                f"Volatility 2 {what}超时（{self.timeout:.0f} 秒）。",
                detail=f"命令: {' '.join(argv)}",
            ) from exc
        except OSError as exc:
            raise Volatility2Error(
                f"无法启动 Volatility 2: {exc}",
                detail=f"命令: {' '.join(argv)}",
            ) from exc

    def load_catalog(self) -> Vol2Catalog:
        result = self._run(["--info"], what="查询插件/Profile")
        if result.returncode != 0:
            raise _failure_from_result(result, "查询插件/Profile ")
        version = _version_from_text(result.stderr) or _version_from_text(result.stdout)
        if not version or version.split(".", 1)[0] != "2":
            raise Volatility2Error(
                "该命令不是可用的 Volatility 2（--info 未返回 Volatility 2 版本行）。"
                "请检查 --vol2-command 或 --vol2-python/--vol2-path。",
                detail=_tail(result.stderr + "\n" + result.stdout),
            )
        plugins, profiles = parse_vol2_info(result.stdout)
        if not plugins:
            raise Volatility2Error(
                "Volatility 2 --info 没有返回可识别的插件列表。",
                detail=_tail(result.stdout + "\n" + result.stderr),
            )
        failures: list[str] = []
        seen_failures: set[str] = set()
        for stream in (result.stderr, result.stdout):
            for line in stream.splitlines():
                if not line.strip().startswith("*** Failed to import"):
                    continue
                cleaned = _clean_text(line.strip())
                if cleaned not in seen_failures:
                    seen_failures.add(cleaned)
                    failures.append(cleaned)
        return Vol2Catalog(
            version=version,
            plugins=tuple(
                Vol2Plugin(name, description)
                for name, description in sorted(
                    plugins.items(), key=lambda item: item[0].casefold()
                )
            ),
            profiles=tuple(profiles),
            failures=tuple(failures),
        )

    def parameter_specs(self, plugin_name: str) -> list[ParameterSpec]:
        if not _PLUGIN_NAME_RE.fullmatch(plugin_name):
            raise Volatility2Error(f"非法的 Volatility 2 插件名: {plugin_name!r}")
        cached = self._specs_cache.get(plugin_name)
        if cached is not None:
            return list(cached)
        result = self._run(
            [plugin_name, "-h"],
            timeout=self.timeout,
            what=f"读取 {plugin_name} 帮助",
        )
        if result.returncode != 0:
            raise _failure_from_result(result, f"读取 {plugin_name} 帮助")
        specs = tuple(parse_vol2_help_options(result.stdout))
        if not any(line.strip() == "Options:" for line in result.stdout.splitlines()):
            raise Volatility2Error(
                f"Volatility 2 没有返回 {plugin_name} 的选项帮助。",
                detail=_tail(result.stdout + "\n" + result.stderr),
            )
        self._specs_cache[plugin_name] = specs
        return list(specs)


_PLUGIN_NAME_RE = re.compile(r"[A-Za-z0-9_]+")
_OPTION_NAME_RE = re.compile(r"[a-z0-9][a-z0-9_-]*")


def _validate_plugin_name(name: str) -> str:
    value = str(name).strip()
    if not _PLUGIN_NAME_RE.fullmatch(value):
        raise Volatility2Error(f"非法的 Volatility 2 插件名: {name!r}")
    return value


def build_vol2_argv(
    *,
    base_argv: Sequence[str],
    plugin_name: str,
    parameters: Mapping[str, Any],
    image_path: Path | str,
    output_path: Path | str,
    profile: str = "",
    global_options: Mapping[str, Any] | None = None,
) -> list[str]:
    """Build the Volatility 2 JSON invocation without a shell.

    Plugin-specific option names plus a curated allowlist of global options
    (dtb/kdbg/kpcr/cookie/shift*/force) may be supplied.  Output paths,
    --write, --profile, and other globals are owned by this function and can
    never be overridden by form values.
    """

    if not base_argv:
        raise Volatility2Error("Volatility 2 命令为空。")
    command = _validate_plugin_name(plugin_name)
    argv = [
        *[str(item) for item in base_argv],
        f"--filename={Path(image_path).expanduser()}",
        "--output=json",
        f"--output-file={Path(output_path).expanduser()}",
    ]
    profile_text = str(profile or "").strip()
    if profile_text:
        argv.append(f"--profile={profile_text}")
    for raw_name, raw_value in (global_options or {}).items():
        name = str(raw_name)
        kind = VOL2_ADVANCED_OPTION_KINDS.get(name)
        if kind is None:
            raise Volatility2Error(f"不允许的 Vol2 全局选项: {name!r}")
        if kind == "bool":
            if bool(raw_value):
                argv.append(f"--{name}")
            continue
        if raw_value is None:
            continue
        text = str(raw_value).strip()
        if text:
            argv.append(f"--{name}={text}")
    argv.append(command)
    for raw_name, raw_value in parameters.items():
        name = str(raw_name)
        if not _OPTION_NAME_RE.fullmatch(name) or name in VOL2_GLOBAL_OPTIONS:
            raise Volatility2Error(f"不允许通过 Vol2 表单传递选项: {name!r}")
        if isinstance(raw_value, bool):
            if raw_value:
                argv.append(f"--{name}")
            continue
        if raw_value is None:
            continue
        if isinstance(raw_value, (list, tuple)):
            text = ",".join(str(item) for item in raw_value)
        else:
            text = str(raw_value)
        if text:
            argv.append(f"--{name}={text}")
    return argv


def _arm_child_parent_death() -> None:
    """Ask Linux to terminate the Vol2 child if its Python 3 worker dies."""

    if not sys.platform.startswith("linux"):
        return
    try:
        import ctypes

        libc = ctypes.CDLL(None, use_errno=True)
        if libc.prctl(1, signal.SIGTERM, 0, 0, 0) == 0 and os.getppid() == 1:
            os.kill(os.getpid(), signal.SIGTERM)
    except Exception:
        pass


def _vol2_error_message(
    plugin_name: str,
    stderr_lines: Sequence[str],
    stdout_text: str,
) -> tuple[str, str]:
    combined = "\n".join([*stderr_lines, stdout_text])
    lowered = combined.lower()
    hint = ""
    if "rendering using the unified output format has not been implemented" in lowered:
        hint = "该插件没有实现 unified_output，无法通过 JSON 输出表格。"
    elif "you must set a profile" in lowered or "invalid profile" in lowered:
        hint = "请检查左侧的 Volatility 2 Profile。"
    elif "no module named" in lowered:
        hint = "Volatility 2 环境缺少可选依赖；请在其 Python 2 环境中安装。"
    summary = ""
    for line in reversed([*stderr_lines, *stdout_text.splitlines()]):
        clean = _clean_text(line).strip()
        if not clean:
            continue
        if "ERROR" in clean.upper() or "CRITICAL" in clean.upper():
            summary = clean
            break
        if not summary:
            summary = clean
    if len(summary) > 300:
        summary = summary[:299] + "…"
    message = f"Volatility 2 插件 {plugin_name} 执行失败"
    if summary:
        message += f": {summary}"
    if hint and hint not in message:
        message += f"（{hint}）"
    return message, hint


def _prepare_vol2_bytes_columns(
    columns: Sequence[Any],
    rows: list[list[Any]],
    plugin_name: str,
) -> set[int]:
    """Return known byte columns and convert their hex strings to bytes.

    Returning the matched column indexes lets ``TableData.from_rows`` expand
    them into separate hex and ASCII columns even when a row is missing.
    """

    known = VOL2_BYTES_COLUMNS.get(plugin_name)
    if not known:
        return set()
    indices = {
        index
        for index, column in enumerate(columns)
        if str(column) in known
    }
    for index in indices:
        for row in rows:
            if index >= len(row):
                continue
            value = row[index]
            if not isinstance(value, str):
                continue
            text = value.strip()
            if not text or text == "-":
                continue
            if text.lower().startswith("0x"):
                text = text[2:]
            if not text or len(text) % 2:
                continue
            try:
                raw = bytes.fromhex(text)
            except ValueError:
                continue
            if raw:
                row[index] = raw
    return indices


def run_vol2_plugin(
    *,
    base_argv: Sequence[str],
    plugin_name: str,
    parameters: Mapping[str, Any],
    image_path: Path | str,
    profile: str = "",
    global_options: Mapping[str, Any] | None = None,
    output_dir: Path | str | None = None,
    progress_callback: Callable[[float, str], None] | None = None,
    log_callback: Callable[[int, str], None] | None = None,
) -> TableData:
    """Run one Volatility 2 plugin through JSON and return a TableData."""

    plugin = _validate_plugin_name(plugin_name)
    progress = progress_callback or (lambda _percent, _message: None)
    log = log_callback or (lambda _level, _message: None)
    temp_dir = Path(tempfile.mkdtemp(prefix="vol3-tui-vol2-"))
    json_path = temp_dir / "result.json"
    stdout_path = temp_dir / "stdout.log"
    stderr_lines: deque[str] = deque(maxlen=200)
    run_dir: Path | None = None

    if output_dir is not None:
        try:
            run_dir = Path(output_dir).expanduser().absolute()
            run_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            shutil.rmtree(temp_dir, ignore_errors=True)
            raise Volatility2Error(
                f"无法创建 Volatility 2 输出目录 {run_dir or output_dir}: {exc}"
            ) from exc
    try:
        argv = build_vol2_argv(
            base_argv=base_argv,
            plugin_name=plugin,
            parameters=parameters,
            image_path=image_path,
            output_path=json_path,
            profile=profile,
            global_options=global_options,
        )
        progress(5.0, "启动 Volatility 2…")
        with stdout_path.open("wb") as stdout_file:
            try:
                process = subprocess.Popen(
                    argv,
                    stdin=subprocess.DEVNULL,
                    stdout=stdout_file,
                    stderr=subprocess.PIPE,
                    cwd=str(run_dir) if run_dir is not None else str(temp_dir),
                    close_fds=True,
                    preexec_fn=_arm_child_parent_death,
                )
            except OSError as exc:
                raise Volatility2Error(
                    f"无法启动 Volatility 2 插件 {plugin}: {exc}"
                ) from exc
            try:
                stderr = process.stderr
                if stderr is not None:
                    for raw in stderr:
                        line = raw.decode("utf-8", "replace").rstrip("\r\n")
                        if not line.strip():
                            continue
                        stderr_lines.append(line)
                        log(_line_level(line), _clean_text(line))
                returncode = process.wait()
            except BaseException:
                if process.poll() is None:
                    try:
                        process.kill()
                    except OSError:
                        pass
                process.wait()
                raise
        stdout_text = ""
        try:
            stdout_text = stdout_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass

        if returncode != 0 or not json_path.is_file() or json_path.stat().st_size == 0:
            message, _hint = _vol2_error_message(plugin, stderr_lines, stdout_text)
            if returncode not in (0, None):
                message += f"（退出码 {returncode}）"
            detail_parts = []
            if stderr_lines:
                detail_parts.append(
                    "Volatility 2 stderr（末尾）:\n"
                    + _tail("\n".join(stderr_lines), 3000)
                )
            if stdout_text:
                detail_parts.append("Volatility 2 stdout（末尾）:\n" + _tail(stdout_text, 2000))
            raise Volatility2Error(message, detail="\n\n".join(detail_parts))

        progress(90.0, "解析 Volatility 2 结果…")
        try:
            payload = json.loads(json_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise Volatility2Error(
                f"无法解析 Volatility 2 的 JSON 结果: {exc}",
                detail=_tail(stdout_text + "\n" + "\n".join(stderr_lines)),
            ) from exc
        if not isinstance(payload, dict):
            raise Volatility2Error("Volatility 2 返回的 JSON 不是对象。")
        columns = payload.get("columns")
        rows = payload.get("rows")
        if not isinstance(columns, list) or not isinstance(rows, list):
            raise Volatility2Error("Volatility 2 的 JSON 结果缺少 columns 或 rows。")
        if any(not isinstance(row, list) for row in rows):
            raise Volatility2Error("Volatility 2 的 JSON 结果行不是数组。")
        bytes_columns = _prepare_vol2_bytes_columns(columns, rows, plugin)
        return TableData.from_rows(columns, rows, hexdump_columns=bytes_columns)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
