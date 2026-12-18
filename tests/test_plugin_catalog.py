"""Tests for plugin catalog classification, quick entries and filtering."""

from __future__ import annotations

from vol3_tui.plugin_catalog import (
    PluginInfo,
    available_categories,
    categorize,
    filter_plugins,
    os_for_shortcut,
    quick_plugins_for,
)


def _info(key: str, shortcut: str, os_name: str, category: str) -> PluginInfo:
    return PluginInfo(
        key=key,
        shortcut=shortcut,
        os=os_name,
        category=category,
        description=f"description for {shortcut}",
    )


def test_categories_and_operating_systems_are_derived_from_shortcut():
    assert os_for_shortcut("windows.registry.hivelist") == "windows"
    assert os_for_shortcut("linux.pslist") == "linux"
    assert os_for_shortcut("frameworkinfo") == "unknown"
    assert categorize("windows.netscan") == "Windows / 网络"
    assert categorize("windows.pslist") == "Windows / 进程"
    assert categorize("windows.registry.hivelist") == "Windows / 文件与注册表"
    assert categorize("linux.sockstat") == "Linux / 网络"
    assert categorize("linux.bash") == "Linux / 进程"


def test_quick_plugins_are_restricted_to_the_requested_os():
    plugins = [
        _info(
            "windows.pslist.PsList",
            "windows.pslist",
            "windows",
            "Windows / 进程",
        ),
        _info("linux.pslist.PsList", "linux.pslist", "linux", "Linux / 进程"),
        _info("linux.bash.Bash", "linux.bash", "linux", "Linux / 进程"),
    ]
    windows = quick_plugins_for(plugins, "windows")
    linux = quick_plugins_for(plugins, "linux")
    unknown = quick_plugins_for(plugins, "unknown")
    assert [item.shortcut for item in windows] == ["windows.pslist"]
    assert [item.shortcut for item in linux] == ["linux.pslist", "linux.bash"]
    assert {item.shortcut for item in unknown} == {
        "windows.pslist",
        "linux.pslist",
        "linux.bash",
    }


def test_filtering_uses_name_description_category_and_exact_category():
    plugins = [
        _info(
            "windows.pslist.PsList",
            "windows.pslist",
            "windows",
            "Windows / 进程",
        ),
        _info("linux.pslist.PsList", "linux.pslist", "linux", "Linux / 进程"),
        _info("linux.sockstat.Sockstat", "linux.sockstat", "linux", "Linux / 网络"),
    ]
    assert [item.shortcut for item in filter_plugins(plugins, "DESCRIPTION")] == [
        "windows.pslist",
        "linux.pslist",
        "linux.sockstat",
    ]
    assert [item.shortcut for item in filter_plugins(plugins, "sock")] == [
        "linux.sockstat"
    ]
    assert [item.shortcut for item in filter_plugins(plugins, category="Linux / 网络")] == [
        "linux.sockstat"
    ]
    assert len(filter_plugins(plugins, category="all")) == 3


def test_available_categories_are_order_stable_and_omit_absent_groups():
    plugins = [
        _info("linux.pslist.PsList", "linux.pslist", "linux", "Linux / 进程"),
        _info("windows.pslist.PsList", "windows.pslist", "windows", "Windows / 进程"),
    ]
    categories = available_categories(plugins)
    assert categories == ["Windows / 进程", "Linux / 进程"]
