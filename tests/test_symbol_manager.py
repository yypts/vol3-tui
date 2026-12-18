"""Tests for read-only image inspection and local symbol directory handling."""

from __future__ import annotations

from pathlib import Path


from vol3_tui.symbol_manager import (
    OsDetection,
    SymbolManager,
    SymbolStatus,
    configure_volatility_symbol_paths,
    detect_image_format,
    detect_os,
    human_size,
)
from vol3_tui.config import normalize_symbol_dirs


def _write(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_search_dirs_keep_custom_order_and_deduplicate(tmp_path):
    custom = tmp_path / "custom"
    custom.mkdir()
    manager = SymbolManager(
        [str(custom), f"{custom}/", str(tmp_path / "second")],
        builtin_dirs=[str(tmp_path / "builtin")],
    )
    assert manager.search_dirs() == [
        str(custom.absolute()),
        str((tmp_path / "second").absolute()),
        str((tmp_path / "builtin").absolute()),
    ]
    assert manager.symbol_dirs == [str(custom.absolute()), str((tmp_path / "second").absolute())]


def test_symbol_status_counts_isf_per_os_and_distinguishes_other_os(tmp_path):
    root = tmp_path / "symbols"
    _write(root / "linux" / "kernel-a.json", b"{}")
    _write(root / "linux" / "kernel-b.json.xz", b"not really xz")
    _write(root / "windows" / "ntkrnlmp.pdb" / "GUID.json.gz", b"x")
    (root / "linux" / "not-an-isf.txt").write_text("ignore", encoding="utf-8")
    manager = SymbolManager([str(root)], builtin_dirs=[])

    linux = manager.status(
        OsDetection(os="linux", confidence="medium", banner="Linux version test")
    )
    assert linux.isf_count == 3
    assert linux.os_isf_count == 2
    assert linux.has_symbols is True
    assert "2 个 Linux ISF" in linux.summary
    assert linux.banner == "Linux version test"

    windows = manager.status(OsDetection(os="windows", confidence="medium"))
    assert windows.isf_count == 3
    assert windows.os_isf_count == 1

    unknown = manager.status(OsDetection())
    assert unknown.isf_count == 3
    assert unknown.os_isf_count == 0
    assert unknown.has_symbols is False
    assert "OS 未识别" in unknown.summary


def test_missing_hint_changes_wording_when_downloads_are_explicitly_enabled(tmp_path):
    manager = SymbolManager([], builtin_dirs=[])
    linux_detection = OsDetection(
        os="linux", confidence="medium", banner="Linux version 6.1.0-test"
    )
    linux_hint = manager.missing_hint(linux_detection, download_enabled=True)
    assert "主要支持 Windows PDB" in linux_hint
    assert "网络下载已禁用" not in linux_hint

    windows_detection = OsDetection(os="windows", confidence="medium")
    windows_hint = manager.missing_hint(windows_detection, download_enabled=True)
    assert "Microsoft Symbol Server" in windows_hint
    assert "已显式允许联网下载" in windows_hint


def test_missing_hint_is_actionable_and_contains_version_and_directories(tmp_path):
    root = tmp_path / "symbols"
    root.mkdir()
    detection = OsDetection(
        os="linux",
        confidence="medium",
        banner="Linux version 6.1.0-test (builder@host) #1 SMP",
    )
    manager = SymbolManager([str(root)], builtin_dirs=[])
    status = SymbolStatus(
        os="linux",
        search_dirs=(str(root),),
        isf_count=0,
        os_isf_count=0,
        banner=detection.banner,
    )
    hint = manager.missing_hint(detection, status)
    assert "Linux version 6.1.0-test" in hint
    assert str(root) in hint
    assert "dwarf2json" in hint
    assert "--symbol-dirs" in hint
    assert "F3" in hint
    assert "网络下载已禁用" in hint
    assert "已搜索目录" in hint


def test_image_format_signature_detection():
    assert detect_image_format(b"AVML...") == "AVML"
    assert detect_image_format(b"EMiL....") == "LiME"
    assert detect_image_format(b"\x7fELFxxxx") == "ELF core"
    assert detect_image_format(b"MDMP....") == "Windows crash dump"
    assert detect_image_format(b"random bytes") == "raw/dd"


def test_detect_linux_os_and_extracts_banner(tmp_path):
    image = _write(
        tmp_path / "memory.raw",
        b"\x00" * 64
        + b"Linux version 6.1.0-demo (builder@host) #1 SMP PREEMPT\n",
    )
    detection = detect_os(image)
    assert detection.os == "linux"
    assert detection.image_format == "raw/dd"
    assert detection.confidence in {"medium", "high"}
    assert detection.banner == "Linux version 6.1.0-demo (builder@host) #1 SMP PREEMPT"


def test_detect_windows_os_from_kernel_signatures(tmp_path):
    image = _write(
        tmp_path / "memory.raw",
        b"ntoskrnl.exe\x00SystemRoot\\Windows\\System32\\ntdll.dll\x00Windows NT",
    )
    detection = detect_os(image)
    assert detection.os == "windows"
    assert detection.confidence == "high"
    assert detection.banner == ""


def test_avml_header_is_reported_even_when_os_is_unknown(tmp_path):
    image = _write(tmp_path / "memory.avml", b"AVML" + b"\x00" * 100)
    detection = detect_os(image)
    assert detection.image_format == "AVML"
    assert detection.os == "unknown"
    assert detection.label == "未识别 OS"


def test_empty_and_unknown_images_do_not_guess(tmp_path):
    empty = tmp_path / "empty"
    empty.write_bytes(b"")
    assert detect_os(empty).os == "unknown"
    random = _write(tmp_path / "random.bin", b"\x01\x02\x03" * 100)
    detection = detect_os(random)
    assert detection.os == "unknown"
    assert detection.confidence == "unknown"


def test_confirmed_detection_records_evidence():
    detection = OsDetection(os="unknown", confidence="unknown")
    confirmed = detection.confirmed("windows", "windows.pslist.PsList 执行成功")
    assert confirmed.os == "windows"
    assert confirmed.confidence == "confirmed"
    assert "windows.pslist.PsList 执行成功" in confirmed.evidence
    assert "插件已确认" in confirmed.label


def test_human_size():
    assert human_size(0) == "0 B"
    assert human_size(1024) == "1.00 KiB"
    assert human_size(1024 * 1024) == "1.00 MiB"
    assert human_size(1024**3) == "1.00 GiB"


def test_normalize_symbol_dirs_expands_user(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    result = normalize_symbol_dirs(["~/symbols", "~/symbols/"])
    assert result == [str(tmp_path / "symbols")]


def test_volatility_symbol_paths_include_custom_directories(tmp_path):
    from volatility3 import symbols
    from volatility3.framework import constants

    original_paths = list(constants.SYMBOL_BASEPATHS)
    original_module_paths = list(symbols.__path__)
    try:
        custom = str(tmp_path / "custom-symbols")
        paths = configure_volatility_symbol_paths([custom])
        assert paths[0] == custom
        assert custom in paths
        assert constants.SYMBOL_BASEPATHS == paths
        assert list(symbols.__path__) == paths
    finally:
        constants.SYMBOL_BASEPATHS = original_paths
        symbols.__path__ = original_module_paths
