"""Plugin metadata, functional categories and curated quick-entry lists."""

from __future__ import annotations

import inspect
from dataclasses import dataclass
from typing import Iterable, Sequence, Type


KNOWN_OS = ("windows", "linux", "mac")
OS_LABELS = {"windows": "Windows", "linux": "Linux", "mac": "macOS"}

CATEGORY_WIN_PROCESS = "Windows / 进程"
CATEGORY_WIN_NETWORK = "Windows / 网络"
CATEGORY_WIN_FILES = "Windows / 文件与注册表"
CATEGORY_WIN_SYSTEM = "Windows / 系统与内核"
CATEGORY_WIN_SECURITY = "Windows / 凭据与安全"
CATEGORY_LINUX_PROCESS = "Linux / 进程"
CATEGORY_LINUX_NETWORK = "Linux / 网络"
CATEGORY_LINUX_SYSTEM = "Linux / 文件与内核"
CATEGORY_LINUX_SECURITY = "Linux / 安全分析"
CATEGORY_MAC = "macOS / 其他"
CATEGORY_OTHER = "框架 / 其他"

CATEGORY_ORDER = [
    CATEGORY_WIN_PROCESS,
    CATEGORY_WIN_NETWORK,
    CATEGORY_WIN_FILES,
    CATEGORY_WIN_SYSTEM,
    CATEGORY_WIN_SECURITY,
    CATEGORY_LINUX_PROCESS,
    CATEGORY_LINUX_NETWORK,
    CATEGORY_LINUX_SYSTEM,
    CATEGORY_LINUX_SECURITY,
    CATEGORY_MAC,
    CATEGORY_OTHER,
]


@dataclass(frozen=True)
class QuickPlugin:
    shortcut: str
    os: str
    label: str


QUICK_PLUGINS: tuple[QuickPlugin, ...] = (
    QuickPlugin("windows.pslist", "windows", "进程列表"),
    QuickPlugin("windows.pstree", "windows", "进程树"),
    QuickPlugin("windows.cmdline", "windows", "命令行"),
    QuickPlugin("windows.netscan", "windows", "网络连接"),
    QuickPlugin("windows.info", "windows", "系统信息"),
    QuickPlugin("windows.filescan", "windows", "文件对象"),
    QuickPlugin("windows.dlllist", "windows", "DLL 列表"),
    QuickPlugin("windows.handles", "windows", "句柄"),
    QuickPlugin("windows.envars", "windows", "环境变量"),
    QuickPlugin("windows.svcscan", "windows", "服务"),
    QuickPlugin("windows.psscan", "windows", "进程池扫描"),
    QuickPlugin("windows.malfind", "windows", "可疑内存"),
    QuickPlugin("linux.pslist", "linux", "进程列表"),
    QuickPlugin("linux.pstree", "linux", "进程树"),
    QuickPlugin("linux.psaux", "linux", "进程与参数"),
    QuickPlugin("linux.bash", "linux", "Bash 历史"),
    QuickPlugin("linux.sockstat", "linux", "套接字"),
    QuickPlugin("linux.lsof", "linux", "打开文件"),
    QuickPlugin("linux.mountinfo", "linux", "挂载信息"),
    QuickPlugin("linux.envars", "linux", "环境变量"),
    QuickPlugin("linux.lsmod", "linux", "内核模块"),
    QuickPlugin("linux.library_list", "linux", "共享库"),
    QuickPlugin("mac.pslist", "mac", "进程列表"),
    QuickPlugin("mac.psaux", "mac", "进程与参数"),
    QuickPlugin("mac.bash", "mac", "Bash 历史"),
    QuickPlugin("mac.lsof", "mac", "打开文件"),
    QuickPlugin("mac.netstat", "mac", "网络连接"),
)

_QUICK_BY_SHORTCUT = {item.shortcut: item for item in QUICK_PLUGINS}

