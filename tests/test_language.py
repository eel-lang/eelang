"""The redesigned language, at the forms level (no erl needed): atoms, strings, dict
patterns, type patterns, multi-subject match, imports, reserved names.

Semantics-level coverage lives in the differential suite and the erl-backed tests.
"""

from __future__ import annotations

import pytest

from eel.compiler import compile_source
from eel.errors import EelError
from eel.term import Atom


def _body(source: str, name: str = "m"):
    """The module's only function and its body (the last expression of the clause)."""
    forms = compile_source(source, "src/m.eel", name)
    fn = [f for f in forms if f[0] == Atom("function")][0]
    return fn[4][0][4][0]


def _call(source: str) -> object:
    return _body(source)[0]


def test_capitalized_names_are_atoms():
    assert _body("def m():\n    Ok\n") == (Atom("atom"), 2, Atom("ok"))
    assert _body("def m():\n    MyError\n") == (Atom("atom"), 2, Atom("my_error"))
    assert _body("def m():\n    True\n") == (Atom("atom"), 2, Atom("true"))
    assert _body("def m():\n    None\n") == (Atom("atom"), 2, Atom("nil"))


def test_quotes_do_not_make_atoms():
    # both quote styles are strings now; the tag is a binary
    assert _body("def m():\n    'ok'\n")[0] == Atom("bin")
    assert _body("def m():\n    \"ok\"\n")[0] == Atom("bin")


def test_dict_keys_string_and_atom():
    body = _body("def m():\n    {'k': 1}\n")
    key = body[2][0][2]
    assert key[0] == Atom("bin")  # a string key is a binary

    body = _body("def m():\n    {Ok: 1}\n")
    key = body[2][0][2]
    assert key == (Atom("atom"), 2, Atom("ok"))


def test_capitalized_assignment_target_is_a_match():
    body = _body("def m():\n    Ok = f()\n    1\ndef f():\n    1\n")
    assert body == (
        Atom("match"), 2,
        (Atom("atom"), 2, Atom("ok")),
        (Atom("call"), 2, (Atom("atom"), 2, Atom("f")), []),
    )


def test_dict_target_rewrites_into_a_map_pattern():
    body = _body("def m(d):\n    {'key': [x, y]} = d\n    x + y\n")
    match = body
    assert body[2] == (
        Atom("map"), 2,
        [(Atom("map_field_exact"), 2, (Atom("bin"), 2, [(Atom("bin_element"), 2, (Atom("string"), 2, "key"), Atom("default"), [Atom("utf8")])]), (Atom("cons"), 2, (Atom("var"), 2, Atom("X")), (Atom("cons"), 2, (Atom("var"), 2, Atom("Y")), (Atom("nil"), 2))))],
    )


def test_dict_target_with_atom_key():
    body = _body("def m(d):\n    {Ok: v} = d\n    v\n")
    match = body
    assert match[2][2][0] == (
        Atom("map_field_exact"), 2,
        (Atom("atom"), 2, Atom("ok")),
        (Atom("var"), 2, Atom("V")),
    )


def test_nested_dict_target_rewrites():
    body = _body("def m(d):\n    ({\"a\": x}, y) = d\n    x\n")
    match = body
    assert match[2][0] == Atom("tuple")
    assert match[2][2][0][0] == Atom("map")


def test_plain_dict_literal_is_not_rewritten():
    body = _body("def m():\n    x = {'a': 1}\n    x\n")
    assert body[0] == Atom("match")  # an ordinary binding, not a marker call
    assert body[2] == (Atom("var"), 2, Atom("X"))


def test_multi_subject_match_is_a_pair():
    body = _body(
        "def m(x, y):\n"
        "    match x, y:\n"
        "        case 1, list():\n"
        "            'list'\n"
        "        case 1, z:\n"
        "            z\n"
    )
    case = body
    assert case[0] == Atom("case")
    assert case[2] == (Atom("tuple"), 2, [(Atom("var"), 2, Atom("X")), (Atom("var"), 2, Atom("Y"))])
    first, second = case[3]
    # the type pattern: a fresh variable plus an is_list guard
    assert first[2] == [(Atom("tuple"), 3, [(Atom("integer"), 3, 1), (Atom("var"), 3, Atom("_eel@tp1"))])]
    assert first[3] == [[(Atom("call"), 3, (Atom("remote"), 3, (Atom("atom"), 3, Atom("erlang")), (Atom("atom"), 3, Atom("is_list"))), [(Atom("var"), 3, Atom("_eel@tp1"))])]]
    assert second[2] == [(Atom("tuple"), 5, [(Atom("integer"), 5, 1), (Atom("var"), 5, Atom("Z"))])]
    assert second[3] == []


