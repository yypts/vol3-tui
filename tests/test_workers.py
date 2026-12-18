"""Tests for the subprocess job protocol, cancellation and errors."""

from __future__ import annotations

import sys
import time

from vol3_tui.workers import PluginJob


class ProbeJob(PluginJob):
    def _command(self) -> list[str]:
        return [sys.executable, "-m", "tests.worker_probe"]


def _job(scenario: str, *, download_symbols: bool = False) -> ProbeJob:
    return ProbeJob(
        image_path="/tmp/not-used.raw",
        plugin_name=scenario,
        parameters={},
        symbol_dirs=[],
        output_dir=None,
        download_symbols=download_symbols,
    )


def test_job_payload_carries_the_opt_in_download_flag():
    assert _job("probe_result")._payload()["download_symbols"] is False
    assert _job("probe_result", download_symbols=True)._payload()["download_symbols"] is True


def test_progress_log_and_result_events_are_decoded():
    job = _job("probe_result")
    job.start()
    events = list(job.iter_events())
    assert [event.kind for event in events] == ["progress", "log", "result"]
    assert events[0].percent == 25
    assert events[0].message == "first step"
    assert events[1].level == 20
    assert events[1].message == "probe log line"
    table = events[-1].data
    assert table.columns == ["PID", "Name"]
    assert table.rows == [[4, "System"], [8, "child"]]
    assert job.finished is True


def test_structured_error_event_is_decoded():
    job = _job("probe_error")
    job.start()
    events = list(job.iter_events())
    assert len(events) == 1
    event = events[0]
    assert event.kind == "error"
    assert event.data.message == "missing symbol table"
    assert event.data.detail == "probe detail"
    assert event.data.needs_symbols is True
    assert job.finished is True


def test_abnormal_exit_is_reported_instead_of_hanging():
    job = _job("probe_crash")
    job.start()
    events = list(job.iter_events())
    assert events
    event = events[-1]
    assert event.kind == "error"
    assert "退出码 7" in event.data.message
    assert "probe crashed on purpose" in event.data.detail
    assert job.finished is True


def test_cancel_terminates_sleeping_worker_and_reports_cancelled():
    job = _job("probe_sleep")
    job.start()
    iterator = job.iter_events()
    first = next(iterator)
    assert first.kind == "progress"
    time.sleep(0.1)
    started = time.monotonic()
    job.cancel()
    assert job.cancel_requested is True
    remaining = list(iterator)
    elapsed = time.monotonic() - started
    assert remaining[-1].kind == "cancelled"
    assert elapsed < 4.0
    assert job.finished is True
