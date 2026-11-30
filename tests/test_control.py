"""The redesigned control flow: if/match as statements, tail-only return, the value of a
body, the join of live names, guard rules, truthiness.

Form-level tests run without erl; the semantics tests build a module and run it.
"""

from __future__ import annotations

import pathlib
import shutil
import subprocess
import tempfile

import pytest

from eel.compiler import compile_source
from eel.errors import EelError
from eel.term import Atom

from platform_support import cli_build

ERL = shutil.which("erl")


def _body(source: str):
    forms = compile_source(source, "src/m.eel", "m")
    fn = [f for f in forms if f[0] == Atom("function")][0]
    return fn[4][0][4]


def _run(source: str, call: str) -> str:
    """Build the source as a project and evaluate `m:<call>`; returns the printed term."""
    tmp = pathlib.Path(tempfile.mkdtemp())
    (tmp / "src").mkdir()
    (tmp / "src" / "m.eel").write_text(source)
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval",
         f'io:format("~p~n", [m:{call}]), halt().'],
        capture_output=True, text=True, check=True,
    )
    return out.stdout.strip()


def test_last_expression_is_the_value():
    assert _body("def f():\n    5\n")[-1] == (Atom("integer"), 2, 5)


def test_last_assignment_value_is_the_rhs():
    body = _body("def f():\n    x = 5\n")
    assert body[-1] == (Atom("match"), 2, (Atom("var"), 2, Atom("X")), (Atom("integer"), 2, 5))


def test_tail_return_is_allowed():
    # a branch of the last statement is in tail position
    body = _body("def f(x):\n    if x:\n        return 1\n    else:\n        return 2\n")
    assert body[0][0] == Atom("case")
    assert body[0][3][0][4] == [(Atom("integer"), 3, 1)]
    assert body[0][3][1][4] == [(Atom("integer"), 5, 2)]


def test_early_return_is_an_error():
    with pytest.raises(EelError, match="return is allowed only in tail position"):
        compile_source("def f(x):\n    return 1\n    x\n", "src/m.eel", "m")
    with pytest.raises(EelError, match="return is allowed only in tail position"):
        compile_source(
            "def f(x):\n    if x:\n        return 1\n    print(1)\n", "src/m.eel", "m"
        )


def test_branch_without_else_yields_nil_on_the_missing_path():
    body = _body("def f(c):\n    if c:\n        1\n")
    assert body[0][3][1][4] == [(Atom("atom"), 2, Atom("nil"))]


def test_join_uses_fresh_names_per_branch():
    body = _body("def f(c):\n    if c:\n        v = 1\n    else:\n        v = 2\n    v\n")
    case = body[0][3]
    names = {case[3][0][4][-1][2], case[3][1][4][-1][2], body[0][2][2]}
    assert len(names) == 3, names  # three distinct versions


def test_branch_local_name_is_not_joined():
    body = _body("def f(c):\n    if c:\n        tmp = 10\n        r = tmp + 1\n    else:\n        r = 0\n    r\n")
    joined = body[0][2]
    assert joined[2] == Atom("R@2")  # only r is live, tmp stays local to the branch


def test_possibly_unbound_is_an_error():
    with pytest.raises(EelError, match="may be unbound after"):
        compile_source("def f(c):\n    if c:\n        x = 1\n    x\n", "src/m.eel", "m")


def test_bound_before_the_branch_stays_valid():
    body = _body("def f(c):\n    i = 0\n    if c:\n        i = 1\n    i\n")
    case = body[1][3]
    # the untouched path falls back to the pre-branch version
    assert case[3][1][4] == [(Atom("var"), 3, Atom("I"))]


def test_captured_name_cannot_be_rebound():
    with pytest.raises(EelError, match="captured by a closure"):
        compile_source(
            "def f():\n    y = 1\n    g = lambda: y\n    y = 2\n    g()\n", "src/m.eel", "m"
        )


def test_guard_call_is_an_error():
    with pytest.raises(EelError):
        compile_source(
            "def pos(n):\n    n > 0\ndef f(n):\n    match n:\n        case k if pos(k):\n            1\n        case _:\n            0\n",
            "src/m.eel", "m",
        )


@pytest.mark.skipif(not ERL, reason="erl is not in PATH")
def test_body_value_and_assignment_value_in_erl():
    src = (
        "def five():\n    5\n"
        "def assign():\n    x = 5\n"
        "def pick(c):\n    if c:\n        'yes'\n    else:\n        'no'\n"
        "def noelse(c):\n    if c:\n        1\n"
    )
    assert _run(src, "five()") == "5"
    assert _run(src, "assign()") == "5"
    assert _run(src, "pick(true)") == '<<"yes">>'
    assert _run(src, "pick(false)") == '<<"no">>'
    assert _run(src, "noelse(false)") == "nil"


