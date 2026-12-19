"""Tests for result pagination and session interaction controls."""

from __future__ import annotations

import time

import pytest
from textual.widgets import Button, DataTable, Input, Select, Static

from vol3_tui.app import Vol3TuiApp
from vol3_tui.config import AppConfig
from vol3_tui.volatility_service import TableData
from vol3_tui.widgets.confirm_screen import ConfirmScreen
from vol3_tui.widgets.results_table import ResultsPanel


@pytest.fixture()
def synthetic_image(tmp_path):
    image = tmp_path / "synthetic.raw"
    image.write_bytes(
        b"Linux version 6.1.0-test (builder@host) #1 SMP PREEMPT\n" + b"\x00" * 4096
    )
    return image


async def _wait_until(predicate, pilot, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        await pilot.pause(0.05)
    pytest.fail("condition was not met before timeout")


def _static_text(widget: Static) -> str:
    rendered = widget.render()
    return str(rendered.text if hasattr(rendered, "text") else rendered)


@pytest.mark.asyncio
async def test_result_pagination_actions_and_download_toggle(
    tmp_path, synthetic_image
):
    app = Vol3TuiApp(
        image_path=synthetic_image,
        config=AppConfig(
            symbol_dirs=[], export_dir=str(tmp_path / "exports")
        ),
        config_path=tmp_path / "config.toml",
        download_symbols=False,
    )
    async with app.run_test(size=(140, 48)) as pilot:
        await _wait_until(
            lambda: app._bootstrap_ready and not app._bootstrap_in_progress,
            pilot,
        )

        # F7 focuses the engine selector without changing the engine.
        await pilot.press("f7")
        await pilot.pause(0.1)
        assert app.focused is app.query_one("#engine-select", Select)
        assert app.engine == "vol3"

        table = TableData.from_rows(
            ["ID", "Name"], [[index, f"row {index}"] for index in range(1, 1202)]
        )
        panel = app.query_one("#results-panel", ResultsPanel)
        panel.set_table(table, title="结果 · pages")
        app.current_table = table
        app._update_controls()
        await pilot.pause(0.2)

        table_widget = app.query_one("#results-table", DataTable)
        assert panel.page_count == 3
        assert panel.page == 0
        assert table_widget.row_count == 500
        assert table_widget.get_row_at(0)[0].plain == "1"
        assert _static_text(app.query_one("#page-info", Static)).strip() == "1/3"
        assert "显示 1–500 行" in _static_text(app.query_one("#result-count", Static))
        assert app.query_one("#page-prev", Button).disabled is True
        assert app.query_one("#page-next", Button).disabled is False

        app.set_focus(table_widget)
        await pilot.press("alt+right")
        await pilot.pause(0.2)
        assert panel.page == 1
        assert table_widget.row_count == 500
        assert table_widget.get_row_at(0)[0].plain == "501"
        assert app.query_one("#page-prev", Button).disabled is False
        assert app.query_one("#page-next", Button).disabled is False
        table_widget.move_cursor(row=0, column=1, animate=False)
        await pilot.pause(0.1)
        assert panel.copy_current_cell() == ("Name", "row 501")
        assert len(panel.table_for_export(False).rows) == 1201

        await pilot.press("alt+right")
        await pilot.pause(0.2)
        assert panel.page == 2
        assert table_widget.row_count == 201
        assert table_widget.get_row_at(0)[0].plain == "1001"
        assert app.query_one("#page-prev", Button).disabled is False
        assert app.query_one("#page-next", Button).disabled is True
        assert "显示 1001–1201 行" in _static_text(
            app.query_one("#result-count", Static)
        )

        await pilot.click("#page-prev")
        await pilot.pause(0.2)
        assert panel.page == 1
        assert table_widget.get_row_at(0)[0].plain == "501"

        await pilot.press("alt+left")
        await pilot.pause(0.2)
        assert panel.page == 0
        assert table_widget.get_row_at(0)[0].plain == "1"

        # Filtering resets to page one and hides page controls when one page.
        app.query_one("#result-filter", Input).value = "row 1199"
        await pilot.pause(0.2)
        assert panel.page == 0
        assert panel.page_count == 1
        assert app.query_one("#page-next", Button).display is False
        assert table_widget.row_count == 1
        summary = _static_text(app.query_one("#result-count", Static))
        assert "匹配 1 / 共 1201 行" in summary
        app.query_one("#result-filter", Input).value = ""
        await pilot.pause(0.2)
        assert panel.page_count == 3
        assert app.query_one("#page-next", Button).display is True

        # F8 toggles session-only download mode only after confirmation.
        assert app.download_symbols is False
        assert "禁用（离线）" in str(app.query_one("#image-info").render())

        await pilot.press("f8")
        await _wait_until(
            lambda: isinstance(app.screen, ConfirmScreen), pilot
        )
        await pilot.pause(0.25)
        await pilot.click("#confirm-no")
        await _wait_until(
            lambda: not isinstance(app.screen, ConfirmScreen), pilot
        )
        assert app.download_symbols is False
        assert app.config.download_symbols is False

        await pilot.press("f8")
        await _wait_until(
            lambda: isinstance(app.screen, ConfirmScreen), pilot
        )
        await pilot.pause(0.25)
        await pilot.click("#confirm-yes")
        await _wait_until(
            lambda: not isinstance(app.screen, ConfirmScreen), pilot
        )
        await pilot.pause(0.2)
        assert app.download_symbols is True
        assert app.config.download_symbols is False
        assert "允许（仅 Windows PDB）" in str(
            app.query_one("#image-info").render()
        )

        await pilot.press("f8")
        await _wait_until(
            lambda: isinstance(app.screen, ConfirmScreen), pilot
        )
        await pilot.pause(0.25)
        await pilot.click("#confirm-yes")
        await _wait_until(
            lambda: not isinstance(app.screen, ConfirmScreen), pilot
        )
        await pilot.pause(0.2)
        assert app.download_symbols is False
        assert app.config.download_symbols is False
        assert "禁用（离线）" in str(app.query_one("#image-info").render())

