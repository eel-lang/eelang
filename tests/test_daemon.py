"""The compiler daemon (an Erlang VM on a unix socket): the only background process.

A build starts it on demand; the next commands — each a fresh Python process — reuse it;
a daemon of another compiler build is restarted, never reused; it is detached from the
command that started it and leaves by itself when no client comes for a while.

Everything here goes through the public surface: `build()`, `DAEMON`, `python -m eel`.
"""

from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import time

import pytest

from eel import etf
from eel.compiler import DAEMON, PROTOCOL, build, daemon_pid_file, daemon_socket
from eel.errors import CompilerBug
from eel.term import Atom

from platform_support import ROOT, needs_unix_sockets

pytestmark = needs_unix_sockets


@pytest.fixture
def clean_processes():
    DAEMON.stop()
    yield
    DAEMON.stop()


def _project(tmp_path: pathlib.Path) -> pathlib.Path:
    proj = tmp_path / "app"
    (proj / "src").mkdir(parents=True)
    (proj / "src" / "hello.eel").write_text('def hello():\n    "hi"\n')
    return proj


def _pid() -> str:
    return daemon_pid_file().read_text().strip()


def _cli(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "eel", *args],
        cwd=ROOT, check=check, capture_output=True, text=True,
    )


def _alive(pid: str) -> bool:
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    return True


# --- one set of forms the linter rejects, for both compilers ---

_REJECTED = [
    (Atom("attribute"), 0, Atom("module"), Atom("t")),
    (Atom("attribute"), 0, Atom("export"), [(Atom("m"), 0)]),
    (Atom("attribute"), 0, Atom("file"), ("src/t.eel", 0)),
    (Atom("function"), 2, Atom("m"), 0, [
        (Atom("clause"), 2, [], [],
         [(Atom("call"), 3, (Atom("atom"), 3, Atom("nope")), [])]),
    ]),
]
_REJECTED_TEXT = (
    "src/t.eel:3: the generated Erlang was rejected — "
    "this is a compiler bug (undefined function nope/0)"
)


# --- started on demand, reused across commands ---


def test_a_build_starts_the_daemon_on_demand(clean_processes, tmp_path):
    """The first build starts the daemon — and compiles everything through it, the runtime
    included: the runtime used to go to an escript inside the process first, and only then
    the daemon was started beside it."""
    from eel.compiler import COMPILER

    assert DAEMON.ping() is None
    starts = COMPILER.starts
    build(_project(tmp_path))
    assert COMPILER.starts == starts             # nothing was compiled in-process
    info = DAEMON.ping()
    assert info is not None and info["version"] == str(PROTOCOL)
    assert daemon_socket().exists() and daemon_pid_file().exists()


def test_builds_reuse_the_running_daemon(clean_processes, tmp_path):
    proj = _project(tmp_path)
    DAEMON.start()
    build(proj)
    pid = _pid()

    # edit the source so the second build really compiles something
    (proj / "src" / "hello.eel").write_text('def hello():\n    "hi again"\n')
    build(proj)
    assert _pid() == pid                       # the same Erlang process
    assert int(DAEMON.ping()["compiled"]) == 2


def test_the_daemon_outlives_the_command_that_started_it(clean_processes, tmp_path):
    """`eel build` exits right away; the VM stays for the next command, in another process."""
    proj = _project(tmp_path)
    _cli("build", str(proj))
    pid = _pid()

    status = _cli("daemon", "status")
    assert "running" in status.stdout
    assert _pid() == pid
    assert DAEMON.ping() is not None          # seen from this process too


def test_daemon_start_status_stop(clean_processes):
    off = _cli("daemon", "status", check=False)
    assert off.returncode == 1 and "not running" in off.stdout

    started = _cli("daemon", "start")
    assert "running" in started.stdout
    pid = _pid()

    again = _cli("daemon", "start")           # already running: nothing starts twice
    assert "running" in again.stdout
    assert _pid() == pid

    stopped = _cli("daemon", "stop")
    assert "stopped" in stopped.stdout
    assert not _alive(pid)
    assert not daemon_socket().exists() and not daemon_pid_file().exists()


