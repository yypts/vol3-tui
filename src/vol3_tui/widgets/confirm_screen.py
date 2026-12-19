"""Small confirmation dialog for session-changing actions."""

from __future__ import annotations

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Static


class ConfirmScreen(ModalScreen[bool | None]):
    """Ask the user to confirm a potentially destructive/network action."""

    BINDINGS = [
        Binding("escape", "cancel_confirm", "取消", show=False),
    ]

    def __init__(
        self,
        *,
        title: str,
        message: str,
        confirm_label: str = "确认",
        cancel_label: str = "取消",
        danger: bool = False,
    ) -> None:
        super().__init__()
        self._title = title
        self._message = message
        self._confirm_label = confirm_label
        self._cancel_label = cancel_label
        self._danger = danger

    def compose(self) -> ComposeResult:
        with Vertical(id="confirm-dialog"):
            yield Static(Text(self._title, style="bold"), classes="dialog-title")
            yield Static(Text(self._message), classes="dialog-subtitle")
            with Horizontal(classes="dialog-actions"):
                yield Button(
                    self._confirm_label,
                    id="confirm-yes",
                    variant="warning" if self._danger else "primary",
                )
                yield Button(self._cancel_label, id="confirm-no")

    def on_mount(self) -> None:
        # Deliberately focus the safe choice first.  Defer until compose
        # children are queryable when the dialog is pushed early.
        self.call_after_refresh(self._focus_safe_choice)

    def _focus_safe_choice(self) -> None:
        try:
            self.query_one("#confirm-no", Button).focus()
        except Exception:
            pass

    @on(Button.Pressed, "#confirm-yes")
    def _handle_yes(self, event: Button.Pressed) -> None:
        self.dismiss(True)

    @on(Button.Pressed, "#confirm-no")
    def _handle_no(self, event: Button.Pressed) -> None:
        self.dismiss(False)

    def action_cancel_confirm(self) -> None:
        self.dismiss(False)
