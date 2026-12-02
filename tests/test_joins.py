"""Branches and the join of their names (REVIEW-MASTER §1.0–1.1, §3.1–3.3).

A branch in the middle of a body hands on the names read after it — however they are read;
a branch that is the last statement of a block continues that block: its value and its
names go on. Every program here was compiled wrongly or refused before the generator was
rewritten, with no diagnostic. The shapes are checked on sets in `test_analysis.py`, the
meaning here, through a build and `erl`.
"""

from __future__ import annotations

import pytest

from eel.compiler import compile_source
from eel.errors import CompilerBug, EelError
from eel.term import Atom

from platform_support import eval_module, run_module

needs_erl = pytest.mark.skipif(not __import__("shutil").which("erl"), reason="erl is not in PATH")


def _body(source: str, name: str = "f") -> list:
    forms = compile_source(source, "src/m.eel", "m")
    fn = next(f for f in forms if f[0] == Atom("function") and f[2] == Atom(name))
    return fn[4][0][4]


# --- REVIEW §1.1: a trailing branch keeps its bindings ---


@needs_erl
def test_an_elif_chain_in_the_middle_of_a_body():
    source = (
        "def sign(n):\n"
        "    if n > 0:\n        v = 'pos'\n"
        "    elif n < 0:\n        v = 'neg'\n"
        "    else:\n        v = 'zero'\n"
        "    v\n"
    )
    assert run_module(source, ["m:sign(5)", "m:sign(-5)", "m:sign(0)"]) == [
        '<<"pos">>', '<<"neg">>', '<<"zero">>']


@needs_erl
def test_an_elif_with_a_name_bound_before_the_branch():
    source = (
        "def f(c):\n"
        "    v = 0\n"
        "    if c:\n        v = 1\n"
        "    elif not c:\n        v = 2\n"
        "    v * 10\n"
    )
    assert run_module(source, ["m:f(true)", "m:f(false)"]) == ["10", "20"]


@needs_erl
def test_a_nested_if_written_by_hand():
    source = (
        "def f(c, d):\n"
        "    if c:\n"
        "        if d:\n            x = 1\n"
        "        else:\n            x = 2\n"
        "    else:\n        x = 3\n"
        "    x\n"
    )
    assert run_module(source, ["m:f(true, true)", "m:f(true, false)",
                               "m:f(false, true)", "m:f(false, false)"]) == ["1", "2", "3", "3"]


@needs_erl
def test_a_match_inside_a_case():
    source = (
        "def f(v, w):\n"
        "    match v:\n"
        "        case 1:\n"
        "            match w:\n"
        "                case 1:\n                    x = 10\n"
        "                case _:\n                    x = 11\n"
        "        case _:\n            x = 20\n"
        "    x\n"
    )
    assert run_module(source, ["m:f(1, 1)", "m:f(1, 9)", "m:f(2, 1)"]) == ["10", "11", "20"]


@needs_erl
def test_an_if_inside_the_wildcard_case_of_a_match():
    source = (
        "def f(v, d):\n"
        "    match v:\n"
        "        case 1:\n            x = 'one'\n"
        "        case _:\n"
        "            if d:\n                x = 'd'\n"
        "            else:\n                x = 'nd'\n"
        "    x\n"
    )
    assert run_module(source, ["m:f(2, true)", "m:f(2, false)", "m:f(1, true)"]) == [
        '<<"d">>', '<<"nd">>', '<<"one">>']


@needs_erl
def test_three_levels_of_trailing_branches():
    """A branch that is the last statement of a branch that is the last statement… all the
    way up: every level continues the same body."""
    source = (
        "def f(a, b, c):\n"
        "    if a:\n"
        "        if b:\n"
        "            if c:\n                r = 1\n"
        "            else:\n                r = 2\n"
        "        else:\n            r = 3\n"
        "    else:\n        r = 4\n"
        "    (r, a)\n"
    )
    assert run_module(source, ["m:f(true, true, true)", "m:f(true, true, false)",
                               "m:f(true, false, true)", "m:f(false, true, true)"]) == [
        "{1,true}", "{2,true}", "{3,true}", "{4,false}"]


@needs_erl
def test_a_trailing_branch_is_the_value_and_the_names_of_a_case_body():
    source = (
        "def f(v, d):\n"
        "    match v:\n"
        "        case 1:\n"
        "            if d:\n                x = 'a'\n"
        "            else:\n                x = 'b'\n"
        "        case _:\n            x = 'c'\n"
        "    x\n"
    )
    assert run_module(source, ["m:f(1, true)", "m:f(1, false)", "m:f(7, true)"]) == [
        '<<"a">>', '<<"b">>', '<<"c">>']


# --- REVIEW §1.0: every way of reading a name after a branch sees the new version ---


@needs_erl
def test_reading_through_an_index_after_a_branch():
    source = "def k(c):\n    x = [1, 5]\n    if c:\n        x = [2, 7]\n    x[1]\n"
    assert run_module(source, ["m:k(true)", "m:k(false)"]) == ["7", "5"]


@needs_erl
def test_reading_through_a_conditional_expression_after_a_branch():
    source = "def f(c):\n    x = 1\n    if c:\n        x = 2\n    x if True else 0\n"
    assert run_module(source, ["m:f(true)", "m:f(false)"]) == ["2", "1"]


@needs_erl
def test_reading_through_in_after_a_branch():
    source = "def f(c):\n    x = 1\n    if c:\n        x = 2\n    x in [2]\n"
    assert run_module(source, ["m:f(true)", "m:f(false)"]) == ["true", "false"]


