"""Volatility 3 service layer: discovery, parameters, execution and tables.

Only the public Python API of Volatility 3 is used. No shell commands are built
and no plugin logic is re-implemented here.
"""

from __future__ import annotations

import logging
import os
import tempfile
import threading
import traceback
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence, Type

from volatility3 import framework
import volatility3.plugins as volatility_plugins
from volatility3.framework import automagic, constants, contexts, exceptions, interfaces
from volatility3.framework import plugins as framework_plugins
from volatility3.framework.automagic import stacker
from volatility3.framework.configuration import requirements
from volatility3.framework.interfaces import configuration
from volatility3.framework.interfaces.plugins import FileHandlerInterface
from volatility3.framework.interfaces.renderers import BaseAbsentValue
from volatility3.framework.renderers import Disassembly, format_hints
from volatility3.framework.symbols.windows import pdbutil

from .plugin_catalog import PluginInfo, build_plugin_info
from .symbol_manager import configure_volatility_symbol_paths

vollog = logging.getLogger(__name__)

# Keep the original descriptor rather than a bound method so offline mode can be
# lifted for an explicit, user-requested download run and then re-armed.
_ORIGINAL_PDB_DOWNLOAD_DESCRIPTOR = pdbutil.PDBUtility.__dict__.get(
    "download_pdb_isf"
)


class ParameterError(ValueError):
    """Raised when a form value cannot be converted for a plugin requirement."""


class PluginNotFoundError(LookupError):
    """Raised when a plugin key or shortcut is not available."""


@dataclass(frozen=True)
class ParameterSpec:
    """Metadata used to render a small form and validate a plugin parameter."""

    name: str
    kind: str
    description: str
    optional: bool = True
    required: bool = False
    default: Any = None
    choices: tuple[str, ...] = ()
    element_type: str | None = None
    min_elements: int = 0
    max_elements: int = 0

    @property
    def title(self) -> str:
        return self.name


@dataclass(frozen=True)
class PluginFailure:
    """Serializable description of a failed plugin run."""

    message: str
    detail: str = ""
    needs_symbols: bool = False


@dataclass
class TableData:
    """Uniform result table: string columns and JSON-safe cell values."""

    columns: list[str]
    rows: list[list[Any]]

    @property
    def row_count(self) -> int:
        return len(self.rows)

    @classmethod
    def from_rows(
        cls,
        columns: Sequence[str],
        rows: Sequence[Sequence[Any]],
        *,
        hexdump_columns: Iterable[int] = (),
    ) -> "TableData":
        """Normalize rows and split HexBytes columns into hex/ASCII columns.

        ``hexdump_columns`` can force columns whose values are raw bytes or
        strings known to represent byte data.  Columns containing
        ``format_hints.HexBytes`` values are detected automatically.
        """

        unique_columns = _unique_columns([str(column) for column in columns])
        raw_rows = [list(row) for row in rows]
        expanded = {
            int(index)
            for index in hexdump_columns
            if 0 <= int(index) < len(unique_columns)
        }
        for index in range(len(unique_columns)):
            if index in expanded:
                continue
            if any(
                index < len(row)
                and isinstance(row[index], format_hints.HexBytes)
                for row in raw_rows
            ):
                expanded.add(index)
        if expanded:
            return _expanded_table(unique_columns, raw_rows, expanded)
        converted = [
            [normalize_value(value) for value in row] for row in raw_rows
        ]
        return cls(columns=unique_columns, rows=converted)

    @classmethod
    def from_treegrid(cls, grid: interfaces.renderers.TreeGrid) -> "TableData":
        """Populate a Volatility TreeGrid and flatten its nodes into rows."""

        columns = _unique_columns([column.name for column in grid.columns])
        raw_rows: list[list[Any]] = []

        def visitor(node: interfaces.renderers.TreeNode, accumulator: Any) -> Any:
            raw_rows.append(list(node.values))
            return accumulator

        grid.populate(visitor, None)
        expanded = {
            index
            for index, column in enumerate(grid.columns)
            if getattr(column, "type", None) is format_hints.HexBytes
        }
        for index in range(len(columns)):
            if index in expanded:
                continue
            if any(
                index < len(row)
                and isinstance(row[index], format_hints.HexBytes)
                for row in raw_rows
            ):
                expanded.add(index)
        if expanded:
            return _expanded_table(columns, raw_rows, expanded)
        rows = [
            [normalize_value(value) for value in row] for row in raw_rows
        ]
        return cls(columns=columns, rows=rows)

    @classmethod
    def empty(cls) -> "TableData":
        return cls(columns=[], rows=[])

    def records(self) -> list[dict[str, Any]]:
        """Return rows as dictionaries keyed by column name."""

        return [dict(zip(self.columns, row)) for row in self.rows]

    def filtered(self, predicate: Callable[[Sequence[Any]], bool]) -> "TableData":
        return TableData(
            columns=list(self.columns),
            rows=[row for row in self.rows if predicate(row)],
        )