def test_type_pattern_alone():
    body = _body(
        "def m(x):\n"
        "    match x:\n"
        "        case int():\n"
        "            'int'\n"
        "        case _:\n"
        "            'other'\n"
    )
    assert body[3][0][2] == [(Atom("var"), 3, Atom("_eel@tp1"))]
    assert body[3][0][3][0][0][2][3][2] == Atom("is_integer")


def test_single_branch_match_is_an_error():
    with pytest.raises(EelError, match="use `Pattern = expr`"):
        compile_source("def m(x):\n    match x:\n        case 1:\n            'one'\n", "src/m.eel", "m")


def test_capitalized_def_name_is_an_error():
    with pytest.raises(EelError, match="capitalized names are atoms"):
        compile_source("def F():\n    1\n", "src/m.eel", "m")


def test_capitalized_parameter_is_an_error():
    with pytest.raises(EelError, match="capitalized names are atoms"):
        compile_source("def f(Ok):\n    Ok\n", "src/m.eel", "m")


def test_capitalized_call_is_an_error():
    with pytest.raises(EelError, match="they take no arguments"):
        compile_source("def m():\n    Ok(1)\n", "src/m.eel", "m")


def test_capitalized_class_pattern_is_an_error():
    with pytest.raises(EelError, match="capitalized pattern takes no arguments"):
        compile_source(
            "def m(x):\n    match x:\n        case MyError(m):\n            m\n        case _:\n            'other'\n",
            "src/m.eel", "m",
        )


def test_unknown_pattern_call_is_an_error():
    with pytest.raises(EelError, match="type patterns are"):
        compile_source(
            "def m(x):\n    match x:\n        case foo(x):\n            x\n        case _:\n            'other'\n",
            "src/m.eel", "m",
        )


def test_timeout_outside_receive_is_an_error():
    with pytest.raises(EelError, match="Timeout is only allowed inside `match receive\\(\\):`"):
        compile_source("def m():\n    Timeout(1)\n", "src/m.eel", "m")


def test_match_marker_is_reserved():
    with pytest.raises(EelError, match="reserved"):
        compile_source("def m():\n    __eel_match__(1, 2)\n", "src/m.eel", "m")


def test_receive_is_reserved():
    with pytest.raises(EelError, match="receive"):
        compile_source("def receive(x):\n    x\n", "src/m.eel", "m")


def test_classes_are_gone():
    with pytest.raises(EelError, match="classes are not supported"):
        compile_source("class T(AtomPrefixed):\n    x: int\n", "src/m.eel", "m")


def test_from_import_stays_hierarchical():
    body = _body("from a.b import f as g\ndef m(x):\n    g(x)\n")
    call = body
    assert call[2] == (
        Atom("remote"), 3,
        (Atom("atom"), 0, Atom("a@b")),
        (Atom("atom"), 0, Atom("f")),
    )


def test_module_import_call():
    body = _body("import a.b.c as u\ndef m(x):\n    u.f(x)\n")
    call = body
    assert call[2] == (
        Atom("remote"), 3,
        (Atom("atom"), 3, Atom("a@b@c")),
        (Atom("atom"), 3, Atom("f")),
    )


def test_module_import_alias_defaults_to_last_component():
    body = _body("import lists\ndef m(x):\n    lists.reverse(x)\n")
    call = body
    assert call[2] == (
        Atom("remote"), 3,
        (Atom("atom"), 3, Atom("lists")),
        (Atom("atom"), 3, Atom("reverse")),
    )


def test_calling_a_module_alias_is_an_error():
    with pytest.raises(EelError, match="is a module"):
        compile_source("import lists as l\ndef m(x):\n    l(x)\n", "src/m.eel", "m")
