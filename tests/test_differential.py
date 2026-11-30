"""Differential tests: one program runs under CPython and under eel; the output must match.

Each program is `tests/differential_programs/<name>.eel` — a module whose `main()` prints
everything. Under CPython it runs through the atom rewrite and shim (`oracle.py`); under eel
it is built into a temp project and run with `erl -eval '<name>:main()'`.

Programs must stay in the intersection of the two worlds: no eel-only imports, no processes,
no atoms in patterns. Hand-written tests cover the rest (specs/architecture.md, Verification).
"""

from __future__ import annotations

import pathlib
import shutil
import subprocess
import tempfile

import pytest

from oracle import run_cpython
from platform_support import cli_build

ERL = shutil.which("erl")
PROGRAMS = pathlib.Path(__file__).parent / "differential_programs"

needs_erl = pytest.mark.skipif(not ERL, reason="erl is not in PATH")

IDS = sorted(p.stem for p in PROGRAMS.glob("*.eel"))


def _run_eel(tmp: pathlib.Path, name: str) -> str:
    src = tmp / "src"
    src.mkdir()
    source = (PROGRAMS / f"{name}.eel").read_text(encoding="utf-8")
    (src / f"{name}.eel").write_text(source, encoding="utf-8")
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval", f"{name}:main(), halt()."],
        capture_output=True, text=True, check=True,
    )
    return out.stdout


@needs_erl
@pytest.mark.parametrize("name", IDS)
def test_same_output(name):
    source = (PROGRAMS / f"{name}.eel").read_text(encoding="utf-8")
    expected = run_cpython(source)
    with tempfile.TemporaryDirectory() as d:
        actual = _run_eel(pathlib.Path(d), name)
    assert actual == expected, f"eel output {actual!r} != CPython output {expected!r}"
