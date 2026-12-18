"""Read-only image inspection, OS hints and local ISF symbol management."""

from __future__ import annotations

import os
import re
import threading
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Iterable, Sequence

from .config import normalize_symbol_dirs

ISF_EXTENSIONS = (".json", ".json.gz", ".json.xz", ".json.bz2")
OS_LABELS = {"windows": "Windows", "linux": "Linux", "mac": "macOS", "unknown": "未知 OS"}
KNOWN_OS = ("windows", "linux", "mac")
CONFIDENCE_LABELS = {
    "confirmed": "插件已确认",
    "high": "高",
    "medium": "中",
    "low": "低",
    "unknown": "未知",
}

_BUILTIN_SYMBOL_DIRS: tuple[str, ...] | None = None
_BUILTIN_LOCK = threading.Lock()


def _builtin_symbol_dirs() -> tuple[str, ...]:
    global _BUILTIN_SYMBOL_DIRS
    with _BUILTIN_LOCK:
        if _BUILTIN_SYMBOL_DIRS is None:
            try:
                from volatility3.framework import constants

                _BUILTIN_SYMBOL_DIRS = tuple(constants.SYMBOL_BASEPATHS)
            except Exception:  # pragma: no cover - only without a working Volatility install
                _BUILTIN_SYMBOL_DIRS = ()
        return _BUILTIN_SYMBOL_DIRS


def configure_volatility_symbol_paths(symbol_dirs: Iterable[str]) -> list[str]:
    """Apply extra ISF directories to Volatility's in-process search path.

    This mirrors the supported CLI integration (``volatility3.symbols.__path__``)
    and also updates ``constants.SYMBOL_BASEPATHS`` for components that consult
    the constants directly. It performs no downloads and only accepts local
    filesystem paths.
    """

    custom = normalize_symbol_dirs(symbol_dirs)
    paths = normalize_symbol_dirs(list(custom) + list(_builtin_symbol_dirs()))
    try:
        from volatility3 import symbols as volatility_symbols
        from volatility3.framework import constants as volatility_constants

        volatility_constants.SYMBOL_BASEPATHS = paths
        volatility_symbols.__path__ = list(paths)
    except Exception:
        # The caller will report import errors from the service layer; keeping
        # path configuration best-effort makes symbol management usable in tests.
        pass
    return paths


def human_size(size: int) -> str:
    value = float(size)
    units = ["B", "KiB", "MiB", "GiB", "TiB"]
    for unit in units:
        if value < 1024 or unit == units[-1]:
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.2f} {unit}"
        value /= 1024
    return f"{size} B"


def detect_image_format(sample: bytes) -> str:
    """Identify common memory-image containers from their leading bytes."""

    head = sample[:16]
    if head.startswith(b"AVML"):
        return "AVML"
    if head[:4] in (b"EMiL", b"LiME"):
        return "LiME"
    if head.startswith(b"\x7fELF"):
        return "ELF core"
    if head.startswith(b"MDMP") or head.startswith(b"PAGEDU"):
        return "Windows crash dump"
    if head.startswith(b"\x1f\x8b"):
        return "gzip 压缩镜像"
    if head.startswith(b"\xfd7zXZ\x00"):
        return "xz 压缩镜像"
    return "raw/dd"


@dataclass(frozen=True)
class OsDetection:
    os: str = "unknown"
    confidence: str = "unknown"
    evidence: tuple[str, ...] = ()
    banner: str = ""
    image_format: str = "raw/dd"

    @property
    def label(self) -> str:
        base = OS_LABELS.get(self.os, "未知 OS")
        if self.os == "unknown":
            return "未识别 OS"
        if self.confidence == "confirmed":
            return f"{base}（插件已确认）"
        confidence = CONFIDENCE_LABELS.get(self.confidence, self.confidence)
        return f"{base}（启发式，置信度{confidence}）"

    @property
    def short_label(self) -> str:
        return OS_LABELS.get(self.os, "未知 OS")

    def confirmed(self, os_name: str, evidence: str = "插件执行成功") -> "OsDetection":
        if os_name not in KNOWN_OS:
            return self
        retained_banner = self.banner if os_name == self.os else ""
        existing = list(self.evidence)
        existing.append(evidence)
        return replace(
            self,
            os=os_name,
            confidence="confirmed",
            evidence=tuple(existing),
            banner=retained_banner,
        )


@dataclass(frozen=True)
class SymbolStatus:
    os: str
    search_dirs: tuple[str, ...]
    isf_count: int = 0
    os_isf_count: int = 0
    banner: str = ""

    @property
    def has_symbols(self) -> bool:
        return self.os_isf_count > 0

    @property
    def summary(self) -> str:
        label = OS_LABELS.get(self.os, "OS")
        if self.os == "unknown":
            return f"{self.isf_count} 个 ISF（OS 未识别）"
        if self.os_isf_count:
            return f"发现 {self.os_isf_count} 个 {label} ISF"
        if self.isf_count:
            return f"未发现 {label} ISF（其他目录有 {self.isf_count} 个）"
        return "未发现 ISF"


