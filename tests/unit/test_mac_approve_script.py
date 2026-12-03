import subprocess
from pathlib import Path

import pytest

from browser_harness import macos


@pytest.fixture
def pending_prompt(monkeypatch):
    monkeypatch.setattr(macos.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(macos, "daemon_browser_ready", lambda: False)
    monkeypatch.setattr(
        macos, "remote_debugging_toggle_profiles", lambda: [Path("/profiles/Helium")]
    )


def _osascript_times_out(monkeypatch):
    def run(*args, **kwargs):
        raise subprocess.TimeoutExpired(["osascript"], 5)

    monkeypatch.setattr(macos.subprocess, "run", run)


def test_script_lists_processes_once_instead_of_probing_each_browser():
    assert "exists process" not in macos._APPLESCRIPT
    assert macos._APPLESCRIPT.count("name of every process") == 1


def test_timeout_with_accessibility_granted_is_reported_as_a_timeout(
    monkeypatch, pending_prompt
):
    monkeypatch.setattr(macos, "_accessibility_trusted", lambda: True)
    _osascript_times_out(monkeypatch)

    status, detail = macos.approve_remote_debugging()

    assert status == "timeout"
    assert "System Events" in detail
    assert "Automation" in detail


def test_timeout_with_unknown_accessibility_is_reported_as_accessibility(
    monkeypatch, pending_prompt
):
    monkeypatch.setattr(macos, "_accessibility_trusted", lambda: None)
    _osascript_times_out(monkeypatch)

    status, detail = macos.approve_remote_debugging()

    assert status == "accessibility-required"
    assert "Accessibility" in detail
