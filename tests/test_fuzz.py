"""A small grammatical fuzzer against the CPython oracle (REVIEW-MASTER §9.9).

Random programs of assignments, `if/elif/else` and `match` with guards, closed by reads of
every kind — a name, an index, `in`, a conditional expression, a call — run under CPython
and under eel; the printed lines must be the same. This is the net that catches a silently
wrong join: every program of REVIEW §1.0–1.1 has this shape.

The programs stay in the intersection of the two worlds: integers, lists of integers,
strings, booleans and lambdas; every variable is bound before the first branch that
reassigns it (eel refuses a name assigned on some paths only — Python does not); nothing
prints a dict (its order is eel's, a documented deviation) or a float.

Many programs go into one module and one build, so a few hundred of them cost seconds.
`EEL_FUZZ_PROGRAMS` and `EEL_FUZZ_SEED` change the run.
"""

from __future__ import annotations

import contextlib
import io
import os
import pathlib
import random
import shutil
import subprocess
import tempfile

import pytest

from eel.compiler import COMPILER

from oracle import atoms, rewrite_for_cpython

from platform_support import UNIX_SOCKETS, build

needs_erl = pytest.mark.skipif(not shutil.which("erl"), reason="erl is not in PATH")

PROGRAMS = int(os.environ.get("EEL_FUZZ_PROGRAMS", "150"))
SEED = int(os.environ.get("EEL_FUZZ_SEED", "20261201"))

INTS, LISTS, STRS, BOOLS, FUNCS = ["i0", "i1", "i2"], ["l0", "l1"], ["s0"], ["b0", "b1"], ["f0"]

INITIALS = (
    "i0 = 3\ni1 = -4\ni2 = 0\nl0 = [1, 2]\nl1 = [7]\ns0 = \"ab\"\nb0 = True\nb1 = False\n"
    "f0 = lambda x: x\n"
)

READS = [
    "i0", "i1", "i2", "l0", "l1", "s0", "b0", "b1", "f0(i0)", "f0(l0[0])", "l0[0]", "l0[-1]",
    "l1[0]", "i0 in l0", "i1 not in l1", "i0 if b0 else i2",
    "len(l0) + len(s0)", "[x for x in l1 if x > i0]", "i0 and i1", "b0 or i2", "not s0",
    "len([x for x in l0 if x])", "i2 ** 2", "s0 + \"!\"", "f0(1) if b1 else f0(-1)",
]