def _unique_columns(columns: Sequence[str]) -> list[str]:
    result: list[str] = []
    counts: dict[str, int] = {}
    for original in columns:
        name = str(original)
        counts[name] = counts.get(name, 0) + 1
        candidate = name if counts[name] == 1 else f"{name}_{counts[name]}"
        while candidate in result:
            counts[name] += 1
            candidate = f"{name}_{counts[name]}"
        result.append(candidate)
    return result


def _hexdump_cell_parts(value: Any) -> tuple[str, str]:
    """Split one cell value from a forced/detected hexdump column."""

    try:
        if isinstance(value, (format_hints.HexBytes, bytes, bytearray, memoryview)):
            return _hexdump_parts(bytes(value))
        if isinstance(value, BaseAbsentValue):
            return normalize_value(value), ""
        return normalize_value(value), ""
    except Exception:
        try:
            return str(value), ""
        except Exception:
            return "<unprintable>", ""


def _expanded_table(
    columns: Sequence[str],
    rows: Sequence[Sequence[Any]],
    hexdump_columns: Iterable[int],
) -> TableData:
    """Replace selected columns with separate ``(hex)`` and ``(ASCII)`` columns."""

    indices = set(hexdump_columns)
    expanded_columns: list[str] = []
    for index, column in enumerate(columns):
        if index in indices:
            expanded_columns.extend((f"{column} (hex)", f"{column} (ASCII)"))
        else:
            expanded_columns.append(column)
    expanded_columns = _unique_columns(expanded_columns)

    expanded_rows: list[list[Any]] = []
    for raw_row in rows:
        expanded_row: list[Any] = []
        for index in range(len(columns)):
            value = raw_row[index] if index < len(raw_row) else None
            if index in indices:
                hex_text, ascii_text = _hexdump_cell_parts(value)
                expanded_row.extend((hex_text, ascii_text))
            else:
                expanded_row.append(normalize_value(value))
        expanded_rows.append(expanded_row)
    return TableData(columns=expanded_columns, rows=expanded_rows)


def _bytes_to_text(value: bytes) -> str:
    if not value:
        return ""
    try:
        decoded = value.decode("utf-8")
    except UnicodeDecodeError:
        return "0x" + value.hex()
    if all(character.isprintable() or character in "\r\n\t" for character in decoded):
        return decoded
    return "0x" + value.hex()


def _hexdump_parts(value: bytes, width: int = 16) -> tuple[str, str]:
    """Return aligned multi-line hex and ASCII renderings for bytes."""

    if not value:
        return "", ""
    hex_lines: list[str] = []
    ascii_lines: list[str] = []
    for offset in range(0, len(value), width):
        chunk = value[offset : offset + width]
        hex_lines.append(" ".join(f"{byte:02x}" for byte in chunk))
        ascii_lines.append(
            "".join(
                chr(byte) if 0x20 <= byte <= 0x7E else "." for byte in chunk
            )
        )
    return "\n".join(hex_lines), "\n".join(ascii_lines)


def _hexdump_text(value: bytes, width: int = 16) -> str:
    """Render bytes as the historical combined hex + ASCII text form.

    Table columns now use separate hex/ASCII columns via
    :func:`_expanded_table`; this combined form remains for value
    normalization and backward-compatible callers.
    """

    hex_text, ascii_text = _hexdump_parts(value, width)
    if not hex_text:
        return ""
    hex_width = width * 3 - 1
    return "\n".join(
        f"{hex_line:<{hex_width}} {ascii_line}"
        for hex_line, ascii_line in zip(
            hex_text.split("\n"), ascii_text.split("\n")
        )
    )


