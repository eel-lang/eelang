"""`and`/`or` are lazy and return an operand; `not` is a boolean (REVIEW-MASTER §1.2).

Control flow is a `case` over Python's truthiness of the left operand — never a runtime
call with both operands evaluated. The same lowering serves the conditions of `if` and the
filters of comprehensions.
"""

from __future__ import annotations

import pytest

from eel.compiler import compile_source
from eel.term import Atom

from platform_support import eval_module, run_module

needs_erl = pytest.mark.skipif(not __import__("shutil").which("erl"), reason="erl is not in PATH")

DRAIN = "Drain = fun D() -> receive M -> [M | D()] after 0 -> [] end end, "

SOURCE = '''
def boom():
    1 / 0

def effect(v):
    send(self(), v)
    v

def left_or():
    effect(1) or effect(2)

def right_or():
    effect(0) or effect(2)

def left_and():
    effect(0) and effect(2)

def right_and():
    effect(1) and effect(2)

def both_sides_of_or():
    1 or boom()

def crashing_side_of_or():
    0 or boom()

def crashing_side_of_and():
    False and boom()

def live_side_of_and():
    True and boom()

def operands_not_booleans():
    (0 or "x", 1 and 2, "" or [], None or 0, [1] and "y", 0.0 or Ok)

def chain():
    0 and boom() or 7

def not_returns_a_boolean():
    (not 0, not "a", not [], not None, not not 1)

def filter_skips_without_evaluating():
    [y for y in [0, ""] if y and boom()]

def filter_short_circuits_or():
    [y for y in [1] if y or boom()]

def filter_keeps_truthy():
    [y for y in [0, 1, "", "a", [], [0]] if y]

def condition_of_if_is_lazy():
    if 1 or boom():
        "yes"
    else:
        "no"

def nested():
    (None or 0 or "" or "found", 0 and boom() or "second")
'''


# --- forms: no runtime and_/or_, a case over truthy ---


def _body(source: str, name: str = "m") -> list:
    forms = compile_source(source, "src/m.eel", "m")
    fn = next(f for f in forms if f[0] == Atom("function") and f[2] == Atom(name))
    return fn[4][0][4]


def test_or_is_a_case_over_the_truth_of_the_left_operand():
    form = _body("def m(a, b):\n    a or b\n")[-1]
    assert form[0] == Atom("case")
    assert form[2] == (Atom("call"), 2, (Atom("remote"), 2, (Atom("atom"), 2, Atom("eel_rt")),
                                         (Atom("atom"), 2, Atom("truthy"))), [(Atom("var"), 2, Atom("A"))])
    then, other = form[3]
    assert then[2] == [(Atom("atom"), 2, Atom("true"))] and then[4] == [(Atom("var"), 2, Atom("A"))]
    assert other[2] == [(Atom("atom"), 2, Atom("false"))] and other[4] == [(Atom("var"), 2, Atom("B"))]


def test_and_is_the_mirror_image():
    form = _body("def m(a, b):\n    a and b\n")[-1]
    then, other = form[3]
    assert then[4] == [(Atom("var"), 2, Atom("B"))]
    assert other[4] == [(Atom("var"), 2, Atom("A"))]


def test_an_impure_left_operand_is_evaluated_exactly_once():
    """A call cannot be repeated: it is bound by an anonymous fun applied once, and the
    case looks at that binding."""
    form = _body("def f(x):\n    x\ndef m():\n    f(1) or 2\n")[-1]
    assert form[0] == Atom("call")                       # (fun(B) -> case … end)(f(1))
    fun, args = form[2], form[3]
    assert fun[0] == Atom("fun")
    binder = fun[2][1][0][2][0][2]
    case = fun[2][1][0][4][0]
    assert case[2][3][0][2] == binder
    assert args == [(Atom("call"), 4, (Atom("atom"), 4, Atom("f")), [(Atom("integer"), 4, 1)])]
    assert str(binder).startswith("_eel@b")


def test_a_pure_left_operand_is_repeated_without_a_temp():
    """A variable, a literal, a container of them, a native operator: evaluating it twice
    gives the same result — so it is simply written twice, with no anonymous fun. (`not x`,
    `x + 1`, `x < 1` are runtime calls: they take the anonymous-fun path above.)"""
    for expression in ("x", "x == 1", "(x, 2)", "[x]", "None", "Ok"):
        form = _body(f"def m(x):\n    {expression} or 2\n")[-1]
        assert form[0] == Atom("case"), expression
        assert "_eel@" not in str(form), expression


def _remote_calls(form, out=None) -> list:
    out = [] if out is None else out
    if isinstance(form, tuple):
        if form[:1] == (Atom("call"),) and isinstance(form[2], tuple) and form[2][:1] == (Atom("remote"),):
            out.append((form[2][2][2], form[2][3][2]))
        for item in form:
            _remote_calls(item, out)
    elif isinstance(form, (list,)):
        for item in form:
            _remote_calls(item, out)
    return out


def test_no_boolean_helpers_are_called():
    """`and`/`or` used to be `eel_rt:and_(A, B)` with both sides eager; the helpers are gone."""
    forms = compile_source(SOURCE, "src/m.eel", "m")
    called = {name for _, name in _remote_calls(forms)}
    assert "truthy" in called and "not_" in called
    assert not {"and_", "or_"} & called


# --- meaning ---


@needs_erl
def test_the_right_side_runs_only_when_needed():
    calls = ["{m:left_or(), Drain()}", "{m:right_or(), Drain()}", "{m:left_and(), Drain()}",
             "{m:right_and(), Drain()}"]
    assert run_module(SOURCE, calls, prelude=DRAIN) == [
        "{1,[1]}", "{2,[0,2]}", "{0,[0]}", "{2,[1,2]}"]


@needs_erl
def test_a_crashing_side_is_skipped_or_runs():
    assert run_module(SOURCE, ["m:both_sides_of_or()", "m:crashing_side_of_and()",
                               "m:chain()", "m:nested()"]) == ["1", "false", "7",
                                                             '{<<"found">>,<<"second">>}']
    for call in ("m:crashing_side_of_or()", "m:live_side_of_and()", "m:boom()"):
        code, _, err = eval_module(SOURCE, [call])
        assert code != 0 and "badarith" in err, call


@needs_erl
def test_operands_not_booleans():
    assert run_module(SOURCE, ["m:operands_not_booleans()", "m:not_returns_a_boolean()"]) == [
        '{<<"x">>,2,[],0,<<"y">>,ok}', "{true,false,true,true,true}"]


@needs_erl
def test_comprehension_filters_are_lazy():
    assert run_module(SOURCE, ["m:filter_skips_without_evaluating()", "m:filter_short_circuits_or()",
                               "m:filter_keeps_truthy()", "m:condition_of_if_is_lazy()"]) == [
        "[]", "[1]", '[1,<<"a">>,[0]]', '<<"yes">>']


@needs_erl
def test_a_chain_stops_at_the_first_truthy_or_falsy_operand():
    assert run_module(SOURCE, ["m:nested()"]) == ['{<<"found">>,<<"second">>}']


@needs_erl
def test_arguments_are_eager_as_in_python():
    """Only `and`/`or` choose what runs: a crashing argument is evaluated before the call."""
    source = SOURCE + "\ndef eager():\n    effect(boom())\n"
    code, _, err = eval_module(source, ["m:eager()"])
    assert code != 0 and "badarith" in err