class Program:
    """A program in the common subset; every variable keeps its type on every path."""

    def __init__(self, seed: int):
        self.r = random.Random(seed)

    # --- values ---

    def int_value(self, depth: int = 0) -> str:
        r = self.r
        out = [str(r.randint(-20, 20))]
        for name in INTS:
            out += [name, f"{name} + {r.randint(-9, 9)}", f"{name} * {r.randint(-3, 3)}",
                    f"{name} - {r.randint(-9, 9)}", f"{name} % {r.choice([3, 5, 7])}",
                    f"{name} // {r.choice([2, 3, 4])}", f"{name} ** 2"]
        for name in LISTS:
            out += [f"{name}[0]", f"{name}[-1]", f"len({name})", f"{name}[0] + {name}[-1]"]
        out += [f"len({STRS[0]})", f"{FUNCS[0]}({r.randint(-3, 3)})"]
        if depth < 2:
            out += [f"{self.int_value(depth + 1)} + {self.int_value(depth + 1)}"]
        return self.r.choice(out)

    def list_value(self) -> str:
        """A list of integers — never empty: the lists are indexed afterwards."""
        r = self.r
        out = [f"[{', '.join(self.int_value(2) for _ in range(r.randint(1, 3)))}]"]
        for name in LISTS:
            out += [name, f"[x + {r.randint(-2, 2)} for x in {name}]"]
        out += [f"{LISTS[0]} + {LISTS[1]}", "[x for x in range(3)]"]
        return self.r.choice(out)

    def str_value(self) -> str:
        return self.r.choice(['"a"', '"bb"', '"ccc"', '"x y"', "s0", 's0 + "z"', '"q" + s0'])

    def bool_value(self) -> str:
        r, out = self.r, ["True", "False", *BOOLS]
        out += [f"not {n}" for n in (*BOOLS, *INTS, *LISTS, *STRS)]
        out += [f"{INTS[0]} > {INTS[1]}", f"{INTS[1]} <= {INTS[2]}", f"{INTS[0]} == {INTS[2]}",
                f"{INTS[0]} != {r.randint(-20, 20)}", f"{r.randint(-5, 5)} in {LISTS[0]}",
                f"{r.randint(-5, 5)} not in {LISTS[1]}", "len(s0) > 1", "s0 == \"bb\"",
                f"len({LISTS[0]}) == 2"]
        return self.r.choice(out)

    def func_value(self) -> str:
        """A closure of one integer argument — returning an integer: `f0(…)` is read as an
        integer value, so a lambda returning a list here would break the types."""
        c = self.r.randint(-5, 5)
        return self.r.choice([f"lambda x: x + {c}", f"lambda x: x * {c}", f"lambda x: x - {c}",
                              "lambda x: x"])

    def condition(self, depth: int = 0) -> str:
        r = self.r
        out = [f"{INTS[0]} < {INTS[1]}", f"{INTS[1]} >= {r.randint(-10, 10)}",
               f"{INTS[2]} == {r.randint(-10, 10)}", f"{INTS[0]} != {INTS[1]}"]
        out += [*LISTS, *BOOLS, *INTS, *STRS]
        out += [f"not {n}" for n in (*LISTS, *BOOLS, *INTS)]
        out += [f"len({LISTS[0]}) > 1"] + [f"{r.randint(-3, 3)} in {n}" for n in LISTS]
        out += [f"len(s0) > {r.randint(1, 3)}"]
        if depth < 2:
            a, b = self.condition(depth + 1), self.condition(depth + 1)
            out += [f"{a} and {b}", f"{a} or {b}", f"not ({a})"]
        return self.r.choice(out)

    # --- statements ---

    def assign(self) -> str:
        name, value = self.r.choice([
            (self.r.choice(INTS), self.int_value()),
            (self.r.choice(LISTS), self.list_value()),
            (STRS[0], self.str_value()),
            (self.r.choice(BOOLS), self.bool_value()),
            (FUNCS[0], self.func_value()),
        ])
        return f"{name} = {value}"

    def block(self, depth: int, indent: str) -> list[str]:
        out = []
        for _ in range(self.r.randint(1, 3)):
            if depth < 2 and self.r.random() < 0.3:
                out += [indent + line for line in self.statement(depth + 1)]
            else:
                out.append(indent + self.assign())
        return out

    def statement(self, depth: int) -> list[str]:
        """Statements at the current indentation (the caller adds the indent)."""
        if self.r.random() < 0.6:
            return self.if_chain(depth)
        return self.match_stmt(depth)

    def if_chain(self, depth: int) -> list[str]:
        lines = [f"if {self.condition()}:"]
        lines += self.block(depth, "    ")
        while self.r.random() < 0.4:
            lines += [f"elif {self.condition()}:"] + self.block(depth, "    ")
        lines += ["else:"] + self.block(depth, "    ")
        return lines

    def match_stmt(self, depth: int) -> list[str]:
        """Unlike `elif`/`else`, a `case` sits one level under its `match`; and a `match`
        needs at least one clause besides the wildcard (eel refuses a single branch)."""
        r = self.r

        def clause(pattern: str, body: tuple = ()) -> list[str]:
            return [f"    case {pattern}:"] + list(body) + self.block(depth, "        ")

        if r.random() < 0.5:
            lines = [f"match {r.choice(INTS)}:"]
            lines += clause(f"{r.randint(-3, 3)}")
            for literal in r.sample(range(-3, 4), r.randint(1, 3)):
                if r.random() < 0.7:
                    lines += clause(f"{literal}")
            if r.random() < 0.5:
                a, b = r.sample(range(10, 20), 2)
                lines += clause(f"{a} | {b}")
            if r.random() < 0.5:
                lines += clause("n if n > 0", ("        i1 = n + 1",))
        else:
            lines = [f"match {r.choice(LISTS)}:"]
            for shape in ("[_, _]", "[_]", "[]", "[1, _, _]"):
                if r.random() < 0.6:
                    lines += clause(shape)
            if len(lines) == 1:
                lines += clause("[_]")
        lines += clause("_")
        return lines

    # --- the whole program ---

    def source(self, name: str, seed_line: str) -> str:
        lines = [f"def {name}():"]
        for line in INITIALS.splitlines():
            lines.append(f"    {line}")
        lines.append(f"    print(\"== {seed_line}\")")
        for _ in range(self.r.randint(1, 3)):
            lines += [f"    {line}" for line in self.statement(0)]
        reads = self.r.sample(READS, len(READS))
        for read in reads:
            lines.append(f"    print({read})")
        return "\n".join(lines) + "\n"


