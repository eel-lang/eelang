"""CLI: `eel build`, `eel run`, `eel shell`."""

from __future__ import annotations

import pathlib
import shutil
import subprocess
import sys
import tempfile

import pytest

from platform_support import BUILD_FLAGS, ROOT, needs_erl

ERL = shutil.which("erl")


def _project(files: dict) -> pathlib.Path:
    root = pathlib.Path(tempfile.mkdtemp())
    (root / "src").mkdir()
    for name, body in files.items():
        (root / "src" / f"{name}.eel").write_text(body)
    return root


def _cli(*args, stdin: str | None = None, check: bool = True):
    # only `build` and `run` compile, so only they take the platform's build flags
    flags = BUILD_FLAGS if args and args[0] in ("build", "run") else []
    return subprocess.run(
        [sys.executable, "-m", "eel", *args, *flags],
        cwd=ROOT, capture_output=True, text=True, input=stdin, check=check,
    )


@pytest.mark.skipif(not ERL, reason="erl is not in PATH")
def test_run_calls_the_function():
    root = _project({
        "app": "def answer():\n    42\n\ndef echo(name):\n    name\n",
    })
    out = _cli("run", str(root), "app", "answer")
    assert out.stdout.strip() == "42"

    out = _cli("run", str(root), "app", "echo", "hi")
    assert out.stdout.strip() == '<<"hi">>'


@pytest.mark.skipif(not ERL, reason="erl is not in PATH")
def test_run_builds_first_and_reports_errors():
    root = _project({"app": "def f():\n    for x in [1]:\n        x\n"})
    out = _cli("run", str(root), "app", "f", check=False)
    assert out.returncode == 1
    assert out.stderr.startswith("eel: ")
    assert "Traceback" not in out.stderr


@needs_erl
def test_shell_evaluates_cells():
    out = _cli("shell", stdin="1 + 2\nquit\n")
    # the prompt and the value share a line: `eel> 3`
    assert any(line.endswith("eel> 3") for line in out.stdout.splitlines()), out.stdout


@needs_erl
def test_shell_keeps_state_and_reports_errors():
    out = _cli("shell", stdin="x = 5\nx * 2\n1 / 0\nquit\n")
    lines = out.stdout.splitlines()
    assert any(line.endswith("eel> 10") for line in lines), out.stdout
    assert "eel: " in out.stderr


@needs_erl
def test_shell_prints_nothing_for_definitions():
    out = _cli("shell", stdin="def f(x):\n    x + 1\nquit\n")
    assert "#Fun" not in out.stdout


def test_a_python_syntax_error_is_a_clean_compile_error():
    root = _project({"bad": "def f(x):\n    x +\n"})
    out = _cli("build", str(root), check=False)
    assert out.returncode == 1
    assert out.stderr.startswith("eel: ")
    assert "SyntaxError" not in out.stderr
    assert "Traceback" not in out.stderr


def test_a_directory_without_src_is_an_error(tmp_path):
    out = _cli("build", str(tmp_path), check=False)
    assert out.returncode == 1
    assert out.stderr.startswith("eel: ")
    assert "src/" in out.stderr
    assert "Traceback" not in out.stderr


@pytest.mark.skipif(not ERL, reason="erl is not in PATH")
@pytest.mark.skipif(sys.platform == "win32", reason="os.kill cannot send SIGINT to a console process on Windows")
def test_shell_sigint_interrupts_the_cell_and_survives():
    import os
    import signal
    import time

    proc = subprocess.Popen(
        [sys.executable, "-m", "eel", "shell"],
        cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True,
    )
    try:
        # a cell that blocks in a selective receive
        proc.stdin.write("match receive():\n    case 1:\n        'one'\n    case _:\n        0\n")
        proc.stdin.flush()
        time.sleep(1.0)
        os.kill(proc.pid, signal.SIGINT)
        time.sleep(0.5)
        proc.stdin.write("40 + 2\n")
        proc.stdin.write("quit\n")
        proc.stdin.flush()
        out, err = proc.communicate(timeout=60)
        assert "interrupted" in err, err
        assert any(line.endswith("eel> 42") for line in out.splitlines()), out
    finally:
        proc.kill()