def test_daemon_stop_and_restart(clean_processes, tmp_path):
    proj = _project(tmp_path)
    DAEMON.start()
    build(proj)
    assert daemon_socket().exists()

    assert DAEMON.stop() is True
    assert not daemon_socket().exists()
    assert DAEMON.ping() is None

    DAEMON.start()
    assert DAEMON.ping() is not None


def test_a_daemon_of_another_compiler_build_is_restarted(clean_processes, monkeypatch):
    """`ping` answers with the fingerprint of the escript the daemon runs: a client of
    another build never reuses it."""
    DAEMON.start()
    before = _pid()
    assert DAEMON.ping()["build"] == DAEMON.fingerprint()

    monkeypatch.setattr(DAEMON, "fingerprint", staticmethod(lambda: "another-build"))
    DAEMON.ensure()
    assert DAEMON.ping()["build"] == "another-build"
    assert _pid() != before                 # a new Erlang VM; the old one was asked to leave
    assert not _alive(before)


def test_no_daemon_flag_keeps_everything_off(clean_processes, tmp_path):
    proj = _project(tmp_path)
    _cli("build", str(proj), "--no-daemon")
    assert not daemon_socket().exists()
    assert DAEMON.ping() is None


# --- errors ---


def test_compile_error_through_daemon(clean_processes, tmp_path):
    DAEMON.start()
    blob = tmp_path / "t.etf"
    blob.write_bytes(etf.encode([(str(tmp_path / "t"), _REJECTED, "src/t.eel")]))

    with pytest.raises(CompilerBug) as exc:
        DAEMON.compile(blob, False)
    assert str(exc.value) == _REJECTED_TEXT
    assert DAEMON.ping() is not None           # the daemon survives an error


def test_the_same_error_through_the_in_process_escript(tmp_path):
    """The daemon and the in-process escript report one rejected form identically."""
    from eel.compiler import COMPILER

    blob = tmp_path / "t.etf"
    blob.write_bytes(etf.encode([(str(tmp_path / "t"), _REJECTED, "src/t.eel")]))
    with pytest.raises(CompilerBug) as in_process:
        COMPILER.compile(blob, False)

    with pytest.raises(CompilerBug) as through_daemon:
        DAEMON.compile(blob, False, autostart=True)
    assert str(through_daemon.value) == _REJECTED_TEXT == str(in_process.value)


def test_compile_without_a_daemon_does_not_start_one(clean_processes, tmp_path):
    """`autostart` is off: a missing daemon is `DaemonUnavailable`, the caller decides."""
    from eel.compiler import DaemonUnavailable

    blob = tmp_path / "t.etf"
    blob.write_bytes(etf.encode([]))
    with pytest.raises(DaemonUnavailable):
        DAEMON.compile(blob, False)
    assert DAEMON.ping() is None


# --- the idle exit: a forgotten daemon does not stay forever ---

IDLE_MS = "1500"


def test_the_daemon_exits_when_idle(clean_processes, monkeypatch):
    monkeypatch.setenv("EEL_DAEMON_IDLE_MS", IDLE_MS)
    DAEMON.start()
    proc = DAEMON._proc                 # started by this process: we can wait for it
    pid = _pid()
    assert daemon_socket().exists()

    proc.wait(timeout=30)               # nobody came: it leaves by itself
    assert not _alive(pid)
    assert not daemon_socket().exists()
    assert not daemon_pid_file().exists()
    assert DAEMON.ping() is None