@needs_erl
def test_reading_as_an_argument_and_a_receiver_after_a_branch():
    source = (
        "def f(c, xs):\n"
        "    x = [1, 2]\n"
        "    if c:\n        x = [3, 4]\n"
        "    (len(x), x.count(3), [i for i in x])\n"
    )
    assert run_module(source, ["m:f(true, [])", "m:f(false, [])"]) == ["{2,1,[3,4]}", "{2,0,[1,2]}"]


@needs_erl
def test_a_dict_pattern_after_a_branch():
    source = (
        "def f(c):\n"
        "    if c:\n        y = 1\n"
        "    else:\n        y = 2\n"
        "    {\"k\": z} = {\"k\": 3}\n"
        "    (y, z)\n"
    )
    assert run_module(source, ["m:f(true)", "m:f(false)"]) == ["{1,3}", "{2,3}"]


def test_a_capture_through_an_index_is_checked():
    with pytest.raises(EelError, match="captured by a closure and cannot be rebound"):
        compile_source("def f():\n    x = 1\n    g = lambda: x[0]\n    x = [2]\n    g()\n",
                       "src/m.eel", "m")


@needs_erl
def test_a_closure_called_after_a_branch_is_the_new_one():
    source = "def f(c):\n    g = lambda n: n\n    if c:\n        g = lambda n: n + 1\n    g(1)\n"
    assert run_module(source, ["m:f(true)", "m:f(false)"]) == ["2", "1"]


@needs_erl
def test_a_nested_def_called_after_a_branch_is_the_new_one():
    source = (
        "def f(c):\n"
        "    def g(n):\n        n\n"
        "    if c:\n"
        "        def g(n):\n            n + 1\n"
        "    g(1)\n"
    )
    assert run_module(source, ["m:f(true)", "m:f(false)"]) == ["2", "1"]


@needs_erl
def test_a_decorator_taken_from_a_branch():
    source = (
        "def f(c):\n"
        "    def d(fn):\n        lambda n: fn(n) + 1\n"
        "    if c:\n"
        "        def d(fn):\n            lambda n: fn(n) + 2\n"
        "    @d\n"
        "    def q(n):\n        n\n"
        "    q(10)\n"
    )
    assert run_module(source, ["m:f(true)", "m:f(false)"]) == ["12", "11"]


@needs_erl
def test_a_name_read_after_a_branch_and_assigned_deeper_inside_it():
    source = (
        "def f(a, b):\n"
        "    r = 0\n"
        "    if a:\n"
        "        if b:\n            r = 1\n"
        "        else:\n            r = 2\n"
        "    r\n"
    )
    assert run_module(source, ["m:f(true, true)", "m:f(true, false)", "m:f(false, true)"]) == [
        "1", "2", "0"]


# --- what a branch hands on ---


@needs_erl
def test_the_missing_else_path_yields_none_not_the_empty_list():
    source = "def f(c):\n    if c:\n        1\n"
    assert run_module(source, ["m:f(true)", "m:f(false)", "m:f(false) =:= nil",
                               "m:f(false) =:= []", "[] == nil"]) == [
        "1", "nil", "true", "false", "false"]


@needs_erl
def test_a_name_bound_before_keeps_its_value_on_the_untouched_path():
    source = "def f(c):\n    i = 100\n    if c:\n        i = 1\n    i\n"
    assert run_module(source, ["m:f(true)", "m:f(false)"]) == ["1", "100"]


def test_only_the_live_names_are_joined():
    body = _body("def f(c):\n    if c:\n        t = 10\n        r = t + 1\n    else:\n        r = 0\n"
                 "    r\n")
    match, case = body[0], body[0][3]
    assert match[2] == (Atom("var"), 2, Atom("R@2"))          # r only: t stays in the branch
    assert case[3][0][4][-1][2] == Atom("R")
    assert case[3][1][4][-1][2] == Atom("R@1")


def test_an_elif_chain_is_one_case():
    body = _body("def f(c, d):\n    if c:\n        v = 1\n    elif d:\n        v = 2\n"
                 "    else:\n        v = 3\n    v\n")
    assert body[0][0] == Atom("match") and body[0][3][0] == Atom("case")
    then, inner = body[0][3][3]
    assert then[4][-1][2] == Atom("V")                          # the first branch
    assert inner[4][-1][0] == Atom("case")                      # `elif` runs where it is: inside `false`
    assert inner[4][-1][3][0][4][-1][2] == Atom("V@1")          # the second branch
    assert inner[4][-1][3][1][4][-1][2] == Atom("V@2")          # else
    names = {body[0][2][2], then[4][-1][2], inner[4][-1][3][0][4][-1][2],
             inner[4][-1][3][1][4][-1][2]}
    assert len(names) == 4                                     # minted once each


def test_a_name_assigned_only_in_some_branches_is_refused_with_the_branch_line():
    with pytest.raises(EelError, match=r"^2: 'x' is assigned only in some branches"):
        compile_source("def f(c):\n    if c:\n        x = 1\n    x\n", "src/m.eel", "m")
    with pytest.raises(EelError, match=r"^2: 'x' is assigned only in some branches"):
        compile_source("def f(c, d):\n    if c:\n        if d:\n            x = 1\n    x\n",
                       "src/m.eel", "m")
    with pytest.raises(EelError, match=r"^2: 'r' is assigned only in some branches"):
        compile_source("def f(v):\n    match v:\n        case 1:\n            r = 1\n"
                       "        case _:\n            0\n    r\n", "src/m.eel", "m")


@needs_erl
def test_an_unmatched_match_crashes_the_process():
    code, _, err = eval_module("def f(v):\n    match v:\n        case 1:\n            r = 'one'\n"
                               "        case 2:\n            r = 'two'\n    r\n", ["m:f(3)"])
    assert code != 0 and "case_clause" in err