_WINDOWS_PROCESS = {
    "pslist",
    "pstree",
    "psscan",
    "cmdline",
    "cmdscan",
    "consoles",
    "envars",
    "getservicesids",
    "getsids",
    "threads",
    "thrdscan",
    "sessions",
    "svcscan",
    "svclist",
    "devicetree",
    "callbacks",
    "timers",
    "joblinks",
    "privileges",
    "deskscan",
    "desktops",
    "windowstations",
    "suspended_threads",
    "orphan_kernel_threads",
    "psxview",
    "hollowprocesses",
    "processghosting",
    "skeleton_key_check",
    "suspicious_threads",
}
_WINDOWS_NETWORK = {"netscan", "netstat"}
_WINDOWS_SECURITY = {
    "malfind",
    "yarascan",
    "hashdump",
    "lsadump",
    "cachedump",
    "etwpatch",
    "driverirp",
    "skeleton_key_check",
    "truecrypt",
}
_WINDOWS_FILES = {
    "filescan",
    "dlllist",
    "handles",
    "ldrmodules",
    "modules",
    "driverscan",
    "drivermodule",
    "unloadedmodules",
    "modscan",
    "symlinkscan",
    "mutantscan",
    "mftscan",
    "hivelist",
    "hivescan",
    "printkey",
    "userassist",
    "scheduled_tasks",
    "bigpools",
    "poolscanner",
    "memmap",
    "vadinfo",
    "vadwalk",
    "vadregexscan",
    "vadyarascan",
}
_WINDOWS_SYSTEM = {
    "info",
    "crashinfo",
    "verinfo",
    "kdbg",
    "kpcrs",
    "ssdt",
    "statistics",
    "virtmap",
    "windows",
    "modules",
    "modscan",
    "mbrscan",
    "debugregisters",
    "iat",
}

_LINUX_PROCESS = {
    "pslist",
    "pstree",
    "psaux",
    "psscan",
    "kthreads",
    "pidhashtable",
    "bash",
    "envars",
    "capabilities",
    "check_creds",
    "tty_check",
    "ptrace",
    "pscallstack",
}
_LINUX_NETWORK = {"sockstat", "sockscan", "lsof", "ip", "netfilter"}
_LINUX_SECURITY = {
    "malfind",
    "check_afinfo",
    "check_idt",
    "check_modules",
    "check_syscall",
    "hidden_modules",
    "keyboard_notifiers",
    "modxview",
    "tty_check",
    "vmaregexscan",
    "ebpf",
    "vmayarascan",
}
_LINUX_SYSTEM = {
    "mountinfo",
    "lsmod",
    "library_list",
    "elfs",
    "vmcoreinfo",
    "pagecache",
    "proc",
    "kallsyms",
    "iomem",
    "boottime",
    "kmsg",
    "module_extract",
}


@dataclass(frozen=True)
class PluginInfo:
    """Description of one discovered Volatility 3 plugin."""

    key: str
    shortcut: str
    os: str
    category: str
    description: str
    quick_label: str = ""

    @property
    def display_name(self) -> str:
        return self.shortcut

    @property
    def os_label(self) -> str:
        return OS_LABELS.get(self.os, "未知 OS")


def _first_paragraph(plugin_class: Type[object]) -> str:
    doc = inspect.getdoc(plugin_class) or ""
    for paragraph in doc.split("\n\n"):
        cleaned = " ".join(paragraph.split())
        if cleaned:
            return cleaned
    return "此插件没有提供说明。"


def _shortcut_from_module(module: str) -> str:
    prefix = "volatility3.plugins."
    if module.startswith(prefix):
        return module[len(prefix) :]
    # Defensive fallback for externally supplied plugin classes.
    parts = module.split(".")
    if len(parts) >= 2 and parts[-2] in KNOWN_OS:
        return ".".join(parts[-2:])
    return module


def os_for_shortcut(shortcut: str) -> str:
    first = shortcut.split(".", 1)[0]
    return first if first in KNOWN_OS else "unknown"


