"""Differential tests: one program runs under CPython and under eel; the output must match."""

from __future__ import annotations

import pathlib
import subprocess

import pytest

from oracle import run_cpython
from platform_support import ERL, cli_build, eval_module, needs_erl

PROGRAMS = pathlib.Path(__file__).parent / "differential_programs"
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
def test_same_output(name, tmp_path):
    source = (PROGRAMS / f"{name}.eel").read_text(encoding="utf-8")
    expected = run_cpython(source)
    actual = _run_eel(tmp_path, name)
    assert actual == expected, f"eel output {actual!r} != CPython output {expected!r}"