def _matching_banner(sample: bytes, prefix: bytes) -> str:
    match = re.search(re.escape(prefix) + rb"[^\x00\r\n]{3,512}", sample)
    if match:
        return match.group(0).decode("utf-8", "replace").strip()
    return ""


def detect_os(
    image_path: Path | str, *, sample_size: int = 32 * 1024 * 1024
) -> OsDetection:
    """Read a bounded prefix of the image and make a signature-based OS guess.

    This is deliberately a heuristic: Volatility 3 has no global OS-detection
    API, and compressed images may hide the signatures. A plugin's successful
    execution is used later to confirm the OS.
    """

    path = Path(image_path).expanduser()
    with path.open("rb") as handle:
        sample = handle.read(sample_size)
    image_format = detect_image_format(sample)
    lowered = sample.lower()

    scores = {"windows": 0, "linux": 0, "mac": 0}
    evidence: dict[str, list[str]] = {name: [] for name in scores}

    def mark(os_name: str, score: int, needle: bytes, label: str) -> None:
        if needle in lowered:
            scores[os_name] += score
            evidence[os_name].append(label)

    # Windows kernel/user-memory strings. Keep the score weighted toward
    # kernel-specific names to avoid generic "windows" substrings.
    mark("windows", 6, b"ntoskrnl.exe", "ntoskrnl.exe")
    mark("windows", 3, b"systemroot", "SystemRoot")
    mark("windows", 3, b"\\windows\\system32", "\\Windows\\System32")
    mark("windows", 2, b"ntdll.dll", "ntdll.dll")
    mark("windows", 1, b"windows nt", "Windows NT")

    mark("linux", 6, b"linux version ", "Linux version banner")
    mark("linux", 2, b"linux_banner", "linux_banner")
    mark("linux", 1, b"/sbin/init", "/sbin/init")
    mark("linux", 1, b"kallsyms", "kallsyms")
    mark("linux", 1, b"sys_call_table", "sys_call_table")

    mark("mac", 6, b"darwin kernel version", "Darwin Kernel Version")
    mark("mac", 2, b"/system/library/", "/System/Library/")
    mark("mac", 1, b"apple kernel", "Apple kernel")

    linux_banner = _matching_banner(sample, b"Linux version ")
    darwin_banner = _matching_banner(sample, b"Darwin Kernel Version ")
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    top_os, top_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0

    if top_score < 5 or top_score - second_score < 2:
        return OsDetection(
            os="unknown",
            confidence="unknown",
            evidence=("未发现足以判定 OS 的特征签名",),
            banner="",
            image_format=image_format,
        )

    confidence = "high" if top_score >= 8 and top_score - second_score >= 4 else "medium"
    banner = ""
    if top_os == "linux":
        banner = linux_banner
    elif top_os == "mac":
        banner = darwin_banner
    return OsDetection(
        os=top_os,
        confidence=confidence,
        evidence=tuple(evidence[top_os][:5]),
        banner=banner,
        image_format=image_format,
    )


