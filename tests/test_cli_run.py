"""CLI: `eel build`, `eel run`, `eel shell`."""

from __future__ import annotations

import pathlib
import shutil
import subprocess
import sys
import tempfile

import pytest

from platform_support import BUILD_FLAGS, ROOT

ERL = shutil.which("erl")


def _project(files: dict) -> pathlib.Path:
    root = pathlib.Path(tempfile.mkdtemp())
    (root / "src").mkdir()
    for name, body in files.items():
        (root / "src" / f"{name}.eel").write_text(body)
    return root


def _cli(*args, stdin: str | None = None, check: bool = True):
    return subprocess.run(
        [sys.executable, "-m", "eel", *args, *BUILD_FLAGS],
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


def test_shell_evaluates_cells():
    out = _cli("shell", stdin="1 + 2\nquit\n")
    # the prompt and the value share a line: `eel> 3`
    assert any(line.endswith("eel> 3") for line in out.stdout.splitlines()), out.stdout


def test_shell_keeps_state_and_reports_errors():
    out = _cli("shell", stdin="x = 5\nx * 2\n1 / 0\nquit\n")
    lines = out.stdout.splitlines()
    assert any(line.endswith("eel> 10") for line in lines), out.stdout
    assert "eel: " in out.stderr


def test_shell_prints_nothing_for_definitions():
    out = _cli("shell", stdin="def f(x):\n    x + 1\nquit\n")
    assert "#Fun" not in out.stdout
