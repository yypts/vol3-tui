"""Tiny subprocess worker used only by tests.

It implements the same JSON-Lines protocol as the production worker without
loading Volatility, making progress, result, error and cancellation tests fast.
"""

from __future__ import annotations

import json
import sys
import time


def _send(message: dict) -> None:
    sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main() -> int:
    payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    scenario = payload.get("plugin_name")

    if scenario == "probe_result":
        _send({"kind": "progress", "percent": 25, "description": "first step"})
        _send({"kind": "log", "level": 20, "message": "probe log line"})
        _send(
            {
                "kind": "result",
                "columns": ["PID", "Name"],
                "rows": [[4, "System"], [8, "child"]],
            }
        )
        return 0
    if scenario == "probe_error":
        _send(
            {
                "kind": "error",
                "message": "missing symbol table",
                "detail": "probe detail",
                "needs_symbols": True,
            }
        )
        return 0
    if scenario == "probe_crash":
        sys.stderr.write("probe crashed on purpose\n")
        sys.stderr.flush()
        return 7
    if scenario == "probe_sleep":
        _send({"kind": "progress", "percent": 1, "description": "looping"})
        for index in range(200):
            time.sleep(0.05)
            _send({"kind": "progress", "percent": min(99, index + 2), "description": "looping"})
        return 0
    _send({"kind": "error", "message": f"unknown probe scenario: {scenario}"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
