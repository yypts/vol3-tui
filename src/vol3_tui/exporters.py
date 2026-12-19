"""Atomic CSV and JSON export helpers."""

from __future__ import annotations

import csv
import json
import os
import re
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping, TextIO

from .volatility_service import TableData


class ExportError(Exception):
    """Raised when an export path or write cannot be handled safely."""


class ExportCancelled(ExportError):
    """Raised when the user cancels an in-progress export."""


ProgressCallback = Callable[[int, int], None]


def _check_cancelled(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise ExportCancelled("导出已取消；未写入目标文件。")


def _notify_progress(
    progress: ProgressCallback | None, completed: int, total: int
) -> None:
    if progress is not None:
        progress(completed, total)


def safe_file_stem(value: str, fallback: str = "results") -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", value or "").strip("._-")
    return stem[:80] or fallback


def suggest_export_path(
    export_dir: Path | str,
    plugin_name: str,
    format_name: str,
    *,
    when: datetime | None = None,
    filtered: bool = False,
) -> Path:
    """Create a non-existing default path in the configured export directory."""

    fmt = format_name.lower().lstrip(".")
    if fmt not in {"csv", "json"}:
        raise ValueError("导出格式必须是 csv 或 json。")
    directory = Path(export_dir).expanduser()
    timestamp = when or datetime.now()
    stem = f"{safe_file_stem(plugin_name)}_{timestamp:%Y%m%d_%H%M%S}"
    if filtered:
        stem += "_filtered"
    candidate = directory / f"{stem}.{fmt}"
    counter = 1
    while candidate.exists():
        candidate = directory / f"{stem}_{counter}.{fmt}"
        counter += 1
    return candidate


def _csv_value(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "True" if value else "False"
    return value


def _atomic_write(
    path: Path | str,
    overwrite: bool,
    writer: Callable[[TextIO], None],
    *,
    newline: str = "",
) -> Path:
    target = Path(path).expanduser().absolute()
    if target.exists():
        if target.is_dir():
            raise ExportError(f"导出路径是一个目录: {target}")
        if not overwrite:
            raise ExportError(
                f"文件已存在，未覆盖: {target}\n请选择新文件名，或在导出界面确认覆盖。"
            )
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ExportError(f"无法创建导出目录 {target.parent}: {exc}") from exc

    temporary: str | None = None
    try:
        fd, temporary = tempfile.mkstemp(
            prefix=f".{target.name}.",
            suffix=".tmp",
            dir=str(target.parent),
        )
        with os.fdopen(fd, "w", encoding="utf-8", newline=newline) as handle:
            writer(handle)
            handle.flush()
            os.fsync(handle.fileno())
        if target.exists() and not overwrite:
            raise ExportError(
                f"文件在导出完成前出现，未覆盖: {target}\n请选择新文件名，或在导出界面确认覆盖。"
            )
        os.replace(temporary, target)
        temporary = None
    except ExportError:
        raise
    except OSError as exc:
        raise ExportError(f"无法写入导出文件 {target}: {exc}") from exc
    finally:
        if temporary:
            try:
                os.unlink(temporary)
            except OSError:
                pass
    return target


def export_csv(
    table: TableData,
    path: Path | str,
    *,
    overwrite: bool = False,
    progress: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> Path:
    """Write *table* as UTF-8 CSV with a header row, refusing overwrite by default.

    ``progress`` receives ``(completed_rows, total_rows)`` as rows are written.
    ``cancel_event`` is checked before rows and before the atomic replace.
    """

    total = len(table.rows)
    _check_cancelled(cancel_event)

    def writer(handle: TextIO) -> None:
        csv_writer = csv.writer(handle, lineterminator="\n")
        csv_writer.writerow(table.columns)
        _notify_progress(progress, 0, total)
        for index, row in enumerate(table.rows, start=1):
            _check_cancelled(cancel_event)
            csv_writer.writerow(_csv_value(value) for value in row)
            _notify_progress(progress, index, total)
        _check_cancelled(cancel_event)

    return _atomic_write(path, overwrite, writer)


def _indent_json(text: str, prefix: str) -> str:
    return text.replace("\n", "\n" + prefix)


def export_json(
    table: TableData,
    path: Path | str,
    *,
    overwrite: bool = False,
    metadata: Mapping[str, Any] | None = None,
    progress: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> Path:
    """Write a structured JSON table, streaming rows so it can report progress.

    ``progress`` receives ``(completed_rows, total_rows)`` as rows are written.
    ``cancel_event`` is checked before rows and before the atomic replace.
    """

    columns = list(table.columns)
    total = len(table.rows)
    _check_cancelled(cancel_event)

    def writer(handle: TextIO) -> None:
        try:
            handle.write("{\n")
            handle.write('  "format": "vol3-tui-table-v1",\n')
            handle.write('  "metadata": ')
            metadata_text = json.dumps(
                dict(metadata or {}), ensure_ascii=False, indent=2, default=str
            )
            handle.write(_indent_json(metadata_text, "  "))
            handle.write(",\n  \"columns\": ")
            handle.write(
                json.dumps(columns, ensure_ascii=False, default=str)
            )
            handle.write(f',\n  "row_count": {total},\n  "rows": [')
            _notify_progress(progress, 0, total)
            for index, row in enumerate(table.rows, start=1):
                _check_cancelled(cancel_event)
                record = dict(zip(columns, row))
                record_text = json.dumps(
                    record, ensure_ascii=False, indent=2, default=str
                )
                handle.write("" if index == 1 else ",")
                handle.write("\n    " + _indent_json(record_text, "    "))
                _notify_progress(progress, index, total)
            if total:
                handle.write("\n  ")
            handle.write("]\n}\n")
            _check_cancelled(cancel_event)
        except (TypeError, ValueError) as exc:
            raise ExportError(f"结果无法序列化为 JSON: {exc}") from exc

    return _atomic_write(path, overwrite, writer)


def export_table(
    table: TableData,
    path: Path | str,
    format_name: str,
    *,
    overwrite: bool = False,
    metadata: Mapping[str, Any] | None = None,
    progress: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> Path:
    """Dispatch by format name."""

    fmt = format_name.lower().lstrip(".")
    if fmt == "csv":
        return export_csv(
            table,
            path,
            overwrite=overwrite,
            progress=progress,
            cancel_event=cancel_event,
        )
    if fmt == "json":
        return export_json(
            table,
            path,
            overwrite=overwrite,
            metadata=metadata,
            progress=progress,
            cancel_event=cancel_event,
        )
    raise ExportError(f"不支持的导出格式: {format_name}")
