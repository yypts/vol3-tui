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
from ..volatility_service import (
    ParameterError,
    ParameterSpec,
    parameter_initial_value,
    parse_form_values,
)


class ParameterFormScreen(ModalScreen[dict[str, Any] | None]):
    """Modal form generated from a plugin's simple requirements."""

    BINDINGS = [
        Binding("escape", "cancel_form", "取消", show=False),
    ]

    def __init__(
        self, plugin: PluginInfo, specs: Sequence[ParameterSpec]
    ) -> None:
        super().__init__()
        self.plugin = plugin
        self.specs = list(specs)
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

    def compose(self) -> ComposeResult:
        with Vertical(id="form-dialog"):
            yield Static(
                Text(f"{self.plugin.shortcut} · 参数", style="bold"),
                classes="dialog-title",
            )
            yield Static(
                Text(self.plugin.description),
                classes="dialog-subtitle",
            )
            with VerticalScroll(id="form-scroll"):
                if not self.specs:
                    yield Static(
                        Text("该插件没有可配置的简单参数，直接运行即可。"),
                        classes="param-help",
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
        field_id = self._first_focus_id or "form-submit"
        try:
            self.query_one(f"#{field_id}").focus()
        except Exception:
            try:
                self.query_one("#form-submit", Button).focus()
            except Exception:
                pass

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