def _hex_text(value: int) -> str:
    if value < 0:
        return f"-0x{-value:x}"
    return f"0x{value:x}"


def _bin_text(value: int) -> str:
    if value < 0:
        return f"-0b{-value:b}"
    return f"0b{value:b}"


def normalize_value(value: Any) -> Any:
    """Turn a Volatility value into a JSON-safe scalar for tables and export."""

    try:
        if value is None:
            return ""
        if isinstance(value, BaseAbsentValue):
            return str(value)
        if isinstance(value, format_hints.HexBytes):
            return _hexdump_text(bytes(value))
        if isinstance(value, (bytes, bytearray, memoryview)):
            return _bytes_to_text(bytes(value))
        if isinstance(value, format_hints.Hex):
            return _hex_text(int(value))
        if isinstance(value, format_hints.Bin):
            return _bin_text(int(value))
        if isinstance(value, (datetime,)):
            return value.isoformat(sep=" ")
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float, str)):
            return value
        if isinstance(value, Disassembly):
            return f"{value.architecture}: {_bytes_to_text(bytes(value.data))}"
        return str(value)
    except Exception:
        # Forensic data occasionally contains unusual wrappers; a table cell
        # must never be allowed to abort the whole plugin run.
        try:
            return str(value)
        except Exception:
            return "<unprintable>"


def _sanitize_text(text: str, *, preserve_newlines: bool = False) -> str:
    if preserve_newlines:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    out: list[str] = []
    for character in text:
        codepoint = ord(character)
        if character == "\n" and preserve_newlines:
            out.append("\n")
        elif character in "\r\n\t":
            out.append(" ")
        elif codepoint < 32 or codepoint == 127:
            continue
        else:
            out.append(character)
    return "".join(out)


def _truncate_cell(text: str, max_length: int, *, multiline: bool) -> str:
    if max_length <= 0:
        return ""
    if max_length <= 1:
        return text[:max_length]
    if len(text) <= max_length:
        return text
    if multiline and "\n" in text:
        # Keep complete lines so a hexdump never loses the ASCII side halfway
        # through a row; details and cell copy still get the full value.
        kept: list[str] = []
        used = 0
        for line in text.split("\n"):
            candidate = used + (1 if kept else 0) + len(line)
            if candidate + 1 > max_length:
                break
            kept.append(line)
            used = candidate
        if kept:
            return "\n".join(kept) + "…"
    return text[: max_length - 1] + "…"


def format_cell(
    value: Any,
    *,
    max_length: int | None = None,
    multiline: bool = False,
) -> str:
    """Render a stored cell for a terminal without control-character injection."""

    if value is None:
        text = ""
    elif isinstance(value, bool):
        text = "True" if value else "False"
    else:
        text = str(value)
    text = _sanitize_text(text, preserve_newlines=multiline)
    if max_length is not None:
        text = _truncate_cell(text, max_length, multiline=multiline)
    return text


def parameter_initial_value(spec: ParameterSpec) -> Any:
    """Return the default shown in the generated form."""

    if spec.kind == "bool":
        return False if spec.default is None else bool(spec.default)
    if spec.kind == "choice":
        if spec.default in spec.choices:
            return spec.default
        if spec.default is None and spec.optional:
            return None
        return spec.choices[0] if spec.choices else None
    if spec.default is None:
        return ""
    if spec.kind == "list":
        if isinstance(spec.default, (list, tuple)):
            return [str(item) for item in spec.default]
        return [str(spec.default)]
    if spec.kind == "bytes":
        if isinstance(spec.default, (bytes, bytearray)):
            return bytes(spec.default).hex()
        return str(spec.default)
    return spec.default


def _parse_bool(value: Any, name: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "on"}:
            return True
        if normalized in {"0", "false", "no", "off"}:
            return False
    raise ParameterError(f"参数 {name} 需要布尔值（true/false）。")


def _parse_int(value: Any, name: str) -> int:
    if isinstance(value, bool):
        raise ParameterError(f"参数 {name} 需要整数。")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        try:
            return int(text, 0)
        except ValueError as exc:
            raise ParameterError(f"参数 {name} 需要整数（支持十进制或 0x 十六进制）。") from exc
    raise ParameterError(f"参数 {name} 需要整数。")


