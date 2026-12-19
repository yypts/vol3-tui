"""Child process entry point for one plugin run.

The parent sends a JSON configuration on stdin. This process emits JSON Lines
events on a private duplicate of stdout; ordinary stdout is redirected to
stderr so incidental prints from third-party plugins cannot corrupt the
protocol. Symbol downloads remain disabled unless the parent's explicit flag
enables Volatility's own symbol retrieval; Linux/macOS ISF auto-download is not
provided by upstream.
"""

from __future__ import annotations

import json
import logging
import os
import signal
import sys
import threading
from typing import Any, Mapping


class _Protocol:
    def __init__(self, stream: Any) -> None:
        self._stream = stream
        self._lock = threading.Lock()
        self._broken = False

    def send(self, message: Mapping[str, Any], *, ignore_errors: bool = False) -> None:
        if self._broken:
            if not ignore_errors:
                raise BrokenPipeError("protocol stream is closed")
            return
        try:
            data = json.dumps(message, ensure_ascii=False, separators=(",", ":"))
        except Exception:
            if ignore_errors:
                return
            raise
        try:
            with self._lock:
                self._stream.write(data)
                self._stream.write("\n")
                self._stream.flush()
        except Exception:
            self._broken = True
            if not ignore_errors:
                raise


class _ProtocolLogHandler(logging.Handler):
    def __init__(self, protocol: _Protocol) -> None:
        super().__init__()
        self._protocol = protocol

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        self._protocol.send(
            {
                "kind": "log",
                "level": record.levelno,
                "message": message,
            },
            ignore_errors=True,
        )


def _configure_logging(protocol: _Protocol) -> None:
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
    root.setLevel(logging.INFO)
    root.addHandler(_ProtocolLogHandler(protocol))
    logging.getLogger("volatility3").setLevel(logging.INFO)
    # Volatility's own verbose CLI normally hides these info messages. Keep
    # plugin output visible but avoid flooding the TUI with automagic chatter.
    logging.getLogger("volatility3.framework.automagic").setLevel(logging.WARNING)


def _decode_value(value: Any) -> Any:
    if isinstance(value, dict):
        if set(value.keys()) == {"__vol3_tui_bytes__"} and isinstance(
            value.get("__vol3_tui_bytes__"), str
        ):
            return bytes.fromhex(value["__vol3_tui_bytes__"])
        return {key: _decode_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_decode_value(item) for item in value]
    return value


def _arm_parent_death_signal() -> None:
    """On Linux, terminate this worker if the TUI process disappears."""

    if not sys.platform.startswith("linux"):
        return
    try:
        import ctypes

        libc = ctypes.CDLL(None, use_errno=True)
        # PR_SET_PDEATHSIG = 1
        if libc.prctl(1, signal.SIGTERM, 0, 0, 0) == 0:
            if os.getppid() == 1:
                os.kill(os.getpid(), signal.SIGTERM)
    except Exception:
        pass


def _run_vol2(
    payload: Mapping[str, Any],
    protocol: _Protocol,
    progress_callback: Any,
) -> None:
    from .vol2_service import Volatility2Error, run_vol2_plugin

    def log_callback(level: int, message: str) -> None:
        protocol.send(
            {"kind": "log", "level": int(level), "message": str(message)},
            ignore_errors=True,
        )

    try:
        table = run_vol2_plugin(
            base_argv=[str(item) for item in (payload.get("vol2_argv") or [])],
            plugin_name=str(payload["plugin_name"]),
            parameters=_decode_value(payload.get("parameters", {})) or {},
            image_path=str(payload["image_path"]),
            profile=str(payload.get("vol2_profile", "")),
            global_options=_decode_value(payload.get("vol2_global_options", {})) or {},
            output_dir=payload.get("output_dir"),
            progress_callback=progress_callback,
            log_callback=log_callback,
        )
    except BaseException as exc:
        detail = getattr(exc, "detail", "") if isinstance(exc, Volatility2Error) else ""
        message = str(exc).strip() or type(exc).__name__
        if not isinstance(exc, Volatility2Error):
            message = f"Volatility 2 执行异常: {type(exc).__name__}: {message}"
        protocol.send(
            {
                "kind": "error",
                "message": message,
                "detail": str(detail or ""),
                "needs_symbols": False,
            },
            ignore_errors=True,
        )
        return

    try:
        protocol.send(
            {
                "kind": "result",
                "columns": table.columns,
                "rows": table.rows,
            }
        )
    except (TypeError, ValueError) as exc:
        protocol.send(
            {
                "kind": "error",
                "message": f"结果无法序列化: {exc}",
                "detail": "",
                "needs_symbols": False,
            },
            ignore_errors=True,
        )
    except BrokenPipeError:
        return


def _run(payload: Mapping[str, Any], protocol: _Protocol) -> None:
    from .volatility_service import VolatilityService, describe_exception

    def progress_callback(percent: float, description: str) -> None:
        try:
            value = max(0.0, min(100.0, float(percent)))
        except (TypeError, ValueError):
            value = 0.0
        protocol.send(
            {
                "kind": "progress",
                "percent": value,
                "description": str(description),
            },
            ignore_errors=True,
        )

    if str(payload.get("engine", "vol3")) == "vol2":
        _run_vol2(payload, protocol, progress_callback)
        return

    try:
        download_symbols = bool(payload.get("download_symbols", False))
        table = VolatilityService.run_plugin(
            str(payload["plugin_name"]),
            _decode_value(payload.get("parameters", {})) or {},
            str(payload["image_path"]),
            progress_callback=progress_callback,
            output_dir=payload.get("output_dir"),
            symbol_dirs=payload.get("symbol_dirs", []) or [],
            download_symbols=download_symbols,
        )
    except BaseException as exc:
        failure = describe_exception(exc)
        protocol.send(
            {
                "kind": "error",
                "message": failure.message,
                "detail": failure.detail,
                "needs_symbols": failure.needs_symbols,
            },
            ignore_errors=True,
        )
        return

    try:
        protocol.send(
            {
                "kind": "result",
                "columns": table.columns,
                "rows": table.rows,
            }
        )
    except (TypeError, ValueError) as exc:
        protocol.send(
            {
                "kind": "error",
                "message": f"结果无法序列化: {exc}",
                "detail": "",
                "needs_symbols": False,
            },
            ignore_errors=True,
        )
    except BrokenPipeError:
        return


def main() -> int:
    # Keep the original stdout as a private, line-oriented protocol channel,
    # then make fd 1 point to stderr for any stray prints from dependencies.
    protocol_fd = os.dup(1)
    protocol_stream = os.fdopen(protocol_fd, "w", encoding="utf-8", buffering=1)
    protocol = _Protocol(protocol_stream)
    try:
        os.dup2(2, 1)
    except OSError:
        pass
    _arm_parent_death_signal()
    _configure_logging(protocol)

    try:
        raw = sys.stdin.buffer.read()
        payload = json.loads(raw.decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("worker configuration must be a JSON object")
    except Exception as exc:
        protocol.send(
            {
                "kind": "error",
                "message": f"无法读取插件任务配置: {exc}",
                "detail": "",
                "needs_symbols": False,
            },
            ignore_errors=True,
        )
        return 2

    _run(payload, protocol)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
