"""Image metadata panel."""

from __future__ import annotations

from pathlib import Path

from rich.text import Text
from textual.widgets import Static

from ..symbol_manager import OsDetection, SymbolStatus, human_size


class ImageInfoPanel(Static):
    def show_loading(self, image_path: Path | str) -> None:
        text = Text()
        text.append("镜像\n", style="bold")
        text.append(f"{image_path}\n", style="dim")
        text.append("正在读取镜像信息并加载插件…")
        self.update(text)

    def show_error(self, message: str) -> None:
        text = Text()
        text.append("镜像信息不可用\n", style="bold red")
        text.append(message)
        self.update(text)

    def show_info(
        self,
        *,
        image_path: Path | str,
        size: int,
        detection: OsDetection,
        status: SymbolStatus,
        plugin_count: int,
        download_symbols: bool = False,
    ) -> None:
        text = Text()
        text.append("镜像\n", style="bold")
        text.append(f"{image_path}\n", style="dim")
        text.append("大小  ", style="bold")
        text.append(f"{human_size(size)} · 格式 {detection.image_format}\n")
        text.append("OS    ", style="bold")
        text.append(f"{detection.label}\n")
        text.append("下载  ", style="bold")
        if download_symbols:
            text.append("允许（仅 Windows PDB）", style="yellow")
        else:
            text.append("禁用（离线）", style="dim")
        text.append("\n")
        text.append("符号  ", style="bold")
        verified = status.has_symbols and detection.confidence == "confirmed"
        if status.has_symbols:
            label = {"linux": "Linux", "windows": "Windows", "mac": "macOS"}.get(
                detection.os, detection.short_label
            )
            summary = (
                f"已验证 {label} ISF 可用"
                if verified
                else f"候选 {status.os_isf_count} 个 {label} ISF"
            )
        else:
            summary = status.summary
        text.append(summary, style="green" if verified else "yellow")
        text.append("\n")
        text.append("目录  ", style="bold")
        text.append(f"{len(status.search_dirs)} 个搜索目录\n", style="dim")
        text.append("插件  ", style="bold")
        text.append(f"已发现 {plugin_count} 个\n", style="dim")
        self.update(text)
