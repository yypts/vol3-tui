"""Tests for persistent per-plugin parameter presets."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest
from textual.widgets import Input, Static

from vol3_tui.app import Vol3TuiApp
from vol3_tui.config import AppConfig
from vol3_tui.presets import PresetError, PresetStore, normalize_preset_name
from vol3_tui.widgets.parameter_form import ParameterFormScreen

FAKE_VOL2 = Path(__file__).with_name("vol2_fake.py").absolute()


async def _wait_until(predicate, pilot, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        await pilot.pause(0.05)
    pytest.fail("condition was not met before timeout")


def test_preset_store_roundtrip_scope_isolation_and_delete(tmp_path):
    path = tmp_path / "presets.json"
    store = PresetStore(path)
    assert store.names("vol3", "win.pslist") == []
    assert store.load("vol3", "win.pslist", "none") is None

    assert (
        store.save(
            "vol3", "win.pslist", "  quick   查看 ",
            {"pid": "4", "verified": True, "optional": None},
        )
        == "quick 查看"
    )
    store.save("vol3", "win.pslist", "完整", {"pid": "", "tree": False})
    store.save("vol2", "lsadump", "quick", {"sys-offset": "0x1"})
    assert store.names("vol3", "win.pslist") == ["quick 查看", "完整"]
    assert store.names("vol2", "lsadump") == ["quick"]
    assert store.names("vol3", "lsadump") == []
    assert store.load("vol3", "win.pslist", "quick 查看") == {
        "pid": "4",
        "verified": True,
        "optional": None,
    }
    assert store.load("vol2", "lsadump", "quick") == {"sys-offset": "0x1"}

    reopened = PresetStore(path)
    assert reopened.load("vol3", "win.pslist", "完整") == {
        "pid": "",
        "tree": False,
    }
    assert reopened.delete("vol3", "win.pslist", "quick 查看") is True
    assert reopened.delete("vol3", "win.pslist", "quick 查看") is False
    assert reopened.names("vol3", "win.pslist") == ["完整"]
    assert PresetStore(path).names("vol2", "lsadump") == ["quick"]
    assert json.loads(path.read_text(encoding="utf-8"))["presets"]["vol2"]


def test_preset_name_and_value_validation(tmp_path):
    with pytest.raises(PresetError, match="不能为空"):
        normalize_preset_name("   ")
    with pytest.raises(PresetError, match="控制字符"):
        normalize_preset_name("line\nbreak")
    with pytest.raises(PresetError, match="过长"):
        normalize_preset_name("x" * 81)
    assert normalize_preset_name(" a   b ") == "a b"

    store = PresetStore(tmp_path / "presets.json")
    with pytest.raises(PresetError, match="JSON"):
        store.save("vol3", "plugin", "bad", {"data": b"bytes"})
    with pytest.raises(PresetError, match="对象"):
        store.save("vol3", "plugin", "bad", ["not", "a", "mapping"])
    assert store.names("vol3", "plugin") == []
    assert not (tmp_path / "presets.json").exists()


def test_preset_store_rejects_malformed_files(tmp_path):
    path = tmp_path / "presets.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(PresetError, match="解析"):
        PresetStore(path)
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(PresetError, match="顶层"):
        PresetStore(path)
    path.write_text(
        json.dumps({"version": 3, "presets": {}}), encoding="utf-8"
    )
    with pytest.raises(PresetError, match="版本"):
        PresetStore(path)
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "presets": {"vol3": {"plugin": {"bad": ["not", "object"]}}},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(PresetError, match="对象"):
        PresetStore(path)


def test_failed_atomic_preset_write_keeps_old_data(tmp_path, monkeypatch):
    import vol3_tui.presets as presets_module

    store = PresetStore(tmp_path / "presets.json")
    store.save("vol3", "plugin", "old", {"x": "1"})
    original = (tmp_path / "presets.json").read_text(encoding="utf-8")

    def failing_replace(_source, _target):
        raise OSError("disk full")

    monkeypatch.setattr(presets_module.os, "replace", failing_replace)
    with pytest.raises(PresetError, match="无法写入"):
        store.save("vol3", "plugin", "new", {"x": "2"})
    assert store.names("vol3", "plugin") == ["old"]
    assert (tmp_path / "presets.json").read_text(encoding="utf-8") == original
    assert not list(tmp_path.glob(".*.tmp"))


@pytest.mark.asyncio
async def test_parameter_form_saves_loads_and_deletes_presets(tmp_path):
    image = tmp_path / "synthetic.raw"
    image.write_bytes(
        b"Linux version 6.1.0-test (builder@host) #1 SMP PREEMPT\n"
        + b"\x00" * 4096
    )
    app = Vol3TuiApp(
        image_path=image,
        config=AppConfig(
            symbol_dirs=[],
            engine="vol2",
            vol2_python=sys.executable,
            vol2_path=str(FAKE_VOL2),
            vol2_profile="Win7SP1x64",
        ),
        config_path=tmp_path / "config.toml",
    )
    async with app.run_test(size=(140, 48)) as pilot:
        await _wait_until(
            lambda: app._bootstrap_ready and not app._bootstrap_in_progress,
            pilot,
        )
        assert app.preset_store is not None
        lsadump = next(plugin for plugin in app.plugins if plugin.key == "lsadump")
        app._open_plugin_form(lsadump)
        await _wait_until(
            lambda: isinstance(app.screen, ParameterFormScreen), pilot
        )
        await pilot.pause(0.4)
        form = app.screen
        assert isinstance(form, ParameterFormScreen)
        assert form._presets_enabled() is True

        form.query_one("#param-widget-0", Input).value = "0x11"
        form.query_one("#param-widget-1", Input).value = "0x22"
        form.query_one("#preset-name", Input).value = "默认偏移"
        await pilot.pause(0.1)
        await pilot.click("#preset-save")
        await _wait_until(
            lambda: app.preset_store is not None
            and app.preset_store.names("vol2", "lsadump") == ["默认偏移"],
            pilot,
        )
        assert (tmp_path / "presets.json").exists()
        assert app.preset_store.load("vol2", "lsadump", "默认偏移") == {
            "sys-offset": "0x11",
            "sec-offset": "0x22",
        }
        assert "已保存预设" in str(
            form.query_one("#preset-message", Static).render()
        )

        form.query_one("#param-widget-0", Input).value = "0x99"
        form.query_one("#param-widget-1", Input).value = "0x88"
        await pilot.pause(0.1)
        await pilot.click("#preset-load")
        await pilot.pause(0.2)
        assert form.query_one("#param-widget-0", Input).value == "0x11"
        assert form.query_one("#param-widget-1", Input).value == "0x22"
        assert "已加载预设" in str(
            form.query_one("#preset-message", Static).render()
        )

        await pilot.click("#preset-delete")
        await pilot.pause(0.2)
        assert app.preset_store is not None
        assert app.preset_store.names("vol2", "lsadump") == ["默认偏移"]
        assert "再次点击" in str(
            form.query_one("#preset-message", Static).render()
        )
        await pilot.click("#preset-delete")
        await _wait_until(
            lambda: app.preset_store is not None
            and app.preset_store.names("vol2", "lsadump") == [],
            pilot,
        )
        await pilot.pause(0.1)
        assert "已删除预设" in str(
            form.query_one("#preset-message", Static).render()
        )


def test_app_disables_presets_when_file_is_malformed(tmp_path):
    presets_path = tmp_path / "presets.json"
    presets_path.write_text("{bad json", encoding="utf-8")
    image = tmp_path / "synthetic.raw"
    image.write_bytes(b"Linux version 6.1.0-test\n" + b"\x00" * 4096)
    app = Vol3TuiApp(
        image_path=image,
        config=AppConfig(symbol_dirs=[]),
        config_path=tmp_path / "config.toml",
    )
    assert app.preset_store is None
    assert "预设" in app._preset_warning
    assert presets_path.read_text(encoding="utf-8") == "{bad json"