def _parse_float(value: Any, name: str) -> float:
    if isinstance(value, bool):
        raise ParameterError(f"参数 {name} 需要数字。")
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError as exc:
            raise ParameterError(f"参数 {name} 需要数字。") from exc
    raise ParameterError(f"参数 {name} 需要数字。")


def _parse_bytes(value: Any, name: str) -> bytes:
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    if isinstance(value, str):
        text = value.strip().lower().replace(" ", "")
        if text.startswith("0x"):
            text = text[2:]
        try:
            return bytes.fromhex(text)
        except ValueError as exc:
            raise ParameterError(f"参数 {name} 需要十六进制字节串。") from exc
    raise ParameterError(f"参数 {name} 需要十六进制字节串。")


def _parse_scalar(value: Any, type_name: str, name: str) -> Any:
    if type_name == "int":
        return _parse_int(value, name)
    if type_name == "float":
        return _parse_float(value, name)
    if type_name == "bool":
        return _parse_bool(value, name)
    if type_name == "bytes":
        return _parse_bytes(value, name)
    return str(value)


def _coerce_parameter(spec: ParameterSpec, raw: Any) -> Any:
    if raw is None:
        return None
    options = {
        "bool": _parse_bool,
        "int": _parse_int,
        "float": _parse_float,
        "bytes": _parse_bytes,
    }
    if spec.kind in options:
        return options[spec.kind](raw, spec.name)
    if spec.kind == "string":
        if isinstance(raw, (bytes, bytearray)):
            raw = bytes(raw).decode("utf-8", "replace")
        if not isinstance(raw, str):
            raw = str(raw)
        if not raw.strip():
            return None
        return raw
    if spec.kind == "choice":
        if not isinstance(raw, str):
            raw = str(raw)
        if raw not in spec.choices:
            raise ParameterError(
                f"参数 {spec.name} 必须是以下之一: {', '.join(spec.choices)}"
            )
        return raw
    if spec.kind == "list":
        type_name = spec.element_type or "str"
        if isinstance(raw, str):
            text = raw.strip()
            if not text:
                return None
            tokens = [
                token
                for token in _split_list(
                    text, allow_whitespace=type_name in {"int", "float", "bool"}
                )
                if token
            ]
        elif isinstance(raw, (list, tuple)):
            tokens = list(raw)
        else:
            tokens = [raw]
        values = [_parse_scalar(token, type_name, spec.name) for token in tokens]
        if not values:
            return None
        if spec.min_elements and len(values) < spec.min_elements:
            raise ParameterError(
                f"参数 {spec.name} 至少需要 {spec.min_elements} 个值。"
            )
        if spec.max_elements and len(values) > spec.max_elements:
            raise ParameterError(
                f"参数 {spec.name} 最多允许 {spec.max_elements} 个值。"
            )
        return values
    raise ParameterError(f"不支持的参数类型: {spec.kind}")


def _split_list(text: str, *, allow_whitespace: bool = False) -> list[str]:
    for separator in (";", "\n"):
        text = text.replace(separator, ",")
    tokens = [token.strip() for token in text.split(",") if token.strip()]
    if not allow_whitespace:
        return tokens
    expanded: list[str] = []
    for token in tokens:
        expanded.extend(part for part in token.split() if part)
    return expanded


def parse_form_values(
    specs: Sequence[ParameterSpec], raw_values: Mapping[str, Any]
) -> dict[str, Any]:
    """Validate form data and return typed plugin configuration values.

    Omitted optional values are not placed in the returned mapping, allowing
    Volatility's own requirement defaults to apply.
    """

    parsed: dict[str, Any] = {}
    for spec in specs:
        if spec.name not in raw_values:
            if spec.required:
                raise ParameterError(f"参数 {spec.name} 为必填项。")
            continue
        raw = raw_values.get(spec.name)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            if spec.required:
                raise ParameterError(f"参数 {spec.name} 为必填项。")
            continue
        value = _coerce_parameter(spec, raw)
        if value is None:
            if spec.required:
                raise ParameterError(f"参数 {spec.name} 为必填项。")
            continue
        parsed[spec.name] = value
    return parsed


