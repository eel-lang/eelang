"""Session fixtures: leave the machine as we found it — the background process and /tmp.

The daemon tests stop the compiler daemon to start from a clean slate; a daemon that was
running before the suite is brought back afterwards, and one that was not is stopped.
The temp projects the tests build in are removed when the session ends.
"""

from __future__ import annotations

import shutil
import tempfile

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
    DAEMON.ensure() if was_running else DAEMON.stop()


@pytest.fixture(scope="session", autouse=True)
def _temp_projects():
    """Every directory a test makes with `tempfile.mkdtemp` — a project to build, a probe's
    output — goes when the session ends. Only this session's own: what another process made
    in /tmp is not touched."""
    made = []
    mkdtemp = tempfile.mkdtemp

    def remembering(*args, **kwargs):
        path = mkdtemp(*args, **kwargs)
        made.append(path)
        return path

    tempfile.mkdtemp = remembering
    yield
    tempfile.mkdtemp = mkdtemp
    for path in made:
        shutil.rmtree(path, ignore_errors=True)
