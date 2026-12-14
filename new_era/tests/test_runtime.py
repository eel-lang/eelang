"""EUnit tables for the runtime (`eel_rt/src/eel_rt.erl`)."""

from __future__ import annotations

import os
import pathlib
import subprocess

import pytest

from eel.toolchain import erlang_bin, find_erl

ROOT = pathlib.Path(__file__).resolve().parent.parent
RUNTIME = ROOT / "eel_rt" / "src" / "eel_rt.erl"
EUNIT = pathlib.Path(__file__).parent / "runtime" / "eel_rt_tests.erl"

ERL = find_erl()
ERLC = (
    str(erlang_bin() / ("erlc.exe" if os.name == "nt" else "erlc"))
    if erlang_bin()
    else None
)

needs_erl = pytest.mark.skipif(
    not (ERL and ERLC and pathlib.Path(ERLC).exists()),
    reason="erl and erlc are not found",
)


@needs_erl
def test_runtime_unit_tables(tmp_path):
    for source in (RUNTIME, EUNIT):
        subprocess.run(
            [ERLC, "-o", str(tmp_path), "-pa", str(tmp_path), str(source)],
            check=True, capture_output=True, text=True,
        )
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(tmp_path), "-eval",
         "case eunit:test(eel_rt_tests, []) of ok -> halt(0); _ -> halt(1) end."],
        capture_output=True, text=True,
    )
    assert out.returncode == 0, out.stdout + out.stderr
