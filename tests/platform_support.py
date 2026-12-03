"""What this platform lets the suite exercise.

The compiler daemon talks over a unix socket, and Windows has none. There the suite drives
the compiler the way that needs no daemon: `eel build --no-daemon` and `build(daemon=False)`
compile through an escript inside the process. Everywhere else the tests go through the
default path, as before.

Without Erlang/OTP the tests that need it are skipped, never failed: `needs_erl` on a test
that compiles and runs, `needs_escript` on one that only compiles.
"""

from __future__ import annotations

import pathlib
import shutil
import socket
import subprocess
import sys
import tempfile

import pytest

from eel.toolchain import find_escript

#: Whether the platform has unix sockets at all.
UNIX_SOCKETS = hasattr(socket, "AF_UNIX")

#: `erl` in PATH — what the tests run; and `escript` — what they compile with.
ERL = shutil.which("erl")

needs_erl = pytest.mark.skipif(
    ERL is None or find_escript() is None, reason="Erlang/OTP (erl and escript) is not found"
)

needs_escript = pytest.mark.skipif(find_escript() is None, reason="escript is not found")

#: The compiler daemon needs unix sockets — and an escript to run.
needs_unix_sockets = pytest.mark.skipif(
    not UNIX_SOCKETS or find_escript() is None,
    reason="the compiler daemon needs unix sockets and Erlang/OTP",
)

ROOT = pathlib.Path(__file__).resolve().parent.parent

#: The flags that make `python -m eel build` compile on this platform.
BUILD_FLAGS = [] if UNIX_SOCKETS else ["--no-daemon"]


def cli_build(project, *extra, check: bool = True) -> subprocess.CompletedProcess:
    """`python -m eel build PROJECT` through the compiler this platform has."""
    return subprocess.run(
        [sys.executable, "-m", "eel", "build", str(project), *BUILD_FLAGS, *extra],
        cwd=ROOT, capture_output=True, text=True, check=check,
    )


def run_module(source: str, calls, module: str = "m", prelude: str = "") -> list[str]:
    """Build `source` as a one-module project and evaluate Erlang expressions in it.

    Each call is printed with `~p` on its own line; the lines come back in order. `prelude`
    is Erlang text that runs before the calls (bindings, helper funs). A call that crashes
    fails the test with the Erlang error (use `eval_module` for crashes)."""
    code, out, err = eval_module(source, calls, module, prelude)
    assert code == 0, f"erl exited with {code}: {err[-800:]}"
    return out.splitlines()


def eval_module(source: str, calls, module: str = "m", prelude: str = "") -> tuple[int, str, str]:
    """Like `run_module`, but for programs meant to crash: (exit code, stdout, stderr)."""
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="eel-run-"))
    (tmp / "src").mkdir()
    (tmp / "src" / f"{module}.eel").write_text(source)
    build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    script = prelude + ", ".join(f'io:format("~p~n", [{call}])' for call in calls) + ", halt()."
    out = subprocess.run([shutil.which("erl"), "-noshell", "-pa", str(ebin), "-eval", script],
                         capture_output=True, text=True, cwd=tmp)
    return out.returncode, out.stdout, out.stderr


def build(root, **options) -> pathlib.Path:
    """`eel.compiler.build` (the library entry point) through the compiler this platform has."""
    options.setdefault("daemon", UNIX_SOCKETS)
    from eel.compiler import build

    return build(root, **options)
