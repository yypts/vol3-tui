"""Tests for atomic CSV/JSON export and overwrite protection."""

from __future__ import annotations

import csv
import json
import threading
from datetime import datetime

import pytest

from vol3_tui.exporters import (
    ExportCancelled,
    ExportError,
    export_csv,
    export_json,
    export_table,
    safe_file_stem,
    suggest_export_path,
)
from volatility3.framework.renderers import format_hints

from vol3_tui.volatility_service import TableData


@pytest.fixture()
def table():
    return TableData(
        columns=["PID", "Name", "Note"],
        rows=[[1, "init", "comma, quote \" and\nnewline"], [2, "bash", "ok"]],
    )


def test_csv_export_preserves_values_and_writes_header(tmp_path, table):
    target = export_csv(table, tmp_path / "results.csv")
    assert target.is_absolute()
    with target.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.reader(handle))
    assert rows[0] == ["PID", "Name", "Note"]
    assert rows[1] == ["1", "init", 'comma, quote " and\nnewline']
    assert rows[2] == ["2", "bash", "ok"]


def test_export_refuses_to_overwrite_existing_file(tmp_path, table):
    target = tmp_path / "results.csv"
    export_csv(table, target)
    original = target.read_bytes()
    with pytest.raises(ExportError, match="文件已存在"):
        export_csv(table, target)
    assert target.read_bytes() == original
    replacement = TableData(columns=["PID"], rows=[[99]])
    export_csv(replacement, target, overwrite=True)
    assert target.read_text(encoding="utf-8").splitlines() == ["PID", "99"]


def test_json_export_has_metadata_columns_and_rows(tmp_path, table):
    target = export_json(
        table,
        tmp_path / "results.json",
        metadata={"plugin": "windows.pslist.PsList", "filtered": False},
    )
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert payload["format"] == "vol3-tui-table-v1"
    assert payload["metadata"]["plugin"] == "windows.pslist.PsList"
    assert payload["columns"] == ["PID", "Name", "Note"]
    assert payload["row_count"] == 2
    assert payload["rows"] == [
        {"PID": 1, "Name": "init", "Note": "comma, quote \" and\nnewline"},
        {"PID": 2, "Name": "bash", "Note": "ok"},
    ]


def test_export_table_dispatches_and_rejects_unknown_format(tmp_path, table):
    csv_path = export_table(table, tmp_path / "x.csv", "CSV")
    json_path = export_table(table, tmp_path / "x.json", "json")
    assert csv_path.suffix == ".csv"
    assert json_path.suffix == ".json"
    with pytest.raises(ExportError, match="不支持的导出格式"):
        export_table(table, tmp_path / "x.xml", "xml")


def test_directory_target_is_rejected(tmp_path, table):
    target = tmp_path / "a-directory"
    target.mkdir()
    with pytest.raises(ExportError, match="目录"):
        export_csv(table, target)


def test_suggest_export_path_avoids_overwrite_and_is_sanitized(tmp_path):
    when = datetime(2025, 1, 2, 3, 4, 5)
    first = suggest_export_path(tmp_path, "windows.pslist.PsList", "csv", when=when)
    assert first.name == "windows.pslist.PsList_20250102_030405.csv"
    first.write_text("occupied", encoding="utf-8")
    second = suggest_export_path(tmp_path, "windows.pslist.PsList", "csv", when=when)
    assert second != first
    assert second.name == "windows.pslist.PsList_20250102_030405_1.csv"
    filtered = suggest_export_path(
        tmp_path, "windows.pslist.PsList", "json", when=when, filtered=True
    )
    assert filtered.name.endswith("_filtered.json")
    assert safe_file_stem("weird / name") == "weird_name"


def test_suggest_export_path_rejects_unknown_format(tmp_path):
    with pytest.raises(ValueError):
        suggest_export_path(tmp_path, "plugin", "xml")

def test_csv_and_json_report_row_progress(tmp_path, table):
    csv_events = []
    export_csv(
        table,
        tmp_path / "progress.csv",
        progress=lambda completed, total: csv_events.append((completed, total)),
    )
    assert csv_events == [(0, 2), (1, 2), (2, 2)]

    json_events = []
    export_json(
        table,
        tmp_path / "progress.json",
        metadata={"plugin": "windows.pslist.PsList"},
        progress=lambda completed, total: json_events.append((completed, total)),
    )
    assert json_events == [(0, 2), (1, 2), (2, 2)]
    payload = json.loads((tmp_path / "progress.json").read_text(encoding="utf-8"))
    assert payload["rows"][1] == {"PID": 2, "Name": "bash", "Note": "ok"}


@pytest.mark.parametrize("format_name", ["csv", "json"])
def test_cancelled_export_removes_temp_file_and_keeps_original(
    tmp_path, table, format_name
):
    target = tmp_path / f"existing.{format_name}"
    target.write_text("original", encoding="utf-8")
    cancel_event = threading.Event()
    before = {path.name for path in tmp_path.iterdir()}

    def progress(completed, total):
        if completed == 1:
            cancel_event.set()

    with pytest.raises(ExportCancelled, match="取消"):
        export_table(
            table,
            target,
            format_name,
            overwrite=True,
            progress=progress,
            cancel_event=cancel_event,
        )
    assert target.read_text(encoding="utf-8") == "original"
    assert {path.name for path in tmp_path.iterdir()} == before


@pytest.mark.parametrize("format_name", ["csv", "json"])
def test_export_can_be_cancelled_before_writing(tmp_path, table, format_name):
    target = tmp_path / f"never.{format_name}"
    cancel_event = threading.Event()
    cancel_event.set()
    with pytest.raises(ExportCancelled, match="取消"):
        export_table(
            table,
            target,
            format_name,
            progress=lambda completed, total: pytest.fail(
                "progress must not run after an early cancel"
            ),
            cancel_event=cancel_event,
        )
    assert not target.exists()
    assert list(tmp_path.iterdir()) == []


def test_export_preserves_split_hex_and_ascii_columns(tmp_path):
    table = TableData.from_rows(
        ["PID", "Data"], [[1, format_hints.HexBytes(b"ABC\x00")]]
    )
    assert table.columns == ["PID", "Data (hex)", "Data (ASCII)"]
    csv_target = export_csv(table, tmp_path / "hexdump.csv")
    with csv_target.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.reader(handle))
    assert rows == [["PID", "Data (hex)", "Data (ASCII)"], ["1", "41 42 43 00", "ABC."]]

    json_target = export_json(table, tmp_path / "hexdump.json")
    payload = json.loads(json_target.read_text(encoding="utf-8"))
    assert payload["columns"] == ["PID", "Data (hex)", "Data (ASCII)"]
    assert payload["rows"] == [
        {"PID": 1, "Data (hex)": "41 42 43 00", "Data (ASCII)": "ABC."}
    ]
