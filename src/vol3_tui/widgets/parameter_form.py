"""Generated plugin parameter form."""

from __future__ import annotations

from typing import Any, Sequence

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, Select, Static, Switch

from ..plugin_catalog import PluginInfo
from ..presets import PresetError, PresetStore
from ..volatility_service import (
    ParameterError,
    ParameterSpec,
    parameter_initial_value,
    parse_form_values,
)


class ParameterFormScreen(ModalScreen[dict[str, Any] | None]):
    """Modal form generated from ParameterSpec items."""

    BINDINGS = [
        Binding("escape", "cancel_form", "取消", show=False),
    ]

    def __init__(
        self,
        plugin: PluginInfo | None,
        specs: Sequence[ParameterSpec],
        *,
        title: str | None = None,
        subtitle: str | None = None,
        empty_text: str = "该插件没有可配置的简单参数，直接运行即可。",
        preset_store: PresetStore | None = None,
        preset_scope: str = "",
    ) -> None:
        super().__init__()
        self.plugin = plugin
        self.specs = list(specs)
        self._custom_title = title
        self._custom_subtitle = subtitle
        self._empty_text = empty_text
        self.preset_store = preset_store
        self.preset_scope = preset_scope
        self._delete_armed: str | None = None
        self._fields: list[tuple[ParameterSpec, str]] = []
        self._first_focus_id: str | None = None

    @staticmethod
    def _initial_text(spec: ParameterSpec) -> str:
        value = parameter_initial_value(spec)
        if isinstance(value, (list, tuple)):
            return ", ".join(str(item) for item in value)
        if value is None:
            return ""
        return str(value)

    def _heading(self) -> str:
        if self._custom_title is not None:
            return self._custom_title
        if self.plugin is not None:
            return f"{self.plugin.shortcut} · 参数"
        return "参数"

    def _subtitle(self) -> str:
        if self._custom_subtitle is not None:
            return self._custom_subtitle
        return self.plugin.description if self.plugin is not None else ""

    def compose(self) -> ComposeResult:
        with Vertical(id="form-dialog"):
            yield Static(
                Text(self._heading(), style="bold"),
                classes="dialog-title",
            )
            yield Static(
                Text(self._subtitle()),
                classes="dialog-subtitle",
            )
            with VerticalScroll(id="form-scroll"):
                if not self.specs:
                    yield Static(
                        Text(self._empty_text),
                        classes="param-help",
                    )
                if self._presets_enabled():
                    with Vertical(classes="param-block", id="preset-box"):
                        yield Label(
                            Text("参数预设", style="bold"),
                            classes="param-label",
                        )
                        yield Static(
                            Text(
                                "按当前引擎和插件保存；写入配置目录的 presets.json。"
                            ),
                            classes="param-help",
                        )
                        yield Select(
                            self._preset_options(),
                            allow_blank=False,
                            value="",
                            id="preset-select",
                        )
                        with Horizontal(classes="preset-row"):
                            yield Button("加载", id="preset-load")
                            yield Button("删除", id="preset-delete")
                        yield Input(
                            placeholder="新预设名称",
                            id="preset-name",
                        )
                        with Horizontal(classes="preset-row"):
                            yield Button(
                                "保存当前参数", id="preset-save", variant="primary"
                            )
                        yield Static(
                            "", id="preset-message", classes="preset-message",
                            markup=False,
                        )
                for index, spec in enumerate(self.specs):
                    widget_id = f"param-widget-{index}"
                    self._fields.append((spec, widget_id))
                    if self._first_focus_id is None:
                        self._first_focus_id = widget_id
                    with Vertical(classes="param-block"):
                        badge = "必填" if spec.required else "可选"
                        title = Text(f"{spec.name}  [{badge}]", style="bold")
                        title.append(f"  {spec.kind}", style="dim")
                        yield Label(title, classes="param-label")
                        if spec.description and spec.description != spec.name:
                            yield Static(
                                Text(spec.description),
                                classes="param-help",
                            )
                        if spec.kind == "bool":
                            initial = bool(parameter_initial_value(spec))
                            yield Switch(value=initial, id=widget_id)
                        elif spec.kind == "choice":
                            options = [
                                (choice, choice) for choice in spec.choices
                            ]
                            initial = parameter_initial_value(spec)
                            allow_blank = spec.optional
                            if initial is None:
                                yield Select(
                                    options,
                                    allow_blank=True,
                                    value=Select.BLANK,
                                    id=widget_id,
                                )
                            else:
                                yield Select(
                                    options,
                                    allow_blank=allow_blank,
                                    value=initial,
                                    id=widget_id,
                                )
                        else:
                            if spec.required:
                                placeholder = "必填"
                            else:
                                placeholder = "留空表示不设置"
                            if spec.kind == "list":
                                placeholder = "逗号分隔；必填" if spec.required else "逗号分隔；留空表示不设置"
                            elif spec.kind == "int":
                                placeholder = (
                                    "整数（支持 0x 十六进制）；必填"
                                    if spec.required
                                    else "留空使用插件默认值"
                                )
                            elif spec.kind == "float":
                                placeholder = "数字；必填" if spec.required else "留空使用插件默认值"
                            elif spec.kind == "bytes":
                                placeholder = (
                                    "十六进制字节串，例如 0x4142；必填"
                                    if spec.required
                                    else "十六进制字节串，例如 0x4142；留空表示不设置"
                                )
                            yield Input(
                                value=self._initial_text(spec),
                                placeholder=placeholder,
                                id=widget_id,
                            )
            yield Static("", id="form-error", classes="form-error", markup=False)
            with Horizontal(classes="dialog-actions"):
                yield Button("运行", id="form-submit", variant="primary")
                yield Button("取消", id="form-cancel")

    def on_mount(self) -> None:
        self.call_after_refresh(self._focus_initial)

    def _focus_initial(self) -> None:
        field_id = self._first_focus_id or "form-submit"
        try:
            self.query_one(f"#{field_id}").focus()
        except Exception:
            try:
                self.query_one("#form-submit", Button).focus()
            except Exception:
                pass

    def _presets_enabled(self) -> bool:
        return (
            self.preset_store is not None
            and self.plugin is not None
            and bool(self.preset_scope)
            and bool(self.specs)
        )

    def _preset_options(self) -> list[tuple[str, str]]:
        names: list[str] = []
        if self._presets_enabled():
            assert self.preset_store is not None
            assert self.plugin is not None
            names = self.preset_store.names(
                self.preset_scope, self.plugin.key
            )
        return [("（无预设）", "")] + [(name, name) for name in names]

    def _show_preset_message(self, message: str, *, ok: bool = False) -> None:
        style = "green" if ok else "red"
        self.query_one("#preset-message", Static).update(
            Text(message, style=style)
        )

    def _refresh_preset_options(self, selected: str = "") -> None:
        select = self.query_one("#preset-select", Select)
        select.set_options(self._preset_options())
        select.value = selected if selected else ""

    @staticmethod
    def _preset_input_text(spec: ParameterSpec, value: Any) -> str:
        if spec.kind == "bytes" and isinstance(value, (bytes, bytearray)):
            return bytes(value).hex()
        if spec.kind == "list" and isinstance(value, (list, tuple)):
            parts = [
                bytes(item).hex()
                if isinstance(item, (bytes, bytearray))
                else str(item)
                for item in value
            ]
            return ", ".join(parts)
        return str(value)

    def _apply_preset(self, parsed: dict[str, Any]) -> None:
        for spec, widget_id in self._fields:
            widget = self.query_one(f"#{widget_id}")
            present = spec.name in parsed
            value = parsed.get(spec.name)
            if isinstance(widget, Switch):
                widget.value = (
                    bool(value)
                    if present
                    else bool(parameter_initial_value(spec))
                )
            elif isinstance(widget, Select):
                if present:
                    widget.value = value
                else:
                    initial = parameter_initial_value(spec)
                    widget.value = (
                        Select.BLANK if initial is None else initial
                    )
            elif isinstance(widget, Input):
                widget.value = (
                    self._preset_input_text(spec, value)
                    if present
                    else self._initial_text(spec)
                )

    @on(Button.Pressed, "#preset-load")
    def _handle_preset_load(self, event: Button.Pressed) -> None:
        if not self._presets_enabled():
            return
        assert self.preset_store is not None
        assert self.plugin is not None
        selected = self.query_one("#preset-select", Select).value
        if not isinstance(selected, str) or not selected:
            self._show_preset_message("请先选择一个预设。")
            return
        try:
            values = self.preset_store.load(
                self.preset_scope, self.plugin.key, selected
            )
        except Exception as exc:
            self._show_preset_message(f"读取预设失败: {exc}")
            return
        if values is None:
            self._refresh_preset_options()
            self._show_preset_message("预设不存在或已被删除。")
            return
        try:
            parsed = parse_form_values(self.specs, values)
        except ParameterError as exc:
            self._show_preset_message(f"预设无法应用: {exc}")
            return
        self._apply_preset(parsed)
        self._delete_armed = None
        self.query_one("#form-error", Static).update("")
        self._show_preset_message(f"已加载预设: {selected}", ok=True)

    @on(Button.Pressed, "#preset-save")
    def _handle_preset_save(self, event: Button.Pressed) -> None:
        if not self._presets_enabled():
            return
        assert self.preset_store is not None
        assert self.plugin is not None
        raw = self._collect_raw()
        try:
            parse_form_values(self.specs, raw)
        except ParameterError as exc:
            self._show_preset_message(f"无法保存预设: {exc}")
            return
        name = self.query_one("#preset-name", Input).value
        try:
            saved_name = self.preset_store.save(
                self.preset_scope, self.plugin.key, name, raw
            )
        except (PresetError, OSError) as exc:
            self._show_preset_message(str(exc))
            return
        self._delete_armed = None
        self._refresh_preset_options(selected=saved_name)
        self.query_one("#preset-name", Input).value = ""
        self._show_preset_message(f"已保存预设: {saved_name}", ok=True)

    @on(Select.Changed, "#preset-select")
    def _preset_selection_changed(self, event: Select.Changed) -> None:
        self._delete_armed = None

    @on(Button.Pressed, "#preset-delete")
    def _handle_preset_delete(self, event: Button.Pressed) -> None:
        if not self._presets_enabled():
            return
        assert self.preset_store is not None
        assert self.plugin is not None
        selected = self.query_one("#preset-select", Select).value
        if not isinstance(selected, str) or not selected:
            self._show_preset_message("请先选择一个预设。")
            return
        if self._delete_armed != selected:
            self._delete_armed = selected
            self._show_preset_message(
                f"再次点击“删除”确认删除预设: {selected}"
            )
            return
        self._delete_armed = None
        try:
            deleted = self.preset_store.delete(
                self.preset_scope, self.plugin.key, selected
            )
        except (PresetError, OSError) as exc:
            self._show_preset_message(str(exc))
            return
        if not deleted:
            self._refresh_preset_options()
            self._show_preset_message("预设不存在或已被删除。")
            return
        self._refresh_preset_options()
        self._show_preset_message(f"已删除预设: {selected}", ok=True)

    def _collect_raw(self) -> dict[str, Any]:
        raw: dict[str, Any] = {}
        for spec, widget_id in self._fields:
            widget = self.query_one(f"#{widget_id}")
            if isinstance(widget, Switch):
                raw[spec.name] = widget.value
            elif isinstance(widget, Select):
                value = widget.value
                raw[spec.name] = (
                    None if value is Select.BLANK or value is Select.NULL else value
                )
            elif isinstance(widget, Input):
                raw[spec.name] = widget.value
        return raw

    def _show_error(self, message: str) -> None:
        self.query_one("#form-error", Static).update(message)

    def _submit(self) -> None:
        try:
            parsed = parse_form_values(self.specs, self._collect_raw())
        except ParameterError as exc:
            self._show_error(str(exc))
            return
        except Exception as exc:  # defensive: form errors must not close the app
            self._show_error(f"无法读取表单: {exc}")
            return
        self.dismiss(parsed)

    @on(Button.Pressed, "#form-submit")
    def _handle_submit_button(self, event: Button.Pressed) -> None:
        self._submit()

    @on(Button.Pressed, "#form-cancel")
    def _handle_cancel_button(self, event: Button.Pressed) -> None:
        self.dismiss(None)

    def action_cancel_form(self) -> None:
        self.dismiss(None)
