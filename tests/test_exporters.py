"""Tests for atomic CSV/JSON export and overwrite protection."""

from __future__ import annotations

import csv
import json
from datetime import datetime

import pytest

from vol3_tui.exporters import (
    ExportError,
    export_csv,
    export_json,
    export_table,
    safe_file_stem,
    suggest_export_path,
)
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
