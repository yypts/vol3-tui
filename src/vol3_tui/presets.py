"""Persistent named parameter presets stored next to the configuration file."""

from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Mapping

PRESET_VERSION = 1
MAX_PRESET_NAME_LENGTH = 80
DEFAULT_PRESET_FILENAME = "presets.json"


class PresetError(Exception):
    """Raised when preset data or a preset file cannot be used safely."""


def normalize_preset_name(name: Any) -> str:
    """Return a trimmed single-line preset name or raise PresetError."""

    if not isinstance(name, str):
        name = str(name)
    if any(ord(character) < 32 or ord(character) == 127 for character in name):
        raise PresetError("预设名称不能包含换行或控制字符。")
    value = " ".join(name.split())
    if not value:
        raise PresetError("预设名称不能为空。")
    if len(value) > MAX_PRESET_NAME_LENGTH:
        raise PresetError(
            f"预设名称过长（最多 {MAX_PRESET_NAME_LENGTH} 个字符）。"
        )
    return value


def _normalize_values(values: Any) -> dict[str, Any]:
    if not isinstance(values, Mapping):
        raise PresetError("预设内容必须是一个对象。")
    normalized: dict[str, Any] = {}
    for raw_name, raw_value in values.items():
        if not isinstance(raw_name, str) or not raw_name:
            raise PresetError("预设参数名必须是非空字符串。")
        normalized[raw_name] = copy.deepcopy(raw_value)
    try:
        json.dumps(normalized, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise PresetError(f"预设内容无法保存为 JSON: {exc}") from exc
    return normalized


def _empty_data() -> dict[str, Any]:
    return {"version": PRESET_VERSION, "presets": {}}


def _validate_data(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise PresetError("预设文件顶层必须是一个对象。")
    version = payload.get("version", PRESET_VERSION)
    if version != PRESET_VERSION:
        raise PresetError(f"不支持的预设文件版本: {version!r}")
    raw_scopes = payload.get("presets", {})
    if not isinstance(raw_scopes, dict):
        raise PresetError("预设文件中的 presets 必须是一个对象。")

    scopes: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
    for raw_scope, raw_plugins in raw_scopes.items():
        if not isinstance(raw_scope, str) or not raw_scope:
            raise PresetError("预设文件中的引擎名必须是非空字符串。")
        if not isinstance(raw_plugins, dict):
            raise PresetError(f"预设文件中的 {raw_scope} 必须是一个对象。")
        plugins: dict[str, dict[str, dict[str, Any]]] = {}
        for raw_plugin, raw_entries in raw_plugins.items():
            if not isinstance(raw_plugin, str) or not raw_plugin:
                raise PresetError("预设文件中的插件名必须是非空字符串。")
            if not isinstance(raw_entries, dict):
                raise PresetError(
                    f"预设文件中的 {raw_scope}/{raw_plugin} 必须是一个对象。"
                )
            entries: dict[str, dict[str, Any]] = {}
            for raw_entry_name, raw_values in raw_entries.items():
                if not isinstance(raw_entry_name, str):
                    raise PresetError("预设名称必须是字符串。")
                name = normalize_preset_name(raw_entry_name)
                entries[name] = _normalize_values(raw_values)
            plugins[raw_plugin] = entries
        scopes[raw_scope] = plugins
    return {"version": PRESET_VERSION, "presets": scopes}


class PresetStore:
    """Small JSON store for named per-plugin parameter mappings.

    The file is loaded on construction and replaced atomically on every write.
    A malformed file raises PresetError instead of being silently overwritten.
    """

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path).expanduser()
        self._data = _empty_data()
        self._load()

    def _load(self) -> None:
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except FileNotFoundError:
            return
        except json.JSONDecodeError as exc:
            raise PresetError(f"无法解析预设文件 {self.path}: {exc}") from exc
        except (OSError, ValueError) as exc:
            raise PresetError(f"无法读取预设文件 {self.path}: {exc}") from exc
        self._data = _validate_data(payload)

    def reload(self) -> None:
        self._data = _empty_data()
        self._load()

    def names(self, scope: str, plugin_key: str) -> list[str]:
        entries = self._data["presets"].get(scope, {}).get(plugin_key, {})
        return sorted(entries, key=lambda name: name.casefold())

    def load(
        self, scope: str, plugin_key: str, name: str
    ) -> dict[str, Any] | None:
        entries = self._data["presets"].get(scope, {}).get(plugin_key, {})
        value = entries.get(name)
        if value is None:
            return None
        return copy.deepcopy(value)

    def save(
        self,
        scope: str,
        plugin_key: str,
        name: str,
        values: Mapping[str, Any],
    ) -> str:
        normalized_name = normalize_preset_name(name)
        normalized_values = _normalize_values(values)
        updated = copy.deepcopy(self._data)
        updated["presets"].setdefault(scope, {}).setdefault(
            plugin_key, {}
        )[normalized_name] = normalized_values
        self._write(updated)
        self._data = updated
        return normalized_name

    def delete(self, scope: str, plugin_key: str, name: str) -> bool:
        updated = copy.deepcopy(self._data)
        try:
            entries = updated["presets"][scope][plugin_key]
        except KeyError:
            return False
        if name not in entries:
            return False
        del entries[name]
        if not entries:
            del updated["presets"][scope][plugin_key]
        if not updated["presets"][scope]:
            del updated["presets"][scope]
        self._write(updated)
        self._data = updated
        return True

    def _write(self, data: Mapping[str, Any]) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            file_descriptor, temporary = tempfile.mkstemp(
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                dir=str(self.path.parent),
            )
            try:
                with os.fdopen(file_descriptor, "w", encoding="utf-8") as handle:
                    json.dump(
                        data,
                        handle,
                        ensure_ascii=False,
                        indent=2,
                        allow_nan=False,
                    )
                    handle.write("\n")
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary, self.path)
            except BaseException:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass
                raise
        except (OSError, TypeError, ValueError) as exc:
            raise PresetError(f"无法写入预设文件 {self.path}: {exc}") from exc
