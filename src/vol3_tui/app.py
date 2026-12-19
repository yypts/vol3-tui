"""Vol3-tui Textual application."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import (
    Button,
    DataTable,
    Footer,
    Header,
    Input,
    OptionList,
    Select,
    Static,
    TabbedContent,
    TabPane,
)

from . import __version__
from .config import (
    ENGINE_VOL2,
    ENGINE_VOL3,
    AppConfig,
    ConfigError,
    normalize_symbol_dirs,
    save_config,
)
from .exporters import ExportCancelled, ExportError, export_table
from .plugin_catalog import (
    PluginInfo,
    available_categories,
    filter_plugins,
    quick_label,
    quick_plugins_for,
)
from .presets import DEFAULT_PRESET_FILENAME, PresetError, PresetStore
from .symbol_manager import (
    OsDetection,
    SymbolManager,
    SymbolStatus,
    detect_os,
)
from .vol2_service import (
    Volatility2Error,
    Volatility2Service,
    build_plugin_infos,
    normalize_vol2_global_options,
    quick_plugins_for_vol2,
    vol2_advanced_specs,
)
from .volatility_service import (
    ParameterSpec,
    PluginFailure,
    TableData,
    VolatilityService,
)
from .widgets.confirm_screen import ConfirmScreen
from .widgets.details import DetailsPanel
from .widgets.export_progress import ExportProgressScreen
from .widgets.export_screen import ExportRequest, ExportScreen
from .widgets.help_screen import HelpScreen
from .widgets.image_info import ImageInfoPanel
from .widgets.log_panel import LogPanel
from .widgets.parameter_form import ParameterFormScreen
from .widgets.profile_picker import ProfilePickerScreen
from .widgets.progress import ProgressPanel
from .widgets.results_table import ResultsPanel
from .widgets.symbol_dirs import SymbolDirsScreen
from .workers import PluginJob, WorkerEvent


class Vol3TuiApp(App[None]):
    """Main TUI. Image I/O is read-only; plugin work runs in child processes."""

    CSS = """
    Screen {
        background: $surface;
    }
    Header {
        background: $primary;
        color: $text;
    }
    #body {
        height: 1fr;
    }
    #sidebar {
        width: 39;
        min-width: 32;
        padding: 0 1;
        border-right: solid $primary 30%;
    }
    #image-info {
        height: auto;
        max-height: 14;
        border: round $primary 25%;
        padding: 0 1;
    }
    #engine-bar {
        height: 3;
        align-vertical: middle;
    }
    #engine-label {
        width: auto;
        padding: 0 1 0 0;
        content-align: left middle;
        color: $text-muted;
    }
    #engine-select {
        width: 1fr;
    }
    #vol2-bar {
        height: 3;
        align-vertical: middle;
    }
    #vol2-profile-label {
        width: auto;
        padding: 0 1 0 0;
        content-align: left middle;
        color: $text-muted;
    }
    #vol2-profile {
        width: 1fr;
    }
    #vol2-actions {
        height: 3;
        align-vertical: middle;
    }
    #vol2-profile-pick, #vol2-advanced {
        width: 1fr;
        min-width: 0;
        height: 3;
        padding: 0 1;
        margin-left: 0;
    }
    #vol2-advanced {
        margin-left: 1;
    }
    #plugin-tabs {
        height: 1fr;
    }
    TabbedContent {
        height: 1fr;
    }
    TabPane {
        height: 1fr;
        padding: 0;
    }
    #all-plugins-pane {
        height: 1fr;
    }
    #plugin-filter {
        margin: 1 0 0 0;
    }
    #category-filter {
        margin: 0;
    }
    #quick-list, #all-list {
        height: 1fr;
        margin-top: 1;
        border: round $primary 20%;
    }
    #workspace {
        width: 1fr;
        padding: 0 1;
    }
    #action-bar {
        height: 3;
        align-vertical: middle;
    }
    #current-plugin {
        width: 1fr;
        height: 3;
        content-align: left middle;
        padding: 0 1;
    }
    Button {
        margin-left: 1;
    }
    #run-button, #cancel-button, #export-button {
        min-width: 7;
    }
    #progress-panel {
        height: 3;
        border-bottom: solid $primary 20%;
        padding: 0 1;
    }
    #progress-bar {
        height: 1;
    }
    #progress-text {
        height: 1;
        color: $text-muted;
    }
    #results-panel {
        height: 1fr;
    }
    #results-toolbar {
        height: 3;
        align-vertical: middle;
    }
    #page-prev, #page-next {
        min-width: 6;
        width: 6;
        height: 3;
        padding: 0;
    }
    #page-info {
        width: auto;
        min-width: 5;
        height: 3;
        content-align: center middle;
        padding: 0 1;
        color: $text-muted;
    }
    #results-title {
        width: auto;
        height: 3;
        content-align: left middle;
        padding: 0 1 0 0;
        text-style: bold;
    }
    #result-filter {
        width: 1fr;
        margin-right: 1;
    }
    #result-count {
        width: auto;
        height: 3;
        content-align: right middle;
        color: $text-muted;
    }
    #results-table {
        height: 1fr;
        border: round $primary 25%;
    }
    #details-panel {
        height: 8;
        margin-top: 1;
        border: round $primary 25%;
        padding: 0 1;
    }
    #details-title {
        height: 1;
        text-style: bold;
    }
    #details-body {
        height: 1fr;
    }
    #log-panel {
        height: 7;
        margin: 0 1;
        border: round $primary 20%;
    }

    ParameterFormScreen, ExportScreen, ExportProgressScreen, SymbolDirsScreen,
    HelpScreen, ProfilePickerScreen, ConfirmScreen {
        align: center middle;
        background: $background 70%;
    }
    #form-dialog {
        width: 78;
        max-width: 96%;
        height: 88%;
        background: $surface;
        border: thick $primary;
        padding: 1 2;
    }
    #profile-dialog {
        width: 60;
        max-width: 96%;
        height: 74%;
        max-height: 88%;
        background: $surface;
        border: thick $primary;
        padding: 1 2;
    }
    #profile-list {
        height: 1fr;
        margin-top: 1;
        border: round $primary 25%;
    }
    #confirm-dialog {
        width: 66;
        max-width: 96%;
        height: auto;
        max-height: 80%;
        background: $surface;
        border: thick $primary;
        padding: 1 2;
    }
    #export-dialog {
        width: 78;
        max-width: 96%;
        height: auto;
        max-height: 92%;
        background: $surface;
        border: thick $primary;
        padding: 1 2;
    }
    #export-progress-dialog {
        width: 76;
        max-width: 96%;
        height: auto;
        max-height: 80%;
        background: $surface;
        border: thick $primary;
        padding: 1 2;
    }
    #export-progress-bar {
        margin: 1 0;
    }
    #export-progress-status {
        height: auto;
        color: $text-muted;
    }
    #symbols-dialog {
        width: 82;
        max-width: 96%;
        height: 84%;
        background: $surface;
        border: thick $primary;
        padding: 1 2;
    }
    #help-dialog {
        width: 96;
        max-width: 96%;
        height: 88%;
        background: $surface;
        border: thick $primary;
        padding: 1 2;
    }
    .dialog-title {
        height: 1;
        text-style: bold;
        color: $accent;
    }
    .dialog-subtitle {
        height: auto;
        color: $text-muted;
        margin-bottom: 1;
    }
    .dialog-note {
        height: auto;
        color: $text-muted;
        margin-top: 1;
    }
    .param-block {
        height: auto;
        margin-bottom: 1;
    }
    .param-label {
        height: 1;
    }
    .param-help {
        height: auto;
        color: $text-muted;
    }
    #preset-box {
        border: round $primary 25%;
        padding: 0 1;
    }
    .preset-row {
        height: 3;
        align-vertical: middle;
    }
    #preset-name {
        width: 1fr;
    }
    .preset-message {
        height: auto;
        margin-top: 0;
    }
    .field-label {
        height: 1;
        margin-top: 1;
        text-style: bold;
    }
    .form-error {
        height: auto;
        color: $error;
        margin-top: 1;
    }
    .dialog-actions {
        height: auto;
        margin-top: 1;
        align-horizontal: right;
    }
    #form-scroll {
        height: 1fr;
        padding-right: 1;
    }
    #help-scroll {
        height: 1fr;
        padding-right: 1;
    }
    #symbol-dirs-text {
        height: 1fr;
        margin: 1 0;
    }
    """

    TITLE = "Vol3 TUI"
    ENABLE_COMMAND_PALETTE = False

    BINDINGS = [
        Binding("f5", "run_plugin", "运行", show=True),
        Binding("f6", "cancel_plugin", "取消", show=True),
        Binding("f7", "focus_engine", "引擎", show=True),
        Binding("f8", "toggle_download_symbols", "下载", show=True),
        Binding("ctrl+f", "focus_filter", "过滤", show=True, priority=True),
        Binding("f2", "export_results", "导出", show=True),
        Binding("f4", "copy_cell", "复制", show=True),
        Binding("f1", "show_help", "帮助", show=True),
        Binding("f3", "edit_symbol_dirs", "符号目录", show=True),
        Binding("alt+left", "previous_page", "上页", show=False),
        Binding("alt+right", "next_page", "下页", show=False),
        Binding("ctrl+l", "toggle_logs", "日志", show=False, priority=True),
        Binding("ctrl+c", "cancel_or_copy_cell", "取消/复制", show=False),
        Binding("ctrl+q", "quit", "退出", show=True),
    ]

    def __init__(
        self,
        *,
        image_path: Path | str,
        config: AppConfig,
        config_path: Path | str,
        startup_warnings: Sequence[str] = (),
        download_symbols: bool | None = None,
    ) -> None:
        super().__init__()
        self.image_path = Path(image_path).expanduser().absolute()
        self.config = config
        self.config_path = Path(config_path).expanduser()
        self.startup_warnings = list(startup_warnings)
        self.preset_store: PresetStore | None = None
        self._preset_warning = ""
        try:
            self.preset_store = PresetStore(
                self.config_path.parent / DEFAULT_PRESET_FILENAME
            )
        except PresetError as exc:
            self._preset_warning = f"参数预设不可用: {exc}"
        self.download_symbols = (
            config.download_symbols
            if download_symbols is None
            else bool(download_symbols)
        )
        self.config.symbol_dirs = normalize_symbol_dirs(self.config.symbol_dirs)
        self.config.last_image = str(self.image_path)

        self.service = VolatilityService()
        self.symbol_manager = SymbolManager(self.config.symbol_dirs)
        self.engine = (
            self.config.engine
            if self.config.engine in (ENGINE_VOL3, ENGINE_VOL2)
            else ENGINE_VOL3
        )
        self.vol2_service: Volatility2Service | None = None
        self._vol2_version = ""
        self._vol2_profiles: list[str] = []
        self._vol2_global_options: dict[str, Any] = {}
        self._bootstrap_in_progress = False
        self._form_request = 0
        self._symbol_generation = 0
        self.detection = OsDetection()
        self.symbol_status: SymbolStatus | None = None
        self.image_size = 0
        self.plugins: list[PluginInfo] = []
        self._plugins_by_key: dict[str, PluginInfo] = {}
        self.current_plugin: PluginInfo | None = None
        self.current_table: TableData | None = None
        self.current_job: PluginJob | None = None
        self.job_running = False
        self.export_running = False
        self._export_thread: threading.Thread | None = None
        self._export_cancel_event: threading.Event | None = None
        self._export_screen: ExportProgressScreen | None = None
        self._job_info: PluginInfo | None = None
        self._job_started_at = 0.0
        self._quick_map: list[PluginInfo] = []
        self._all_map: list[PluginInfo] = []
        self._category = "all"
        self._bootstrap_ready = False
        self._load_error: str | None = None

    # ------------------------------------------------------------------ layout
    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Horizontal(id="body"):
            with Vertical(id="sidebar"):
                with Horizontal(id="engine-bar"):
                    yield Static("引擎", id="engine-label")
                    yield Select(
                        [("Volatility 3", ENGINE_VOL3), ("Volatility 2", ENGINE_VOL2)],
                        allow_blank=False,
                        value=self.engine,
                        id="engine-select",
                    )
                with Horizontal(id="vol2-bar"):
                    yield Static("Profile", id="vol2-profile-label")
                    yield Input(
                        value=self.config.vol2_profile,
                        placeholder="如 Win7SP1x64",
                        id="vol2-profile",
                    )
                with Horizontal(id="vol2-actions"):
                    yield Button("内置 Profile…", id="vol2-profile-pick")
                    yield Button("全局选项…", id="vol2-advanced")
                yield ImageInfoPanel(id="image-info")
                with TabbedContent(initial="tab-quick", id="plugin-tabs"):
                    with TabPane("快捷", id="tab-quick"):
                        yield OptionList(id="quick-list", markup=False)
                    with TabPane("全部", id="tab-all"):
                        with Vertical(id="all-plugins-pane"):
                            yield Input(
                                placeholder="过滤名称或描述",
                                id="plugin-filter",
                                disabled=True,
                            )
                            yield Select(
                                [("全部分类", "all")],
                                allow_blank=False,
                                value="all",
                                id="category-filter",
                                disabled=True,
                            )
                            yield OptionList(id="all-list", markup=False)
            with Vertical(id="workspace"):
                with Horizontal(id="action-bar"):
                    yield Static("未选择插件", id="current-plugin")
                    yield Button(
                        "运行 F5",
                        id="run-button",
                        variant="primary",
                        compact=True,
                        disabled=True,
                    )
                    yield Button(
                        "取消 F6",
                        id="cancel-button",
                        compact=True,
                        disabled=True,
                    )
                    yield Button(
                        "导出 F2",
                        id="export-button",
                        compact=True,
                        disabled=True,
                    )
                yield ProgressPanel(id="progress-panel")
                yield ResultsPanel(id="results-panel")
                yield DetailsPanel(id="details-panel")
        yield LogPanel(
            id="log-panel",
            max_lines=3000,
            wrap=True,
            highlight=False,
            markup=False,
            auto_scroll=True,
        )
        yield Footer(show_command_palette=False)

    def on_mount(self) -> None:
        self.title = "Vol3 TUI"
        self._update_title()
        self.query_one("#log-panel", LogPanel).display = self.config.show_logs
        self._apply_engine_widgets()
        self.query_one("#image-info", ImageInfoPanel).show_loading(
            self.image_path, engine_label=self._engine_label()
        )
        self._log("info", f"vol3-tui {__version__} 启动")
        self._log("info", f"引擎: {self._engine_label()}")
        self._log("info", f"镜像: {self.image_path}")
        if self.engine == ENGINE_VOL3:
            if self.download_symbols:
                self._log(
                    "warning",
                    "符号下载: 已显式允许（仅主要支持 Windows PDB；Linux/macOS ISF 仍需本地匹配文件）",
                )
                self._notify(
                    "已显式允许符号联网下载；自动下载目前主要支持 Windows PDB。",
                    title="符号下载已开启",
                    severity="warning",
                )
            else:
                self._log("info", "符号下载: 已禁用（离线模式）")
        elif self.download_symbols:
            self._log("info", "符号下载开关仅用于 Volatility 3；当前为 Volatility 2 引擎")
        for warning in self.startup_warnings:
            self._log("warning", warning)
        if self._preset_warning:
            self._log("warning", self._preset_warning)
            self._notify(
                self._preset_warning,
                title="参数预设",
                severity="warning",
            )
        self._bootstrap_in_progress = True
        self._update_controls()
        self._bootstrap(self.engine)

    def on_unmount(self) -> None:
        self._cancel_export()
        if self.current_job is not None:
            self.current_job.cancel()
        self._save_config(silent=True)

    # --------------------------------------------------------------- utilities
    def _log(self, level: str, message: str) -> None:
        try:
            self.query_one("#log-panel", LogPanel).log_message(level, message)
        except Exception:
            pass

    def _notify(self, message: str, *, title: str = "vol3-tui", severity: str = "information") -> None:
        try:
            self.notify(message, title=title, severity=severity, markup=False)
        except Exception:
            pass

    def _modal_open(self) -> bool:
        return isinstance(self.screen, ModalScreen)

    def _engine_label(self) -> str:
        if self.engine == ENGINE_VOL2:
            suffix = f" {self._vol2_version}" if self._vol2_version else ""
            return f"Volatility 2{suffix}"
        return "Volatility 3"

    def _current_vol2_profile(self) -> str:
        try:
            value = self.query_one("#vol2-profile", Input).value
        except Exception:
            value = self.config.vol2_profile
        return value.strip()

    def _vol2_profile_os(self) -> str:
        profile = self._current_vol2_profile().lower()
        if profile.startswith("win"):
            return "windows"
        if profile.startswith("linux"):
            return "linux"
        if profile.startswith("mac"):
            return "mac"
        if self.detection.os in ("windows", "linux", "mac"):
            return self.detection.os
        return "unknown"

    def _vol2_profile_known(self, profile: str) -> bool:
        return not (
            profile and self._vol2_profiles and profile not in self._vol2_profiles
        )

    def _vol2_runtime_label(self) -> str:
        service = self.vol2_service
        if service is None:
            return ""
        return "内置 Linux x86_64" if service.using_bundled else "外部 Vol2 命令"

    def _update_title(self) -> None:
        self.sub_title = f"{self._engine_label()} · {self.image_path.name}"

    def _apply_engine_widgets(self) -> None:
        self._update_title()
        try:
            is_vol2 = self.engine == ENGINE_VOL2
            self.query_one("#vol2-bar", Horizontal).display = is_vol2
            self.query_one("#vol2-actions", Horizontal).display = is_vol2
            engine_select = self.query_one("#engine-select", Select)
            if engine_select.value != self.engine:
                engine_select.value = self.engine
        except Exception:
            pass

    def _save_config(self, *, silent: bool = False) -> None:
        try:
            save_config(self.config_path, self.config)
        except ConfigError as exc:
            if not silent:
                self._log("warning", str(exc))
                self._notify(str(exc), title="配置保存失败", severity="warning")

    @staticmethod
    def _plugin_menu_summary(plugin: PluginInfo) -> str:
        label = quick_label(plugin)
        if label:
            return label
        description = plugin.description.strip()
        if len(description) > 64:
            description = description[:63].rstrip() + "…"
        return description or plugin.category

    def _refresh_image_info(self) -> None:
        try:
            panel = self.query_one("#image-info", ImageInfoPanel)
            if self.engine == ENGINE_VOL2:
                if not self._bootstrap_ready:
                    return
                profile = self._current_vol2_profile()
                panel.show_info(
                    image_path=self.image_path,
                    size=self.image_size,
                    detection=self.detection,
                    plugin_count=len(self.plugins),
                    engine=ENGINE_VOL2,
                    engine_version=self._vol2_version,
                    profile=profile,
                    profile_known=self._vol2_profile_known(profile),
                    runtime_label=self._vol2_runtime_label(),
                    advanced_count=len(self._vol2_global_options),
                )
                return
            if self.symbol_status is None:
                return
            panel.show_info(
                image_path=self.image_path,
                size=self.image_size,
                detection=self.detection,
                status=self.symbol_status,
                plugin_count=len(self.plugins),
                engine=ENGINE_VOL3,
                download_symbols=self.download_symbols,
            )
        except Exception:
            pass

    def _update_current_plugin_label(self) -> None:
        widget = self.query_one("#current-plugin", Static)
        if self.current_plugin is None:
            widget.update(Text("未选择插件", style="dim"))
            return
        text = Text()
        text.append(self.current_plugin.shortcut, style="bold")
        label = quick_label(self.current_plugin)
        if label:
            text.append(f"  {label}")
        text.append(f"  [{self.current_plugin.os_label}]", style="dim")
        widget.update(text)

    def _update_controls(self) -> None:
        run_button = self.query_one("#run-button", Button)
        cancel_button = self.query_one("#cancel-button", Button)
        export_button = self.query_one("#export-button", Button)
        run_button.disabled = (
            not self._bootstrap_ready
            or self.job_running
            or self.export_running
            or self.current_plugin is None
        )
        cancel_button.disabled = not (
            self.job_running
            and self.current_job is not None
            and not self.current_job.cancel_requested
        )
        export_button.disabled = (
            self.job_running
            or self.export_running
            or self.current_table is None
        )
        all_filter = self.query_one("#plugin-filter", Input)
        all_filter.disabled = not self._bootstrap_ready
        self.query_one("#category-filter", Select).disabled = not self._bootstrap_ready
        engine_select = self.query_one("#engine-select", Select)
        engine_select.disabled = (
            self._bootstrap_in_progress
            or self.job_running
            or self.export_running
        )
        profile_input = self.query_one("#vol2-profile", Input)
        profile_input.disabled = (
            self.engine != ENGINE_VOL2
            or self._bootstrap_in_progress
            or self.job_running
            or self.export_running
        )
        vol2_controls_ready = (
            self.engine == ENGINE_VOL2
            and self._bootstrap_ready
            and not self._bootstrap_in_progress
            and not self.job_running
            and not self.export_running
        )
        self.query_one("#vol2-profile-pick", Button).disabled = (
            not vol2_controls_ready
        )
        self.query_one("#vol2-advanced", Button).disabled = not vol2_controls_ready

    def _switch_engine(self, engine: str) -> None:
        if engine not in (ENGINE_VOL3, ENGINE_VOL2) or engine == self.engine:
            return
        self.engine = engine
        self.config.engine = engine
        self._form_request += 1
        self._symbol_generation += 1
        self.vol2_service = None
        self._vol2_version = ""
        self._vol2_profiles = []
        self.symbol_status = None
        self._bootstrap_ready = False
        self._bootstrap_in_progress = True
        self.current_plugin = None
        self.current_table = None
        self._plugins_by_key = {}
        self.plugins = []
        self._quick_map = []
        self._all_map = []
        self._category = "all"
        self._load_error = None

        self.query_one("#results-panel", ResultsPanel).clear()
        self.query_one("#details-panel", DetailsPanel).clear_row()
        self.query_one("#quick-list", OptionList).clear_options()
        self.query_one("#all-list", OptionList).clear_options()
        plugin_filter = self.query_one("#plugin-filter", Input)
        plugin_filter.value = ""
        plugin_filter.disabled = True
        category = self.query_one("#category-filter", Select)
        category.set_options([("全部分类", "all")])
        category.value = "all"
        category.disabled = True
        self._update_current_plugin_label()
        self.query_one("#progress-panel", ProgressPanel).set_message(
            f"正在加载 {self._engine_label()}…"
        )
        self._apply_engine_widgets()
        self.query_one("#image-info", ImageInfoPanel).show_loading(
            self.image_path, engine_label=self._engine_label()
        )
        self._update_controls()
        self._log("info", f"切换引擎: {self._engine_label()}")
        self._bootstrap(engine)

    # --------------------------------------------------------------- bootstrap
    @work(exclusive=True, group="bootstrap", name="load-plugins")
    async def _bootstrap(self, engine: str | None = None) -> None:
        engine = engine or self.engine
        if engine == ENGINE_VOL2:
            self._log(
                "info",
                "正在加载 Volatility 2 插件并检查镜像（可能需要几秒）…",
            )
            try:
                data = await asyncio.to_thread(self._load_vol2_bootstrap_data)
            except Exception as exc:
                if engine == self.engine:
                    self._bootstrap_failed(exc)
                return
            if engine != self.engine:
                return
            self._bootstrap_vol2_ui(*data)
            return
        self._silence_parent_volatility_logging()
        self._log("info", "正在加载 Volatility 3 插件并检查镜像（可能需要几秒）…")
        try:
            data = await asyncio.to_thread(self._load_bootstrap_data)
        except Exception as exc:
            if engine == self.engine:
                self._bootstrap_failed(exc)
            return
        if engine != self.engine:
            return
        self._bootstrap_ui(*data)

    @staticmethod
    def _silence_parent_volatility_logging() -> None:
        # Plugin discovery runs in the UI process; its console chatter would
        # corrupt the TUI. Plugin runtime logs come from the child process.
        logger = logging.getLogger("volatility3")
        logger.handlers.clear()
        logger.addHandler(logging.NullHandler())
        logger.propagate = False

    def _load_bootstrap_data(
        self,
    ) -> tuple[
        list[PluginInfo],
        list[str],
        OsDetection,
        SymbolStatus,
        int,
        str | None,
    ]:
        self.service.configure_symbols(self.config.symbol_dirs)
        self.service.enforce_offline()
        self.symbol_manager.set_symbol_dirs(self.config.symbol_dirs)
        size = self.image_path.stat().st_size
        detection = detect_os(self.image_path)
        status = self.symbol_manager.status(detection)
        plugin_error: str | None = None
        try:
            plugins = self.service.plugin_infos()
            failures = self.service.load_failures()
        except Exception as exc:
            plugins = []
            failures = []
            plugin_error = f"{type(exc).__name__}: {exc}"
        return plugins, failures, detection, status, size, plugin_error

    def _load_vol2_bootstrap_data(
        self,
    ) -> tuple[
        Volatility2Service,
        list[PluginInfo],
        list[str],
        OsDetection,
        int,
        str,
        list[str],
    ]:
        service = Volatility2Service(
            command=self.config.vol2_command,
            python=self.config.vol2_python,
            path=self.config.vol2_path,
            profile=self.config.vol2_profile,
        )
        size = self.image_path.stat().st_size
        detection = detect_os(self.image_path)
        catalog = service.load_catalog()
        plugins = build_plugin_infos(
            {plugin.name: plugin.description for plugin in catalog.plugins}
        )
        return (
            service,
            plugins,
            list(catalog.failures),
            detection,
            size,
            catalog.version,
            list(catalog.profiles),
        )

    def _bootstrap_vol2_ui(
        self,
        service: Volatility2Service,
        plugins: list[PluginInfo],
        failures: list[str],
        detection: OsDetection,
        size: int,
        version: str,
        profiles: list[str],
    ) -> None:
        self.vol2_service = service
        self._vol2_version = version
        self._vol2_profiles = profiles
        self.plugins = plugins
        self._plugins_by_key = {plugin.key: plugin for plugin in plugins}
        self.detection = detection
        self.symbol_status = None
        self.image_size = size
        self._load_error = None
        self._bootstrap_ready = True
        self._bootstrap_in_progress = False
        service.profile = self._current_vol2_profile()
        self._apply_engine_widgets()
        self._refresh_category_options()
        self._populate_quick_plugins()
        self._populate_all_plugins()
        self._refresh_image_info()
        self._update_controls()
        progress = self.query_one("#progress-panel", ProgressPanel)
        progress.set_idle(f"就绪 · 已发现 {len(plugins)} 个 Volatility 2 插件 · 按 F5")
        runtime_label = (
            "内置 Linux x86_64 运行时"
            if service.using_bundled
            else "外部 Vol2 命令"
        )
        self._log(
            "success",
            f"Volatility 2 {version} 就绪: {len(plugins)} 个可用插件，"
            f"{len(profiles)} 个内置 profile（{runtime_label}）",
        )
        if failures:
            shown = "; ".join(failures[:6])
            suffix = f" 等共 {len(failures)} 条" if len(failures) > 6 else ""
            self._log("warning", f"Volatility 2 加载警告: {shown}{suffix}")
        if failures:
            self._log("debug", "Volatility 2 加载警告详情:\n" + "\n".join(failures))
        profile = self._current_vol2_profile()
        if not profile:
            self._log(
                "warning",
                "Volatility 2 未设置 Profile；请在左侧输入，例如 Win7SP1x64。"
                "imageinfo/kdbgscan 可在未设置时运行，其他多数插件需要 profile。",
            )
            self._notify(
                "请在左侧设置 Volatility 2 Profile（例如 Win7SP1x64）。",
                title="Volatility 2",
                severity="warning",
            )
        elif profile not in profiles:
            self._log(
                "info",
                f"Volatility 2 profile {profile} 不在内置列表中；"
                "如果是自定义 profile，可继续使用。",
            )
        if self.query_one("#quick-list", OptionList).option_count:
            self.set_focus(self.query_one("#quick-list", OptionList))
        elif self.query_one("#all-list", OptionList).option_count:
            self.set_focus(self.query_one("#all-list", OptionList))

    def _bootstrap_ui(
        self,
        plugins: list[PluginInfo],
        failures: list[str],
        detection: OsDetection,
        status: SymbolStatus,
        size: int,
        plugin_error: str | None,
    ) -> None:
        self.plugins = plugins
        self._plugins_by_key = {plugin.key: plugin for plugin in plugins}
        self.detection = detection
        self.symbol_status = status
        self.image_size = size
        self._load_error = plugin_error
        self._bootstrap_ready = True
        self._bootstrap_in_progress = False

        self._refresh_category_options()
        self._populate_quick_plugins()
        self._populate_all_plugins()
        self._refresh_image_info()
        self._update_controls()
        progress = self.query_one("#progress-panel", ProgressPanel)
        progress.set_idle(f"就绪 · 已发现 {len(plugins)} 个插件 · 从左侧选择后按 F5")

        self._log(
            "success",
            f"插件加载完成: {len(plugins)} 个可用"
            + (f"，{len(failures)} 个可选插件未加载" if failures else ""),
        )
        if plugin_error:
            self._log("error", f"插件发现失败: {plugin_error}")
            self._notify(
                "插件发现失败，详情见日志。",
                title="Volatility 插件",
                severity="error",
            )
        if failures:
            shown = ", ".join(failures[:8])
            suffix = f" 等共 {len(failures)} 个" if len(failures) > 8 else ""
            self._log(
                "warning",
                f"未加载插件（通常是缺少可选依赖）: {shown}{suffix}",
            )
        if detection.os == "unknown":
            self._log(
                "warning",
                "未通过镜像签名识别 OS；插件执行成功后将由插件所属 OS 确认。",
            )
        elif not status.has_symbols:
            self._log("warning", status.summary)
            self._log(
                "info",
                self.symbol_manager.missing_hint(
                    detection, status, download_enabled=self.download_symbols
                ),
            )

        if self.query_one("#quick-list", OptionList).option_count:
            self.set_focus(self.query_one("#quick-list", OptionList))
        elif self.query_one("#all-list", OptionList).option_count:
            self.set_focus(self.query_one("#all-list", OptionList))

    def _bootstrap_failed(self, exc: BaseException) -> None:
        self._bootstrap_ready = False
        self._bootstrap_in_progress = False
        text = str(exc).strip() or f"{type(exc).__name__}"
        if not isinstance(exc, Volatility2Error):
            text = f"{type(exc).__name__}: {exc}"
        self._load_error = text
        self._log("error", f"初始化失败: {text}")
        detail = getattr(exc, "detail", "")
        if detail:
            self._log("debug", str(detail))
        self._notify(
            "初始化失败，详情见日志。",
            title=self._engine_label(),
            severity="error",
        )
        try:
            self.query_one("#image-info", ImageInfoPanel).show_error(
                text, engine_label=self._engine_label()
            )
            self.query_one("#progress-panel", ProgressPanel).set_message("初始化失败")
        except Exception:
            pass
        try:
            self._apply_engine_widgets()
        except Exception:
            pass
        self._update_controls()

    # --------------------------------------------------------- plugin browsing
    def _refresh_category_options(self) -> None:
        categories = available_categories(self.plugins)
        if self._category not in {"all", *categories}:
            self._category = "all"
        select = self.query_one("#category-filter", Select)
        options: list[tuple[str, str]] = [("全部分类", "all")]
        options.extend((category, category) for category in categories)
        select.set_options(options)
        select.value = self._category

    def _populate_quick_plugins(self) -> None:
        option_list = self.query_one("#quick-list", OptionList)
        option_list.clear_options()
        if self.engine == ENGINE_VOL2:
            quick_os = self._vol2_profile_os()
            entries = quick_plugins_for_vol2(self.plugins, quick_os)
        else:
            quick_os = self.detection.os
            entries = quick_plugins_for(self.plugins, quick_os)
        self._quick_map = entries
        labels = []
        unknown_os = quick_os not in ("windows", "linux", "mac")
        for plugin in entries:
            label = self._plugin_menu_summary(plugin)
            if unknown_os:
                labels.append(f"{plugin.os_label} · {plugin.shortcut} — {label}")
            else:
                labels.append(f"{plugin.shortcut} — {label}")
        if labels:
            option_list.add_options(labels)
            option_list.highlighted = 0

    def _populate_all_plugins(self) -> None:
        option_list = self.query_one("#all-list", OptionList)
        query = self.query_one("#plugin-filter", Input).value
        category = self._category if self._category != "all" else None
        filtered = filter_plugins(self.plugins, query, category)
        self._all_map = filtered
        option_list.clear_options()
        option_list.add_options(
            [
                f"{plugin.shortcut} — {self._plugin_menu_summary(plugin)}"
                for plugin in filtered
            ]
        )
        option_list.highlighted = 0 if filtered else None
        self.query_one("#plugin-filter", Input).placeholder = (
            f"过滤名称或描述（{len(self.plugins)} 个插件）"
        )

    @on(Input.Changed, "#plugin-filter")
    def _handle_plugin_filter(self, event: Input.Changed) -> None:
        if self._bootstrap_ready:
            self._populate_all_plugins()

    @on(Select.Changed, "#category-filter")
    def _handle_category_filter(self, event: Select.Changed) -> None:
        value = event.value
        self._category = value if isinstance(value, str) else "all"
        if self._bootstrap_ready:
            self._populate_all_plugins()

    @on(Select.Changed, "#engine-select")
    def _handle_engine_changed(self, event: Select.Changed) -> None:
        value = event.value
        if not isinstance(value, str) or value not in (ENGINE_VOL3, ENGINE_VOL2):
            return
        if value == self.engine:
            return
        if self._bootstrap_in_progress or self.job_running:
            self._apply_engine_widgets()
            self._notify(
                "插件正在运行或引擎仍在加载，暂时不能切换引擎。",
                title="引擎",
                severity="warning",
            )
            return
        if self.current_table is not None:
            target_label = (
                "Volatility 2" if value == ENGINE_VOL2 else "Volatility 3"
            )
            self.push_screen(
                ConfirmScreen(
                    title="切换引擎？",
                    message=(
                        "切换引擎会清空当前结果和详情，并重新加载插件。\n\n"
                        f"当前引擎: {self._engine_label()}\n"
                        f"目标引擎: {target_label}"
                    ),
                    confirm_label="切换引擎",
                    cancel_label="保留当前",
                ),
                callback=lambda confirmed: self._handle_engine_switch_confirmed(
                    value, confirmed
                ),
            )
            return
        self._switch_engine(value)

    def _handle_engine_switch_confirmed(
        self, target: str, confirmed: bool | None
    ) -> None:
        if not confirmed:
            self._apply_engine_widgets()
            return
        if target == self.engine:
            return
        self._switch_engine(target)

    @on(Input.Changed, "#vol2-profile")
    def _handle_vol2_profile_changed(self, event: Input.Changed) -> None:
        value = event.value.strip()
        self.config.vol2_profile = value
        if self.vol2_service is not None:
            self.vol2_service.profile = value
        if self.engine == ENGINE_VOL2 and self._bootstrap_ready:
            self._refresh_image_info()
            self._populate_quick_plugins()

    def _vol2_ui_guard(self) -> bool:
        if self._modal_open():
            return False
        if self.engine != ENGINE_VOL2:
            self._notify(
                "该设置仅在 Volatility 2 引擎下可用。",
                title="Volatility 2",
                severity="warning",
            )
            return False
        if self.job_running:
            self._notify(
                "Vol2 插件正在运行；请等待完成或取消后再修改设置。",
                title="Volatility 2",
                severity="warning",
            )
            return False
        if not self._bootstrap_ready or self._bootstrap_in_progress:
            self._notify("Vol2 插件仍在加载，请稍候。", severity="warning")
            return False
        return True

    def _open_vol2_profile_picker(self) -> None:
        if not self._vol2_ui_guard():
            return
        if not self._vol2_profiles:
            self._notify(
                "当前 Vol2 没有返回内置 profile；可在左侧输入自定义名称。",
                title="Volatility 2",
                severity="warning",
            )
            return
        self.push_screen(
            ProfilePickerScreen(
                self._vol2_profiles, current=self._current_vol2_profile()
            ),
            callback=self._handle_vol2_profile_picked,
        )

    def _handle_vol2_profile_picked(self, profile: str | None) -> None:
        if profile is None or self.engine != ENGINE_VOL2:
            return
        value = str(profile).strip()
        if not value or value == self._current_vol2_profile():
            return
        try:
            self.query_one("#vol2-profile", Input).value = value
        except Exception:
            return
        self._log("info", f"Vol2 Profile 已选择: {value}")

    @on(Button.Pressed, "#vol2-profile-pick")
    def _profile_pick_button_pressed(self, event: Button.Pressed) -> None:
        self._open_vol2_profile_picker()

    def _open_vol2_advanced_options(self) -> None:
        if not self._vol2_ui_guard():
            return
        specs = vol2_advanced_specs(self._vol2_global_options)
        self.push_screen(
            ParameterFormScreen(
                None,
                specs,
                title="Volatility 2 全局选项（本次会话）",
                subtitle=(
                    "仅影响本次会话后续的 Vol2 插件；留空/关闭表示不传。"
                    "这些选项通常用于自动检测失败时手动指定地址。"
                ),
            ),
            callback=self._handle_vol2_advanced_result,
        )

    def _handle_vol2_advanced_result(
        self, result: dict[str, object] | None
    ) -> None:
        if result is None:
            return
        try:
            normalized = normalize_vol2_global_options(result)
        except Volatility2Error as exc:
            self._log("error", f"Vol2 全局选项无效: {exc}")
            self._notify(str(exc), title="Volatility 2", severity="error")
            return
        self._vol2_global_options = normalized
        if normalized:
            shown = ", ".join(
                f"{name}={value}" for name, value in normalized.items()
            )
            self._log("info", f"Vol2 全局选项已更新（仅本次会话）: {shown}")
            self._notify(
                f"已启用 {len(normalized)} 项 Vol2 全局选项（仅本次会话）。",
                title="Volatility 2",
                severity="information",
            )
        else:
            self._log("info", "Vol2 全局选项已清空（仅本次会话）")
            self._notify(
                "Vol2 全局选项已清空。",
                title="Volatility 2",
                severity="information",
            )
        self._refresh_image_info()

    @on(Button.Pressed, "#vol2-advanced")
    def _advanced_options_button_pressed(self, event: Button.Pressed) -> None:
        self._open_vol2_advanced_options()

    @on(OptionList.OptionSelected, "#quick-list")
    def _handle_quick_selected(self, event: OptionList.OptionSelected) -> None:
        index = event.option_index
        if 0 <= index < len(self._quick_map):
            self._open_plugin_form(self._quick_map[index])

    @on(OptionList.OptionSelected, "#all-list")
    def _handle_all_selected(self, event: OptionList.OptionSelected) -> None:
        index = event.option_index
        if 0 <= index < len(self._all_map):
            self._open_plugin_form(self._all_map[index])

    # ----------------------------------------------------------- plugin control
    def _open_plugin_form(self, plugin: PluginInfo | None = None) -> None:
        if self._modal_open():
            return
        if self.job_running:
            self._notify(
                "已有插件正在运行；请等待完成或按 F6 取消。",
                severity="warning",
            )
            return
        if not self._bootstrap_ready:
            self._notify("插件仍在加载，请稍候。", severity="warning")
            return
        chosen = plugin or self.current_plugin
        if chosen is None:
            self._notify("请先在左侧选择一个插件。", severity="warning")
            return
        self.current_plugin = chosen
        self._update_current_plugin_label()
        self._update_controls()
        self._form_request += 1
        token = self._form_request
        if self.engine == ENGINE_VOL2:
            self._notify(
                f"正在读取 {chosen.shortcut} 的 Volatility 2 参数…",
                title="Volatility 2",
                severity="information",
            )
            self._load_vol2_specs(chosen, token)
            return
        try:
            specs = self.service.parameter_specs(chosen.key)
        except Exception as exc:
            self._log("error", f"读取 {chosen.shortcut} 参数失败: {exc}")
            self._notify(
                f"无法读取 {chosen.shortcut} 的参数: {exc}",
                title="插件错误",
                severity="error",
            )
            return
        self._push_parameter_form(chosen, specs)

    def _push_parameter_form(
        self, plugin: PluginInfo, specs: Sequence[ParameterSpec]
    ) -> None:
        self.push_screen(
            ParameterFormScreen(
                plugin,
                specs,
                preset_store=self.preset_store,
                preset_scope=self.engine,
            ),
            callback=lambda result: self._handle_form_result(plugin, result),
        )

    @work(thread=True, exclusive=True, group="vol2-form", name="load-vol2-specs")
    def _load_vol2_specs(self, plugin: PluginInfo, token: int) -> None:
        service = self.vol2_service
        if service is None:
            message = "Volatility 2 服务尚未初始化。"
            try:
                self.call_from_thread(
                    self._vol2_specs_failed, plugin, token, message
                )
            except Exception:
                pass
            return
        try:
            specs = service.parameter_specs(plugin.key)
        except Exception as exc:
            message = str(exc).strip() or f"{type(exc).__name__}: {exc}"
            try:
                self.call_from_thread(
                    self._vol2_specs_failed, plugin, token, message
                )
            except Exception:
                pass
            return
        try:
            self.call_from_thread(
                self._vol2_specs_ready, plugin, token, specs
            )
        except Exception:
            pass

    def _vol2_specs_ready(
        self,
        plugin: PluginInfo,
        token: int,
        specs: list[ParameterSpec],
    ) -> None:
        if (
            token != self._form_request
            or self.engine != ENGINE_VOL2
            or self.current_plugin is not plugin
            or self._modal_open()
            or self.job_running
        ):
            return
        self._push_parameter_form(plugin, specs)

    def _vol2_specs_failed(
        self, plugin: PluginInfo, token: int, message: str
    ) -> None:
        if (
            token != self._form_request
            or self.engine != ENGINE_VOL2
            or self.current_plugin is not plugin
        ):
            return
        self._log("error", f"读取 {plugin.shortcut} 的 Vol2 参数失败: {message}")
        self._notify(
            f"无法读取 {plugin.shortcut} 的参数: {message}",
            title="Volatility 2",
            severity="error",
        )

    def _handle_form_result(
        self, plugin: PluginInfo, result: dict[str, object] | None
    ) -> None:
        if result is None or self.job_running:
            return
        self._start_plugin(plugin, result)

    def _start_plugin(self, plugin: PluginInfo, params: dict[str, object]) -> None:
        if self.engine == ENGINE_VOL2 and self.vol2_service is None:
            self._notify(
                "Volatility 2 尚未初始化，请先重新加载引擎。",
                title="Volatility 2",
                severity="error",
            )
            return
        self.current_plugin = plugin
        self.current_table = None
        self._update_current_plugin_label()
        self.query_one("#results-panel", ResultsPanel).clear()
        self.query_one("#details-panel", DetailsPanel).clear_row()
        self.query_one("#progress-panel", ProgressPanel).set_progress(
            0.0, "启动插件子进程…"
        )
        self.current_job = None
        self._job_info = plugin
        self._job_started_at = time.monotonic()
        self.job_running = True

        export_dir = self.config.export_dir_path()
        try:
            if self.image_path.parent == export_dir.expanduser().absolute():
                self._log(
                    "warning",
                    "导出目录与镜像目录相同；请确认你明确希望在此写入插件文件产物。",
                )
        except Exception:
            pass

        vol2_argv: tuple[str, ...] = ()
        vol2_profile = ""
        vol2_global_options: dict[str, Any] = {}
        if self.engine == ENGINE_VOL2 and self.vol2_service is not None:
            vol2_argv = self.vol2_service.base_argv
            vol2_profile = self._current_vol2_profile()
            vol2_global_options = dict(self._vol2_global_options)
            self.vol2_service.profile = vol2_profile
        job = PluginJob(
            image_path=self.image_path,
            plugin_name=plugin.key,
            parameters=params,
            symbol_dirs=self.config.symbol_dirs if self.engine == ENGINE_VOL3 else (),
            output_dir=export_dir,
            download_symbols=(
                self.download_symbols if self.engine == ENGINE_VOL3 else False
            ),
            engine=self.engine,
            vol2_argv=vol2_argv,
            vol2_profile=vol2_profile,
            vol2_global_options=vol2_global_options,
        )
        # Spawn from the UI/event-loop thread, then only read the queue from the
        # Textual worker thread. Starting multiprocessing from arbitrary threads
        # can race with file-descriptor bookkeeping in other threads.
        try:
            job.start()
        except Exception as exc:
            self.current_job = None
            self.job_running = False
            self._job_info = None
            message = f"无法启动插件进程: {exc}"
            self._log("error", message)
            self._notify(message, title=f"{plugin.shortcut} 失败", severity="error")
            self.query_one("#progress-panel", ProgressPanel).set_message("启动失败")
            self.query_one("#details-panel", DetailsPanel).show_message("启动失败", message)
            self._update_controls()
            return
        self.current_job = job
        self._update_controls()
        if self.engine == ENGINE_VOL2:
            self._log(
                "info",
                f"运行 Volatility 2 插件 {plugin.shortcut}"
                f"（后台子进程，profile={vol2_profile or '未设置'}）",
            )
        else:
            self._log("info", f"运行插件 {plugin.shortcut}（后台子进程）")
        self._log("info", f"  参数: {params}")
        if vol2_global_options:
            self._log("info", f"  Vol2 全局选项: {vol2_global_options}")
        self._run_job_worker(job, plugin)

    @work(thread=True, exclusive=True, group="plugin", name="run-plugin")
    def _run_job_worker(self, job: PluginJob, plugin: PluginInfo) -> None:
        events = job.iter_events()
        try:
            for event in events:
                try:
                    self.call_from_thread(
                        self._handle_job_event, job, plugin, event
                    )
                except RuntimeError:
                    # The app is shutting down; the job cleans itself up.
                    break
        except Exception as exc:
            try:
                self.call_from_thread(self._handle_job_crash, job, exc)
            except Exception:
                pass
        finally:
            try:
                events.close()
            except Exception:
                pass
            try:
                self.call_from_thread(self._finish_job, job)
            except Exception:
                pass

    def _handle_job_event(
        self, job: PluginJob, plugin: PluginInfo, event: WorkerEvent
    ) -> None:
        if self.current_job is not job:
            return
        progress = self.query_one("#progress-panel", ProgressPanel)
        if event.kind == "progress":
            progress.set_progress(event.percent or 0.0, event.message)
        elif event.kind == "log":
            self._log_volatility_record(event.level, event.message)
        elif event.kind == "result":
            self._handle_job_result(plugin, event.data)
        elif event.kind == "error":
            self._handle_job_error(plugin, event.data)
        elif event.kind == "cancelled":
            progress.set_message(f"已取消 · {plugin.shortcut}")
            self._log("warning", f"插件 {plugin.shortcut} 已取消")
            self.query_one("#details-panel", DetailsPanel).show_message(
                "任务已取消", "插件任务已被终止，没有产生新结果。"
            )
            self._notify(f"{plugin.shortcut} 已取消。", severity="warning")
            self._update_controls()

    def _log_volatility_record(self, level: int, message: str) -> None:
        try:
            self.query_one("#log-panel", LogPanel).log_record(level, message)
        except Exception:
            pass

    def _handle_job_result(self, plugin: PluginInfo, data: object) -> None:
        elapsed = max(0.0, time.monotonic() - self._job_started_at)
        if not isinstance(data, TableData):
            self._handle_job_error(
                plugin,
                PluginFailure("插件进程返回了无法识别的结果对象。"),
            )
            return
        self.current_table = data
        panel = self.query_one("#results-panel", ResultsPanel)
        panel.set_table(data, title=f"结果 · {plugin.shortcut}")
        self._log(
            "success",
            f"{plugin.shortcut} 完成: {data.row_count} 行，{len(data.columns)} 列，"
            f"{elapsed:.1f} 秒"
            + ("（Volatility 2）" if self.engine == ENGINE_VOL2 else ""),
        )
        if data.row_count == 0:
            if self.engine == ENGINE_VOL2:
                self._log(
                    "warning",
                    "插件未返回任何行；请确认镜像、Vol2 Profile 与参数。",
                )
            else:
                self._log("warning", "插件未返回任何行；请确认镜像、符号表与参数。")
        self.query_one("#progress-panel", ProgressPanel).set_progress(
            100.0, f"完成 · {data.row_count} 行"
        )
        if self.engine == ENGINE_VOL3:
            self._confirm_os_from_plugin(plugin)
            if self.download_symbols:
                # A successful run may have downloaded and converted a new PDB
                # ISF; rescan in the background so the symbol panel reflects it.
                self._request_symbol_refresh()
        try:
            self.set_focus(self.query_one("#results-table", DataTable))
        except Exception:
            pass
        self._update_controls()

    def _handle_job_error(self, plugin: PluginInfo, data: object) -> None:
        failure = data if isinstance(data, PluginFailure) else PluginFailure(str(data))
        self._log("error", f"{plugin.shortcut} 失败: {failure.message}")
        if failure.detail:
            self._log("debug", failure.detail.rstrip())
        self.query_one("#details-panel", DetailsPanel).show_message(
            "运行失败", failure.message
        )
        self.query_one("#progress-panel", ProgressPanel).set_message(
            f"失败 · {plugin.shortcut}"
        )
        self._notify(
            failure.message.splitlines()[0],
            title=f"{plugin.shortcut} 失败",
            severity="error",
        )
        if failure.needs_symbols and self.engine == ENGINE_VOL3:
            hint = self.symbol_manager.missing_hint(
                self.detection,
                self.symbol_status,
                download_enabled=self.download_symbols,
            )
            self._log("info", hint)
            self._request_symbol_refresh()
        self._update_controls()

    def _handle_job_crash(self, job: PluginJob, exc: BaseException) -> None:
        if self.current_job is not job:
            return
        message = f"后台任务异常: {type(exc).__name__}: {exc}"
        self._log("error", message)
        self.query_one("#progress-panel", ProgressPanel).set_message("后台任务异常")
        self._notify(message, title="vol3-tui", severity="error")
        self.query_one("#details-panel", DetailsPanel).show_message("后台任务异常", message)

    def _finish_job(self, job: PluginJob) -> None:
        if self.current_job is not job:
            return
        self.current_job = None
        self.job_running = False
        self._job_info = None
        self._update_controls()

    def _confirm_os_from_plugin(self, plugin: PluginInfo) -> None:
        if self.engine != ENGINE_VOL3:
            return
        if plugin.os not in ("windows", "linux", "mac"):
            return
        previous = self.detection
        if previous.os == plugin.os and previous.confidence == "confirmed":
            return
        confirmed = previous.confirmed(plugin.os, f"{plugin.shortcut} 执行成功")
        self.detection = confirmed
        self._log("info", f"OS 已由插件确认: {plugin.os_label}")
        try:
            self.symbol_status = self.symbol_manager.status(confirmed)
        except Exception:
            pass
        self._refresh_image_info()
        self._populate_quick_plugins()
        self._update_controls()

    # ------------------------------------------------------------------ actions
    def _action_guard(self) -> bool:
        if self._modal_open():
            return False
        return True

    def action_run_plugin(self) -> None:
        if not self._action_guard():
            return
        self._open_plugin_form()

    def action_cancel_plugin(self) -> None:
        if self._modal_open():
            return
        job = self.current_job
        if job is None or not self.job_running:
            self._notify("当前没有正在运行的插件任务。", severity="information")
            return
        if job.cancel_requested:
            return
        self._log("warning", f"正在取消 {job.plugin_name}…")
        self.query_one("#progress-panel", ProgressPanel).set_message("正在取消，终止子进程…")
        job.cancel()
        self._update_controls()

    def action_copy_cell(self) -> None:
        if not self._action_guard():
            return
        if self.job_running:
            self._notify(
                "插件正在运行；请等待完成或取消后再复制。",
                title="复制",
                severity="warning",
            )
            return
        if self.current_table is None:
            self._notify("没有可复制的结果；请先运行插件。", title="复制", severity="warning")
            return
        panel = self.query_one("#results-panel", ResultsPanel)
        copied = panel.copy_current_cell()
        if copied is None:
            self._notify(
                "请先在结果表格中选择一个单元格。",
                title="复制",
                severity="warning",
            )
            return
        field, text = copied
        try:
            self.copy_to_clipboard(text)
        except Exception as exc:
            self._log("warning", f"复制字段 {field} 失败: {exc}")
            self._notify("写入剪贴板失败。", title="复制失败", severity="error")
            return
        preview = text.replace("\n", " ⏎ ")
        if len(preview) > 60:
            preview = preview[:59] + "…"
        message = f"已复制 {field}"
        message += f": {preview}" if preview else "（空值）"
        self._notify(message, title="复制", severity="information")

    def action_cancel_or_copy_cell(self) -> None:
        if self._modal_open():
            return
        if self.job_running and self.current_job is not None:
            self.action_cancel_plugin()
            return
        self.action_copy_cell()

    def action_focus_filter(self) -> None:
        if not self._action_guard():
            return
        if self.current_table is None:
            self._notify("尚无可过滤的结果；请先运行插件。", severity="warning")
            return
        self.query_one("#results-panel", ResultsPanel).focus_filter()

    def action_focus_engine(self) -> None:
        if self._modal_open():
            return
        select = self.query_one("#engine-select", Select)
        if select.disabled:
            self._notify(
                "引擎正在初始化或插件正在运行，暂时不能切换。",
                title="引擎",
                severity="warning",
            )
            return
        self.set_focus(select)

    def action_toggle_download_symbols(self) -> None:
        if not self._action_guard():
            return
        if self.engine != ENGINE_VOL3:
            self._notify(
                "符号下载模式仅适用于 Volatility 3 引擎。",
                title="Volatility 2",
                severity="warning",
            )
            return
        if self.job_running:
            self._notify(
                "插件正在运行；请等待完成或取消后再切换下载模式。",
                title="符号下载",
                severity="warning",
            )
            return
        target = not self.download_symbols
        if target:
            screen = ConfirmScreen(
                title="启用符号下载？（仅本次会话）",
                message=(
                    "本次会话将允许 Volatility 3 在需要时联网下载其支持的符号"
                    "（目前主要是 Windows PDB）。\n\n"
                    "• 不会写入配置；退出后恢复启动时的设置。\n"
                    "• 只有运行需要符号且本地缺失的插件时才可能联网。\n"
                    "• 建议先通过 --symbol-dirs 指定可写符号目录。\n"
                    "• Linux/macOS 的 ISF 仍需匹配的本地文件。"
                ),
                confirm_label="启用下载",
                cancel_label="保持离线",
                danger=True,
            )
        else:
            screen = ConfirmScreen(
                title="关闭符号下载？（仅本次会话）",
                message=(
                    "本次会话将恢复离线模式，不再允许 Volatility 3 自动下载符号。"
                    "\n\n不会修改配置文件；退出后恢复启动时的设置。"
                ),
                confirm_label="关闭下载",
                cancel_label="取消",
            )
        self.push_screen(
            screen,
            callback=lambda confirmed: self._handle_download_toggle_confirmed(
                target, confirmed
            ),
        )

    def _handle_download_toggle_confirmed(
        self, target: bool, confirmed: bool | None
    ) -> None:
        if not confirmed or self.engine != ENGINE_VOL3 or self.job_running:
            return
        if self.download_symbols == target:
            return
        self.download_symbols = target
        if target:
            self._log(
                "warning",
                "符号下载模式（本次会话）: 已开启；仅主要支持 Windows PDB，"
                "退出后恢复启动设置",
            )
            self._notify(
                "本次会话已允许符号联网下载（不写入配置）。",
                title="符号下载",
                severity="warning",
            )
        else:
            self._log(
                "info",
                "符号下载模式（本次会话）: 已关闭；恢复离线模式，退出后恢复启动设置",
            )
            self._notify(
                "本次会话已切回离线模式（不写入配置）。",
                title="符号下载",
                severity="information",
            )
        self._refresh_image_info()
        self._update_controls()

    def _focus_results_table(self) -> None:
        try:
            self.set_focus(self.query_one("#results-table", DataTable))
        except Exception:
            pass

    def action_previous_page(self) -> None:
        if self._action_guard() and self.current_table is not None:
            if self.query_one("#results-panel", ResultsPanel).previous_page():
                self._focus_results_table()

    def action_next_page(self) -> None:
        if self._action_guard() and self.current_table is not None:
            if self.query_one("#results-panel", ResultsPanel).next_page():
                self._focus_results_table()

    def action_export_results(self) -> None:
        if not self._action_guard():
            return
        if self.job_running:
            self._notify("插件正在运行；请等待完成或取消后再导出。", severity="warning")
            return
        if self.export_running:
            self._notify(
                "已有导出任务正在运行；请等待完成或取消。",
                title="导出",
                severity="warning",
            )
            return
        if self.current_plugin is None or self.current_table is None:
            self._notify("没有可导出的结果；请先运行插件。", severity="warning")
            return
        panel = self.query_one("#results-panel", ResultsPanel)
        self.push_screen(
            ExportScreen(
                plugin=self.current_plugin,
                export_dir=self.config.export_dir_path(),
                total_rows=self.current_table.row_count,
                filtered_rows=panel.filtered_count if panel.has_filter else self.current_table.row_count,
                has_filter=panel.has_filter,
            ),
            callback=self._handle_export_result,
        )

    def _handle_export_result(self, request: ExportRequest | None) -> None:
        if (
            request is None
            or self.current_plugin is None
            or self.current_table is None
        ):
            return
        if self.export_running:
            self._notify(
                "已有导出任务正在运行；请等待完成或取消。",
                title="导出",
                severity="warning",
            )
            return
        panel = self.query_one("#results-panel", ResultsPanel)
        table = panel.table_for_export(request.filtered_only)
        metadata = {
            "tool": f"vol3-tui {__version__}",
            "engine": self.engine,
            "plugin": self.current_plugin.key,
            "image": str(self.image_path),
            "exported_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "filtered_only": request.filtered_only,
            "filter_text": panel.query if request.filtered_only else "",
            "row_count": table.row_count,
        }
        if self.engine == ENGINE_VOL2:
            metadata["profile"] = self._current_vol2_profile()
            if self._vol2_global_options:
                metadata["vol2_global_options"] = dict(
                    self._vol2_global_options
                )

        cancel_event = threading.Event()
        screen = ExportProgressScreen(
            path=request.path,
            format_name=request.format,
            total_rows=table.row_count,
            cancel_event=cancel_event,
        )
        self.export_running = True
        self._export_cancel_event = cancel_event
        self._export_screen = screen
        self._export_thread = None
        self._update_controls()
        self.push_screen(screen)
        self.call_after_refresh(
            self._start_export_worker,
            table,
            request,
            metadata,
            screen,
            cancel_event,
        )

    def _cancel_export(self) -> None:
        event = self._export_cancel_event
        if event is not None:
            event.set()

    def _start_export_worker(
        self,
        table: Any,
        request: ExportRequest,
        metadata: dict[str, Any],
        screen: ExportProgressScreen,
        cancel_event: threading.Event,
    ) -> None:
        if not self.export_running or self._export_screen is not screen:
            return
        thread = threading.Thread(
            target=self._export_thread_main,
            args=(table, request, metadata, screen, cancel_event),
            name="vol3-tui-export",
            daemon=True,
        )
        self._export_thread = thread
        thread.start()

    def _export_thread_main(
        self,
        table: Any,
        request: ExportRequest,
        metadata: dict[str, Any],
        screen: ExportProgressScreen,
        cancel_event: threading.Event,
    ) -> None:
        last_emit = 0.0

        def report_progress(completed: int, total: int) -> None:
            nonlocal last_emit
            now = time.monotonic()
            if completed not in (0, total) and now - last_emit < 0.12:
                return
            last_emit = now
            try:
                self.call_from_thread(
                    self._update_export_progress, screen, completed, total
                )
            except Exception:
                pass

        try:
            written = export_table(
                table,
                request.path,
                request.format,
                overwrite=request.overwrite,
                metadata=metadata,
                progress=report_progress,
                cancel_event=cancel_event,
            )
        except ExportCancelled:
            outcome = ("cancelled", None, "")
        except (ExportError, OSError) as exc:
            outcome = ("error", None, str(exc))
        except Exception as exc:
            outcome = ("error", None, f"{type(exc).__name__}: {exc}")
        else:
            outcome = ("success", str(written), "")
        try:
            self.call_from_thread(
                self._finish_export, screen, outcome[0], outcome[1], outcome[2]
            )
        except Exception:
            pass

    def _update_export_progress(
        self,
        screen: ExportProgressScreen,
        completed: int,
        total: int,
    ) -> None:
        if not self.export_running or self._export_screen is not screen:
            return
        screen.update_progress(completed, total)

    def _finish_export(
        self,
        screen: ExportProgressScreen,
        outcome: str,
        written: str | None,
        message: str,
    ) -> None:
        if self._export_screen is not screen:
            return
        self.export_running = False
        self._export_thread = None
        self._export_cancel_event = None
        self._export_screen = None
        try:
            if self.screen is screen:
                screen.dismiss(None)
        except Exception:
            pass
        if outcome == "success" and written:
            self._log(
                "success",
                f"已导出 {screen.total_rows} 行（{screen.format_name.upper()}）"
                f"到 {written}",
            )
            self._notify(
                f"已导出 {screen.total_rows} 行到 {written}",
                title="导出完成",
                severity="information",
            )
            self.config.export_dir = str(Path(written).parent)
            self._save_config()
        elif outcome == "cancelled":
            self._log("info", "导出已取消；未写入目标文件")
            self._notify(
                "导出已取消；未写入目标文件。",
                title="导出已取消",
                severity="information",
            )
        else:
            self._log("error", f"导出失败: {message}")
            self._notify(message, title="导出失败", severity="error")
        self._update_controls()

    def action_show_help(self) -> None:
        if not self._action_guard():
            return
        self.push_screen(HelpScreen())

    def action_edit_symbol_dirs(self) -> None:
        if not self._action_guard():
            return
        if self.engine != ENGINE_VOL3:
            self._notify(
                "符号目录和 ISF 扫描仅适用于 Volatility 3 引擎。",
                title="Volatility 2",
                severity="warning",
            )
            return
        if self.job_running:
            self._notify("插件正在运行；请等待完成或取消后再修改符号目录。", severity="warning")
            return
        if not self._bootstrap_ready:
            self._notify("仍在初始化，请稍候。", severity="warning")
            return
        self.push_screen(
            SymbolDirsScreen(self.config.symbol_dirs),
            callback=self._handle_symbol_dirs_result,
        )

    def _handle_symbol_dirs_result(self, result: list[str] | None) -> None:
        if result is None:
            return
        normalized = normalize_symbol_dirs(result)
        if normalized == self.config.symbol_dirs:
            return
        self.config.symbol_dirs = normalized
        self.symbol_manager.set_symbol_dirs(normalized)
        self.service.configure_symbols(normalized)
        self._save_config()
        self._log("info", "符号目录已更新: " + (", ".join(normalized) or "（仅使用内置目录）"))
        self._request_symbol_refresh()

    def action_toggle_logs(self) -> None:
        if not self._action_guard():
            return
        panel = self.query_one("#log-panel", LogPanel)
        panel.display = not panel.display
        self.config.show_logs = panel.display
        self._save_config()
        if panel.display:
            self._log("info", "日志面板已显示")

    async def action_quit(self) -> None:
        if self.current_job is not None:
            self.current_job.cancel()
        self._cancel_export()
        thread = self._export_thread
        if thread is not None and thread.is_alive():
            # Keep the event loop alive so the worker can deliver its cleanup
            # callback and the final atomic rename or temporary-file removal.
            await asyncio.to_thread(thread.join, 5.0)
        self._save_config(silent=True)
        self.exit()

    # --------------------------------------------------------- symbol refresh
    def _request_symbol_refresh(self) -> None:
        self._symbol_generation += 1
        self._refresh_symbols_worker(self._symbol_generation)

    @work(thread=True, exclusive=True, group="symbols", name="refresh-symbols")
    def _refresh_symbols_worker(self, generation: int) -> None:
        try:
            self.symbol_manager.invalidate_cache()
            status = self.symbol_manager.status(self.detection)
        except Exception as exc:
            try:
                self.call_from_thread(
                    self._symbol_refresh_failed,
                    generation,
                    f"{type(exc).__name__}: {exc}",
                )
            except Exception:
                pass
            return
        try:
            self.call_from_thread(
                self._symbol_refresh_done, status, generation
            )
        except Exception:
            pass

    def _symbol_refresh_done(self, status: SymbolStatus, generation: int) -> None:
        if generation != self._symbol_generation or self.engine != ENGINE_VOL3:
            return
        self.symbol_status = status
        self._refresh_image_info()
        self._log("info", f"符号目录扫描完成: {status.summary}")
        if self.detection.os != "unknown" and not status.has_symbols:
            self._log(
                "info",
                self.symbol_manager.missing_hint(
                    self.detection, status, download_enabled=self.download_symbols
                ),
            )
        self._update_controls()

    def _symbol_refresh_failed(self, generation: int, message: str) -> None:
        if generation != self._symbol_generation:
            return
        self._log("warning", f"扫描符号目录失败: {message}")

    # ------------------------------------------------------------- button hookup
    @on(Button.Pressed, "#run-button")
    def _run_button_pressed(self, event: Button.Pressed) -> None:
        self.action_run_plugin()

    @on(Button.Pressed, "#cancel-button")
    def _cancel_button_pressed(self, event: Button.Pressed) -> None:
        self.action_cancel_plugin()

    @on(Button.Pressed, "#export-button")
    def _export_button_pressed(self, event: Button.Pressed) -> None:
        self.action_export_results()

    # ------------------------------------------------------- results messages
    @on(ResultsPanel.RowChanged)
    def _results_row_changed(self, event: ResultsPanel.RowChanged) -> None:
        try:
            self.query_one("#details-panel", DetailsPanel).show_row(
                event.columns,
                event.row,
                row_number=event.row_number,
            )
        except Exception:
            pass

    @on(ResultsPanel.RowCleared)
    def _results_row_cleared(self, event: ResultsPanel.RowCleared) -> None:
        try:
            self.query_one("#details-panel", DetailsPanel).clear_row()
        except Exception:
            pass
