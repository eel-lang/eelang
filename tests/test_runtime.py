"""EUnit tables for the runtime (`eel/runtime/eel_rt.erl`).

The runtime is plain Erlang, so its tests are Erlang too: this module compiles both and
runs `eunit:test/2` inside erl (see specs/architecture.md, Verification).
"""

from __future__ import annotations

import pathlib
import shutil
import subprocess
import tempfile

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
RUNTIME = ROOT / "eel" / "runtime" / "eel_rt.erl"
EUNIT = pathlib.Path(__file__).parent / "runtime" / "eel_rt_tests.erl"

ERL = shutil.which("erl")
ERLC = shutil.which("erlc")

needs_erl = pytest.mark.skipif(
    not (ERL and ERLC), reason="erl and erlc are not in PATH"
)


@needs_erl
def test_runtime_unit_tables():
    tmp = pathlib.Path(tempfile.mkdtemp())
    for source in (RUNTIME, EUNIT):
        subprocess.run(
            [ERLC, "-o", str(tmp), "-pa", str(tmp), str(source)],
            check=True, capture_output=True, text=True,
        )
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(tmp), "-eval",
         'case eunit:test(eel_rt_tests, []) of ok -> halt(0); _ -> halt(1) end.'],
        capture_output=True, text=True,
    )
    assert out.returncode == 0, out.stdout + out.stderr
