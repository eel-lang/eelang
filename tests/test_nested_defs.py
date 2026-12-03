"""Nested `def` inside a function body: a fun value, recursion, decorators."""

from __future__ import annotations

import pathlib
import shutil
import subprocess
import tempfile

import pytest

from eel.compiler import compile_source
from eel.errors import EelError
from eel.term import Atom

from platform_support import cli_build, needs_erl

ERL = shutil.which("erl")


def _function(source: str, name: str = "m"):
    forms = compile_source(source, "src/m.eel", "m")
    return next(f for f in forms if f[0] == Atom("function") and f[2] == Atom(name))


def _find(form, pred, out=None) -> list:
    """Every sub-form matching the predicate."""
    out = [] if out is None else out
    if isinstance(form, tuple):
        if pred(form):
            out.append(form)
        for item in form:
            _find(item, pred, out)
    elif isinstance(form, list):
        for item in form:
            _find(item, pred, out)
    return out


def _build(source: str, module: str = "n") -> pathlib.Path:
    tmp = pathlib.Path(tempfile.mkdtemp())
    (tmp / "src").mkdir()
    (tmp / "src" / f"{module}.eel").write_text(source)
    cli_build(tmp)
    return tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"


def _run(ebin: pathlib.Path, expr: str) -> str:
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval", f'{expr}, halt().'],
        capture_output=True, text=True, check=True,
    )
    return out.stdout.strip()


def test_nested_def_is_named_fun():
    fn = _function("def m():\n    def f(x):\n        x\n")
    match = fn[4][0][4][0]
    assert match[0] == Atom("match")
    assert match[2] == (Atom("var"), 2, Atom("F"))
    fun = match[3]
    assert fun[0] == Atom("named_fun") and fun[2] == Atom("F")
    # recursion goes through the fun name, not through a module function
    fn = _function("def m(n):\n    def f(x):\n        f(x)\n    f(n)\n", "m")
    calls = _find(fn, lambda f: f[0] == Atom("call") and f[2] == (Atom("var"), 3, Atom("F")))
    assert calls, "no call through the variable F"


def test_nested_def_errors():
    for source in [
        "def m():\n    def f(x=1):\n        x\n",
        "def m():\n    def f(*args):\n        args\n",
    ]:
        with pytest.raises(EelError):
            compile_source(source, "src/m.eel", "m")


@needs_erl
def test_nested_def_shadows_builtin():
    src = "def m(v):\n    def print(x):\n        x + 1\n    print(v)\n"
    names = [f[2] for f in compile_source(src, "src/m.eel", "m") if f[0] == Atom("function")]
    assert Atom("eel_print") not in names
    ebin = _build(src)
    assert _run(ebin, 'io:format("~p", [n:m(1)])') == "2"


@needs_erl
def test_module_semantics():
    ebin = _build(
        "def dec(f):\n"
        "    def fun(x):\n"
        "        f(x) + 100\n"
        "\n"
        "@dec\n"
        "def g(x):\n"
        "    x * 2\n"
        "\n"
        "def rec(n):\n"
        "    def down(k):\n"
        "        if k > 0:\n"
        "            down(k - 1)\n"
        "        else:\n"
        '            "done"\n'
        "    down(n)\n"
        "\n"
        "def captured_ok():\n"
        "    y = 1\n"
        "    def f(x):\n"
        "        x + y\n"
        "    f(1)\n"
        "\n"
        "def rebind():\n"
        "    def f(x):\n"
        "        1\n"
        "    def f(x):\n"
        "        2\n"
        "    f(0)\n"
        "\n"
        "def branch(c):\n"
        "    if c:\n"
        "        def f(x):\n"
        "            x + 1\n"
        "    else:\n"
        "        def f(x):\n"
        "            x + 2\n"
        "    f(0)\n"
        "\n"
        "def f(x):\n"
        "    1\n"
        "\n"
        "def shadow():\n"
        "    def f(x):\n"
        "        2\n"
        "    f(0)\n"
    )
    assert _run(ebin, 'io:format("~p ~p ~p ~p ~p ~p ~p ~p", '
                      '[n:g(1), n:rec(3), n:captured_ok(), n:rebind(), '
                      'n:branch(true), n:branch(false), n:shadow(), n:f(0)])') == (
        '102 <<"done">> 2 2 1 2 2 1'
    )


def test_captured_name_cannot_be_rebound():
    import pytest
    from eel.errors import EelError

    with pytest.raises(EelError, match="captured by a closure"):
        compile_source(
            "def captured():\n"
            "    y = 1\n"
            "    def f(x):\n"
            "        x + y\n"
            "    y = 100\n"
            "    f(1)\n",
            "src/m.eel", "m",
        )
    with pytest.raises(EelError, match="captured by a closure"):
        compile_source(
            "def lam():\n    y = 1\n    f = lambda: y\n    y = 2\n    f()\n",
            "src/m.eel", "m",
        )


@needs_erl
def test_nested_decorator_inside_function():
    ebin = _build(
        "def outer():\n"
        "    def twice(fn):\n"
        "        lambda x: fn(fn(x))\n"
        "    @twice\n"
        "    def inc(x):\n"
        "        x + 1\n"
        "    inc(1)\n"
    )
    assert _run(ebin, 'io:format("~p", [n:outer()])') == "3"


@needs_erl
def test_shell_mode_nested_def():
    from eel.session import Session, compile_cell
    from eel.repl import ErlangRepl

    s = Session()
    repl = ErlangRepl()
    try:
        for cell in [
            "def dec(f):\n    def fun(x):\n        f(x)\n",
            "@dec\ndef g(x):\n    x + 1\n",
            "def rec(n):\n    def down(k):\n        if k > 0:\n"
            '            down(k - 1)\n        else:\n            "done"\n    down(n)\n',
            "def outer():\n    def twice(fn):\n        lambda x: fn(fn(x))\n"
            "    @twice\n    def inc(x):\n        x + 1\n    inc(1)\n",
        ]:
            forms, _ = compile_cell(cell, s)
            assert repl.eval_forms(forms)[0] == "ok"

        for cell, expected in [("g(3)", "4"), ("rec(3)", '<<"done">>'), ("outer()", "3")]:
            forms, _ = compile_cell(cell, s)
            assert repl.eval_forms(forms) == ("ok", expected)
    finally:
        repl.close()
