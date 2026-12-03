"""Opt-in macOS approval of one named browser's remote debugging prompt.

Set BH_AUTO_APPROVE to a browser's process name, such as "Helium", and a local connection that is waiting on
that browser's prompt presses Allow once. The prompt does not say which program asked, so while a connection
waits, another program's prompt in the same browser could be the one that is pressed.
"""

from __future__ import annotations

import platform
import sys
import time
from collections.abc import Mapping

from . import macos

SETTING = "BH_AUTO_APPROVE"
INTERVAL = 1.0
ATTEMPTS = 15


class AutoApprover:
    """Press Allow at most once for one connection; call it from the wait loop."""

    def __init__(self, browser: str):
        self.browser = browser
        self._attempts = 0
        self._next_attempt = 0.0
        self._done = False

    def __call__(self) -> None:
        if self._done or time.monotonic() < self._next_attempt:
            return
        self._attempts += 1
        status, detail = macos.approve_remote_debugging(browsers=(self.browser,))
        self._next_attempt = time.monotonic() + INTERVAL
        if status == "ready":
            self._done = True
        elif status != "not-found":
            self._stop(f"{status}: {detail}")
        elif self._attempts >= ATTEMPTS:
            self._stop(f"no prompt found in {self.browser}")

    def _stop(self, reason: str) -> None:
        self._done = True
        print(
            f"browser-harness: automatic approval stopped ({reason}); click Allow in {self.browser} to continue.",
            file=sys.stderr,
        )


def from_env(env: Mapping[str, str]) -> AutoApprover | None:
    """The approver that BH_AUTO_APPROVE asks for, or None when a person approves."""
    browser = env.get(SETTING, "").strip()
    if not browser or platform.system() != "Darwin":
        return None
    if browser not in macos._BROWSER_PROCESSES:
        print(
            f"browser-harness: ignoring {SETTING}={browser!r}; use one of: {', '.join(macos._BROWSER_PROCESSES)}",
            file=sys.stderr,
        )
        return None
    return AutoApprover(browser)
