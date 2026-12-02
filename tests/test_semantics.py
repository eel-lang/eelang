"""Where eel departs from Python, and what it borrows from it (goal-and-requirements.md,
"Deviations from Python"; REVIEW-MASTER §2.5–2.11, §9.8).

Each test is one documented decision: sequences compare lexicographically as in Python, a
string iterates by characters, a module function is a value, the timeout of a receive
takes a name, a dict keeps the order of its terms.
"""

from __future__ import annotations

import pytest

from eel.compiler import compile_source
from eel.errors import EelError
from eel.forms import local_fun
from eel.term import Atom

from platform_support import eval_module, run_module

needs_erl = pytest.mark.skipif(not __import__("shutil").which("erl"), reason="erl is not in PATH")

# --- sequences compare as in Python (REVIEW §2.6) ---

SEQUENCES = '''
def lists():
    ([1, 2] < [1, 3], [1] < [1, 2], [1, 2] < [1], [1, 2] <= [1, 2], [2] > [1, 9], [1, 2] == [1, 2])

def tuples():
    ((1, "a") <= (1, "b"), (2,) > (1, 9), () < (0,), (1, 2) >= (1, 2))

def nested():
    ([[1], [2]] < [[1, 2], [3]], ((1,), (1, 2)) < ((1,), (2,)))

def sorted_strings():
    (["b", "a"] < ["b", "b"], ["ab"] < ["b"])

def mixed_list():
    [1] < [True]

def mixed_tuple():
    (1,) < ("a",)
'''


@needs_erl
def test_lists_and_tuples_compare_element_by_element():
    assert run_module(SEQUENCES, ["m:lists()", "m:tuples()", "m:nested()", "m:sorted_strings()"]) == [
        "{true,true,false,true,true,true}", "{true,true,true,true}", "{true,true}", "{true,true}"]


@needs_erl
def test_values_of_different_types_inside_a_sequence_crash():
    for call in ("m:mixed_list()", "m:mixed_tuple()"):
        code, _, err = eval_module(SEQUENCES, [call])
        assert code != 0 and "bad_compare" in err, call


# --- a string iterates by characters (REVIEW §2.7) ---

STRINGS = '''
def chars(s):
    [c + "!" for c in s]

def indexes(s):
    [c for c in s]

def length(s):
    len(s)

def count(s):
    s.count("a")
'''


@needs_erl
def test_a_string_iterates_by_its_characters():
    # (`~p` prints a non-Latin-1 binary as its bytes)
    assert run_module(STRINGS, ['m:chars(<<"ab"/utf8>>)', 'm:indexes(<<"я"/utf8>>)',
                                'm:chars(<<>>)', 'm:length(<<"абв"/utf8>>)']) == [
        '[<<"a!">>,<<"b!">>]', '[<<209,143>>]', "[]", "3"]


@needs_erl
def test_a_non_iterable_crashes_with_a_named_reason():
    code, _, err = eval_module(STRINGS, ["m:indexes(5)"])
    assert code != 0 and "bad_generator" in err


# --- a module function is a value (REVIEW §2.8) ---

FUNCTIONS = '''
def single():
    7

def one():
    g = single
    g()

def by_argument(fn):
    fn()

def passed():
    by_argument(single)

def both(x):
    x

def both(x, y):
    x + y

def call_both():
    (both(1), both(1, 2))

def inner():
    lambda: single()

def shadowed():
    f = lambda: 2
    f()

def f():
    1
'''


def test_a_module_function_of_one_arity_is_a_local_fun():
    forms = compile_source(FUNCTIONS, "src/m.eel", "m")
    one = next(f for f in forms if f[0] == Atom("function") and f[2] == Atom("one"))
    assert one[4][0][4][0][3] == local_fun(6, "single", 0)


def test_a_name_with_several_arities_cannot_be_taken_as_a_value():
    with pytest.raises(EelError, match=r"both has several arities \(both/1, both/2\)"):
        compile_source(FUNCTIONS + "\ndef g():\n    both\n", "src/m.eel", "m")


