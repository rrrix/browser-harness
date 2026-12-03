import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from browser_harness import admin, auto_approve, macos


@pytest.fixture
def on_mac(monkeypatch):
    monkeypatch.setattr(auto_approve.platform, "system", lambda: "Darwin")


@pytest.fixture
def clock(monkeypatch):
    now = SimpleNamespace(value=100.0)
    monkeypatch.setattr(auto_approve.time, "monotonic", lambda: now.value)
    return now


def _answers(monkeypatch, *statuses):
    calls = []
    remaining = iter(statuses)

    def approve(browsers=None):
        calls.append(browsers)
        return next(remaining)

    monkeypatch.setattr(macos, "approve_remote_debugging", approve)
    return calls


def test_is_off_unless_the_setting_names_a_browser(on_mac):
    assert auto_approve.from_env({}) is None
    assert auto_approve.from_env({"BH_AUTO_APPROVE": "  "}) is None


def test_is_off_outside_macos(monkeypatch):
    monkeypatch.setattr(auto_approve.platform, "system", lambda: "Linux")

    assert auto_approve.from_env({"BH_AUTO_APPROVE": "Helium"}) is None


def test_rejects_a_name_that_is_not_a_known_browser(on_mac, capsys):
    assert auto_approve.from_env({"BH_AUTO_APPROVE": 'Finder" & "'}) is None

    err = capsys.readouterr().err
    assert "BH_AUTO_APPROVE" in err
    assert "Helium" in err


def test_presses_only_the_named_browser_and_only_once(on_mac, clock, monkeypatch):
    calls = _answers(monkeypatch, ("ready", None))
    approve = auto_approve.from_env({"BH_AUTO_APPROVE": "Helium"})

    approve()
    clock.value += 60
    approve()

    assert calls == [("Helium",)]


def test_retries_at_intervals_until_the_prompt_appears(on_mac, clock, monkeypatch):
    calls = _answers(monkeypatch, ("not-found", "retry"), ("ready", None))
    approve = auto_approve.from_env({"BH_AUTO_APPROVE": "Helium"})

    approve()
    approve()
    assert len(calls) == 1
    clock.value += auto_approve.INTERVAL
    approve()

    assert len(calls) == 2


def test_gives_up_after_the_attempt_limit(on_mac, clock, monkeypatch, capsys):
    calls = _answers(
        monkeypatch, *[("not-found", "retry")] * (auto_approve.ATTEMPTS + 5)
    )
    approve = auto_approve.from_env({"BH_AUTO_APPROVE": "Helium"})

    for _ in range(auto_approve.ATTEMPTS + 5):
        approve()
        clock.value += auto_approve.INTERVAL

    assert len(calls) == auto_approve.ATTEMPTS
    assert "click Allow" in capsys.readouterr().err


def test_stops_and_explains_when_approval_cannot_work(
    on_mac, clock, monkeypatch, capsys
):
    calls = _answers(monkeypatch, ("accessibility-required", "grant Accessibility"))
    approve = auto_approve.from_env({"BH_AUTO_APPROVE": "Helium"})

    approve()
    clock.value += 60
    approve()

    assert len(calls) == 1
    assert "grant Accessibility" in capsys.readouterr().err


def test_approval_script_is_limited_to_the_requested_browser(monkeypatch):
    monkeypatch.setattr(macos.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(macos, "daemon_browser_ready", lambda: False)
    monkeypatch.setattr(
        macos, "remote_debugging_toggle_profiles", lambda: [Path("/profiles/Helium")]
    )
    monkeypatch.setattr(macos, "_accessibility_trusted", lambda: True)
    scripts = []
    monkeypatch.setattr(
        macos.subprocess,
        "run",
        lambda *a, **k: (
            scripts.append(k["input"])
            or SimpleNamespace(returncode=0, stdout="ready\n", stderr="")
        ),
    )

    assert macos.approve_remote_debugging(browsers=("Helium",)) == ("ready", None)

    assert 'set browserNames to {"Helium"}' in scripts[0]
    assert "Google Chrome" not in scripts[0]


def test_unknown_browser_never_reaches_the_script(monkeypatch):
    monkeypatch.setattr(macos.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(
        macos.subprocess, "run", lambda *a, **k: pytest.fail("must not run")
    )

    with pytest.raises(ValueError, match="Finder"):
        macos.approve_remote_debugging(browsers=("Finder",))


def _park_daemon(tmp_path, monkeypatch, local=True):
    log_file = tmp_path / "daemon.log"
    log_file.write_text("handshake-wait: click Allow")
    pid_file = tmp_path / "daemon.pid"
    pid_file.write_text(str(os.getpid()))
    monkeypatch.setattr(
        admin, "_log_tail", lambda name=None: "handshake-wait: click Allow"
    )
    monkeypatch.setattr(admin.ipc, "log_path", lambda name: log_file)
    monkeypatch.setattr(admin.ipc, "pid_path", lambda name: pid_file)
    monkeypatch.setattr(admin, "_is_daemon_process", lambda p: True)
    monkeypatch.setattr(admin, "_is_local_chrome_mode", lambda env: local)
    monkeypatch.setattr(admin, "_check_cdp_endpoint", lambda *a: None)
    polls = iter([False, False, False])
    monkeypatch.setattr(admin, "daemon_alive", lambda name=None: next(polls, True))


def test_connecting_presses_the_prompt_while_the_daemon_waits(
    on_mac, tmp_path, monkeypatch
):
    _park_daemon(tmp_path, monkeypatch)
    monkeypatch.setenv("BH_AUTO_APPROVE", "Helium")
    calls = _answers(monkeypatch, ("ready", None))

    admin.ensure_daemon(wait=5.0)

    assert calls == [("Helium",)]


def test_connecting_leaves_the_prompt_to_the_person_by_default(
    on_mac, tmp_path, monkeypatch
):
    _park_daemon(tmp_path, monkeypatch)
    monkeypatch.delenv("BH_AUTO_APPROVE", raising=False)
    calls = _answers(monkeypatch)

    admin.ensure_daemon(wait=5.0)

    assert calls == []


def test_connecting_to_a_remote_browser_never_presses_a_local_prompt(
    on_mac, tmp_path, monkeypatch
):
    _park_daemon(tmp_path, monkeypatch, local=False)
    monkeypatch.setenv("BH_AUTO_APPROVE", "Helium")
    calls = _answers(monkeypatch)

    admin.ensure_daemon(wait=5.0)

    assert calls == []