@pytest.mark.skipif(not ERL, reason="erl is not in PATH")
def test_join_and_branch_local_in_erl():
    src = (
        "def g(c):\n"
        "    if c:\n"
        "        a, b = 1, 2\n"
        "    else:\n"
        "        a, b = 3, 4\n"
        "    (a, b)\n"
        "def local(c):\n"
        "    if c:\n"
        "        tmp = 10\n"
        "        r = tmp + 1\n"
        "    else:\n"
        "        r = 0\n"
        "    r\n"
        "def partial(c):\n"
        "    i = 100\n"
        "    if c:\n"
        "        i = 1\n"
        "    i\n"
    )
    assert _run(src, "g(true)") == "{1,2}"
    assert _run(src, "g(false)") == "{3,4}"
    assert _run(src, "local(true)") == "11"
    assert _run(src, "local(false)") == "0"
    assert _run(src, "partial(true)") == "1"
    assert _run(src, "partial(false)") == "100"


@pytest.mark.skipif(not ERL, reason="erl is not in PATH")
def test_tail_return_in_erl():
    src = (
        "def price(count, vip):\n"
        "    if count <= 0:\n"
        "        0\n"
        "    else:\n"
        "        total = count * 10\n"
        "        if vip:\n"
        "            total - 2\n"
        "        else:\n"
        "            total + 1\n"
    )
    assert _run(src, "price(0, true)") == "0"
    assert _run(src, "price(10, true)") == "98"
    assert _run(src, "price(10, false)") == "101"


@pytest.mark.skipif(not ERL, reason="erl is not in PATH")
def test_nested_branches_are_nested_cases():
    src = (
        "def nested(c, d):\n"
        "    if c:\n"
        "        if d:\n"
        "            1\n"
        "        else:\n"
        "            2\n"
        "    else:\n"
        "        0\n"
    )
    assert [_run(src, f"nested({a}, {b})") for a, b in
            [("true", "true"), ("true", "false"), ("false", "true")]] == ["1", "2", "0"]


@pytest.mark.skipif(not ERL, reason="erl is not in PATH")
def test_multi_subject_match_in_erl():
    src = (
        "def f(x, y):\n"
        "    match x, y:\n"
        "        case 1, list():\n"
        "            'list'\n"
        "        case 1, dict():\n"
        "            'dict'\n"
        "        case 1, z:\n"
        "            z\n"
        "        case _, _:\n"
        "            'other'\n"
    )
    assert _run(src, "f(1, [2])") == '<<"list">>'
    assert _run(src, "f(1, #{})") == '<<"dict">>'
    assert _run(src, "f(1, 7)") == "7"
    assert _run(src, "f(2, 7)") == '<<"other">>'


@pytest.mark.skipif(not ERL, reason="erl is not in PATH")
def test_dict_pattern_assignment_in_erl():
    src = (
        "def f(d):\n"
        '    {"key": [x, y], Ok: z} = d\n'
        "    (x, y, z)\n"
    )
    assert _run(src, 'f(#{<<"key">> => [1, 2], ok => 3})') == "{1,2,3}"


@pytest.mark.skipif(not ERL, reason="erl is not in PATH")
def test_mismatch_crashes():
    tmp = pathlib.Path(tempfile.mkdtemp())
    (tmp / "src").mkdir()
    (tmp / "src" / "m.eel").write_text("def f(d):\n    {Ok: v} = d\n    v\n")
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval", 'm:f(#{}), halt().'],
        capture_output=True, text=True,
    )
    assert out.returncode != 0
    assert "badmatch" in out.stderr


@pytest.mark.skipif(not ERL, reason="erl is not in PATH")
def test_atom_pattern_mismatch_crashes():
    tmp = pathlib.Path(tempfile.mkdtemp())
    (tmp / "src").mkdir()
    (tmp / "src" / "m.eel").write_text("def f():\n    Ok = Error\n    1\n")
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval", 'm:f(), halt().'],
        capture_output=True, text=True,
    )
    assert out.returncode != 0
    assert "badmatch" in out.stderr


def test_guard_with_computations_is_rejected():
    for source in [
        "def f(xs):\n    match xs:\n        case x if 1 in x:\n            1\n        case _:\n            0\n",
        "def f(xs):\n    match xs:\n        case x if xs[0] > 0:\n            1\n        case _:\n            0\n",
        "def f(c):\n    match c:\n        case x if 1 if x else 2:\n            1\n        case _:\n            0\n",
    ]:
        with pytest.raises(EelError, match="a guard cannot compute"):
            compile_source(source, "src/m.eel", "m")


@pytest.mark.skipif(not ERL, reason="erl is not in PATH")
def test_equality_is_total_like_python():
    src = (
        "def f():\n"
        "    (1 == 1.0, 1 == 'a', 'a' == 'a', [] == (), 1 != 'a')\n"
    )
    assert _run(src, "f()") == "{true,false,true,false,true}"


@pytest.mark.skipif(not ERL, reason="erl is not in PATH")
def test_ordering_of_mixed_types_crashes():
    tmp = pathlib.Path(tempfile.mkdtemp())
    (tmp / "src").mkdir()
    (tmp / "src" / "m.eel").write_text("def f():\n    1 < 'a'\n")
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval", 'm:f(), halt().'],
        capture_output=True, text=True,
    )
    assert out.returncode != 0
    assert "bad_compare" in out.stderr