def categorize(shortcut: str) -> str:
    """Map a plugin module shortcut to a stable functional category."""

    os_name = os_for_shortcut(shortcut)
    parts = shortcut.split(".")
    leaf = parts[-1] if parts else shortcut
    if os_name == "windows":
        if shortcut.startswith("windows.registry"):
            return CATEGORY_WIN_FILES
        if "malware" in parts or leaf in _WINDOWS_SECURITY:
            return CATEGORY_WIN_SECURITY
        if leaf in _WINDOWS_NETWORK:
            return CATEGORY_WIN_NETWORK
        if leaf in _WINDOWS_PROCESS:
            return CATEGORY_WIN_PROCESS
        if leaf in _WINDOWS_FILES:
            return CATEGORY_WIN_FILES
        if leaf in _WINDOWS_SYSTEM:
            return CATEGORY_WIN_SYSTEM
        # Unknown Windows plugins are still easier to browse as system tools.
        return CATEGORY_WIN_SYSTEM
    if os_name == "linux":
        if "malware" in parts or leaf in _LINUX_SECURITY:
            return CATEGORY_LINUX_SECURITY
        if leaf in _LINUX_NETWORK:
            return CATEGORY_LINUX_NETWORK
        if leaf in _LINUX_PROCESS:
            return CATEGORY_LINUX_PROCESS
        if leaf in _LINUX_SYSTEM:
            return CATEGORY_LINUX_SYSTEM
        return CATEGORY_LINUX_SYSTEM
    if os_name == "mac":
        return CATEGORY_MAC
    return CATEGORY_OTHER


def build_plugin_info(plugin_key: str, plugin_class: Type[object]) -> PluginInfo:
    """Build catalog metadata from a plugin class discovered by Volatility."""

    module = getattr(plugin_class, "__module__", plugin_key.rsplit(".", 1)[0])
    shortcut = _shortcut_from_module(module)
    quick = _QUICK_BY_SHORTCUT.get(shortcut)
    description = _first_paragraph(plugin_class)
    return PluginInfo(
        key=plugin_key,
        shortcut=shortcut,
        os=os_for_shortcut(shortcut),
        category=categorize(shortcut),
        description=description,
        quick_label=quick.label if quick else "",
    )


def available_categories(plugins: Iterable[PluginInfo]) -> list[str]:
    present = {plugin.category for plugin in plugins}
    ordered = [category for category in CATEGORY_ORDER if category in present]
    ordered.extend(sorted(present.difference(ordered)))
    return ordered


def quick_plugins_for(
    plugins: Sequence[PluginInfo], os_name: str
) -> list[PluginInfo]:
    """Return available quick entries for *os_name*, or all when unknown."""

    if os_name not in KNOWN_OS:
        include = None
    else:
        include = os_name
    found: dict[str, PluginInfo] = {}
    for plugin in sorted(plugins, key=lambda item: item.key):
        if include is not None and plugin.os != include:
            continue
        if plugin.shortcut not in _QUICK_BY_SHORTCUT:
            continue
        found.setdefault(plugin.shortcut, plugin)
    order = {item.shortcut: index for index, item in enumerate(QUICK_PLUGINS)}
    return sorted(found.values(), key=lambda item: order[item.shortcut])


def quick_label(plugin: PluginInfo) -> str:
    quick = _QUICK_BY_SHORTCUT.get(plugin.shortcut)
    return quick.label if quick else plugin.quick_label


def filter_plugins(
    plugins: Iterable[PluginInfo],
    query: str = "",
    category: str | None = None,
) -> list[PluginInfo]:
    """Filter by name/description and exact category; blank selects everything."""

    needle = (query or "").strip().casefold()
    selected_category = category if category and category != "all" else None
    result = []
    for plugin in plugins:
        if selected_category and plugin.category != selected_category:
            continue
        if needle:
            haystack = " ".join(
                (
                    plugin.key,
                    plugin.shortcut,
                    plugin.description,
                    plugin.quick_label,
                    plugin.category,
                    plugin.os_label,
                )
            ).casefold()
            if needle not in haystack:
                continue
        result.append(plugin)
    return result
