"""Background plugin execution in an isolated, cancellable subprocess.

A dedicated subprocess is used instead of threads so cancellation is real: the
UI can terminate the whole plugin process group. The child speaks newline-
delimited JSON over stdout; its ordinary stdout/stderr noise is kept away from
the protocol stream. No shell is involved and the image is only read.
"""

from __future__ import annotations

import json
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence

from .volatility_service import PluginFailure, TableData


@dataclass(frozen=True)
class WorkerEvent:
    """One event sent from the plugin child process to the UI thread."""

    kind: str
    percent: float | None = None
    message: str = ""
    level: int = 0
    data: Any = None


def _encode_value(value: Any) -> Any:
    """Encode the small set of possible form values as JSON."""

    if isinstance(value, (bytes, bytearray)):
        return {"__vol3_tui_bytes__": bytes(value).hex()}
    if isinstance(value, (list, tuple)):
        return [_encode_value(item) for item in value]
    if isinstance(value, Mapping):
        return {str(key): _encode_value(item) for key, item in value.items()}
    if isinstance(value, Path):
        return str(value)
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


class PluginJob:
    """Run one Volatility plugin in a subprocess and iterate its events."""

    def __init__(
        self,
        *,
        image_path: Path | str,
        plugin_name: str,
        parameters: Mapping[str, Any],
        symbol_dirs: Sequence[str] = (),
        output_dir: Path | str | None = None,
        download_symbols: bool = False,
        engine: str = "vol3",
        vol2_argv: Sequence[str] = (),
        vol2_profile: str = "",
        vol2_global_options: Mapping[str, Any] | None = None,
    ) -> None:
        self.image_path = str(image_path)
        self.plugin_name = plugin_name
        self.parameters = dict(parameters)
        self.symbol_dirs = tuple(str(item) for item in symbol_dirs)
        self.output_dir = str(output_dir) if output_dir is not None else None
        self.download_symbols = bool(download_symbols)
        if engine not in ("vol3", "vol2"):
            raise ValueError(f"unsupported engine: {engine}")
        self.engine = engine
        self.vol2_argv = tuple(str(item) for item in vol2_argv)
        self.vol2_profile = str(vol2_profile)
        self.vol2_global_options = dict(vol2_global_options or {})
        self._process: subprocess.Popen[bytes] | None = None
        self._started = False
        self._finished = False
        self._cancel_requested = False
        self._terminal_received = False
        self._force_kill_thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._stderr: deque[str] = deque(maxlen=80)
        self._stderr_thread: threading.Thread | None = None
        self._protocol_errors: list[str] = []

    # ------------------------------------------------------ subprocess plumbing
    def _command(self) -> list[str]:
        # A method rather than an inline literal so tests can substitute a tiny
        # probe worker without changing the production code path.
        return [sys.executable, "-m", "vol3_tui.worker"]

    def _payload(self) -> dict[str, Any]:
        return {
            "protocol": 1,
            "image_path": self.image_path,
            "plugin_name": self.plugin_name,
            "parameters": _encode_value(self.parameters),
            "symbol_dirs": list(self.symbol_dirs),
            "output_dir": self.output_dir,
            "download_symbols": self.download_symbols,
            "engine": self.engine,
            "vol2_argv": list(self.vol2_argv),
            "vol2_profile": self.vol2_profile,
            "vol2_global_options": _encode_value(self.vol2_global_options),
        }

    @property
    def started(self) -> bool:
        return self._started

    @property
    def finished(self) -> bool:
        return self._finished

    @property
    def cancel_requested(self) -> bool:
        return self._cancel_requested

    @property
    def process_id(self) -> int | None:
        process = self._process
        return process.pid if process is not None else None

    def start(self) -> None:
        with self._lock:
            if self._started or self._finished:
                return
            self._process = subprocess.Popen(
                self._command(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,
            )
            self._started = True
            self._stderr_thread = threading.Thread(
                target=self._drain_stderr,
                name=f"vol3-tui-stderr-{self.plugin_name}",
                daemon=True,
            )
            self._stderr_thread.start()

    def _drain_stderr(self) -> None:
        process = self._process
        if process is None or process.stderr is None:
            return
        try:
            for raw in process.stderr:
                line = raw.decode("utf-8", "replace").rstrip()
                if line:
                    self._stderr.append(line)
        except (OSError, ValueError):
            pass

    def _process_group_signal(self, process: subprocess.Popen[bytes], sig: int) -> None:
        try:
            os.killpg(process.pid, sig)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                if sig == signal.SIGTERM:
                    process.terminate()
                else:
                    process.kill()
            except (OSError, ValueError):
                pass

    def _force_kill_after_delay(self, process: subprocess.Popen[bytes]) -> None:
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if process.poll() is not None:
                return
            time.sleep(0.05)
        if process.poll() is None:
            self._process_group_signal(process, signal.SIGKILL)

    def _schedule_force_kill(self, process: subprocess.Popen[bytes]) -> None:
        with self._lock:
            if self._force_kill_thread is not None:
                return
            self._force_kill_thread = threading.Thread(
                target=self._force_kill_after_delay,
                args=(process,),
                name=f"vol3-tui-kill-{self.plugin_name}",
                daemon=True,
            )
            self._force_kill_thread.start()

    def cancel(self) -> None:
        """Request cancellation without blocking the UI thread."""

        with self._lock:
            if self._cancel_requested:
                return
            self._cancel_requested = True
            process = self._process
        if process is None or process.poll() is not None:
            return
        self._process_group_signal(process, signal.SIGTERM)
        self._schedule_force_kill(process)

    # ------------------------------------------------------------- event reading
    def _decode_event(self, message: Any) -> WorkerEvent | None:
        if not isinstance(message, dict):
            self._protocol_errors.append(f"无法识别的协议消息: {type(message).__name__}")
            return None
        kind = message.get("kind")
        if kind == "progress":
            try:
                percent = float(message.get("percent", 0.0))
            except (TypeError, ValueError):
                percent = 0.0
            return WorkerEvent(
                "progress",
                percent=max(0.0, min(100.0, percent)),
                message=str(message.get("description", "")),
            )
        if kind == "log":
            try:
                level = int(message.get("level", logging.INFO))
            except (TypeError, ValueError):
                level = logging.INFO
            return WorkerEvent("log", level=level, message=str(message.get("message", "")))
        if kind == "result":
            columns = message.get("columns")
            rows = message.get("rows")
            if not isinstance(columns, list) or not isinstance(rows, list):
                self._protocol_errors.append("结果消息缺少 columns 或 rows。")
                return None
            try:
                table = TableData(
                    columns=[str(column) for column in columns],
                    rows=[list(row) for row in rows],
                )
            except Exception as exc:
                self._protocol_errors.append(f"结果消息无法解析: {exc}")
                return None
            return WorkerEvent("result", data=table)
        if kind == "error":
            failure = PluginFailure(
                message=str(message.get("message", "插件执行失败")),
                detail=str(message.get("detail", "")),
                needs_symbols=bool(message.get("needs_symbols", False)),
            )
            return WorkerEvent("error", data=failure)
        self._protocol_errors.append(f"未知协议消息类型: {kind!r}")
        return None

    @staticmethod
    def _line_terminal(event: WorkerEvent) -> bool:
        return event.kind in {"result", "error"}

    def _write_payload(self) -> None:
        process = self._process
        if process is None or process.stdin is None:
            return
        text = json.dumps(self._payload(), ensure_ascii=False)
        try:
            process.stdin.write(text.encode("utf-8"))
            process.stdin.close()
        except (BrokenPipeError, OSError, ValueError):
            # The child may have died before reading input; its stderr and exit
            # code are reported by the normal no-terminal path below.
            try:
                process.stdin.close()
            except (OSError, ValueError):
                pass

    def _wait_after_stream(self) -> None:
        process = self._process
        if process is None:
            return
        try:
            process.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            self._process_group_signal(process, signal.SIGKILL)
            try:
                process.wait(timeout=1.0)
            except (subprocess.TimeoutExpired, OSError):
                pass
        except OSError:
            pass

    def _tail_stderr(self, max_lines: int = 12) -> str:
        return "\n".join(list(self._stderr)[-max_lines:])

    def _close(self) -> None:
        with self._lock:
            self._finished = True
            process = self._process
        if process is None:
            return
        # If the protocol ended but the process has not exited, make sure it
        # does not linger. The force-kill watchdog may already be doing this.
        self._wait_after_stream()
        for stream in (process.stdout, process.stderr, process.stdin):
            if stream is not None:
                try:
                    stream.close()
                except (OSError, ValueError):
                    pass
        thread = self._stderr_thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.0)

    def iter_events(self) -> Iterator[WorkerEvent]:
        """Yield worker events until terminal; always clean up the child."""

        if self._cancel_requested:
            yield WorkerEvent("cancelled", message="任务已取消")
            self._close()
            return
        if not self._started:
            try:
                self.start()
            except Exception as exc:
                yield WorkerEvent(
                    "error",
                    data=PluginFailure(
                        f"无法启动插件进程: {exc}",
                        detail="请确认当前 Python 环境可以导入 vol3_tui 包。",
                    ),
                )
                self._close()
                return
        process = self._process
        if process is None or process.stdout is None:
            yield WorkerEvent(
                "error",
                data=PluginFailure("插件进程没有可读取的输出流。"),
            )
            self._close()
            return

        try:
            self._write_payload()
            for raw in process.stdout:
                if self._cancel_requested:
                    break
                text = raw.decode("utf-8", "replace").strip()
                if not text:
                    continue
                try:
                    message = json.loads(text)
                except json.JSONDecodeError as exc:
                    self._protocol_errors.append(f"无法解析子进程输出: {exc}")
                    continue
                event = self._decode_event(message)
                if event is None:
                    continue
                yield event
                if self._line_terminal(event):
                    self._terminal_received = True
                    break

            if self._terminal_received:
                return
            self._wait_after_stream()
            if self._cancel_requested:
                yield WorkerEvent("cancelled", message="任务已取消")
                return
            exit_code = process.returncode
            stderr = self._tail_stderr()
            detail_parts = []
            if self._protocol_errors:
                detail_parts.append("协议错误:\n" + "\n".join(self._protocol_errors[-5:]))
            if stderr:
                detail_parts.append("子进程 stderr（末尾）:\n" + stderr)
            detail = "\n\n".join(detail_parts)
            yield WorkerEvent(
                "error",
                data=PluginFailure(
                    f"插件进程异常退出（退出码 {exit_code}）。",
                    detail=detail or "子进程没有返回结果或错误事件。",
                ),
            )
        finally:
            self._close()
