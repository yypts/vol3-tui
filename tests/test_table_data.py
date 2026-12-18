"""Tests for TreeGrid conversion and cell normalization."""

from __future__ import annotations

from datetime import datetime

from volatility3.framework.renderers import NotAvailableValue, TreeGrid, format_hints
from volatility3.framework.renderers import Disassembly

from vol3_tui.volatility_service import (
    TableData,
    format_cell,
    normalize_value,
)


def test_treegrid_is_flattened_with_column_metadata():
    def generator():
        yield 0, (
            "System",
            4,
            format_hints.Hex(0x1000),
            b"hello",
            NotAvailableValue(),
            datetime(2024, 1, 2, 3, 4, 5),
        )
        yield 1, (
            "child",
            8,
            format_hints.Hex(0x2000),
            b"\x00\xff",
            NotAvailableValue(),
            datetime(2024, 1, 2, 3, 4, 6),
        )

    grid = TreeGrid(
        [
            ("Name", str),
            ("PID", int),
            ("Address", int),
            ("Data", bytes),
            ("Missing", str),
            ("When", datetime),
        ],
        generator(),
    )
    table = TableData.from_treegrid(grid)
    assert table.columns == ["Name", "PID", "Address", "Data", "Missing", "When"]
    assert table.row_count == 2
    assert table.rows[0] == [
        "System",
        4,
        "0x1000",
        "hello",
        "N/A",
        "2024-01-02 03:04:05",
    ]
    assert table.rows[1][0] == "child"
    assert table.rows[1][2] == "0x2000"
    assert table.rows[1][3] == "0x00ff"
    assert table.records()[1]["PID"] == 8


def test_normalization_handles_common_volatility_value_wrappers():
    assert normalize_value(None) == ""
    assert normalize_value(True) is True
    assert normalize_value(123) == 123
    assert normalize_value(format_hints.Hex(0xAB)) == "0xab"
    assert normalize_value(format_hints.Bin(5)) == "0b101"
    assert normalize_value(format_hints.HexBytes(b"ABC")) == "0x414243"
    assert normalize_value(b"plain text") == "plain text"
    assert normalize_value(b"\x00\xff") == "0x00ff"
    assert normalize_value(NotAvailableValue()) == "N/A"
    disassembly = normalize_value(Disassembly(b"\x90\x90", architecture="intel64"))
    assert disassembly.startswith("intel64:")


def test_duplicate_column_names_are_made_unique():
    table = TableData.from_rows(["PID", "PID", "PID_2"], [[1, 2, 3]])
    assert table.columns == ["PID", "PID_2", "PID_2_2"]
    assert table.records() == [{"PID": 1, "PID_2": 2, "PID_2_2": 3}]


def test_table_filter_returns_independent_columns_and_rows():
    table = TableData.from_rows(["PID", "Name"], [[1, "a"], [2, "b"]])
    filtered = table.filtered(lambda row: row[0] == 2)
    assert filtered.columns == ["PID", "Name"]
    assert filtered.rows == [[2, "b"]]
    filtered.columns.append("extra")
    assert table.columns == ["PID", "Name"]


def test_cell_text_is_safe_and_can_be_truncated():
    assert format_cell("line1\nline2\tend") == "line1 line2 end"
    assert format_cell("bad\x00\x1b[31m") == "bad[31m"
    assert format_cell(True) == "True"
    assert format_cell(None) == ""
    assert format_cell("abcdef", max_length=5) == "abcd…"
    assert format_cell("abcdef", max_length=4) == "abc…"


def test_empty_table():
    table = TableData.empty()
    assert table.row_count == 0
    assert table.records() == []
    assert table.columns == []
