"""Export configuration modal with explicit overwrite confirmation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from rich.text import Text
from textual import on
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Input, Label, Select, Static

from ..exporters import suggest_export_path
from ..plugin_catalog import PluginInfo


@dataclass(frozen=True)
class ExportRequest:
    format: str
    path: str
    filtered_only: bool
    overwrite: bool


class ExportScreen(ModalScreen[ExportRequest | None]):
    BINDINGS = [
        Binding("escape", "cancel_export", "取消", show=False),
    ]

    def __init__(
        self,
        *,
        plugin: PluginInfo,
        export_dir: Path | str,
        total_rows: int,
        filtered_rows: int,
        has_filter: bool,
    ) -> None:
        super().__init__()
        self.plugin = plugin
        self.export_dir = Path(export_dir).expanduser()
        self.total_rows = total_rows
        self.filtered_rows = filtered_rows
        self.has_filter = has_filter
        self._format = "csv"
        self._overwrite_armed = False
        self._suggestions = {
            fmt: suggest_export_path(self.export_dir, plugin.shortcut, fmt)
            for fmt in ("csv", "json")
        }

    def compose(self):
        with Vertical(id="export-dialog"):
            yield Static("导出结果", classes="dialog-title")
            summary = Text()
            summary.append(self.plugin.shortcut, style="bold cyan")
            summary.append(f" · 共 {self.total_rows} 行")
            if self.has_filter:
                summary.append(f" · 当前过滤 {self.filtered_rows} 行")
            yield Static(summary, classes="dialog-subtitle")

            yield Label("格式", classes="field-label")
            yield Select(
                [("CSV（表格）", "csv"), ("JSON（带元数据）", "json")],
                allow_blank=False,
                value="csv",
                id="export-format",
            )
            yield Label("导出路径（可编辑）", classes="field-label")
            yield Input(
                value=str(self._suggestions["csv"]),
                id="export-path",
            )
            if self.has_filter:
                yield Checkbox(
                    f"仅导出当前过滤结果（{self.filtered_rows} 行）",
                    value=True,
                    id="export-filtered",
                )
            else:
                yield Static(
                    "当前没有过滤条件，将导出全部结果。",
                    classes="dialog-note",
                )
            yield Static(
                "路径由你确认后才会写入；已有文件需要再次点击“导出”才会覆盖。"
                " 导出开始在后台写入并显示进度，可取消。",
                classes="dialog-note",
            )
            yield Static("", id="export-message", classes="form-error", markup=False)
            with Horizontal(classes="dialog-actions"):
                yield Button("导出", id="export-submit", variant="primary")
                yield Button("取消", id="export-cancel")

    def on_mount(self) -> None:
        self.call_after_refresh(self._focus_initial)

    def _focus_initial(self) -> None:
        try:
            self.query_one("#export-path", Input).focus()
        except Exception:
            pass

    def _clear_overwrite(self) -> None:
        self._overwrite_armed = False
        self.query_one("#export-message", Static).update("")

    @on(Input.Changed, "#export-path")
    def _path_changed(self, event: Input.Changed) -> None:
        self._clear_overwrite()

    @on(Select.Changed, "#export-format")
    def _format_changed(self, event: Select.Changed) -> None:
        value = event.value
        if not isinstance(value, str) or value == self._format:
            return
        old_format = self._format
        self._format = value
        path_input = self.query_one("#export-path", Input)
        current_text = path_input.value.strip()
        if not current_text:
            return
        try:
            current = Path(current_text).expanduser()
        except (OSError, ValueError):
            return
        if current.suffix.lower() in {f".{old_format}", ".csv", ".json"}:
            path_input.value = str(current.with_suffix(f".{value}"))
        self._clear_overwrite()

    @on(Button.Pressed, "#export-submit")
    def _submit(self, event: Button.Pressed) -> None:
        message = self.query_one("#export-message", Static)
        raw_path = self.query_one("#export-path", Input).value.strip()
        if not raw_path:
            message.update("请填写导出路径。")
            return
        try:
            target = Path(raw_path).expanduser().absolute()
        except (OSError, ValueError) as exc:
            message.update(f"导出路径无效: {exc}")
            return

        if target.exists():
            if target.is_dir():
                message.update("导出路径是一个目录，请输入文件名。")
                return
            if not self._overwrite_armed:
                self._overwrite_armed = True
                message.update(
                    f"文件已存在: {target}\n再次点击“导出”将覆盖该文件；修改路径会取消覆盖确认。"
                )
                return

        format_name = self.query_one("#export-format", Select).value
        if not isinstance(format_name, str):
            format_name = "csv"
        filtered_only = False
        if self.has_filter:
            filtered_only = self.query_one("#export-filtered", Checkbox).value
        self.dismiss(
            ExportRequest(
                format=format_name,
                path=str(target),
                filtered_only=filtered_only,
                overwrite=self._overwrite_armed,
            )
        )

    @on(Button.Pressed, "#export-cancel")
    def _cancel(self, event: Button.Pressed) -> None:
        self.dismiss(None)

    def action_cancel_export(self) -> None:
        self.dismiss(None)
