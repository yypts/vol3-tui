"""Progress bar and status text panel."""

from __future__ import annotations

from textual.containers import Vertical
from textual.widgets import ProgressBar, Static


class ProgressPanel(Vertical):
    """Shows the current task status and a 0-100 progress bar."""

    def compose(self):
        yield ProgressBar(
            total=100,
            show_percentage=True,
            show_eta=False,
            id="progress-bar",
        )
        yield Static("就绪 · 从左侧选择插件，然后按 F5", id="progress-text")

    def set_idle(self, message: str = "就绪 · 从左侧选择插件，然后按 F5") -> None:
        self.query_one(ProgressBar).update(total=100, progress=0)
        self.query_one("#progress-text", Static).update(message)

    def set_progress(self, percent: float, description: str = "") -> None:
        value = max(0.0, min(100.0, float(percent)))
        self.query_one(ProgressBar).update(total=100, progress=value)
        suffix = f" · {description}" if description else ""
        self.query_one("#progress-text", Static).update(
            f"运行中 {value:.0f}%{suffix}"
        )

    def set_message(self, message: str) -> None:
        self.query_one("#progress-text", Static).update(message)