def _spec_from_requirement(requirement: Any) -> ParameterSpec | None:
    name = getattr(requirement, "name", None)
    if not name:
        return None
    description = getattr(requirement, "description", None) or name
    default = getattr(requirement, "default", None)
    optional = bool(getattr(requirement, "optional", True))
    required = (not optional) and default is None

    if isinstance(requirement, requirements.ChoiceRequirement):
        return ParameterSpec(
            name=name,
            kind="choice",
            description=description,
            optional=optional,
            required=required,
            default=default,
            choices=tuple(str(choice) for choice in requirement.choices),
        )
    if isinstance(requirement, requirements.ListRequirement):
        element_type = getattr(requirement.element_type, "__name__", "str")
        min_elements = int(getattr(requirement, "min_elements", 0) or 0)
        max_elements = int(getattr(requirement, "max_elements", 0) or 0)
        return ParameterSpec(
            name=name,
            kind="list",
            description=description,
            optional=optional,
            required=required or (min_elements > 0 and default is None),
            default=default,
            element_type=element_type,
            min_elements=min_elements,
            max_elements=max_elements,
        )
    if isinstance(requirement, (requirements.BooleanRequirement, requirements.IntRequirement,
                                requirements.StringRequirement, requirements.BytesRequirement,
                                interfaces.configuration.SimpleTypeRequirement)):
        if isinstance(requirement, requirements.BooleanRequirement):
            kind = "bool"
        elif isinstance(requirement, requirements.IntRequirement):
            kind = "int"
        elif isinstance(requirement, requirements.StringRequirement):
            kind = "string"
        elif isinstance(requirement, requirements.BytesRequirement):
            kind = "bytes"
        else:
            instance_type = getattr(requirement, "instance_type", bool)
            kind = {
                bool: "bool",
                int: "int",
                float: "float",
                bytes: "bytes",
                str: "string",
            }.get(instance_type)
            if kind is None:
                return None
        return ParameterSpec(
            name=name,
            kind=kind,
            description=description,
            optional=optional,
            required=required,
            default=default,
        )
    return None


def parameter_specs_from_requirements(
    plugin_requirements: Iterable[Any],
) -> list[ParameterSpec]:
    """Extract user-facing top-level simple requirements for a generated form."""

    specs: list[ParameterSpec] = []
    seen: set[str] = set()
    for requirement in plugin_requirements:
        spec = _spec_from_requirement(requirement)
        if spec is None or spec.name in seen:
            continue
        seen.add(spec.name)
        specs.append(spec)
    return specs


def _disabled_pdb_download(cls: Any, *args: Any, **kwargs: Any) -> None:
    vollog.warning(
        "自动 PDB 下载已被 vol3-tui 禁用；仅使用本地 ISF。请按缺失提示放置符号表。"
    )
    return None


