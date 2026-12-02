"""Guards (DECISIONS.md, question 1; REVIEW-MASTER §1.3, §3.5).

A guard is an Erlang guard: what Erlang accepts as one, nothing more. Inside it the term
order is Erlang's — `5 < "zzz"` is true — and an exception is false. What is Python's is
the truthiness, and it applies to the whole guard expression: a name, `v and 1` with
`v = 1`, an empty list, `not 0`. Calls stay compile errors.

Outside a guard the same comparisons follow the language's own rule: a list compares with
a list, values of different types crash. That difference is a documented deviation
(goal-and-requirements.md, deviation 4).
"""

from __future__ import annotations

import pytest

from eel.compiler import compile_source
from eel.emit import truthy_chain
from eel.errors import EelError
from eel.forms import atom, bin_, int_, op, remote_call, unary_op, var
from eel.term import Atom

from platform_support import eval_module, run_module

needs_erl = pytest.mark.skipif(not __import__("shutil").which("erl"), reason="erl is not in PATH")

SOURCE = '''
def term_order(v):
    match v:
        case x if x < "zzz":
            "less"
        case _:
            "not less"

def atom_gt(v):
    match v:
        case x if x > 100:
            "greater"
        case _:
            "not greater"

def same_type_lists(v):
    match v:
        case x if x < [2]:
            "less"
        case _:
            "not less"

def an_exception_is_false(v):
    match v:
        case x if x + 1 > 0:
            "number"
        case _:
            "other"

def and_with_a_non_boolean(v):
    match v:
        case x if x and 1:
            "taken"
        case _:
            "no"

def or_with_a_non_boolean(v):
    match v:
        case x if x or None:
            "taken"
        case _:
            "no"

def name_guard(v):
    match v:
        case x if x:
            "truthy"
        case _:
            "falsy"

def not_guard(v):
    match v:
        case x if not x:
            "falsy"
        case _:
            "truthy"

def arithmetic(v):
    match v:
        case x if x * 2 > 10 and x < 20:
            "in range"
        case _:
            "out"

def comparisons(v, lo, hi):
    match v:
        case x if lo == x or x >= hi:
            "edge"
        case _:
            "inside"

def with_a_type_pattern(v):
    match v:
        case int() if v > 0:
            "positive int"
        case int():
            "other int"
        case list() if not v:
            "empty list"
        case _:
            "other"

def literals_are_decided_at_compile_time(v):
    match v:
        case x if True:
            "first"
        case _:
            "second"

def first_false_takes_the_next_case(v):
    match v:
        case x if x > 10:
            "big"
        case x if x > 5:
            "medium"
        case _:
            "small"

def same_comparison_outside_a_guard(a, b):
    a < b
'''


def _body(source: str, name: str = "f") -> list:
    forms = compile_source(source, "src/m.eel", "m")
    fn = next(f for f in forms if f[0] == Atom("function") and f[2] == Atom(name))
    return fn[4][0][4]


# --- the decision: Erlang's term order inside a guard, Python's truthiness of it ---


@needs_erl
def test_inside_a_guard_the_order_is_erlangs():
    assert run_module(SOURCE, ["m:term_order(5)", "m:term_order(9)", "m:term_order(<<\"aaa\">>)",
                               "m:atom_gt(ok)", "m:atom_gt(5)"]) == [
        '<<"less">>', '<<"less">>', '<<"less">>', '<<"greater">>', '<<"not greater">>']


@needs_erl
def test_lists_of_one_type_compare_in_a_guard_and_outside():
    assert run_module(SOURCE, ["m:same_type_lists([1])", "m:same_type_lists([3])"]) == [
        '<<"less">>', '<<"not less">>']
    assert run_module(SOURCE, ["m:same_comparison_outside_a_guard([1, 2], [1, 3])"]) == ["true"]


@needs_erl
def test_an_exception_inside_a_guard_is_false():
    """`<<"s">> + 1` cannot be computed: the case is simply not taken. The same expression
    outside a guard crashes the process."""
    assert run_module(SOURCE, ["m:an_exception_is_false(5)", "m:an_exception_is_false(<<\"s\">>)"]) == [
        '<<"number">>', '<<"other">>']
    code, _, err = eval_module(SOURCE, ['m:same_comparison_outside_a_guard(1, <<"a">>)'])
    assert code != 0 and "bad_compare" in err