def test_an_import_and_a_builtin_are_not_values():
    with pytest.raises(EelError, match="an imported function is not a value — wrap it in a lambda"):
        compile_source("from lists import reverse\ndef f():\n    g = reverse\n", "src/m.eel", "m")
    with pytest.raises(EelError, match="builtin 'len' is not a value"):
        compile_source("def f():\n    g = len\n", "src/m.eel", "m")


@needs_erl
def test_a_module_function_used_as_a_value():
    assert run_module(FUNCTIONS, ["m:one()", "m:passed()", "m:inner()()", "m:call_both()",
                                  "m:shadowed()"]) == ["7", "7", "7", "{1,3}", "2"]


def test_calling_an_arbitrary_expression_is_not_supported():
    with pytest.raises(EelError, match="call through an attribute is not supported"):
        compile_source("def f():\n    (lambda: 1)()\n", "src/m.eel", "m")


# --- the timeout of a receive takes a name (REVIEW §1.5) ---

TIMEOUTS = '''
def wait(ms):
    match receive():
        case (Ok, v):
            v
        case Timeout(ms):
            TimedOut

def wait_from_a_variable(delay):
    d = delay + 5
    match receive():
        case _:
            0
        case Timeout(d):
            TimedOut

def literal():
    match receive():
        case _:
            0
        case Timeout(10):
            TimedOut
'''


def test_a_timeout_name_is_read_not_captured():
    """CPython's parser reads `Timeout(ms)` as a capture of `ms`; a capture there makes no
    sense — eel reads a lowercase name as the timeout expression."""
    forms = compile_source(TIMEOUTS, "src/m.eel", "m")
    wait = next(f for f in forms if f[0] == Atom("function") and f[2] == Atom("wait"))
    receive = wait[4][0][4][0]
    assert receive[0] == Atom("receive") and len(receive) == 5
    assert receive[3] == (Atom("var"), 6, Atom("Ms"))           # the `case Timeout(ms):` line
    literal = next(f for f in forms if f[0] == Atom("function") and f[2] == Atom("literal"))
    assert literal[4][0][4][0][3] == (Atom("integer"), 21, 10)


@needs_erl
def test_a_timeout_from_a_parameter_and_from_a_variable():
    assert run_module(TIMEOUTS, ["m:wait(5)", "m:wait_from_a_variable(5)", "m:literal()"]) == [
        "timed_out", "timed_out", "timed_out"]


def test_what_the_timeout_clause_accepts():
    """Python's pattern grammar allows a literal or a name there and nothing else: a
    computed timeout is bound before the `match` (see `wait_from_a_variable`)."""
    with pytest.raises(EelError, match="invalid syntax"):
        compile_source("def f(d):\n    match receive():\n        case Timeout(d * 2):\n            0\n",
                       "src/m.eel", "m")
    with pytest.raises(EelError, match="Timeout expects a value in milliseconds"):
        compile_source("def f():\n    match receive():\n        case Timeout(Ok):\n            0\n",
                       "src/m.eel", "m")
    with pytest.raises(EelError, match="Timeout takes exactly one positional argument"):
        compile_source("def f():\n    match receive():\n        case Timeout(1, 2):\n            0\n",
                       "src/m.eel", "m")
    with pytest.raises(EelError, match="Timeout is only allowed"):
        compile_source("def f(v):\n    match v:\n        case Timeout(5):\n            0\n", "src/m.eel", "m")


# --- the order of a dict is the order of its terms (REVIEW §2.9) ---

DICTS = '''
def items():
    {"b": 1, "a": 2}.items()

def keys():
    {"b": 1, "a": 2}.keys()

def by_pairs():
    [(k, v) for k, v in {"b": 1, "a": 2}.items()]

def built():
    {"b": 1, "a": 2}
'''


@needs_erl
def test_a_dict_iterates_in_term_order_not_insertion_order():
    """Python: insertion order. eel: the Erlang term order of the keys — a deviation the
    differential oracle has to know about (never print a dict with several keys)."""
    assert run_module(DICTS, ["m:items()", "m:keys()", "m:by_pairs()"]) == [
        '[{<<"a">>,2},{<<"b">>,1}]', '[<<"a">>,<<"b">>]', '[{<<"a">>,2},{<<"b">>,1}]']
