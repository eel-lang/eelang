"""What this platform lets the suite exercise: Erlang is found through eel.toolchain."""

from __future__ import annotations

import pathlib
import shutil
import subprocess
import sys
import tempfile

import pytest

from eel.toolchain import find_erl, find_escript

ERL = find_erl()
ESCRIPT = find_escript()

needs_erl = pytest.mark.skipif(
    ERL is None or ESCRIPT is None,
    reason="Erlang/OTP (erl and escript) is not found",
)
needs_escript = pytest.mark.skipif(ESCRIPT is None, reason="escript is not found")

ROOT = pathlib.Path(__file__).resolve().parent.parent

#: The new era build has no daemon; the flag is accepted as a no-op anyway.
BUILD_FLAGS: list[str] = ["--no-daemon"]


def cli_build(project, *extra, check: bool = True):
    return subprocess.run(
        [sys.executable, "-m", "eel", "build", str(project), *BUILD_FLAGS, *extra],
        cwd=ROOT, capture_output=True, text=True, check=check,
    )


def cli(*args, check: bool = True):
    flags = BUILD_FLAGS if args and args[0] in ("build", "run") else []
    return subprocess.run(
        [sys.executable, "-m", "eel", *args, *flags],
        cwd=ROOT, capture_output=True, text=True, check=check,
    )


def eval_module(source: str, calls, module: str = "m", prelude: str = ""):
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="eel-run-"))
    try:
        (tmp / "src").mkdir()
        (tmp / "src" / f"{module}.eel").write_text(source, encoding="utf-8")
        build(tmp)
        ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
        parts = []
        if prelude.strip():
            parts.append(prelude.strip().rstrip(","))
        parts.extend(f'io:format("~p~n", [{call}])' for call in calls)
        parts.append("halt().")
        script = ", ".join(parts)
        out = subprocess.run(
            [ERL, "-noshell", "-pa", str(ebin), "-eval", script],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            cwd=str(tmp), timeout=60,
        )
        return out.returncode, out.stdout, out.stderr
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def run_module(source: str, calls, module: str = "m", prelude: str = ""):
    code, out, err = eval_module(source, calls, module, prelude)
    assert code == 0, f"erl exited with {code}: {err[-800:]}"
    return out.splitlines()


def build(root, **options):
    from eel.compiler import build as _build

    options.pop("daemon", None)
    return _build(root, **options)


def squeeze(text: str) -> str:
    return "".join(text.split())
