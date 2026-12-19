"""Headless Textual smoke tests using a small synthetic image file."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from rich.text import Text
from textual.widgets import DataTable, Input, Select, Static, TabbedContent
from volatility3.framework.renderers import format_hints

from vol3_tui.app import Vol3TuiApp
from vol3_tui.config import AppConfig
from vol3_tui.plugin_catalog import PluginInfo
from vol3_tui.volatility_service import TableData
from vol3_tui.widgets.export_progress import ExportProgressScreen
from vol3_tui.widgets.export_screen import ExportRequest, ExportScreen
from vol3_tui.widgets.parameter_form import ParameterFormScreen
from vol3_tui.widgets.results_table import ResultsPanel
from vol3_tui.workers import PluginJob


async def _wait_for_bootstrap(app: Vol3TuiApp, pilot) -> None:
    for _ in range(300):
        if app._bootstrap_ready:
            return
        await pilot.pause(0.05)
    pytest.fail("app did not finish bootstrap")


async def _wait_until(predicate, pilot, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        await pilot.pause(0.05)
    pytest.fail("condition was not met before timeout")


@pytest.fixture()
def synthetic_image(tmp_path):
    image = tmp_path / "synthetic.raw"
    image.write_bytes(
        b"Linux version 6.1.0-test (builder@host) #1 SMP PREEMPT\n" + b"\x00" * 4096
    )
    return image


@pytest.mark.asyncio
async def test_app_bootstraps_form_filter_sort_export_and_details(
    tmp_path, synthetic_image
):
    export_dir = tmp_path / "exports"
    app = Vol3TuiApp(
        image_path=synthetic_image,
        config=AppConfig(symbol_dirs=[], export_dir=str(export_dir)),
        config_path=tmp_path / "config.toml",
    )
    async with app.run_test(size=(140, 45)) as pilot:
        await _wait_for_bootstrap(app, pilot)
        assert app.detection.os == "linux"
        assert len(app.plugins) >= 100
        assert app.symbol_status is not None
        quick = app.query_one("#quick-list")
        assert quick.option_count > 0
        assert quick.highlighted == 0
        assert app.focused is quick

        # Enter opens the generated parameter form for the first quick entry.
        await pilot.press("enter")
        await pilot.pause(0.2)
        assert isinstance(app.screen, ParameterFormScreen)
        assert app.current_plugin is not None
        await pilot.press("escape")
        await pilot.pause(0.2)

        # The "all plugins" tab filters by text and by functional category.
        app.query_one("#plugin-tabs", TabbedContent).active = "tab-all"
        await pilot.pause(0.2)
        all_filter = app.query_one("#plugin-filter", Input)
        all_filter.value = "pslist"
        await pilot.pause(0.2)
        assert app._all_map
        assert all("pslist" in plugin.key.casefold() for plugin in app._all_map)
        category = app.query_one("#category-filter", Select)
        category.value = "Linux / 进程"
        await pilot.pause(0.2)
        assert app._all_map
        assert all(plugin.category == "Linux / 进程" for plugin in app._all_map)
        all_filter.value = ""
        category.value = "all"
        await pilot.pause(0.2)

        panel = app.query_one("#results-panel", ResultsPanel)
        table = TableData.from_rows(
            ["PID", "Name", "Note"],
            [[3, "gamma", "third"], [1, "alpha", "first"], [2, "beta", "second"]],
        )
        panel.set_table(table, title="结果 · test")
        app.current_table = table
        app._update_controls()
        await pilot.pause(0.2)
        assert app.query_one("#results-table", DataTable).row_count == 3

        filter_input = app.query_one("#result-filter", Input)
        filter_input.value = "beta"
        await pilot.pause(0.2)
        assert panel.has_filter is True
        assert panel.filtered_count == 1
        assert panel.table_for_export(True).rows == [[2, "beta", "second"]]
        assert app.query_one("#results-table", DataTable).row_count == 1

        # Clear the filter, then sort PID ascending/descending through the same
        # handler used by a header click.
        filter_input.value = ""
        await pilot.pause(0.2)
        table_widget = app.query_one("#results-table", DataTable)
        column_key = next(iter(table_widget.columns.keys()))
        first_event = DataTable.HeaderSelected(
            table_widget, column_key, 0, Text("PID")
        )
        panel._handle_header_selected(first_event)
        await pilot.pause(0.1)
        assert [row[0] for row in panel.table_for_export(False).rows] == [1, 2, 3]
        second_event = DataTable.HeaderSelected(
            table_widget, column_key, 0, Text("PID")
        )
        panel._handle_header_selected(second_event)
        await pilot.pause(0.1)
        assert [row[0] for row in panel.table_for_export(False).rows] == [3, 2, 1]

        # Details panel receives the highlighted row and shows full fields.
        body = app.query_one("#details-body")
        rendered = str(body.render())
        assert "PID" in rendered
        assert "gamma" in rendered

        table_widget.focus()
        await pilot.press("down")
        await pilot.pause(0.2)
        assert "beta" in str(body.render())

        # F2 opens the export dialog; accepting the default path writes a file.
        await pilot.press("f2")
        await pilot.pause(0.3)
        assert isinstance(app.screen, ExportScreen)
        await pilot.click("#export-submit")
        await _wait_until(
            lambda: (
                not app.export_running
                and len(list(export_dir.glob("*.csv"))) == 1
            ),
            pilot,
        )
        exported = list(export_dir.glob("*.csv"))
        assert len(exported) == 1
        lines = exported[0].read_text(encoding="utf-8").splitlines()
        assert lines[0] == "PID,Name,Note"
        assert len(lines) == 4


@pytest.mark.asyncio
async def test_hexdump_ascii_rows_and_cell_copy(tmp_path, synthetic_image):
    app = Vol3TuiApp(
        image_path=synthetic_image,
        config=AppConfig(symbol_dirs=[]),
        config_path=tmp_path / "config.toml",
    )
    async with app.run_test(size=(140, 45)) as pilot:
        await _wait_for_bootstrap(app, pilot)
        panel = app.query_one("#results-panel", ResultsPanel)
        table = TableData.from_rows(
            ["PID", "Secret"],
            [[7, format_hints.HexBytes(bytes(range(0x30, 0x80)))]],
        )
        assert table.columns == ["PID", "Secret (hex)", "Secret (ASCII)"]
        panel.set_table(table, title="结果 · hexdump")
        app.current_table = table
        app._update_controls()
        await pilot.pause(0.2)

        assert app.query_one("#results-table", DataTable).cursor_type == "cell"
        table_widget = app.query_one("#results-table", DataTable)
        row_key = next(iter(table_widget.rows))
        # Both the hex and ASCII cells contain all 5 rows of bytes.
        assert table_widget.get_row_height(row_key) == 5
        for _ in range(40):
            details = str(app.query_one("#details-body").render())
            if "0123456789:;<=>?" in details:
                break
            await pilot.pause(0.05)
        assert "0123456789:;<=>?" in details
        assert "@ABCDEFGHIJKLMNO" in details
        assert "pqrstuvwxyz{|}~." in details
        assert "Secret (hex)" in details
        assert "Secret (ASCII)" in details
        svg = app.export_screenshot()
        assert "0123456789" in svg
        assert "ABCDEFGHIJKLMNO" in svg

        table_widget.focus()
        table_widget.move_cursor(row=0, column=1, animate=False)
        await pilot.press("f4")
        await pilot.pause(0.2)
        assert app._clipboard.startswith("30 31 32 33")  # type: ignore[attr-defined]
        assert "0123456789:;<=>?" not in app._clipboard  # type: ignore[attr-defined]
        assert "pqrstuvwxyz{|}~." not in app._clipboard  # type: ignore[attr-defined]
        # The copied hex cell contains all 5 hex lines, without ASCII.
        assert app._clipboard.count("\n") == 4  # type: ignore[attr-defined]

        table_widget.move_cursor(row=0, column=2, animate=False)
        await pilot.press("f4")
        await pilot.pause(0.2)
        assert app._clipboard.startswith("0123456789:;<=>?")  # type: ignore[attr-defined]
        assert "@ABCDEFGHIJKLMNO" in app._clipboard  # type: ignore[attr-defined]
        assert "pqrstuvwxyz{|}~." in app._clipboard  # type: ignore[attr-defined]
        assert "30 31" not in app._clipboard  # type: ignore[attr-defined]
        # The copied ASCII cell contains all 5 ASCII lines, without hex.
        assert app._clipboard.count("\n") == 4  # type: ignore[attr-defined]

        table_widget.move_cursor(row=0, column=0, animate=False)
        await pilot.press("ctrl+c")
        await pilot.pause(0.2)
        assert app._clipboard == "7"  # type: ignore[attr-defined]

        # Literal brackets in headers/cells must not be parsed as Rich markup.
        markup_table = TableData.from_rows(
            ["[red]Header"], [["[bold]literal"]]
        )
        panel.set_table(markup_table, title="结果 · markup")
        await pilot.pause(0.2)
        table_widget = app.query_one("#results-table", DataTable)
        assert table_widget.get_row_at(0)[0].plain == "[bold]literal"
        assert table_widget.ordered_columns[0].label.plain == "[red]Header"


@pytest.mark.asyncio
async def test_app_cancel_button_terminates_running_job(
    tmp_path, synthetic_image, monkeypatch
):
    import vol3_tui.app as app_module

    class ProbeJob(PluginJob):
        def _command(self) -> list[str]:
            return [sys.executable, "-m", "tests.worker_probe"]

    monkeypatch.setattr(app_module, "PluginJob", ProbeJob)
    app = Vol3TuiApp(
        image_path=synthetic_image,
        config=AppConfig(symbol_dirs=[]),
        config_path=tmp_path / "config.toml",
    )
    fake_plugin = PluginInfo(
        key="probe_sleep",
        shortcut="probe.sleep",
        os="linux",
        category="测试",
        description="test-only probe",
    )
    async with app.run_test(size=(140, 45)) as pilot:
        await _wait_for_bootstrap(app, pilot)
        app.current_plugin = fake_plugin
        app._start_plugin(fake_plugin, {})
        await pilot.pause(0.4)
        assert app.job_running is True
        assert app.current_job is not None
        assert app.current_table is None

        await pilot.press("f6")
        for _ in range(100):
            await pilot.pause(0.05)
            if not app.job_running:
                break
        assert app.job_running is False
        assert app.current_job is None
        lines = app.query_one("#log-panel").lines
        assert any("已取消" in (line.text if hasattr(line, "text") else str(line)) for line in lines)

        # Ctrl+C still cancels a running job; when idle it copies a result cell.
        app._start_plugin(fake_plugin, {})
        await pilot.pause(0.4)
        assert app.job_running is True
        await pilot.press("ctrl+c")
        for _ in range(100):
            await pilot.pause(0.05)
            if not app.job_running:
                break
        assert app.job_running is False
        assert app.current_job is None


@pytest.mark.asyncio
async def test_export_runs_in_background_and_can_be_cancelled(
    tmp_path, synthetic_image, monkeypatch
):
    import vol3_tui.app as app_module
    from vol3_tui.exporters import ExportCancelled

    def slow_export(
        table,
        path,
        format_name,
        *,
        overwrite,
        metadata,
        progress,
        cancel_event,
    ):
        total = len(table.rows)
        progress(0, total)
        for index in range(1, total + 1):
            if cancel_event.is_set():
                raise ExportCancelled("导出已取消。")
            time.sleep(0.02)
            progress(index, total)
        Path(path).write_text("done", encoding="utf-8")
        return Path(path)

    monkeypatch.setattr(app_module, "export_table", slow_export)
    app = Vol3TuiApp(
        image_path=synthetic_image,
        config=AppConfig(symbol_dirs=[], export_dir=str(tmp_path / "exports")),
        config_path=tmp_path / "config.toml",
    )
    async with app.run_test(size=(140, 45)) as pilot:
        await _wait_for_bootstrap(app, pilot)
        table = TableData.from_rows(
            ["ID"], [[index] for index in range(1, 101)]
        )
        panel = app.query_one("#results-panel", ResultsPanel)
        panel.set_table(table)
        app.current_table = table
        app.current_plugin = app.plugins[0]
        app._update_controls()
        target = tmp_path / "slow.csv"
        app._handle_export_result(
            ExportRequest(
                format="csv",
                path=str(target),
                filtered_only=False,
                overwrite=True,
            )
        )
        await _wait_until(
            lambda: isinstance(app.screen, ExportProgressScreen), pilot
        )
        assert app.export_running is True

        def progress_visible() -> bool:
            if not isinstance(app.screen, ExportProgressScreen):
                return False
            try:
                status = str(
                    app.screen.query_one(
                        "#export-progress-status", Static
                    ).render()
                )
            except Exception:
                return False
            return "已写入" in status and "/ 100 行" in status

        await _wait_until(progress_visible, pilot)
        progress_screen = app.screen
        assert isinstance(progress_screen, ExportProgressScreen)
        await pilot.click("#export-cancel-button")
        await _wait_until(
            lambda: (
                not app.export_running
                and not isinstance(app.screen, ExportProgressScreen)
            ),
            pilot,
        )
        assert not target.exists()
        logs = app.query_one("#log-panel").lines
        assert any("导出已取消" in str(line) for line in logs)
        assert app.query_one("#export-button").disabled is False
