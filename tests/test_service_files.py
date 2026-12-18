"""Tests for service-side file safety and offline enforcement."""

from __future__ import annotations

from volatility3.framework import constants
from volatility3.framework.symbols.windows.pdbutil import PDBUtility

from vol3_tui.volatility_service import VolatilityService


def test_plugin_file_handler_writes_inside_export_dir_without_overwrite(tmp_path):
    handler_class = VolatilityService._configure_offline_file_handler(tmp_path)

    first = handler_class("dump.bin")
    first.write(b"first")
    first.close()
    second = handler_class("dump.bin")
    second.write(b"second")
    second.close()

    assert (tmp_path / "dump.bin").read_bytes() == b"first"
    assert (tmp_path / "dump-1.bin").read_bytes() == b"second"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["dump-1.bin", "dump.bin"]


def test_plugin_file_handler_removes_path_components(tmp_path):
    handler_class = VolatilityService._configure_offline_file_handler(tmp_path)
    handler = handler_class("../../escaped.bin")
    handler.write(b"safe")
    handler.close()
    assert (tmp_path / "escaped.bin").read_bytes() == b"safe"
    assert not (tmp_path.parent / "escaped.bin").exists()


def test_offline_enforcement_disables_volatility_pdb_download(monkeypatch):
    monkeypatch.setattr(constants, "OFFLINE", False)
    monkeypatch.setattr(constants, "REMOTE_ISF_URL", "http://example.invalid/banners")
    VolatilityService.enforce_offline()
    assert constants.OFFLINE is True
    assert constants.REMOTE_ISF_URL is None
    assert getattr(PDBUtility.download_pdb_isf, "__name__", "") == "_disabled_pdb_download"


def test_explicit_download_mode_restores_original_pdb_download(monkeypatch):
    monkeypatch.setattr(constants, "OFFLINE", True)
    try:
        VolatilityService.enforce_offline(allow_download=True)
        assert constants.OFFLINE is False
        assert getattr(PDBUtility.download_pdb_isf, "__name__", "") == "download_pdb_isf"
        VolatilityService.enforce_offline(allow_download=False)
        assert constants.OFFLINE is True
        assert getattr(PDBUtility.download_pdb_isf, "__name__", "") == "_disabled_pdb_download"
    finally:
        VolatilityService.enforce_offline()
