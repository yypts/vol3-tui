"""Scrolling plugin/app log panel."""

from __future__ import annotations

import logging
from datetime import datetime

from rich.text import Text
from textual.widgets import RichLog


class LogPanel(RichLog):
    """A RichLog that timestamps and colourises application messages."""

    def log_message(self, level: str, message: str) -> None:
        text = Text()
        text.append(datetime.now().strftime("%H:%M:%S "), style="dim")
        label = {
            "debug": "DEBUG",
            "info": "INFO",
            "success": "OK",
            "warning": "WARN",
            "error": "ERROR",
        }.get(level, level.upper())
        style = {
            "debug": "dim",
            "info": "cyan",
            "success": "bold green",
            "warning": "bold yellow",
            "error": "bold red",
        }.get(level, "cyan")
        text.append(f"{label:<5} ", style=style)
        text.append(str(message))
        self.write(text)

    def log_record(self, level: int, message: str) -> None:
        if level >= logging.ERROR:
            name = "error"
        elif level >= logging.WARNING:
            name = "warning"
        elif level >= logging.INFO:
            name = "info"
        else:
            name = "debug"
        self.log_message(name, message)