@needs_erl
def test_truthiness_is_pythons_for_the_whole_guard():
    assert run_module(SOURCE, ["m:and_with_a_non_boolean(1)", "m:and_with_a_non_boolean(0)",
                               "m:and_with_a_non_boolean(<<\"x\">>)"]) == [
        '<<"taken">>', '<<"no">>', '<<"taken">>']
    assert run_module(SOURCE, ["m:or_with_a_non_boolean(0)", "m:or_with_a_non_boolean(<<\"x\">>)"]) == [
        '<<"no">>', '<<"taken">>']
    for value, expected in [("0", '<<"falsy">>'), ("<<>>", '<<"falsy">>'), ("[]", '<<"falsy">>'),
                            ("nil", '<<"falsy">>'), ("{}", '<<"falsy">>'), ("[0]", '<<"truthy">>'),
                            ("ok", '<<"truthy">>')]:
        assert run_module(SOURCE, [f"m:not_guard({value})"]) == [expected], value
    for value, expected in [("0", '<<"falsy">>'), ("<<>>", '<<"falsy">>'), ("nil", '<<"falsy">>'),
                            ("0.0", '<<"falsy">>'), ("[0]", '<<"truthy">>'), ("ok", '<<"truthy">>')]:
        assert run_module(SOURCE, [f"m:name_guard({value})"]) == [expected], value


@needs_erl
def test_arithmetic_and_comparisons_over_names():
    assert run_module(SOURCE, ["m:arithmetic(7)", "m:arithmetic(25)"]) == ['<<"in range">>', '<<"out">>']
    assert run_module(SOURCE, ["m:comparisons(0, 0, 10)", "m:comparisons(10, 0, 10)",
                               "m:comparisons(5, 0, 10)"]) == ['<<"edge">>', '<<"edge">>', '<<"inside">>']


@needs_erl
def test_a_guard_next_to_a_type_pattern():
    assert run_module(SOURCE, ["m:with_a_type_pattern(3)", "m:with_a_type_pattern(-3)",
                               "m:with_a_type_pattern(<<\"s\">>)", "m:with_a_type_pattern([])",
                               "m:with_a_type_pattern([1])"]) == [
        '<<"positive int">>', '<<"other int">>', '<<"other">>', '<<"empty list">>', '<<"other">>']


@needs_erl
def test_the_first_true_guard_wins():
    assert run_module(SOURCE, ["m:first_false_takes_the_next_case(20)", "m:first_false_takes_the_next_case(7)",
                               "m:first_false_takes_the_next_case(1)"]) == [
        '<<"big">>', '<<"medium">>', '<<"small">>']


@needs_erl
def test_a_literal_guard_still_has_to_match_the_pattern():
    assert run_module(SOURCE, ["m:literals_are_decided_at_compile_time(5)"]) == ['<<"first">>']


# --- forms: a real guard — Erlang's operators, Python's truthiness, no calls ---


def _clauses(source: str, name: str) -> list:
    return _body(source, name)[0][3]


def _guard(name: str, index: int = 0) -> tuple:
    """(the guard sequence of a clause, the clause's line)."""
    clause = _clauses(SOURCE, name)[index]
    return clause[3], clause[1]


def _remote_calls(form, out=None) -> list:
    out = [] if out is None else out
    if isinstance(form, tuple):
        if form[:1] == (Atom("call"),) and isinstance(form[2], tuple) and form[2][:1] == (Atom("remote"),):
            out.append((form[2][2][2], form[2][3][2]))
        for item in form:
            _remote_calls(item, out)
    elif isinstance(form, list):
        for item in form:
            _remote_calls(item, out)
    return out


def _disjuncts(form):
    """The operands of a left-folded `orelse` chain."""
    while form[0] == Atom("op") and form[2] == Atom("orelse"):
        yield from _disjuncts(form[3])
        form = form[4]
    yield form


def test_a_comparison_is_erlangs_own_operator():
    guard, line = _guard("term_order")
    assert guard == [[op(line, "<", var(line, "X"), bin_(line, "zzz"))]]


def test_a_literal_is_decided_here():
    guard, line = _guard("literals_are_decided_at_compile_time")
    assert guard == [[atom(line, "true")]]


