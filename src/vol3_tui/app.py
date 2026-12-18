"""Vol3-tui Textual application."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime
from pathlib import Path
from typing import Sequence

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
from .config import AppConfig, ConfigError, normalize_symbol_dirs, save_config
from .exporters import ExportError, export_table
from .plugin_catalog import (
    PluginInfo,
    available_categories,
    filter_plugins,
    quick_label,
    quick_plugins_for,
)
from .symbol_manager import (
    OsDetection,
    SymbolManager,
    SymbolStatus,
    detect_os,
)
from .volatility_service import (
    PluginFailure,
    TableData,
    VolatilityService,
)
from .widgets.details import DetailsPanel
from .widgets.export_screen import ExportRequest, ExportScreen
from .widgets.help_screen import HelpScreen
from .widgets.image_info import ImageInfoPanel
from .widgets.log_panel import LogPanel
from .widgets.parameter_form import ParameterFormScreen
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
        max-height: 12;
        border: round $primary 25%;
        padding: 0 1;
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

    ParameterFormScreen, ExportScreen, SymbolDirsScreen, HelpScreen {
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
    #export-dialog {
        width: 78;
        max-width: 96%;
        height: auto;
        max-height: 92%;
        background: $surface;
        border: thick $primary;
        padding: 1 2;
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
        Binding("ctrl+f", "focus_filter", "过滤", show=True, priority=True),
        Binding("f2", "export_results", "导出", show=True),
        Binding("f4", "copy_cell", "复制", show=True),
        Binding("f1", "show_help", "帮助", show=True),
        Binding("f3", "edit_symbol_dirs", "符号目录", show=True),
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
        self.download_symbols = (
            config.download_symbols
            if download_symbols is None
            else bool(download_symbols)
        )
        self.config.symbol_dirs = normalize_symbol_dirs(self.config.symbol_dirs)
        self.config.last_image = str(self.image_path)

        self.service = VolatilityService()
        self.symbol_manager = SymbolManager(self.config.symbol_dirs)
        self.detection = OsDetection()
        self.symbol_status: SymbolStatus | None = None
        self.image_size = 0
        self.plugins: list[PluginInfo] = []
        self._plugins_by_key: dict[str, PluginInfo] = {}
        self.current_plugin: PluginInfo | None = None
        self.current_table: TableData | None = None
        self.current_job: PluginJob | None = None
        self.job_running = False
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
        self.sub_title = self.image_path.name
        self.query_one("#log-panel", LogPanel).display = self.config.show_logs
        self.query_one("#image-info", ImageInfoPanel).show_loading(self.image_path)
        self._log("info", f"vol3-tui {__version__} 启动")
        self._log("info", f"镜像: {self.image_path}")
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
        for warning in self.startup_warnings:
            self._log("warning", warning)
        self._update_controls()
        self._bootstrap()

    def on_unmount(self) -> None:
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
        if self.symbol_status is None:
            return
        try:
            self.query_one("#image-info", ImageInfoPanel).show_info(
                image_path=self.image_path,
                size=self.image_size,
                detection=self.detection,
                status=self.symbol_status,
                plugin_count=len(self.plugins),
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
            or self.current_plugin is None
        )
        cancel_button.disabled = not (
            self.job_running
            and self.current_job is not None
            and not self.current_job.cancel_requested
        )
        export_button.disabled = (
            self.job_running or self.current_table is None
        )
        all_filter = self.query_one("#plugin-filter", Input)
        all_filter.disabled = not self._bootstrap_ready
        self.query_one("#category-filter", Select).disabled = not self._bootstrap_ready

    # --------------------------------------------------------------- bootstrap
    @work(exclusive=True, group="bootstrap", name="load-plugins")
    async def _bootstrap(self) -> None:
        self._silence_parent_volatility_logging()
        self._log("info", "正在加载 Volatility 3 插件并检查镜像（可能需要几秒）…")
        try:
            data = await asyncio.to_thread(self._load_bootstrap_data)
        except Exception as exc:
            self._bootstrap_failed(exc)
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
            self.query_one("#quick-list", OptionList).focus()
        elif self.query_one("#all-list", OptionList).option_count:
            self.query_one("#all-list", OptionList).focus()

    def _bootstrap_failed(self, exc: BaseException) -> None:
        self._bootstrap_ready = False
        text = f"{type(exc).__name__}: {exc}"
        self._load_error = text
        self._log("error", f"初始化失败: {text}")
        self._notify("初始化失败，详情见日志。", title="vol3-tui", severity="error")
        try:
            self.query_one("#image-info", ImageInfoPanel).show_error(text)
            self.query_one("#progress-panel", ProgressPanel).set_message("初始化失败")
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
        entries = quick_plugins_for(self.plugins, self.detection.os)
        self._quick_map = entries
        labels = []
        unknown_os = self.detection.os not in ("windows", "linux", "mac")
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
        self.push_screen(
            ParameterFormScreen(chosen, specs),
            callback=lambda result: self._handle_form_result(chosen, result),
        )

    def _handle_form_result(
        self, plugin: PluginInfo, result: dict[str, object] | None
    ) -> None:
        if result is None or self.job_running:
            return
        self._start_plugin(plugin, result)

    def _start_plugin(self, plugin: PluginInfo, params: dict[str, object]) -> None:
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

        job = PluginJob(
            image_path=self.image_path,
            plugin_name=plugin.key,
            parameters=params,
            symbol_dirs=self.config.symbol_dirs,
            output_dir=export_dir,
            download_symbols=self.download_symbols,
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
        self._log("info", f"运行插件 {plugin.shortcut}（后台子进程）")
        self._log("info", f"  参数: {params}")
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
            f"{elapsed:.1f} 秒",
        )
        if data.row_count == 0:
            self._log("warning", "插件未返回任何行；请确认镜像、符号表与参数。")
        self.query_one("#progress-panel", ProgressPanel).set_progress(
            100.0, f"完成 · {data.row_count} 行"
        )
        self._confirm_os_from_plugin(plugin)
        if self.download_symbols:
            # A successful run may have downloaded and converted a new PDB ISF;
            # rescan in the background so the symbol panel reflects it.
            self._refresh_symbols_worker()
        try:
            self.query_one("#results-table", DataTable).focus()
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
        if failure.needs_symbols:
            hint = self.symbol_manager.missing_hint(
                self.detection,
                self.symbol_status,
                download_enabled=self.download_symbols,
            )
            self._log("info", hint)
            self._refresh_symbols_worker()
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

    def action_export_results(self) -> None:
        if not self._action_guard():
            return
        if self.job_running:
            self._notify("插件正在运行；请等待完成或取消后再导出。", severity="warning")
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
        if request is None or self.current_plugin is None or self.current_table is None:
            return
        panel = self.query_one("#results-panel", ResultsPanel)
        table = panel.table_for_export(request.filtered_only)
        metadata = {
            "tool": f"vol3-tui {__version__}",
            "plugin": self.current_plugin.key,
            "image": str(self.image_path),
            "exported_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "filtered_only": request.filtered_only,
            "filter_text": panel.query if request.filtered_only else "",
            "row_count": table.row_count,
        }
        try:
            written = export_table(
                table,
                request.path,
                request.format,
                overwrite=request.overwrite,
                metadata=metadata,
            )
        except (ExportError, OSError) as exc:
            self._log("error", f"导出失败: {exc}")
            self._notify(str(exc), title="导出失败", severity="error")
            return
        except Exception as exc:
            self._log("error", f"导出失败: {type(exc).__name__}: {exc}")
            self._notify(f"导出失败: {exc}", title="导出失败", severity="error")
            return
        self._log(
            "success",
            f"已导出 {table.row_count} 行（{request.format.upper()}）到 {written}",
        )
        self._notify(
            f"已导出 {table.row_count} 行到 {written}",
            title="导出完成",
            severity="information",
        )
        self.config.export_dir = str(written.parent)
        self._save_config()

    def action_show_help(self) -> None:
        if not self._action_guard():
            return
        self.push_screen(HelpScreen())

    def action_edit_symbol_dirs(self) -> None:
        if not self._action_guard():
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
        self._refresh_symbols_worker()

    def action_toggle_logs(self) -> None:
        if not self._action_guard():
            return
        panel = self.query_one("#log-panel", LogPanel)
        panel.display = not panel.display
        self.config.show_logs = panel.display
        self._save_config()
        if panel.display:
            self._log("info", "日志面板已显示")

    def action_quit(self) -> None:
        if self.current_job is not None:
            self.current_job.cancel()
        self._save_config(silent=True)
        self.exit()

    # --------------------------------------------------------- symbol refresh
    @work(thread=True, exclusive=True, group="symbols", name="refresh-symbols")
    def _refresh_symbols_worker(self) -> None:
        try:
            self.symbol_manager.invalidate_cache()
            status = self.symbol_manager.status(self.detection)
        except Exception as exc:
            try:
                self.call_from_thread(
                    self._symbol_refresh_failed, f"{type(exc).__name__}: {exc}"
                )
            except Exception:
                pass
            return
        try:
            self.call_from_thread(self._symbol_refresh_done, status)
        except Exception:
            pass

    def _symbol_refresh_done(self, status: SymbolStatus) -> None:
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

    def _symbol_refresh_failed(self, message: str) -> None:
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