def test_a_client_resets_the_idle_clock(clean_processes, monkeypatch):
    monkeypatch.setenv("EEL_DAEMON_IDLE_MS", IDLE_MS)
    DAEMON.start()
    proc = DAEMON._proc
    # three pings, each well inside the idle period: the daemon stays for all of them
    for _ in range(3):
        time.sleep(0.4)
        assert DAEMON.ping() is not None, "the daemon left while clients were still coming"
    proc.wait(timeout=30)               # and leaves once they stop
    assert DAEMON.ping() is None


def test_the_idle_clock_starts_when_the_last_client_was_served(clean_processes, monkeypatch, tmp_path):
    """A request may take long — that is work, not idleness. The clock used to start when
    the client connected, so a build that compiled for longer than the idle period found
    the daemon gone when it came back."""
    monkeypatch.setenv("EEL_DAEMON_IDLE_MS", "500")
    blob = _heavy_blob(tmp_path)      # prepared first: the daemon must not idle while we cook
    DAEMON.start()
    proc, pid = DAEMON._proc, _pid()

    DAEMON.compile(blob, False)       # compiles for well over half a second
    assert _pid() == pid and DAEMON.ping() is not None      # still here, for the next command
    proc.wait(timeout=30)             # and leaves half a second after it was last used
    assert not _alive(pid)
    assert DAEMON.ping() is None


# --- whose files are they: two clients at once, a client that gave up on a busy daemon ---


def test_a_daemon_leaves_files_that_are_no_longer_its_own(clean_processes, monkeypatch):
    """A client that gave up on a busy daemon may find it idle later — with another daemon
    in its place. When it leaves, the socket and the pid file are not its to remove."""
    monkeypatch.setenv("EEL_DAEMON_IDLE_MS", IDLE_MS)
    DAEMON.start()
    proc, pid = DAEMON._proc, _pid()
    daemon_pid_file().write_text("424242")           # another daemon has taken over

    proc.wait(timeout=30)                            # it leaves…
    assert not _alive(pid)
    assert daemon_socket().exists()                  # …and the files stay
    assert daemon_pid_file().read_text() == "424242"


def test_stop_removes_only_the_files_of_the_daemon_it_stopped(clean_processes, monkeypatch):
    """While one client stops the daemon, another may already have started a new one: the
    first client's cleanup must not take the new daemon's files away."""
    from eel.compiler import DaemonUnavailable

    _cli("daemon", "start")                         # not this process's child: nothing to reap
    old = _pid()

    def a_new_daemon_takes_over(term):
        daemon_pid_file().write_text("424242")
        raise DaemonUnavailable("the daemon is gone")
    monkeypatch.setattr(DAEMON, "_request", a_new_daemon_takes_over)

    assert DAEMON.stop() is False
    assert daemon_pid_file().read_text() == "424242"


# --- a reply can take long ---


def _heavy_blob(tmp_path: pathlib.Path, functions: int = 20) -> pathlib.Path:
    """An ETF blob of a module that takes a while to compile: long `elif` chains."""
    from eel import emit, frontend

    chain = "    v = 0\n" + "".join(
        f"    {'if' if i == 0 else 'elif'} c > {i}:\n        v = v + {i}\n" for i in range(150)
    ) + "    v\n"
    source = "".join(f"def heavy_{k}(c):\n{chain}" for k in range(functions))
    forms = emit.module_forms(frontend.parse_module(source, "src/heavy.eel", "heavy"))
    blob = tmp_path / "heavy.etf"
    blob.write_bytes(etf.encode([(str(tmp_path / "heavy"), forms, "src/heavy.eel")]))
    return blob


def test_the_client_waits_for_a_reply():
    """The daemon serves one request at a time: a big build compiles for longer than a few
    seconds, and a second client waits for the first one's job. The client used to give up
    after five seconds and compile the same forms again in-process, beside the daemon still
    doing that work. (The behavioural check is in test_fuzz.py: its pages are such builds.)"""
    from eel.compiler import CompilerDaemon

    assert CompilerDaemon.timeout >= 60
