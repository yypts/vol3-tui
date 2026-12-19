"""Modal progress view with cancellation for background exports."""

from __future__ import annotations

import threading
from pathlib import Path

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, ProgressBar, Static


class ExportProgressScreen(ModalScreen[None]):
    """Show export progress and let the user cancel the background writer."""

    BINDINGS = [
        Binding("escape", "cancel_export", "取消导出", show=False),
    ]

    def __init__(
        self,
        *,
        path: Path | str,
        format_name: str,
        total_rows: int,
        cancel_event: threading.Event,
    ) -> None:
        super().__init__()
        self.path = Path(path)
        self.format_name = format_name.lower()
        self.total_rows = total_rows
        self.cancel_event = cancel_event
        self._cancel_requested = False

    def compose(self) -> ComposeResult:
        with Vertical(id="export-progress-dialog"):
            yield Static(
                Text("正在导出结果", style="bold"),
                classes="dialog-title",
            )
            summary = Text()
            summary.append(f"{self.format_name.upper()} · {self.total_rows} 行\n")
            path_text = str(self.path)
            if len(path_text) > 240:
                path_text = path_text[:110] + "…" + path_text[-120:]
            summary.append(path_text, style="dim")
            yield Static(summary, classes="dialog-subtitle")
            yield ProgressBar(
                total=max(1, self.total_rows),
                show_percentage=True,
                show_eta=False,
                id="export-progress-bar",
            )
            yield Static("准备写入…", id="export-progress-status")
            yield Static(
                "导出在后台线程执行，界面仍可响应。按 Esc 或按钮取消会清理临时文件。",
                classes="dialog-note",
            )
            with Horizontal(classes="dialog-actions"):
                yield Button(
                    "取消导出", id="export-cancel-button", variant="warning"
                )

    def on_mount(self) -> None:
        self.call_after_refresh(self._focus_initial)

    def _focus_initial(self) -> None:
        try:
            self.query_one("#export-cancel-button", Button).focus()
        except Exception:
            pass

    def update_progress(self, completed: int, total: int) -> None:
        if self._cancel_requested:
            return
        total = max(1, total)
        completed = max(0, min(completed, total))
        try:
            self.query_one("#export-progress-bar", ProgressBar).update(
                total=total, progress=completed
            )
            self.query_one("#export-progress-status", Static).update(
                f"已写入 {completed} / {total} 行"
            )
        except Exception:
            pass

    def request_cancel(self) -> None:
        if self._cancel_requested:
            return
        self._cancel_requested = True
        self.cancel_event.set()
        try:
            self.query_one("#export-cancel-button", Button).disabled = True
            self.query_one("#export-progress-status", Static).update(
                "正在取消，安全清理临时文件…"
            )
        except Exception:
            pass

    @on(Button.Pressed, "#export-cancel-button")
    def _handle_cancel_button(self, event: Button.Pressed) -> None:
        self.request_cancel()

    def action_cancel_export(self) -> None:
        self.request_cancel()
