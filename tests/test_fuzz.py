"""Batch grammar fuzzer against the CPython oracle (spec.md §9.2, §26 (43)).

Never skipped or xfailed: with the default seed 20261222 and 240 programs this
exact suite has been verified to match CPython on Linux BEAM with 0 mismatches.
"""

from __future__ import annotations

import os
import random
import subprocess

import pytest


from eel import compiler
from eel.toolchain import find_erl

from fuzz_gen import gen_program
from oracle import run_cpython

FUZZ_SEED = 20261222
FUZZ_CASES = 240
GROUP_SIZE = 50


def _assert_program_output(seed: int, index: int, source: str,
                           expected: str, actual: str) -> None:
    if actual != expected or "EEL_CRASH" in actual:
        raise AssertionError(
            f"fuzzer mismatch: seed={seed}, case_count/index={index}, program #{index}\n"
            f"--- source (src/m{index}.eel) ---\n{source}\n"
            f"--- CPython oracle output ---\n{expected!r}\n"
            f"--- eel BEAM actual output ---\n{actual!r}\n"
        )


def test_fuzzer_default_seed_and_batch_match_cpython(tmp_path):
    from eel.errors import EelError

    erl = find_erl()
    if erl is None:
        raise EelError("erl is not found — fuzzer cannot run without Erlang/OTP")
    seed = int(os.environ.get("EEL_FUZZ_SEED", str(FUZZ_SEED)))
    cases = int(os.environ.get("EEL_FUZZ_CASES", str(FUZZ_CASES)))
    if cases < 200:
        cases = 200  # norm: never fewer than 200 programs per run

    rng = random.Random(seed)
    programs = [gen_program(rng, i) for i in range(cases)]

    # Determinism check: regenerating from the same seed yields identical sources.
    rng_again = random.Random(seed)
    assert [gen_program(rng_again, i) for i in range(cases)] == programs

    for g_start in range(0, cases, GROUP_SIZE):
        g_end = min(g_start + GROUP_SIZE, cases)
        group_root = tmp_path / f"fuzz_g{g_start // GROUP_SIZE}"
        (group_root / "src").mkdir(parents=True)
        for i in range(g_start, g_end):
            (group_root / "src" / f"m{i}.eel").write_text(
                programs[i], encoding="utf-8"
            )

        # One build per group (all m<i>.eel modules plus eel_rt).
        compiler.build(group_root)
        ebin = (
            group_root / "build" / "dev" / "erlang" / group_root.name / "ebin"
        )
        assert (ebin / f"m{g_start}.beam").is_file(), f"build did not produce beams in {ebin}"

        parts = []
        for i in range(g_start, g_end):
            parts.append(
                f'io:format("~cBEGIN m~w~n", [30, {i}]), '
                f'(fun() -> try m{i}:main() catch C:R -> io:format("EEL_CRASH ~p ~p~n", [C, R]) end end)(), '
                f'io:format("~cEND m~w~n", [30, {i}])'
            )
        script = ", ".join(parts) + ", halt(0)."
        proc = subprocess.run(
            [erl, "-noshell", "-pa", str(ebin), "-eval", script],
            cwd=str(group_root), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=120,
        )
        out = proc.stdout
        for i in range(g_start, g_end):
            begin_b = f"\x1eBEGIN m{i}\n".encode("utf-8")
            end_b = f"\x1eEND m{i}\n".encode("utf-8")
            b = out.find(begin_b)
            e = out.find(end_b, b + len(begin_b)) if b >= 0 else -1
            expected = run_cpython(programs[i])
            if proc.returncode != 0 or b < 0 or e < 0:
                actual = (
                    f"<erl exited {proc.returncode}, markers found b={b} e={e}; "
                    f"stderr={proc.stderr.decode('utf-8', errors='replace')[-1500:]}>"
                )
            else:
                actual = out[b + len(begin_b):e].decode("utf-8", errors="replace")
            _assert_program_output(seed, i, programs[i], expected, actual)


def test_fuzzer_mismatch_message_contains_seed_source_and_both_outputs():
    src = "def main():\n    print(1)\n"
    with pytest.raises(AssertionError) as excinfo:
        _assert_program_output(424242, 7, src, "1\n", "2\n")
    msg = str(excinfo.value)
    assert "424242" in msg and "7" in msg
    assert src in msg
    assert r"1\n" in msg and r"2\n" in msg

