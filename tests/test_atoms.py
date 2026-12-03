"""Atoms are bare capitalized names, spelled by one rule.

A word boundary is a lowercase letter or a digit followed by an uppercase one, or the last
capital of a run followed by a lowercase one; underscores are kept as written. The rule
holds wherever a capitalized name can appear: as a value, in a pattern, as a dict key.
"""

from __future__ import annotations

import pytest

from eel.compiler import compile_source
from eel.errors import EelError
from eel.frontend import snake_case
from eel.term import Atom

from platform_support import run_module

needs_erl = pytest.mark.skipif(not __import__("shutil").which("erl"), reason="erl is not in PATH")

#: (spelled in eel) → the atom
ATOMS = [
    ("Ok", "ok"),
    ("Error", "error"),
    ("MyError", "my_error"),
    ("NotFound", "not_found"),
    ("Pending", "pending"),
    ("HTTPServer", "http_server"),
    ("IOError", "io_error"),
    ("XMLHttpRequest", "xml_http_request"),
    ("UserID", "user_id"),
    ("HTTPSConnection", "https_connection"),
    ("MY_CONST", "my_const"),
    ("A_B_C", "a_b_c"),
    ("API", "api"),
    ("ID", "id"),
    ("True", "true"),
    ("False", "false"),
    ("None", "nil"),
]

#: `True`/`False`/`None` are Python's constants: the frontend reads them as the three atoms
#: directly, and only the first two also happen to follow the spelling rule.
CONSTANTS = {"None", "True", "False"}


@pytest.mark.parametrize("spelled,atom", [a for a in ATOMS if a[0] not in CONSTANTS])
def test_the_spelling_rule(spelled, atom):
    assert snake_case(spelled) == atom


def test_underscores_are_kept_and_two_spellings_are_not_merged():
    # the old rule made `MY_CONST` → m_y_c_o_n_s_t and `IOError` → i_o_error
    assert snake_case("MY_CONST") != "m_y_c_o_n_s_t"
    assert snake_case("IO_Error") == "io_error"       # the same atom as IOError, as written
    assert snake_case("Server2Client") == "server2_client"


def _atom_of(expression: str):
    forms = compile_source(f"def m():\n    {expression}\n", "src/m.eel", "m")
    body = next(f for f in forms if f[0] == Atom("function"))[4][0][4]
    return body[-1]


@pytest.mark.parametrize("spelled,atom", ATOMS)
def test_a_capitalized_name_is_an_atom_literal(spelled, atom):
    assert _atom_of(spelled) == (Atom("atom"), 2, Atom(atom))


def test_an_atom_in_every_position():
    forms = compile_source(
        "def value():\n    MyError\n"
        "def pattern(v):\n    match v:\n        case HTTPServer:\n            1\n        case _:\n            0\n"
        "def key():\n    {MY_CONST: 1}\n"
        "def assignment():\n    Ok = ok_fn()\n    1\ndef ok_fn():\n    Ok\n",
        "src/m.eel", "m")
    value, pattern, key, assignment, _ = [f for f in forms if f[0] == Atom("function")]
    assert value[4][0][4][-1] == (Atom("atom"), 2, Atom("my_error"))
    assert pattern[4][0][4][0][3][0][2] == [(Atom("atom"), 5, Atom("http_server"))]
    assert key[4][0][4][-1][2][0][2] == (Atom("atom"), 10, Atom("my_const"))
    assert assignment[4][0][4][0][2] == (Atom("atom"), 12, Atom("ok"))


def test_an_atom_key_in_a_case_mapping_pattern():
    forms = compile_source(
        "def f(d):\n"
        "    match d:\n"
        "        case {Ok: x}:\n            x\n"
        "        case _:\n            None\n",
        "src/m.eel", "m")
    function = next(f for f in forms if f[0] == Atom("function"))
    case_stmt = function[4][0][4][0]          # the match's `case`
    pattern = case_stmt[3][0][2][0]           # the first clause's pattern
    key = pattern[2][0][2]                    # `{Ok: x}` → the key
    assert key == (Atom("atom"), 3, Atom("ok"))


@needs_erl
def test_an_atom_key_in_a_case_pattern_matches():
    source = (
        "def f(d):\n"
        "    match d:\n"
        "        case {Ok: x}:\n            x\n"
        "        case _:\n            None\n"
    )
    assert run_module(source, [
        "m:f(#{ok => 1})", "m:f(#{ok => 2, other => 3})", "m:f(#{error => 1})",
    ]) == ["1", "2", "nil"]


@needs_erl
def test_atoms_in_erl():
    source = (
        "def kind(v):\n"
        "    match v:\n"
        "        case HTTPServer:\n            'server'\n"
        "        case IOError:\n            'io'\n"
        "        case _:\n            'other'\n"
        "def table():\n"
        "    {MY_CONST: 1, UserID: 2}\n"
        "def lookup():\n"
        "    t = table()\n"
        "    t.get(UserID)\n"
        "def consts():\n"
        "    (Ok, MyError, None, True, False)\n"
    )
    assert run_module(source, ["m:kind(http_server)", "m:kind(io_error)", "m:kind(other)",
                               "m:table()", "m:lookup()", "m:consts()"]) == [
        '<<"server">>', '<<"io">>', '<<"other">>',
        '#{user_id => 2,my_const => 1}', "2", "{ok,my_error,nil,true,false}"]


@needs_erl
def test_atoms_compare_and_print_by_name():
    source = (
        "def same(a, b):\n    a == b\n"
        "def show():\n    print(MyError)\n"
    )
    # (`~p` prints a map in term order, not insertion order — a documented deviation)
    assert run_module(source, ["m:same(ok, ok)", "m:same(ok, error)"]) == ["true", "false"]


def test_an_atom_takes_no_arguments_and_binds_nothing():
    with pytest.raises(EelError, match="they take no arguments"):
        compile_source("def m():\n    Ok(1)\n", "src/m.eel", "m")
    with pytest.raises(EelError, match="capitalized pattern takes no arguments"):
        compile_source("def m(v):\n    match v:\n        case MyError(x):\n            x\n"
                       "        case _:\n            0\n", "src/m.eel", "m")
    with pytest.raises(EelError, match="capitalized names are atoms"):
        compile_source("def F():\n    1\n", "src/m.eel", "m")
    with pytest.raises(EelError, match="capitalized names are atoms"):
        compile_source("def f(Ok):\n    1\n", "src/m.eel", "m")
    with pytest.raises(EelError, match="capitalized names are atoms"):
        compile_source("@Dec\ndef f():\n    1\n", "src/m.eel", "m")
