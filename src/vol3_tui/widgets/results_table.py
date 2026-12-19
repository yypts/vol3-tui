"""Filterable, sortable results table panel."""

from __future__ import annotations

from typing import Any, Sequence

from rich.text import Text
from textual import on
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.widgets import Button, DataTable, Input, Static

from ..volatility_service import TableData, format_cell

DEFAULT_PAGE_SIZE = 500
MAX_CELL_CHARACTERS = 300
MAX_CELL_LINES = 6


class ResultsPanel(Vertical):
    """Renders a TableData and keeps the full data available for export."""

    class RowChanged(Message):
        def __init__(
            self,
            columns: Sequence[str],
            row: Sequence[Any],
            *,
            row_number: int | None = None,
        ) -> None:
            super().__init__()
            self.columns = list(columns)
            self.row = list(row)
            self.row_number = row_number

    class RowCleared(Message):
        pass

    def __init__(
        self, *, id: str | None = None, page_size: int = DEFAULT_PAGE_SIZE
    ) -> None:
        super().__init__(id=id)
        self._page_size = max(1, int(page_size))
        self._page = 0
        self._table: TableData | None = None
        self._query = ""
        self._sort_column: int | None = None
        self._sort_reverse = False
        self._filtered_rows: list[tuple[int, list[Any]]] = []
        self._displayed_rows: list[tuple[int, list[Any]]] = []
        self._highlighted_row: int | None = None

    def compose(self):
        with Horizontal(id="results-toolbar"):
            yield Static("结果", id="results-title")
            yield Input(
                placeholder="过滤当前结果（Ctrl+F）",
                id="result-filter",
                disabled=True,
            )
            yield Button("上页", id="page-prev", disabled=True)
            yield Static("1/1", id="page-info")
            yield Button("下页", id="page-next", disabled=True)
            yield Static("等待运行插件", id="result-count")
        yield DataTable(id="results-table", zebra_stripes=True, cursor_type="cell")

    @property
    def table(self) -> TableData | None:
        return self._table

    @property
    def query(self) -> str:
        return self._query

    @property
    def has_filter(self) -> bool:
        return bool(self._query)

    @property
    def total_count(self) -> int:
        return self._table.row_count if self._table is not None else 0

    @property
    def filtered_count(self) -> int:
        return len(self._filtered_rows)

    def on_mount(self) -> None:
        self._set_page_controls(visible=False, page_number=1, page_count=1)

    def _set_page_controls(
        self, *, visible: bool, page_number: int, page_count: int
    ) -> None:
        previous_button = self.query_one("#page-prev", Button)
        next_button = self.query_one("#page-next", Button)
        info = self.query_one("#page-info", Static)
        previous_button.display = visible
        next_button.display = visible
        info.display = visible
        previous_button.disabled = not visible or page_number <= 1
        next_button.disabled = not visible or page_number >= page_count
        info.update(f"{page_number}/{page_count}")

    def focus_filter(self) -> None:
        filter_input = self.query_one("#result-filter", Input)
        if not filter_input.disabled:
            filter_input.focus()

    def clear(self) -> None:
        self._table = None
        self._page = 0
        self._query = ""
        self._sort_column = None
        self._sort_reverse = False
        self._filtered_rows = []
        self._displayed_rows = []
        self._highlighted_row = None
        self.query_one("#result-filter", Input).disabled = True
        self.query_one("#result-filter", Input).value = ""
        self.query_one("#results-title", Static).update("结果")
        self.query_one("#result-count", Static).update("等待运行插件")
        self._set_page_controls(visible=False, page_number=1, page_count=1)
        table = self.query_one(DataTable)
        table.clear(columns=True)
        self.post_message(self.RowCleared())

    def set_table(self, data: TableData, *, title: str = "结果") -> None:
        self._table = data
        self._page = 0
        self._query = ""
        self._sort_column = None
        self._sort_reverse = False
        self._filtered_rows = []
        self._displayed_rows = []
        self._highlighted_row = None
        filter_input = self.query_one("#result-filter", Input)
        filter_input.disabled = False
        filter_input.value = ""
        self.query_one("#results-title", Static).update(title)
        self._render_view()

    def _visible(self, row: Sequence[Any]) -> bool:
        if not self._query:
            return True
        needle = self._query.casefold()
        for value in row:
            if needle in format_cell(value).casefold():
                return True
        return False

    def _sort_key(self, value: Any) -> tuple[int, float, str]:
        if value is None:
            return (0, 0.0, "")
        if isinstance(value, bool):
            return (1, float(value), "")
        if isinstance(value, (int, float)):
            return (1, float(value), "")
        return (2, 0.0, format_cell(value).casefold())

    def _sorted_rows(self, rows: list[tuple[int, list[Any]]]) -> list[tuple[int, list[Any]]]:
        if self._sort_column is None:
            return rows
        column = self._sort_column
        if column < 0:
            return rows
        return sorted(
            rows,
            key=lambda item: self._sort_key(
                item[1][column] if column < len(item[1]) else None
            ),
            reverse=self._sort_reverse,
        )

    def _highlight(self, text: str, query: str) -> Text:
        # Always return a Text object: DataTable parses bare strings as Rich
        # markup, which would corrupt literal "[" / "]" bytes in hexdumps.
        result = Text(no_wrap=True)
        if not query:
            result.append(text)
            return result
        lowered = text.lower()
        needle = query.lower()
        if not needle:
            result.append(text)
            return result
        cursor = 0
        length = len(needle)
        while True:
            index = lowered.find(needle, cursor)
            if index < 0:
                result.append(text[cursor:])
                break
            result.append(text[cursor:index])
            result.append(
                text[index : index + length], style="bold black on #ffd166"
            )
            cursor = index + length
        return result

    def _table_cell_text(self, value: Any) -> str:
        text = format_cell(value, max_length=MAX_CELL_CHARACTERS, multiline=True)
        lines = text.split("\n")
        if len(lines) > MAX_CELL_LINES:
            text = "\n".join(lines[:MAX_CELL_LINES]) + "…"
        return text

    def copy_current_cell(self) -> tuple[str, str] | None:
        """Return (column name, full text) for the selected table cell."""

        if self._table is None or not self._displayed_rows:
            return None
        table_widget = self.query_one(DataTable)
        coordinate = table_widget.cursor_coordinate
        row_index = coordinate.row
        column_index = coordinate.column
        if not 0 <= row_index < len(self._displayed_rows):
            return None
        if not 0 <= column_index < len(self._table.columns):
            return None
        row = self._displayed_rows[row_index][1]
        if column_index >= len(row):
            return None
        return (
            self._table.columns[column_index],
            format_cell(row[column_index], multiline=True),
        )

    def _publish_highlighted_row(self, row_index: int) -> None:
        if self._table is None or row_index == self._highlighted_row:
            return
        if not 0 <= row_index < len(self._displayed_rows):
            return
        source_index, row = self._displayed_rows[row_index]
        self._highlighted_row = row_index
        self.post_message(
            self.RowChanged(self._table.columns, row, row_number=source_index + 1)
        )

    @property
    def page(self) -> int:
        return self._page

    @property
    def page_count(self) -> int:
        count = len(self._filtered_rows)
        return max(1, (count + self._page_size - 1) // self._page_size)

    def _move_to_page(self, page: int) -> bool:
        target = max(0, min(page, self.page_count - 1))
        if target == self._page:
            return False
        self._page = target
        self._render_view()
        return True

    def next_page(self) -> bool:
        return self._move_to_page(self._page + 1)

    def previous_page(self) -> bool:
        return self._move_to_page(self._page - 1)

    def _focus_table(self) -> None:
        try:
            self.app.set_focus(self.query_one(DataTable))
        except Exception:
            pass

    def _render_view(self) -> None:
        table_widget = self.query_one(DataTable)
        count_widget = self.query_one("#result-count", Static)
        self._highlighted_row = None

        if self._table is None or not self._table.columns:
            self._page = 0
            self._filtered_rows = []
            self._displayed_rows = []
            table_widget.clear(columns=True)
            count_widget.update("等待运行插件")
            self._set_page_controls(visible=False, page_number=1, page_count=1)
            self.post_message(self.RowCleared())
            return

        indexed = list(enumerate(self._table.rows))
        filtered = [(index, row) for index, row in indexed if self._visible(row)]
        filtered = self._sorted_rows(filtered)
        self._filtered_rows = filtered
        page_count = max(
            1, (len(filtered) + self._page_size - 1) // self._page_size
        )
        self._page = max(0, min(self._page, page_count - 1))
        start = self._page * self._page_size
        self._displayed_rows = filtered[start : start + self._page_size]
        self._set_page_controls(
            visible=page_count > 1,
            page_number=self._page + 1,
            page_count=page_count,
        )

        table_widget.clear(columns=True)
        headers: list[Text] = []
        for index, column in enumerate(self._table.columns):
            header = format_cell(column)
            if self._sort_column == index:
                header += " ▼" if self._sort_reverse else " ▲"
            headers.append(Text(header, no_wrap=True))
        table_widget.add_columns(*headers)

        rendered_rows: list[tuple[list[Text], int]] = []
        for _source_index, row in self._displayed_rows:
            cells: list[Text] = []
            height = 1
            for value in row:
                text = self._table_cell_text(value)
                height = max(height, text.count("\n") + 1)
                cells.append(self._highlight(text, self._query))
            rendered_rows.append((cells, height))
        if rendered_rows:
            for cells, height in rendered_rows:
                table_widget.add_row(*cells, height=height)
            table_widget.move_cursor(row=0, column=0, animate=False)
            self._publish_highlighted_row(0)
        else:
            self.post_message(self.RowCleared())

        total = self._table.row_count
        if self._query:
            summary = f"匹配 {len(self._filtered_rows)} / 共 {total} 行"
        else:
            summary = f"共 {total} 行"
        if page_count > 1:
            summary += f" · 显示 {start + 1}–{start + len(self._displayed_rows)} 行"
        count_widget.update(summary)

    @on(Input.Changed, "#result-filter")
    def _handle_filter_changed(self, event: Input.Changed) -> None:
        query = event.value.strip()
        if query == self._query:
            return
        self._query = query
        self._page = 0
        self._render_view()

    @on(DataTable.HeaderSelected)
    def _handle_header_selected(self, event: DataTable.HeaderSelected) -> None:
        if event.data_table.id != "results-table" or self._table is None:
            return
        column = event.column_index
        if self._sort_column == column:
            self._sort_reverse = not self._sort_reverse
        else:
            self._sort_column = column
            self._sort_reverse = False
        self._page = 0
        self._render_view()
        event.stop()

    @on(Button.Pressed, "#page-prev")
    def _handle_previous_page(self, event: Button.Pressed) -> None:
        if self.previous_page():
            self._focus_table()
        event.stop()

    @on(Button.Pressed, "#page-next")
    def _handle_next_page(self, event: Button.Pressed) -> None:
        if self.next_page():
            self._focus_table()
        event.stop()

    @on(DataTable.RowHighlighted)
    def _handle_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        if event.data_table.id != "results-table" or self._table is None:
            return
        self._publish_highlighted_row(event.cursor_row)

    @on(DataTable.CellHighlighted)
    def _handle_cell_highlighted(self, event: DataTable.CellHighlighted) -> None:
        if event.data_table.id != "results-table" or self._table is None:
            return
        self._publish_highlighted_row(event.coordinate.row)

    def table_for_export(self, filtered_only: bool) -> TableData:
        """Return filtered rows (sorted), or all rows (also sorted if active)."""

        if self._table is None:
            return TableData.empty()
        if filtered_only and self._query:
            rows = [row for _index, row in self._filtered_rows]
        elif self._sort_column is not None:
            ordered = self._sorted_rows(list(enumerate(self._table.rows)))
            rows = [row for _index, row in ordered]
        else:
            rows = [row for row in self._table.rows]
        return TableData(
            columns=list(self._table.columns),
            rows=[list(row) for row in rows],
        )
