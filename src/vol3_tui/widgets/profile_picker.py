"""Modal picker for Volatility 2 built-in profiles."""

from __future__ import annotations

from typing import Sequence

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, OptionList, Static


class ProfilePickerScreen(ModalScreen[str | None]):
    """Filterable list of profiles reported by `vol.py --info`."""

    BINDINGS = [
        Binding("escape", "cancel_pick", "取消", show=False),
    ]

    def __init__(
        self, profiles: Sequence[str], *, current: str = ""
    ) -> None:
        super().__init__()
        self.profiles = list(dict.fromkeys(profiles))
        self.current = current.strip()
        self._visible: list[str] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="profile-dialog"):
            yield Static(
                Text("Volatility 2 内置 Profile", style="bold"),
                classes="dialog-title",
            )
            yield Static(
                Text(
                    f"共 {len(self.profiles)} 个内置 profile；选择后立即写入左侧 Profile。"
                    " 需要自定义名称时按 Esc 返回手动输入。"
                ),
                classes="dialog-subtitle",
            )
            yield Input(
                placeholder="过滤 profile 名称",
                id="profile-filter",
            )
            yield OptionList(id="profile-list", markup=False)
            yield Static("", id="profile-empty", classes="form-error")
            with Horizontal(classes="dialog-actions"):
                yield Button("取消", id="profile-cancel")

    def on_mount(self) -> None:
        # Push_screen can schedule the Mount event before this screen's compose
        # children are queryable; defer population until after the first refresh.
        self.call_after_refresh(self._initialize)

    def _initialize(self) -> None:
        self._populate()
        try:
            self.query_one("#profile-filter", Input).focus()
        except Exception:
            pass

    def _populate(self) -> None:
        option_list = self.query_one("#profile-list", OptionList)
        empty = self.query_one("#profile-empty", Static)
        query = self.query_one("#profile-filter", Input).value.strip().casefold()
        self._visible = [
            profile
            for profile in self.profiles
            if not query or query in profile.casefold()
        ]
        option_list.clear_options()
        if not self._visible:
            option_list.highlighted = None
            empty.update(
                "没有匹配的内置 profile；可按 Esc 返回并在左侧手动输入。"
            )
            return
        option_list.add_options(self._visible)
        empty.update("")
        highlighted = 0
        if self.current in self._visible:
            highlighted = self._visible.index(self.current)
        option_list.highlighted = highlighted

    @on(Input.Changed, "#profile-filter")
    def _handle_filter(self, event: Input.Changed) -> None:
        self._populate()

    @on(Input.Submitted, "#profile-filter")
    def _handle_submit(self, event: Input.Submitted) -> None:
        self._choose_highlighted()

    def _choose_highlighted(self) -> None:
        if not self._visible:
            return
        option_list = self.query_one("#profile-list", OptionList)
        index = option_list.highlighted
        if index is None:
            index = 0
        if 0 <= index < len(self._visible):
            self.dismiss(self._visible[index])

    @on(OptionList.OptionSelected, "#profile-list")
    def _handle_selected(self, event: OptionList.OptionSelected) -> None:
        index = event.option_index
        if 0 <= index < len(self._visible):
            self.dismiss(self._visible[index])
        event.stop()

    @on(Button.Pressed, "#profile-cancel")
    def _handle_cancel_button(self, event: Button.Pressed) -> None:
        self.dismiss(None)

    def action_cancel_pick(self) -> None:
        self.dismiss(None)