class VolatilityService:
    """Class-level plugin registry plus one-shot plugin execution."""

    _registry_lock = threading.RLock()
    _loaded = False
    _plugin_classes: dict[str, Type[Any]] = {}
    _plugin_infos: list[PluginInfo] = []
    _load_failures: list[str] = []
    _network_mode: bool | None = None

    @classmethod
    def enforce_offline(cls, *, allow_download: bool = False) -> None:
        """Configure Volatility symbol networking for this process.

        Offline is the default and remains in force unless the user explicitly
        requests a download run (CLI flag or persisted opt-in configuration).
        In download mode Volatility's original PDB download entry point is
        restored; Linux/macOS auto-download is not provided by upstream.
        """

        constants.PARALLELISM = constants.Parallelism.Off
        constants.REMOTE_ISF_URL = None
        if allow_download:
            constants.OFFLINE = False
            if _ORIGINAL_PDB_DOWNLOAD_DESCRIPTOR is not None:
                pdbutil.PDBUtility.download_pdb_isf = _ORIGINAL_PDB_DOWNLOAD_DESCRIPTOR  # type: ignore[method-assign]
            if cls._network_mode is not True:
                vollog.warning(
                    "已显式允许符号联网下载（Volatility 的自动下载主要支持 Windows PDB；"
                    "Linux/macOS ISF 仍需本地匹配文件）。"
                )
            cls._network_mode = True
            return

        constants.OFFLINE = True
        # Volatility falls back to Microsoft's symbol server inside
        # PDBUtility.load_windows_symbol_table when no local ISF matches.
        # Replace that entry point rather than modifying framework source.
        pdbutil.PDBUtility.download_pdb_isf = classmethod(  # type: ignore[method-assign]
            _disabled_pdb_download
        )
        cls._network_mode = False

    @classmethod
    def load_plugins(cls) -> dict[str, Type[Any]]:
        with cls._registry_lock:
            if not cls._loaded:
                # Respect an already-chosen per-run network mode; default to
                # offline only when no mode has been set yet.
                if cls._network_mode is None:
                    cls.enforce_offline()
                failures = framework.import_files(volatility_plugins, True)
                plugin_classes = dict(framework.list_plugins())
                infos = [
                    build_plugin_info(key, plugin_classes[key])
                    for key in sorted(plugin_classes)
                ]
                cls._plugin_classes = plugin_classes
                cls._plugin_infos = infos
                cls._load_failures = list(failures)
                cls._loaded = True
            return dict(cls._plugin_classes)

    @classmethod
    def plugin_infos(cls) -> list[PluginInfo]:
        cls.load_plugins()
        return list(cls._plugin_infos)

    @classmethod
    def load_failures(cls) -> list[str]:
        cls.load_plugins()
        return list(cls._load_failures)

    @classmethod
    def resolve_plugin(cls, plugin_name: str) -> Type[Any]:
        plugin_classes = cls.load_plugins()
        if plugin_name in plugin_classes:
            return plugin_classes[plugin_name]
        wanted = plugin_name.strip()
        matches = []
        for key, plugin_class in plugin_classes.items():
            module = getattr(plugin_class, "__module__", "")
            shortcut = module.removeprefix("volatility3.plugins.")
            if key == wanted or shortcut == wanted or key.casefold() == wanted.casefold():
                matches.append((key, plugin_class))
        if len(matches) == 1:
            return matches[0][1]
        if len(matches) > 1:
            keys = ", ".join(key for key, _ in matches)
            raise PluginNotFoundError(f"插件名 {plugin_name} 不唯一，请使用完整名称: {keys}")
        raise PluginNotFoundError(f"未找到插件: {plugin_name}")

    @classmethod
    def parameter_specs(cls, plugin_name: str) -> list[ParameterSpec]:
        plugin_class = cls.resolve_plugin(plugin_name)
        try:
            declared = plugin_class.get_requirements()
        except Exception as exc:
            raise ParameterError(f"无法读取插件参数: {exc}") from exc
        return parameter_specs_from_requirements(declared)

    @classmethod
    def parse_parameters(
        cls, plugin_name: str, raw_values: Mapping[str, Any]
    ) -> tuple[list[ParameterSpec], dict[str, Any]]:
        specs = cls.parameter_specs(plugin_name)
        return specs, parse_form_values(specs, raw_values)

    @classmethod
    def configure_symbols(cls, symbol_dirs: Iterable[str]) -> list[str]:
        return configure_volatility_symbol_paths(symbol_dirs)

    @staticmethod
    def _configure_offline_file_handler(output_dir: str | os.PathLike[str]) -> Type[FileHandlerInterface]:
        target_dir = Path(output_dir).expanduser()
        target_dir.mkdir(parents=True, exist_ok=True)
        target_dir = target_dir.absolute()

        class OfflineTuiFileHandler(FileHandlerInterface):
            """Write plugin artifacts under the export directory, never the image directory."""

            def __init__(self, filename: str) -> None:
                safe_name = self.sanitize_filename(
                    os.path.basename(str(filename))
                ) or "plugin-output.bin"
                self._target_dir = target_dir
                self._temporary = ""
                fd, self._temporary = tempfile.mkstemp(
                    prefix=".vol3-tui-", suffix=".part", dir=str(target_dir)
                )
                self._file = os.fdopen(fd, "w+b")
                FileHandlerInterface.__init__(self, safe_name)
                for item in dir(self._file):
                    if item.startswith("_") or item in ("closed", "close", "mode", "name"):
                        continue
                    try:
                        setattr(self, item, getattr(self._file, item))
                    except (AttributeError, TypeError):
                        pass

            def __getattr__(self, item: str) -> Any:
                try:
                    file_object = object.__getattribute__(self, "_file")
                except AttributeError:
                    raise AttributeError(item) from None
                return getattr(file_object, item)

            @property
            def closed(self) -> bool:
                return getattr(self, "_file", None) is not None and self._file.closed

            @property
            def mode(self) -> str:
                return getattr(self._file, "mode", "w+b")

            @property
            def name(self) -> str:
                return getattr(self._file, "name", self._temporary)

            def _final_path(self) -> Path:
                filename = self.sanitize_filename(self.preferred_filename) or "plugin-output.bin"
                stem, suffix = os.path.splitext(filename)
                candidate = self._target_dir / filename
                counter = 1
                while candidate.exists():
                    candidate = self._target_dir / f"{stem}-{counter}{suffix}"
                    counter += 1
                return candidate

            def close(self) -> None:
                if self.closed:
                    return None
                output_path = self._final_path()
                self.preferred_filename = output_path.name
                self._file.flush()
                self._file.close()
                try:
                    os.replace(self._temporary, output_path)
                except OSError:
                    try:
                        os.unlink(self._temporary)
                    except OSError:
                        pass
                    raise
                vollog.info("Saved plugin file: %s", output_path)
                return None

        return OfflineTuiFileHandler

    @classmethod
    def run_plugin(
        cls,
        plugin_name: str,
        parameters: Mapping[str, Any],
        image_path: Path | str,
        *,
        progress_callback: Callable[[float, str], None] | None = None,
        output_dir: Path | str | None = None,
        symbol_dirs: Iterable[str] = (),
        download_symbols: bool = False,
    ) -> TableData:
        """Construct and run a plugin through the Volatility Python API."""

        cls.enforce_offline(allow_download=download_symbols)
        cls.configure_symbols(symbol_dirs)
        plugin_class = cls.resolve_plugin(plugin_name)
        specs = cls.parameter_specs(plugin_name)
        parsed = parse_form_values(specs, parameters)

        context = contexts.Context()
        location = requirements.URIRequirement.location_from_file(str(Path(image_path)))
        context.config["automagic.LayerStacker.single_location"] = location
        base_config_path = "plugins"
        for name, value in parsed.items():
            path = configuration.path_join(
                base_config_path, plugin_class.__name__, name
            )
            context.config[path] = value

        available_automagics = automagic.available(context)
        selected_automagics = automagic.choose_automagic(
            available_automagics, plugin_class
        )
        context.config["automagic.LayerStacker.stackers"] = stacker.choose_os_stackers(
            plugin_class
        )
        open_method = (
            cls._configure_offline_file_handler(output_dir)
            if output_dir is not None
            else None
        )
        constructed = framework_plugins.construct_plugin(
            context,
            selected_automagics,
            plugin_class,
            base_config_path,
            progress_callback,
            open_method,
        )
        treegrid = constructed.run()
        return TableData.from_treegrid(treegrid)


