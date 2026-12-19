"""Editor for extra local ISF symbol directories."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Sequence

from textual import on
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Static, TextArea

from ..config import normalize_symbol_dirs


class SymbolDirsScreen(ModalScreen[list[str] | None]):
    BINDINGS = [
        Binding("escape", "cancel_symbols", "取消", show=False),
        Binding("ctrl+s", "save_symbols", "保存", show=False),
    ]

    def __init__(self, current_dirs: Sequence[str]) -> None:
        super().__init__()
        self.current_dirs = list(current_dirs)

    def compose(self):
        with Vertical(id="symbols-dialog"):
            yield Static("符号目录", classes="dialog-title")
            yield Static(
                "每行一个额外的本地目录；空行和以 # 开头的注释会被忽略。\n"
                "这里编辑的是额外目录，Volatility 自带目录始终保留。只接受已经存在的目录。",
                classes="dialog-subtitle",
            )
            yield TextArea(
                "\n".join(self.current_dirs),
                id="symbol-dirs-text",
                soft_wrap=True,
                show_line_numbers=False,
                tab_behavior="focus",
            )
            yield Static(
                "Windows ISF 放在 <目录>/windows/；Linux/macOS ISF 放在 "
                "<目录>/linux/ 或 <目录>/mac/。",
                classes="dialog-note",
            )
            yield Static(
                "保存后会立即更新本会话的 Volatility 搜索路径，并写入配置文件。"
                "不会触发联网。",
                classes="dialog-note",
            )
            yield Static("", id="symbols-error", classes="form-error", markup=False)
            with Horizontal(classes="dialog-actions"):
                yield Button("保存", id="symbols-save", variant="primary")
                yield Button("取消", id="symbols-cancel")

    def on_mount(self) -> None:
        self.call_after_refresh(self._focus_initial)

    def _focus_initial(self) -> None:
        try:
            self.query_one("#symbol-dirs-text", TextArea).focus()
        except Exception:
            pass

    def _parse(self) -> tuple[list[str], list[str]]:
        entries: list[str] = []
        errors: list[str] = []
        for line_number, line in enumerate(
            self.query_one("#symbol-dirs-text", TextArea).text.splitlines(), start=1
        ):
            text = line.strip()
            if not text or text.startswith("#"):
                continue
            path = Path(text).expanduser()
            if not path.is_dir():
                errors.append(f"第 {line_number} 行不是目录: {text}")
                continue
            if not os.access(path, os.R_OK | os.X_OK):
                errors.append(f"第 {line_number} 行目录不可读: {text}")
                continue
            entries.append(str(path))
        return normalize_symbol_dirs(entries), errors

    def _save(self) -> None:
        dirs, errors = self._parse()
        if errors:
            self.query_one("#symbols-error", Static).update("\n".join(errors[:6]))
            return
        self.dismiss(dirs)

    @on(Button.Pressed, "#symbols-save")
    def _handle_save(self, event: Button.Pressed) -> None:
        self._save()

    @on(Button.Pressed, "#symbols-cancel")
    def _handle_cancel(self, event: Button.Pressed) -> None:
        self.dismiss(None)

    def action_save_symbols(self) -> None:
        self._save()

    def action_cancel_symbols(self) -> None:
        self.dismiss(None)
