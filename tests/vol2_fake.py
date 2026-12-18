#!/usr/bin/env python3
"""Small deterministic stand-in for the external Volatility 2 CLI used in tests."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

VERSION = "2.6.1"

INFO_TEXT = """Plugins
-------
lsadump                   - Dump LSA secrets
pslist                    - Print all running processes
psxview                   - Find hidden processes
echo                      - Echo received plugin options
slow                      - Wait for cancellation testing
fail                      - Always fail
linux_pslist              - Linux process list
mac_pslist                - macOS process list

Profiles
--------
Win7SP1x64                - Windows 7 SP1 x64
Win10x64                  - Windows 10 x64
WinXPSP2x86               - Windows XP SP2 x86
"""


def _help_text(plugin: str) -> str:
    extra = ""
    if plugin == "lsadump":
        extra = (
            "  -y SYS-OFFSET, --sys-offset=SYS-OFFSET\n"
            "                        SYSTEM hive offset (virtual)\n"
            "  -s SEC-OFFSET, --sec-offset=SEC-OFFSET\n"
            "                        SECURITY hive offset (virtual)\n"
        )
    elif plugin == "echo":
        extra = (
            "  --token=TOKEN         Echo this token back\n"
            "  --flag                Echo a boolean flag\n"
        )
    elif plugin == "pslist":
        extra = (
            "  -p PID, --pid=PID     Operate on these Process IDs\n"
            "  -P, --physical-offset\n"
            "                        Display physical offsets instead of virtual\n"
        )
    return (
        "Usage: Volatility - A memory forensics analysis platform.\n\n"
        "Options:\n"
        "  -h, --help            list all available options\n"
        "  -f FILENAME, --filename=FILENAME\n"
        "                        Filename to use when opening an image\n"
        "  --profile=WinXPSP2x86\n"
        "                        Name of the profile to load\n"
        "  --output=text         Output in this format\n"
        "  --output-file=OUTPUT_FILE\n"
        "                        Write output in this file\n"
        "  --write               Enable write support\n"
        "  --physical_shift=PHYSICAL_SHIFT\n"
        "                        Linux kernel physical shift address\n"
        "  --virtual_shift=VIRTUAL_SHIFT\n"
        "                        Linux kernel virtual shift address\n"
        + extra
        + "\nModule Output Options: json, text\n\n"
        "---------------------------------\n"
        f"Module {plugin}\n"
        "---------------------------------\n"
    )


def _option_map(args: list[str]) -> tuple[str, dict[str, object]]:
    plugin = ""
    options: dict[str, object] = {}
    for arg in args:
        if arg.startswith("--"):
            body = arg[2:]
            if "=" in body:
                name, value = body.split("=", 1)
                options[name] = value
            else:
                options[body] = True
        elif arg.startswith("-") or not arg:
            continue
        elif not plugin:
            plugin = arg
    return plugin, options


def _banner() -> None:
    sys.stderr.write(f"Volatility Foundation Volatility Framework {VERSION}\n")
    sys.stderr.flush()


def main() -> int:
    args = sys.argv[1:]
    if "--info" in args:
        _banner()
        sys.stdout.write(
            "*** Failed to import volatility.plugins.fake "
            "(ImportError: No module named fake_optional)\n"
        )
        sys.stdout.write(INFO_TEXT)
        return 0
    if "-h" in args or "--help" in args:
        _banner()
        plugin, _options = _option_map(args)
        sys.stdout.write(_help_text(plugin))
        return 0

    plugin, options = _option_map(args)
    output_file = options.get("output-file")
    if not isinstance(output_file, str):
        sys.stderr.write("ERROR   : volatility.debug    : missing --output-file\n")
        return 2
    _banner()
    sys.stderr.write(f"INFO     : volatility.debug    : running fake plugin {plugin}\n")
    sys.stderr.flush()

    if plugin == "slow":
        time.sleep(30)
        payload = {"columns": ["PID"], "rows": [[1]]}
    elif plugin == "fail":
        sys.stderr.write("ERROR   : volatility.debug    : simulated Vol2 failure\n")
        sys.stderr.flush()
        return 1
    elif plugin == "lsadump":
        payload = {
            "columns": ["Item", "Data"],
            "rows": [
                ["DefaultPassword", "48656c6c6f00"],
                ["DPAPI_SYSTEM", "01020304"],
            ],
        }
    elif plugin == "echo":
        passed = {
            key: value
            for key, value in sorted(options.items())
            if key
            not in {
                "filename",
                "output",
                "output-file",
                "profile",
            }
        }
        payload = {
            "columns": ["Option", "Value"],
            "rows": [[key, json.dumps(value)] for key, value in passed.items()],
        }
    elif plugin == "pslist":
        payload = {
            "columns": ["Pid", "Name"],
            "rows": [[4, "System"], [8, "child"]],
        }
    elif plugin in ("linux_pslist", "mac_pslist"):
        payload = {"columns": ["Pid", "Name"], "rows": [[1, plugin]]}
    else:
        sys.stderr.write(
            f"ERROR   : volatility.debug    : unknown fake plugin {plugin}\n"
        )
        return 3

    Path(output_file).write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
