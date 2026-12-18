"""Selected-row details panel."""

from __future__ import annotations

from typing import Any, Sequence

from rich.text import Text
from textual.containers import VerticalScroll
from textual.widgets import Static

from ..volatility_service import format_cell


class DetailsPanel(VerticalScroll):
    """Scrollable full-field view for the currently highlighted result row."""

    def compose(self):
        yield Static("行详情", id="details-title")
        yield Static("选择一行查看完整字段。", id="details-body")

    def clear_row(self) -> None:
        self.query_one("#details-title", Static).update("行详情")
        self.query_one("#details-body", Static).update("选择一行查看完整字段。")

    def show_message(self, title: str, message: str) -> None:
        self.query_one("#details-title", Static).update(title)
        body = Text()
        body.append(message)
        self.query_one("#details-body", Static).update(body)

    def show_row(
        self,
        columns: Sequence[str],
        row: Sequence[Any],
        *,
        row_number: int | None = None,
    ) -> None:
        title = "行详情"
        if row_number is not None:
            title += f" · 第 {row_number} 行"
        self.query_one("#details-title", Static).update(title)
        body = Text()
        for column, value in zip(columns, row):
            body.append(f"{column}\n", style="bold cyan")
            body.append(f"{format_cell(value, multiline=True)}\n\n")
        if not columns:
            body.append("此行没有可显示的字段。")
        self.query_one("#details-body", Static).update(body)
