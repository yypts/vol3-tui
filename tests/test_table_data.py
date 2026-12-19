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


def test_table_expands_hexbytes_into_separate_hex_and_ascii_columns():
    table = TableData.from_rows(
        ["PID", "Data"],
        [
            [7, format_hints.HexBytes(b"ABC\x00DEF")],
            [8, NotAvailableValue()],
        ],
    )
    assert table.columns == ["PID", "Data (hex)", "Data (ASCII)"]
    assert table.rows[0] == [7, "41 42 43 00 44 45 46", "ABC.DEF"]
    assert table.rows[1] == [8, "N/A", ""]


def test_treegrid_hexbytes_columns_expand_and_keep_ascii_alignment():
    def generator():
        yield 0, (format_hints.HexBytes(bytes(range(0x30, 0x50))),)
        yield 1, (NotAvailableValue(),)

    grid = TreeGrid(
        [("Data", format_hints.HexBytes)],
        generator(),
    )
    table = TableData.from_treegrid(grid)
    assert table.columns == ["Data (hex)", "Data (ASCII)"]
    assert table.rows[0][0].splitlines() == [
        "30 31 32 33 34 35 36 37 38 39 3a 3b 3c 3d 3e 3f",
        "40 41 42 43 44 45 46 47 48 49 4a 4b 4c 4d 4e 4f",
    ]
    assert table.rows[0][1].splitlines() == [
        "0123456789:;<=>?",
        "@ABCDEFGHIJKLMNO",
    ]
    assert table.rows[1] == ["N/A", ""]

    absent_only = TableData.from_treegrid(
        TreeGrid(
            [("Data", format_hints.HexBytes)],
            iter([(0, (NotAvailableValue(),))]),
        )
    )
    assert absent_only.columns == ["Data (hex)", "Data (ASCII)"]
    assert absent_only.rows == [["N/A", ""]]


def test_forced_byte_columns_expand_without_changing_plain_bytes_columns():
    forced = TableData.from_rows(
        ["Data"],
        [[b"AB"], ["N/A"]],
        hexdump_columns={0},
    )
    assert forced.columns == ["Data (hex)", "Data (ASCII)"]
    assert forced.rows == [["41 42", "AB"], ["N/A", ""]]

    plain = TableData.from_rows(["Data"], [[b"plain text"]])
    assert plain.columns == ["Data"]
    assert plain.rows == [["plain text"]]


def test_normalization_handles_common_volatility_value_wrappers():
    assert normalize_value(None) == ""
    assert normalize_value(True) is True
    assert normalize_value(123) == 123
    assert normalize_value(format_hints.Hex(0xAB)) == "0xab"
    assert normalize_value(format_hints.Bin(5)) == "0b101"
    hex_bytes = normalize_value(format_hints.HexBytes(b"ABC"))
    assert hex_bytes.startswith("41 42 43")
    assert hex_bytes.endswith("ABC")
    assert normalize_value(b"plain text") == "plain text"
    assert normalize_value(b"\x00\xff") == "0x00ff"
    assert normalize_value(NotAvailableValue()) == "N/A"
    disassembly = normalize_value(Disassembly(b"\x90\x90", architecture="intel64"))
    assert disassembly.startswith("intel64:")


def test_hexbytes_are_rendered_with_ascii_translation():
    payload = b"ABC\x00DEF" + b"\xff" * 9
    rendered = normalize_value(format_hints.HexBytes(payload))
    assert rendered.startswith("41 42 43 00 44 45 46 ff ff ff ff ff ff ff ff ff ")
    assert rendered[48:] == "ABC.DEF........."

    multi = normalize_value(format_hints.HexBytes(bytes(range(0x30, 0x50))))
    lines = multi.splitlines()
    assert len(lines) == 2
    assert lines[0][48:] == "0123456789:;<=>?"
    assert lines[1][48:] == "@ABCDEFGHIJKLMNO"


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
    assert format_cell("line1\nline2", multiline=True) == "line1\nline2"
    assert format_cell("line1\r\nline2", multiline=True) == "line1\nline2"
    assert format_cell("bad\x00\x1b[31m") == "bad[31m"
    assert format_cell(True) == "True"
    assert format_cell(None) == ""
    assert format_cell("abcdef", max_length=5) == "abcd…"
    assert format_cell("abcdef", max_length=4) == "abc…"


def test_multiline_cell_truncation_keeps_complete_lines():
    value = "aaaaaaaaaa\nbbbbbbbbbb\ncccccccccc"
    assert (
        format_cell(value, max_length=23, multiline=True)
        == "aaaaaaaaaa\nbbbbbbbbbb…"
    )


def test_empty_table():
    table = TableData.empty()
    assert table.row_count == 0
    assert table.records() == []
    assert table.columns == []
