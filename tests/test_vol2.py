"""Tests for the Volatility 2 integration layer and engine switching."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest
from textual.widgets import Input, Select, Switch

from vol3_tui.app import Vol3TuiApp
from vol3_tui.config import AppConfig
from vol3_tui.vol2_service import (
    Volatility2Error,
    Volatility2NotConfigured,
    Volatility2Service,
    build_plugin_infos,
    build_vol2_argv,
    bundled_vol2_command,
    normalize_vol2_global_options,
    quick_plugins_for_vol2,
    run_vol2_plugin,
    vol2_advanced_specs,
)
from vol3_tui.widgets.confirm_screen import ConfirmScreen
from vol3_tui.widgets.export_screen import ExportRequest
from vol3_tui.widgets.parameter_form import ParameterFormScreen
from vol3_tui.widgets.profile_picker import ProfilePickerScreen
from vol3_tui.workers import PluginJob

FAKE_VOL2 = Path(__file__).with_name("vol2_fake.py").absolute()


def _service() -> Volatility2Service:
    return Volatility2Service(python=sys.executable, path=str(FAKE_VOL2))


@pytest.fixture()
def synthetic_image(tmp_path):
    image = tmp_path / "synthetic.raw"
    image.write_bytes(
        b"Linux version 6.1.0-test (builder@host) #1 SMP PREEMPT\n" + b"\x00" * 4096
    )
    return image


def _wait_job(job: PluginJob) -> list:
    iterator = job.iter_events()
    try:
        return list(iterator)
    finally:
        iterator.close()


def test_vol2_resolution_errors_are_actionable(monkeypatch):
    monkeypatch.setattr(
        "vol3_tui.vol2_service.bundled_vol2_command", lambda: None
    )
    monkeypatch.setattr(
        "vol3_tui.vol2_service.shutil.which", lambda _name: None
    )
    with pytest.raises(Volatility2NotConfigured, match="未找到可用的 Volatility 2"):
        Volatility2Service()
    with pytest.raises(Volatility2NotConfigured, match="必须同时设置"):
        Volatility2Service(python=sys.executable)
    with pytest.raises(Volatility2NotConfigured, match="Volatility 2 脚本不存在"):
        Volatility2Service(
            python=sys.executable, path="/definitely/not/here/vol.py"
        )
    with pytest.raises(Volatility2NotConfigured, match="不存在"):
        Volatility2Service(command="/definitely/not/here/volatility")


def test_bundled_vol2_is_preferred_over_path_but_not_over_explicit_config(
    tmp_path, monkeypatch
):
    fake = tmp_path / "volatility_2.6_lin64_standalone"
    fake.write_text("#!/bin/sh\n", encoding="utf-8")
    fake.chmod(0o755)
    monkeypatch.setattr(
        "vol3_tui.vol2_service.bundled_vol2_command", lambda: fake
    )
    monkeypatch.setattr(
        "vol3_tui.vol2_service.shutil.which",
        lambda _name: "/should/not/use/volatility",
    )

    bundled = Volatility2Service()
    assert bundled.using_bundled is True
    assert bundled.base_argv == (str(fake),)

    explicit = Volatility2Service(command=str(fake))
    assert explicit.using_bundled is False
    assert explicit.base_argv == (str(fake),)


def test_bundled_vol2_runtime_loads_lsadump_and_its_options():
    command = bundled_vol2_command()
    if command is None:
        pytest.skip("bundled Volatility 2 runtime is not available on this host")
    service = Volatility2Service()
    assert service.using_bundled is True
    assert service.base_argv == (str(command),)
    catalog = service.load_catalog()
    assert catalog.version.startswith("2")
    names = {plugin.name for plugin in catalog.plugins}
    assert {"lsadump", "hashdump", "cachedump"} <= names
    specs = service.parameter_specs("lsadump")
    assert [(spec.name, spec.kind) for spec in specs] == [
        ("sys-offset", "string"),
        ("sec-offset", "string"),
    ]


def test_vol2_catalog_and_option_help_parsing():
    service = _service()
    catalog = service.load_catalog()
    assert catalog.version == "2.6.1"
    assert "lsadump" in {plugin.name for plugin in catalog.plugins}
    assert catalog.profiles[:2] == ("Win7SP1x64", "Win10x64")
    assert catalog.failures and "fake_optional" in catalog.failures[0]

    lsadump = service.parameter_specs("lsadump")
    assert [(spec.name, spec.kind) for spec in lsadump] == [
        ("sys-offset", "string"),
        ("sec-offset", "string"),
    ]
    assert all(spec.optional for spec in lsadump)

    pslist = service.parameter_specs("pslist")
    assert [(spec.name, spec.kind) for spec in pslist] == [
        ("pid", "string"),
        ("physical-offset", "bool"),
    ]

    echo = service.parameter_specs("echo")
    assert [(spec.name, spec.kind) for spec in echo] == [
        ("token", "string"),
        ("flag", "bool"),
    ]
    # Cached metadata must still return a fresh list.
    assert echo is not service.parameter_specs("echo")


def test_vol2_plugin_metadata_and_quick_list():
    catalog = _service().load_catalog()
    infos = build_plugin_infos(
        {plugin.name: plugin.description for plugin in catalog.plugins}
    )
    by_key = {plugin.key: plugin for plugin in infos}
    assert by_key["lsadump"].os == "windows"
    assert by_key["lsadump"].quick_label == "LSA 密钥"
    assert by_key["linux_pslist"].os == "linux"
    assert by_key["mac_pslist"].os == "mac"
    quick = quick_plugins_for_vol2(infos, "windows")
    assert [plugin.key for plugin in quick] == ["pslist", "lsadump", "psxview"]
    assert len(quick_plugins_for_vol2(infos, "unknown")) >= len(quick)


def test_vol2_command_builder_never_accepts_global_or_injected_options(tmp_path):
    with pytest.raises(Volatility2Error):
        build_vol2_argv(
            base_argv=(),
            plugin_name="lsadump",
            parameters={},
            image_path="image.raw",
            output_path=tmp_path / "out.json",
        )
    with pytest.raises(Volatility2Error):
        build_vol2_argv(
            base_argv=("volatility",),
            plugin_name="lsadump",
            parameters={"write": True},
            image_path="image.raw",
            output_path=tmp_path / "out.json",
        )
    with pytest.raises(Volatility2Error):
        build_vol2_argv(
            base_argv=("volatility",),
            plugin_name="lsadump;touch /tmp/x",
            parameters={},
            image_path="image.raw",
            output_path=tmp_path / "out.json",
        )
    with pytest.raises(Volatility2Error):
        build_vol2_argv(
            base_argv=("volatility",),
            plugin_name="lsadump",
            parameters={"profile": "Win7SP1x64"},
            image_path="image.raw",
            output_path=tmp_path / "out.json",
        )

    argv = build_vol2_argv(
        base_argv=("volatility",),
        plugin_name="echo",
        parameters={
            "token": "a b;c",
            "flag": True,
            "disabled": False,
            "empty": "",
            "offset": "0x10",
        },
        image_path="image.raw",
        output_path=tmp_path / "out file.json",
        profile="Win7SP1x64",
    )
    assert argv[:8] == [
        "volatility",
        "--filename=image.raw",
        "--output=json",
        f"--output-file={tmp_path / 'out file.json'}",
        "--profile=Win7SP1x64",
        "echo",
        "--token=a b;c",
        "--flag",
    ]
    assert "--offset=0x10" in argv
    assert "--disabled" not in argv
    assert "--empty" not in argv


def test_vol2_advanced_global_options_are_normalized_and_built_safely():
    assert normalize_vol2_global_options(
        {
            "dtb": " 0x1000 ",
            "force": True,
            "kdbg": "   ",
            "shift": None,
            "physical_shift": "",
        }
    ) == {"dtb": "0x1000", "force": True}
    with pytest.raises(Volatility2Error, match="不允许"):
        normalize_vol2_global_options({"write": True})

    specs = vol2_advanced_specs({"dtb": "0x1000", "force": True})
    defaults = {spec.name: spec.default for spec in specs}
    assert defaults["dtb"] == "0x1000"
    assert defaults["force"] is True
    assert defaults["kdbg"] is None
    assert defaults["virtual_shift"] is None

    argv = build_vol2_argv(
        base_argv=("volatility",),
        plugin_name="echo",
        parameters={},
        image_path="image.raw",
        output_path="out.json",
        profile="Win7SP1x64",
        global_options={
            "dtb": " 0x1000 ",
            "kdbg": "",
            "force": True,
        },
    )
    assert argv == [
        "volatility",
        "--filename=image.raw",
        "--output=json",
        "--output-file=out.json",
        "--profile=Win7SP1x64",
        "--dtb=0x1000",
        "--force",
        "echo",
    ]
    with pytest.raises(Volatility2Error, match="不允许"):
        build_vol2_argv(
            base_argv=("volatility",),
            plugin_name="echo",
            parameters={},
            image_path="image.raw",
            output_path="out.json",
            global_options={"write": True},
        )


def test_vol2_worker_passes_global_options_through_payload(tmp_path):
    job = PluginJob(
        image_path=tmp_path / "image.raw",
        plugin_name="echo",
        parameters={},
        output_dir=tmp_path,
        engine="vol2",
        vol2_argv=(sys.executable, str(FAKE_VOL2)),
        vol2_profile="Win7SP1x64",
        vol2_global_options={"dtb": "0x1000", "force": True},
    )
    assert job._payload()["vol2_global_options"] == {
        "dtb": "0x1000",
        "force": True,
    }
    job.start()
    events = _wait_job(job)
    result = events[-1].data
    rows = dict(result.rows)
    assert rows["dtb"] == '"0x1000"'
    assert rows["force"] == "true"


def test_vol2_worker_runs_fake_cli_and_formats_bytes(tmp_path):
    job = PluginJob(
        image_path=tmp_path / "image.raw",
        plugin_name="lsadump",
        parameters={"sys-offset": "0x1000"},
        output_dir=tmp_path,
        engine="vol2",
        vol2_argv=(sys.executable, str(FAKE_VOL2)),
        vol2_profile="Win7SP1x64",
    )
    payload = job._payload()
    assert payload["engine"] == "vol2"
    assert payload["vol2_argv"] == [sys.executable, str(FAKE_VOL2)]
    assert payload["vol2_profile"] == "Win7SP1x64"
    job.start()
    events = _wait_job(job)
    assert job.finished is True
    assert [event.kind for event in events].count("result") == 1
    result = events[-1].data
    assert result.columns == ["Item", "Data (hex)", "Data (ASCII)"]
    assert result.rows[0][0] == "DefaultPassword"
    assert "Hello." in result.rows[0][2]
    assert "Hello." not in result.rows[0][1]
    assert result.rows[1][1] == "01 02 03 04"
    assert result.rows[1][2] == "...."
    logs = [event.message for event in events if event.kind == "log"]
    assert any("running fake plugin lsadump" in message for message in logs)


def test_vol2_worker_reports_error_and_cancellation(tmp_path):
    failing = PluginJob(
        image_path=tmp_path / "image.raw",
        plugin_name="fail",
        parameters={},
        output_dir=tmp_path,
        engine="vol2",
        vol2_argv=(sys.executable, str(FAKE_VOL2)),
    )
    failing.start()
    events = _wait_job(failing)
    error = events[-1]
    assert error.kind == "error"
    assert error.data.needs_symbols is False
    assert "Volatility 2 插件 fail 执行失败" in error.data.message
    assert "simulated Vol2 failure" in error.data.message

    slow = PluginJob(
        image_path=tmp_path / "image.raw",
        plugin_name="slow",
        parameters={},
        output_dir=tmp_path,
        engine="vol2",
        vol2_argv=(sys.executable, str(FAKE_VOL2)),
    )
    slow.start()
    iterator = slow.iter_events()
    first = next(iterator)
    assert first.kind == "progress"
    started = time.monotonic()
    slow.cancel()
    remaining = list(iterator)
    assert remaining[-1].kind == "cancelled"
    assert time.monotonic() - started < 4.0
    assert slow.finished is True


def test_vol2_run_function_parameter_forwarding(tmp_path):
    table = run_vol2_plugin(
        base_argv=(sys.executable, str(FAKE_VOL2)),
        plugin_name="echo",
        parameters={"token": "abc", "flag": True},
        image_path=tmp_path / "image.raw",
        profile="WinXPSP2x86",
        output_dir=tmp_path,
        global_options={"dtb": "0x1000", "force": True},
    )
    assert table.columns == ["Option", "Value"]
    assert dict(table.rows) == {
        "dtb": '"0x1000"',
        "flag": "true",
        "force": "true",
        "token": '"abc"',
    }


@pytest.mark.asyncio
async def test_app_starts_directly_in_volatility2(tmp_path, synthetic_image):
    app = Vol3TuiApp(
        image_path=synthetic_image,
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
        assert app.engine == "vol2"
        assert app._vol2_version == "2.6.1"
        assert app.query_one("#engine-select", Select).value == "vol2"
        assert app.query_one("#vol2-bar").display is True
        assert app.query_one("#vol2-profile", Input).value == "Win7SP1x64"
        assert [plugin.key for plugin in app._quick_map] == [
            "pslist",
            "lsadump",
            "psxview",
        ]
        assert "Volatility 2 2.6.1" in str(
            app.query_one("#image-info").render()
        )

        # Opening the picker immediately after direct Vol2 startup must not
        # race against modal composition.
        app._open_vol2_profile_picker()
        await _wait_until(
            lambda: isinstance(app.screen, ProfilePickerScreen), pilot
        )
        await pilot.pause(0.2)
        picker = app.screen
        assert isinstance(picker, ProfilePickerScreen)
        picker.query_one("#profile-filter", Input).value = "Win10x64"
        await pilot.pause(0.2)
        await pilot.press("enter")
        await _wait_until(
            lambda: (
                not isinstance(app.screen, ProfilePickerScreen)
                and app._current_vol2_profile() == "Win10x64"
            ),
            pilot,
        )


@pytest.mark.asyncio
async def test_app_uses_bundled_vol2_out_of_the_box(tmp_path, synthetic_image):
    if bundled_vol2_command() is None:
        pytest.skip("bundled Volatility 2 runtime is not available on this host")
    app = Vol3TuiApp(
        image_path=synthetic_image,
        config=AppConfig(
            symbol_dirs=[], engine="vol2", vol2_profile="Win7SP1x64"
        ),
        config_path=tmp_path / "config.toml",
    )
    async with app.run_test(size=(140, 48)) as pilot:
        await _wait_until(
            lambda: app._bootstrap_ready and not app._bootstrap_in_progress,
            pilot,
        )
        assert app.engine == "vol2"
        assert app.vol2_service is not None
        assert app.vol2_service.using_bundled is True
        assert app._vol2_version == "2.6"
        assert any(plugin.key == "lsadump" for plugin in app.plugins)
        assert any(plugin.key == "cachedump" for plugin in app.plugins)
        lsadump = next(plugin for plugin in app.plugins if plugin.key == "lsadump")
        app._open_plugin_form(lsadump)
        await _wait_until(
            lambda: isinstance(app.screen, ParameterFormScreen),
            pilot,
        )
        screen = app.screen
        assert isinstance(screen, ParameterFormScreen)
        assert [spec.name for spec in screen.specs] == [
            "sys-offset",
            "sec-offset",
        ]
        log_text = " ".join(
            line.text if hasattr(line, "text") else str(line)
            for line in app.query_one("#log-panel").lines
        )
        log_text = " ".join(log_text.split())
        assert "内置 Linux x86_64 运行时" in log_text


@pytest.mark.asyncio
async def test_app_surfaces_missing_vol2_configuration(
    tmp_path, synthetic_image, monkeypatch
):
    monkeypatch.setattr(
        "vol3_tui.vol2_service.shutil.which", lambda _name: None
    )
    monkeypatch.setattr(
        "vol3_tui.vol2_service.bundled_vol2_command", lambda: None
    )
    app = Vol3TuiApp(
        image_path=synthetic_image,
        config=AppConfig(symbol_dirs=[], engine="vol2"),
        config_path=tmp_path / "config.toml",
    )
    async with app.run_test(size=(140, 48)) as pilot:
        await _wait_until(
            lambda: (
                app._load_error is not None
                and not app._bootstrap_in_progress
            ),
            pilot,
        )
        assert app.engine == "vol2"
        assert app._bootstrap_ready is False
        assert app.query_one("#engine-select", Select).disabled is False
        assert app.query_one("#vol2-bar").display is True
        image_text = str(app.query_one("#image-info").render())
        assert "镜像信息不可用" in image_text
        assert "未找到可用的 Volatility 2" in image_text


async def _wait_until(predicate, pilot, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        await pilot.pause(0.05)
    pytest.fail("condition was not met before timeout")


@pytest.mark.asyncio
async def test_app_switches_to_volatility2_runs_plugin_and_switches_back(
    tmp_path, synthetic_image
):
    app = Vol3TuiApp(
        image_path=synthetic_image,
        config=AppConfig(
            symbol_dirs=[],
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
        assert app.engine == "vol3"
        assert app.query_one("#vol2-bar").display is False
        select = app.query_one("#engine-select", Select)
        assert select.disabled is False

        select.value = "vol2"
        await _wait_until(
            lambda: (
                app.engine == "vol2"
                and app._bootstrap_ready
                and not app._bootstrap_in_progress
            ),
            pilot,
        )
        assert app.config.engine == "vol2"
        assert app._vol2_version == "2.6.1"
        assert app.query_one("#vol2-bar").display is True
        assert app.vol2_service is not None
        assert any(plugin.key == "lsadump" for plugin in app.plugins)
        assert "lsadump" in [plugin.key for plugin in app._quick_map]
        await pilot.press("f8")
        await pilot.pause(0.1)
        assert app.download_symbols is False
        assert not isinstance(app.screen, ConfirmScreen)
        image_text = str(app.query_one("#image-info").render())
        assert "Volatility 2 2.6.1" in image_text
        assert "Win7SP1x64" in image_text

        assert app.query_one("#vol2-actions").display is True
        assert app.query_one("#vol2-advanced").disabled is False
        profile_input = app.query_one("#vol2-profile", Input)
        assert profile_input.value == "Win7SP1x64"

        app._open_vol2_profile_picker()
        await _wait_until(
            lambda: isinstance(app.screen, ProfilePickerScreen), pilot
        )
        picker = app.screen
        assert isinstance(picker, ProfilePickerScreen)
        await pilot.pause(0.2)
        picker.query_one("#profile-filter", Input).value = "xp"
        await pilot.pause(0.2)
        await pilot.press("enter")
        await _wait_until(
            lambda: (
                not isinstance(app.screen, ProfilePickerScreen)
                and profile_input.value == "WinXPSP2x86"
                and app.config.vol2_profile == "WinXPSP2x86"
            ),
            pilot,
        )
        assert str(app.query_one("#image-info").render()).find("WinXPSP2x86") >= 0

        app._open_vol2_advanced_options()
        await _wait_until(
            lambda: isinstance(app.screen, ParameterFormScreen), pilot
        )
        advanced = app.screen
        assert isinstance(advanced, ParameterFormScreen)
        assert [spec.name for spec in advanced.specs] == [
            "dtb",
            "kdbg",
            "kpcr",
            "cookie",
            "shift",
            "physical_shift",
            "virtual_shift",
            "force",
        ]
        await pilot.pause(0.2)
        advanced.query_one("#param-widget-0", Input).value = "0x1000"
        advanced.query_one("#param-widget-7", Switch).value = True
        await pilot.pause(0.1)
        await pilot.click("#form-submit")
        await _wait_until(
            lambda: (
                not isinstance(app.screen, ParameterFormScreen)
                and app._vol2_global_options
                == {"dtb": "0x1000", "force": True}
            ),
            pilot,
        )
        assert "全局" in str(app.query_one("#image-info").render())

        lsadump = next(plugin for plugin in app.plugins if plugin.key == "lsadump")
        app._open_plugin_form(lsadump)
        await _wait_until(
            lambda: isinstance(app.screen, ParameterFormScreen),
            pilot,
        )
        screen = app.screen
        assert isinstance(screen, ParameterFormScreen)
        assert [spec.name for spec in screen.specs] == ["sys-offset", "sec-offset"]
        await pilot.pause(0.4)
        await pilot.click("#form-submit")
        await _wait_until(
            lambda: (
                not app.job_running
                and app.current_table is not None
            ),
            pilot,
        )
        assert app.current_table is not None
        assert app.current_table.columns == [
            "Item",
            "Data (hex)",
            "Data (ASCII)",
        ]
        assert app.current_table.rows[0][0] == "DefaultPassword"
        assert "Hello." in app.current_table.rows[0][2]
        assert "Hello." not in app.current_table.rows[0][1]
        assert app.detection.os == "linux"  # Vol2 must not run Vol3 OS confirmation
        logs = app.query_one("#log-panel").lines
        log_text = "\n".join(
            line.text if hasattr(line, "text") else str(line) for line in logs
        )
        assert "运行 Volatility 2 插件 lsadump" in log_text
        assert "Volatility 2 2.6.1 就绪" in log_text
        assert "WinXPSP2x86" in log_text

        export_path = tmp_path / "vol2-result.json"
        app._handle_export_result(
            ExportRequest(
                format="json",
                path=str(export_path),
                filtered_only=False,
                overwrite=True,
            )
        )
        await _wait_until(
            lambda: not app.export_running and export_path.exists(), pilot
        )
        exported = json.loads(export_path.read_text(encoding="utf-8"))
        assert exported["metadata"]["engine"] == "vol2"
        assert exported["metadata"]["profile"] == "WinXPSP2x86"
        assert exported["metadata"]["vol2_global_options"] == {
            "dtb": "0x1000",
            "force": True,
        }

        select = app.query_one("#engine-select", Select)
        # Switching with results asks for confirmation; first cancel and keep data.
        select.value = "vol3"
        await _wait_until(
            lambda: isinstance(app.screen, ConfirmScreen), pilot
        )
        await pilot.pause(0.3)
        await pilot.click("#confirm-no")
        await _wait_until(
            lambda: not isinstance(app.screen, ConfirmScreen), pilot
        )
        assert app.engine == "vol2"
        assert select.value == "vol2"
        assert app.current_table is not None

        select.value = "vol3"
        await _wait_until(
            lambda: isinstance(app.screen, ConfirmScreen), pilot
        )
        await pilot.pause(0.3)
        await pilot.click("#confirm-yes")
        await _wait_until(
            lambda: (
                app.engine == "vol3"
                and app._bootstrap_ready
                and not app._bootstrap_in_progress
            ),
            pilot,
        )
        assert app.config.engine == "vol3"
        assert app.query_one("#vol2-bar").display is False
        assert app.query_one("#vol2-actions").display is False
        assert app.query_one("#vol2-profile", Input).disabled is True
        assert app.detection.os == "linux"
        assert len(app.plugins) >= 50