class SymbolManager:
    """Manage local ISF directories and report searchable symbol state.

    Nothing in this class downloads symbols or writes outside normal cache
    locations maintained by Volatility itself. Image inspection uses read-only
    binary file access.
    """

    def __init__(
        self,
        symbol_dirs: Iterable[str] = (),
        *,
        builtin_dirs: Sequence[str] | None = None,
    ) -> None:
        self._custom = normalize_symbol_dirs(symbol_dirs)
        self._builtin = (
            normalize_symbol_dirs(builtin_dirs)
            if builtin_dirs is not None
            else list(_builtin_symbol_dirs())
        )
        self._cache_lock = threading.Lock()
        self._cache_key: tuple[str, ...] | None = None
        self._cache_files: tuple[Path, ...] | None = None

    @property
    def symbol_dirs(self) -> list[str]:
        return list(self._custom)

    def set_symbol_dirs(self, symbol_dirs: Iterable[str]) -> list[str]:
        self._custom = normalize_symbol_dirs(symbol_dirs)
        self.invalidate_cache()
        return self.symbol_dirs

    def invalidate_cache(self) -> None:
        with self._cache_lock:
            self._cache_key = None
            self._cache_files = None

    def search_dirs(self) -> list[str]:
        return normalize_symbol_dirs(list(self._custom) + list(self._builtin))

    def _discover_isf(self, dirs: Sequence[str]) -> tuple[Path, ...]:
        key = tuple(dirs)
        with self._cache_lock:
            if self._cache_key == key and self._cache_files is not None:
                return self._cache_files
        found: list[Path] = []
        seen: set[str] = set()
        for directory in dirs:
            if not os.path.isdir(directory):
                continue
            for root, _subdirs, files in os.walk(directory, followlinks=False):
                for filename in files:
                    lowered = filename.lower()
                    if not lowered.endswith(ISF_EXTENSIONS):
                        continue
                    path = Path(root) / filename
                    absolute = os.path.abspath(os.fspath(path))
                    if absolute in seen:
                        continue
                    seen.add(absolute)
                    found.append(path)
        result = tuple(found)
        with self._cache_lock:
            self._cache_key = key
            self._cache_files = result
        return result

    def _os_count(self, files: Sequence[Path], dirs: Sequence[str], os_name: str) -> int:
        if os_name not in KNOWN_OS:
            return 0
        count = 0
        for path in files:
            for directory in dirs:
                try:
                    relative = path.relative_to(directory)
                except ValueError:
                    continue
                if any(part.lower() == os_name for part in relative.parts[:-1]):
                    count += 1
                break
        return count

    def isf_files(self) -> list[Path]:
        return list(self._discover_isf(tuple(self.search_dirs())))

    def status(self, detection: OsDetection) -> SymbolStatus:
        dirs = tuple(self.search_dirs())
        files = self._discover_isf(dirs)
        return SymbolStatus(
            os=detection.os,
            search_dirs=dirs,
            isf_count=len(files),
            os_isf_count=self._os_count(files, dirs, detection.os),
            banner=detection.banner,
        )

    def missing_hint(
        self,
        detection: OsDetection,
        status: SymbolStatus | None = None,
        *,
        download_enabled: bool = False,
    ) -> str:
        """Produce concrete, copy-pasteable guidance for missing symbols."""

        status = status or self.status(detection)
        os_name = detection.os
        label = OS_LABELS.get(os_name, "未知 OS")
        lines: list[str] = [f"未找到可用于 {label} 的本地符号表。"]
        if os_name == "linux":
            if detection.banner:
                lines.append(f"期望内核 banner（必须与 ISF 内 banner 精确匹配）:\n  {detection.banner}")
            else:
                lines.append(
                    "期望版本: 当前镜像未提取到 kernel banner；请在“全部”标签中运行 "
                    "banners.Banners（或使用 Volatility CLI）获取完整 banner。"
                )
        elif os_name == "windows":
            lines.append(
                "期望版本: 由镜像中的内核 PDB 签名决定（GUID + age）；需要与之匹配的本地 ISF。"
            )
        elif os_name == "mac":
            lines.append("期望版本: 与镜像内核 banner 精确匹配的 macOS ISF。")
        else:
            lines.append("期望版本: OS 尚未识别，可先运行插件确认 OS 后再准备对应 ISF。")

        lines.append("已搜索目录:")
        if status.search_dirs:
            lines.extend(f"  - {directory}" for directory in status.search_dirs)
        else:
            lines.append("  （无）")
        lines.append(
            f"已发现 ISF: {status.isf_count} 个，其中 {label} 专用 {status.os_isf_count} 个。"
        )
        lines.append("放置 ISF 的方法:")
        if os_name in ("unknown", "windows"):
            lines.append(
                "  Windows: 将本地 PDB 转为 ISF 后放到 <符号目录>/windows/ 下，例如:\n"
                "    python -m volatility3.framework.symbols.windows.pdbconv "
                "-f /path/ntkrnlmp.pdb -o ntkrnlmp.json.xz"
            )
        if os_name in ("unknown", "linux"):
            lines.append(
                "  Linux: 用 dwarf2json 从匹配的调试内核生成 JSON，放到 "
                "<符号目录>/linux/ 下，例如:\n"
                "    dwarf2json linux --elf /path/vmlinux > kernel.json"
            )
            lines.append(
                "    生成的 ISF 内 banner 必须与镜像 banner 逐字符匹配；"
                "可先在“全部”标签运行 banners.Banners 获取准确 banner。"
            )
        if os_name in ("unknown", "mac"):
            lines.append(
                "  macOS: 将匹配的 ISF 放到 <符号目录>/mac/ 下，banner 必须精确匹配，"
                "例如:\n    dwarf2json mac --elf /path/kernel > kernel.json"
            )
        lines.append("指定目录的方法:")
        lines.append(
            "  vol3-tui <镜像> --symbol-dirs /path/to/symbols"
            "（可重复指定，一次多个用分号分隔）"
        )
        lines.append("  或在界面中按 F3 添加/删除符号目录；配置会记住这些路径。")
        if download_enabled:
            if os_name == "windows":
                lines.append(
                    "本次运行已显式允许联网下载：Volatility 会尝试从 Microsoft Symbol "
                    "Server 获取并转换匹配的 Windows PDB；请确认网络可达，且符号目录中"
                    "第一个可写目录可用于保存生成的 ISF（建议用 --symbol-dirs 指定）。"
                )
            else:
                lines.append(
                    "本次运行已显式允许联网下载，但 Volatility 3 的自动下载目前主要支持 "
                    "Windows PDB；Linux/macOS 仍需本地生成并匹配 banner 的 ISF。"
                )
        else:
            lines.append(
                "网络下载已禁用：vol3-tui 不会自动联网获取符号表。"
                "如需允许，可在启动时加 --download-symbols，或在配置 "
                "[network] download_symbols = true（默认仍为关闭）。"
            )
        return "\n".join(lines)
