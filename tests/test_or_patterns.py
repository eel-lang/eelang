"""Or-patterns `p1 | p2`: one clause per alternative, sharing the body.

The alternatives must bind the same names — then each clause binds them under the same
Erlang names, and the case body and its guard are written once per clause. Type patterns
are allowed as alternatives: each clause gets its own type check.
"""

from __future__ import annotations

import pytest

from eel.compiler import compile_source
from eel.errors import EelError
from eel.forms import atom, int_, op, remote_call, tuple_, var
from eel.term import Atom

from platform_support import run_module

needs_erl = pytest.mark.skipif(not __import__("shutil").which("erl"), reason="erl is not in PATH")

SOURCE = '''
def unwrap(v):
    match v:
        case (Ok, r) | (Error, r):
            r
        case _:
            "none"

def small(v):
    match v:
        case 1 | 2 | 3:
            "small"
        case _:
            "big"

def positive(v):
    match v:
        case (Ok, n) | (Error, n) if n > 0:
            "positive"
        case _:
            "other"

def sequence(v):
    match v:
        case list() | tuple():
            "seq"
        case int() | float():
            "number"
        case _:
            "other"

def first(v):
    match v:
        case [x] | (x,):
            x
        case _:
            0

def with_a_map(v):
    match v:
        case {"k": n} | {"j": n}:
            n
        case _:
            -1

def mixed_literals(v):
    match v:
        case Ok | None | "s" | 7:
            "hit"
        case _:
            "miss"
'''


def _case(name: str):
    forms = compile_source(SOURCE, "src/m.eel", "m")
    fn = next(f for f in forms if f[0] == Atom("function") and f[2] == Atom(name))
    return fn[4][0][4][0][3]


def test_an_or_pattern_is_one_clause_per_alternative():
    clauses = _case("small")
    line = clauses[0][1]                                  # every alternative keeps the `case` line
    assert [c[2] for c in clauses] == [
        [int_(line, 1)], [int_(line, 2)], [int_(line, 3)], [var(clauses[3][1], "_")]]
    assert all(c[4] == clauses[0][4] for c in clauses[:3])  # one body, written three times


def test_alternatives_bind_the_same_names():
    clauses = _case("unwrap")
    line = clauses[0][1]
    r = var(line, "R")
    assert [c[2] for c in clauses[:2]] == [
        [tuple_(line, [atom(line, "ok"), r])], [tuple_(line, [atom(line, "error"), r])]]
    assert [c[4] for c in clauses[:2]] == [[var(clauses[0][4][0][1], "R")]] * 2


def test_a_guard_is_repeated_for_every_alternative():
    for clause in _case("positive")[:2]:
        line = clause[1]
        assert clause[3] == [[op(line, ">", var(line, "N"), int_(line, 0))]]


def test_type_patterns_as_alternatives_get_their_own_check():
    checks = []
    for clause in _case("sequence"):
        line, binder = clause[1], clause[2][0][2]
        if str(binder).startswith("_eel@tp"):
            calls = clause[3][0]
            function = str(calls[0][2][3][2])
            checks.append((str(binder), function, calls[0][3] == [var(line, binder)]))
        else:
            checks.append(("wildcard", clause[3]))
    assert checks == [
        ("_eel@tp1", "is_list", True), ("_eel@tp2", "is_tuple", True),
        ("_eel@tp3", "is_integer", True), ("_eel@tp4", "is_float", True),
        ("wildcard", []),
    ]