def test_a_name_guard_is_the_truthiness_chain():
    guard, line = _guard("name_guard")
    assert guard == [[truthy_chain(var(line, "X"))]]


def test_not_of_a_name_is_the_negated_chain():
    guard, line = _guard("not_guard")
    assert guard == [[unary_op(line, "not", truthy_chain(var(line, "X")))]]


def test_the_truthiness_applies_to_the_whole_guard():
    """`x and 1`: the name through its chain, the literal as `true` — so with `x = 1` the
    guard is true, as `1 and 1` is in Python."""
    guard, line = _guard("and_with_a_non_boolean")
    assert guard == [[op(line, "andalso", truthy_chain(var(line, "X")), atom(line, "true"))]]


def _literal(form) -> str:
    tag = str(form[0])
    if tag in ("atom", "integer"):
        return str(form[2])
    return {"bin": "<<>>", "nil": "[]", "tuple": "{}"}[tag]


def test_the_chain_covers_every_falsy_value():
    """`not (X =:= false orelse X =:= nil orelse X =:= <<>> orelse …)` — Python's falsy
    values, then zero (which is also 0.0)."""
    guard, line = _guard("name_guard")
    assert guard[0][0][:3] == (Atom("op"), line, Atom("not"))
    chain = guard[0][0][3]
    checks = []
    for part in _disjuncts(chain):
        if str(part[2]) in ("=:=", "=="):
            checks.append((str(part[2]), _literal(part[4])))
        else:                                   # the empty dict: is_map(V) andalso map_size(V) =:= 0
            checks.append((str(part[2]), str(part[3][2][3][2])))
    assert checks == [("=:=", "false"), ("=:=", "nil"), ("=:=", "<<>>"), ("=:=", "[]"),
                      ("=:=", "{}"), ("andalso", "is_map"), ("==", "0")]


def test_a_type_pattern_adds_its_check_to_the_user_guard():
    guard, line = _guard("with_a_type_pattern")
    check = remote_call(line, "erlang", "is_integer", [var(line, "_eel@tp1")])
    assert guard == [[op(line, ">", var(line, "V"), int_(line, 0)), check]]
    second = _clauses(SOURCE, "with_a_type_pattern")[1]
    binder = second[2][0][2]                       # every type pattern has its own binder
    assert str(binder) == "_eel@tp2"
    assert second[3] == [[remote_call(second[1], "erlang", "is_integer", [var(second[1], binder)])]]


def test_a_guard_calls_only_erlang_bifs():
    """A clause with a call to eel_rt in its guard would not be a guard any more: the
    selective receive would stop being selective. Only guard BIFs are allowed."""
    for name in ("term_order", "an_exception_is_false", "and_with_a_non_boolean", "name_guard",
                 "arithmetic", "comparisons", "with_a_type_pattern"):
        for clause in _clauses(SOURCE, name):
            called = _remote_calls(clause[3])
            assert all(module == "erlang" for module, _ in called), (name, called)


def test_what_a_guard_may_not_do():
    for guard, message in [
        ("f(x)", "a guard cannot compute"),
        ("len(x)", "a guard cannot compute"),
        ("x % 2 == 0", "`mod` is not allowed in a guard"),
        ("x // 2 == 0", "`floordiv` is not allowed in a guard"),
        ("x ** 2 > 0", "`pow` is not allowed in a guard"),
        ("1 in x", "a guard cannot compute"),
        ("x[0] > 0", "a guard cannot compute"),
        ("x if x else 0", "a guard cannot compute"),
        ("x or receive()", "a guard cannot compute"),
        ("[y for y in x]", "a guard cannot compute"),
        ("not f(x)", "a guard cannot compute"),
    ]:
        source = f"def f(x):\n    match x:\n        case y if {guard}:\n            1\n        case _:\n            0\n"
        with pytest.raises(EelError, match=message):
            compile_source(source, "src/m.eel", "m"), guard


def test_a_guard_of_receive_is_a_guard_too():
    source = ("def f():\n    match receive():\n        case (Ok, v) if f(v):\n            v\n"
              "        case _:\n            0\n")
    with pytest.raises(EelError, match="a guard cannot compute"):
        compile_source(source, "src/m.eel", "m")
