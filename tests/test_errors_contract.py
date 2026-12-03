"""Error contract: whatever goes wrong reaches the user as `path:line: text` — never as
a term dump, never as a traceback: neither what the Erlang side reports nor what the
Python side runs into.

The forms it compiles are made here by the compiler, so the linter rejecting them is
never the user's doing: it is reported as a `CompilerBug`, with the linter's own
description kept for the bug report.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from eel import etf
from eel.compiler import COMPILER, compile_source
from eel.errors import CompilerBug, EelError
from eel.term import Atom

from platform_support import ROOT, needs_escript


@needs_escript
def test_lint_error_is_clean(tmp_path):
    # a form calling a missing local function — the linter rejects it
    forms = [
        (Atom("attribute"), 0, Atom("module"), Atom("t")),
        (Atom("attribute"), 0, Atom("export"), [(Atom("m"), 0)]),
        (Atom("attribute"), 0, Atom("file"), ("src/t.eel", 0)),
        (Atom("function"), 2, Atom("m"), 0, [
            (Atom("clause"), 2, [], [],
             [(Atom("call"), 3, (Atom("atom"), 3, Atom("nope")), [])]),
        ]),
    ]
    blob = tmp_path / "t.etf"
    blob.write_bytes(etf.encode([(str(tmp_path / "t"), forms, "src/t.eel")]))

    with pytest.raises(CompilerBug) as exc:
        COMPILER.compile(blob, False)
    assert str(exc.value) == (
        "src/t.eel:3: the generated Erlang was rejected — "
        "this is a compiler bug (undefined function nope/0)"
    )


@needs_escript
def test_lint_error_names_the_line_of_the_form(tmp_path):
    # the line comes from the form's annotation: the `.eel` line the generator wrote there
    forms = [
        (Atom("attribute"), 0, Atom("module"), Atom("t")),
        (Atom("attribute"), 0, Atom("export"), [(Atom("m"), 1)]),
        (Atom("attribute"), 0, Atom("file"), ("src/t.eel", 0)),
        (Atom("function"), 7, Atom("m"), 1, [
            (Atom("clause"), 7, [(Atom("var"), 7, Atom("_"))], [], [
                (Atom("match"), 9, (Atom("var"), 9, Atom("_")), (Atom("atom"), 9, Atom("a"))),
                (Atom("op"), 9, Atom("+"), (Atom("var"), 9, Atom("_")),
                 (Atom("var"), 9, Atom("Unbound"))),
            ]),
        ]),
    ]
    blob = tmp_path / "t.etf"
    blob.write_bytes(etf.encode([(str(tmp_path / "t"), forms, "src/t.eel")]))

    with pytest.raises(CompilerBug) as exc:
        COMPILER.compile(blob, False)
    assert str(exc.value).startswith("src/t.eel:9: the generated Erlang was rejected")
    assert "unbound variable" in str(exc.value)


@needs_escript
def test_write_failure_is_clean_and_survivable(tmp_path):
    forms = [
        (Atom("attribute"), 0, Atom("module"), Atom("t")),
        (Atom("attribute"), 0, Atom("export"), [(Atom("m"), 0)]),
        (Atom("function"), 1, Atom("m"), 0, [(Atom("clause"), 1, [], [], [(Atom("integer"), 1, 1)])]),
    ]
    blob = tmp_path / "t.etf"
    blob.write_bytes(etf.encode([(str(tmp_path / "missing" / "t"), forms, "src/t.eel")]))

    with pytest.raises(EelError, match="cannot write .*\\.beam"):
        COMPILER.compile(blob, False)
    # the compiler process survives a failed write and stays usable
    ok = tmp_path / "ok.etf"
    ok.write_bytes(etf.encode([(str(tmp_path / "t"), forms, "src/t.eel")]))
    COMPILER.compile(ok, False)
    assert (tmp_path / "t.beam").exists()


# --- the Python side: a program, not a compiler, that goes too deep ---


def _elif_chain(levels: int) -> str:
    return "def heavy(c):\n    v = 0\n" + "".join(
        f"    {'if' if i == 0 else 'elif'} c > {i}:\n        v = v + {i}\n" for i in range(levels)
    ) + "    v\n"


def test_deep_nesting_is_an_error_with_a_place_not_a_traceback(tmp_path):
    """The frontend and the generator walk the tree by recursion: a nesting of about a
    thousand levels exhausts the Python stack. That is a property of the program — an
    `EelError` with its place, like any other. A few hundred levels compile: the ETF
    encoder writes deep forms over an explicit stack (a long `elif` chain is a `case`
    nested in a `case`)."""
    assert compile_source(_elif_chain(400), "src/m.eel", "m")
    with pytest.raises(EelError, match=r"^src/m\.eel: the code is nested too deeply$"):
        compile_source(_elif_chain(1500), "src/m.eel", "m")

    proj = tmp_path / "app"
    (proj / "src").mkdir(parents=True)
    (proj / "src" / "m.eel").write_text(_elif_chain(1500))
    built = subprocess.run(
        [sys.executable, "-m", "eel", "build", str(proj), "--no-daemon"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert built.returncode == 1
    assert built.stderr.strip() == "eel: src/m.eel: the code is nested too deeply"