def describe_exception(exc: BaseException) -> PluginFailure:
    """Convert any plugin exception into a concise, serializable failure."""

    needs_symbols = False
    if isinstance(exc, exceptions.UnsatisfiedException):
        lines = ["插件需求未满足:"]
        for path, requirement in exc.unsatisfied.items():
            description = getattr(requirement, "description", None) or type(requirement).__name__
            lines.append(f"  - {path}: {description}")
            if isinstance(requirement, requirements.SymbolTableRequirement) or "symbol" in path.lower():
                needs_symbols = True
        message = "\n".join(lines)
    elif isinstance(exc, exceptions.OfflineException):
        message = f"Volatility 处于离线模式，访问网络资源被拒绝: {exc}"
        needs_symbols = True
    elif isinstance(exc, exceptions.SymbolError):
        message = f"符号查找失败: {exc}"
        needs_symbols = True
    else:
        text = str(exc).strip() or type(exc).__name__
        message = f"{type(exc).__name__}: {text}"
    lowered = message.casefold()
    if any(token in lowered for token in ("symbol", "isf", "pdb")):
        needs_symbols = True
    if isinstance(
        exc,
        (
            exceptions.UnsatisfiedException,
            exceptions.OfflineException,
            exceptions.SymbolError,
        ),
    ):
        # These are expected user-actionable outcomes; the requirement list or
        # offline message plus the symbol hint is more useful than a traceback.
        detail = ""
    else:
        detail = "".join(
            traceback.format_exception(type(exc), exc, exc.__traceback__)
        )
    return PluginFailure(message=message, detail=detail, needs_symbols=needs_symbols)
