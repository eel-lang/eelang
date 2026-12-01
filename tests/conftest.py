"""Session fixture: leave the background process as we found it."""

from __future__ import annotations

import pytest

from eel.compiler import DAEMON

from platform_support import UNIX_SOCKETS


@pytest.fixture(scope="session", autouse=True)
def _daemon_lifecycle():
    if not UNIX_SOCKETS:
        # no unix sockets: there is no compiler daemon
        yield
        return
    was_running = DAEMON.ping() is not None
    yield
    if not was_running:
        DAEMON.stop()