def _squeeze(text: str) -> str:
    return "".join(text.split())


def _module(programs: list[str]) -> str:
    return "\n".join(programs)


def _run_eel(source: str, names: list[str]) -> tuple[int, str, str]:
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="eel-fuzz-"))
    (tmp / "src").mkdir()
    (tmp / "src" / "m.eel").write_text(source)
    starts = COMPILER.starts
    out = build(tmp)
    if UNIX_SOCKETS:
        # a page compiles for longer than a few seconds: it goes through the daemon, and the
        # client waits for it — it does not give up and compile the same forms again here
        assert COMPILER.starts == starts, "the page was compiled in-process: the daemon was abandoned"
    ebin = out / "ebin"
    calls = ", ".join(f"m:{name}()" for name in names)
    script = f"L = [{calls}], halt()."
    run = subprocess.run([shutil.which("erl"), "-noshell", "-pa", str(ebin), "-eval", script],
                         capture_output=True, text=True, cwd=tmp)
    return run.returncode, run.stdout, run.stderr


def _cpython_outputs(source: str, count: int) -> list[str]:
    """What CPython prints for each program: the module is compiled once."""
    code = compile(rewrite_for_cpython(source), "<differential>", "exec")
    ns = {"atoms": atoms}
    exec(code, ns)
    out = []
    for k in range(count):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            ns[f"prog_{k}"]()
        out.append(buffer.getvalue())
    return out


@needs_erl
@pytest.mark.parametrize("seed", [SEED + page * 1000 for page in range(3)])
def test_random_programs_agree_with_cpython(seed):
    programs = [Program(seed * 100000 + k).source(f"prog_{k}", f"{seed}:{k}") for k in range(PROGRAMS)]
    source = _module(programs)
    expected = _cpython_outputs(source, PROGRAMS)

    code, out, err = _run_eel(source, [f"prog_{k}" for k in range(PROGRAMS)])
    assert code == 0, _first_crash(source, programs, err)
    assert _squeeze(out) == _squeeze("".join(expected)), _first_divergence(programs, out, expected)


def _first_divergence(programs: list[str], out: str, expected: list[str]) -> str:
    """The first program whose eel output differs — for the failure message."""
    for k, block in enumerate(_split(out)):
        if _squeeze(block) != _squeeze(expected[k]):
            return (f"program prog_{k} differs:\n{programs[k]}\n--- eel:\n{block}"
                    f"--- cpython:\n{expected[k]}")
    return "the outputs differ in a way the per-program comparison does not locate"


def _first_crash(programs: list[str], err: str) -> str:
    return f"erl died:\n{err[-1500:]}\n--- the programs:\n" + "\n".join(programs)