@needs_erl
def test_or_patterns_in_erl():
    assert run_module(SOURCE, [
        "m:unwrap({ok, 1})", "m:unwrap({error, 2})", "m:unwrap({other, 3})", "m:unwrap(5)",
        "m:small(2)", "m:small(4)",
        "m:positive({error, 5})", "m:positive({ok, -5})",
        "m:sequence([1])", "m:sequence({1})", "m:sequence(2.5)", "m:sequence(<<>>)",
        "m:first([9])", "m:first({8})", "m:first([9, 9])",
        "m:with_a_map(#{<<\"j\">> => 4})", "m:with_a_map(#{<<\"k\">> => 3})", "m:with_a_map(#{})",
        "m:mixed_literals(nil)", "m:mixed_literals(<<\"s\">>)", "m:mixed_literals(7)",
        "m:mixed_literals(8)",
    ]) == [
        "1", "2", '<<"none">>', '<<"none">>',
        '<<"small">>', '<<"big">>',
        '<<"positive">>', '<<"other">>',
        '<<"seq">>', '<<"seq">>', '<<"number">>', '<<"other">>',
        "9", "8", "0",
        "4", "3", "-1",
        '<<"hit">>', '<<"hit">>', '<<"hit">>', '<<"miss">>',
    ]


def test_alternatives_binding_different_names_are_an_error():
    with pytest.raises(EelError, match="or-pattern alternatives must bind the same names"):
        compile_source(
            "def f(v):\n    match v:\n        case (Ok, v) | Error:\n            1\n"
            "        case _:\n            0\n", "src/m.eel", "m")
    with pytest.raises(EelError, match="or-pattern alternatives must bind the same names"):
        compile_source(
            "def f(v):\n    match v:\n        case [a, b] | [a]:\n            1\n"
            "        case _:\n            0\n", "src/m.eel", "m")
    with pytest.raises(EelError, match="or-pattern alternatives must bind the same names"):
        compile_source(
            "def f(v):\n    match v:\n        case int() | n:\n            1\n"
            "        case _:\n            0\n", "src/m.eel", "m")


def test_a_star_in_a_match_pattern_comes_last():
    """As in `h, *t = xs`: the emitter builds a cons chain, so a star anywhere else would
    silently match a list of fixed length (found while writing the IDE plugin)."""
    with pytest.raises(EelError, match="only one star, and at the end of the pattern"):
        compile_source(
            "def f(v):\n    match v:\n        case [*a, b]:\n            a\n"
            "        case _:\n            0\n", "src/m.eel", "m")
    with pytest.raises(EelError, match="only one star, and at the end of the pattern"):
        compile_source(
            "def f(v):\n    match v:\n        case [*a, *b]:\n            a\n"
            "        case _:\n            0\n", "src/m.eel", "m")


@needs_erl
def test_a_name_bound_by_an_or_pattern_is_joined_after_the_match():
    """The bound name exists on every alternative — so it is definite, and read after."""
    assert run_module(SOURCE, ["m:first([3])", "m:first({3})"]) == ["3", "3"]


@needs_erl
def test_a_body_that_reassigns_a_name_it_read_is_emitted_once():
    """The body is written once for all the alternatives. It used to be emitted again for
    every alternative on the same scope — the second emission then read the version the
    first one had minted, and Erlang rejected the clause (`unbound_var`). Found by the
    fuzzer in test_fuzz.py."""
    source = (
        "def bump(v, s):\n"
        "    match v:\n"
        "        case 1 | 2:\n"
        "            n = v + 1\n"
        "            s0 = s + \"!\"\n"
        "            (n * 10, s0)\n"
        "        case _:\n"
        "            (0, s)\n"
    )
    assert run_module(source, ['m:bump(1, <<"a">>)', 'm:bump(2, <<"b">>)', 'm:bump(5, <<"c">>)']) == [
        "{20,<<\"a!\">>}", "{30,<<\"b!\">>}", "{0,<<\"c\">>}"]
    forms = compile_source(source, "src/m.eel", "m")
    fn = next(f for f in forms if f[0] == Atom("function") and f[2] == Atom("bump"))
    first, second, _ = fn[4][0][4][0][3]
    assert first[4] == second[4]                 # one body: the same names in every clause
    n_bind, s_bind, value = first[4]
    assert n_bind[2] == var(4, "N") and value[2][0][3] == var(6, "N")   # what was bound here is read here
    assert s_bind[2] == var(5, "S0") and value[2][1] == var(6, "S0")
