"""Operators and basic operations: Python semantics through eel_rt."""

from __future__ import annotations

import pytest

from eel.compiler import compile_source
from eel.errors import EelError
from platform_support import eval_module, needs_erl, run_module, squeeze


@needs_erl
def test_arithmetic_and_plus_overloads():
    src = """
def plus():
    (1 + 2, "a" + "b", [1] + [2])

def floordiv():
    (7 // 2, -7 // 2, 7 // -2, 7.5 // 2)

def mod_pow():
    (7 % 3, -7 % 3, 7 % -3, 2 ** 10, 2 ** -1)

def fdiv():
    (7 / 2, 1 / 2)

def minus_mult():
    (7 - 10, 3 * 4)
"""
    assert run_module(src, [
        "m:plus()", "m:floordiv()", "m:mod_pow()", "m:fdiv()", "m:minus_mult()",
    ]) == [
        '{3,<<"ab">>,[1,2]}', "{3,-4,-4,3.0}", "{1,2,-2,1024,0.5}",
        "{3.5,0.5}", "{-3,12}",
    ]
    code, _out, err = eval_module("def f():\n    1 + \"a\"\n", ["m:f()"])
    assert code != 0 and "bad_argument" in err
    code, _out, err = eval_module("def f(x):\n    x - 1\n", ["m:f(ok)"])
    assert code != 0 and "badarith" in err


@needs_erl
def test_dict_union_merges_like_python():
    src = """
def merge():
    a = {"x": 6, "y": 1}
    b = {"x": 7, "z": 2}
    m = a | b
    (m["x"], m["y"], m["z"], "z" in a, "y" in b, a["x"], b["x"])

def chained():
    m = {"a": 1} | {"b": 2} | {"a": 3}
    (m["a"], m["b"], len(m))

def empty_and_nested():
    a = {} | {"nested": {"x": 1}}
    b = {"nested": {"x": 1}} | {"nested": {"y": 2}}
    (a["nested"]["x"], len(a), b["nested"]["y"], "x" in b["nested"])
"""
    assert run_module(src, ["m:merge()", "m:chained()", "m:empty_and_nested()"]) == [
        "{7,1,2,false,false,6,7}",
        "{3,2,2}",
        "{1,1,2,false}",
    ]
    code, _out, err = eval_module("def f():\n    [1] | [2]\n", ["m:f()"])
    assert code != 0 and "bad_argument" in err


@needs_erl
def test_equality_strict_ordering_and_in():
    src = """
def eq():
    (1 == 1.0, 1 == "a", "a" == "a", [] == (), 1 != "a", None == None)

def inside():
    (20 in [10, 20], 99 in [1], 1.0 in [1], "b" in "abc", "z" in "abc",
     Ok in {"k": 1}, "k" in {"k": 1}, 1 not in [2])

def index_len():
    xs = [10, 20, 30]
    d = {"a": 1, Ok: 2}
    (xs[0], xs[-1], len(xs), d["a"], d[Ok], len(d), len("привет"),
     "привет"[0] == "п", "привет"[-1] == "т")

def ordering():
    ([1, 2] < [1, 3], [1] < [1, 2], (1, 2) <= (1, 2), "a" < "b")
"""
    assert run_module(src, [
        "m:eq()", "m:inside()", "m:index_len()", "m:ordering()",
    ]) == [
        "{true,false,true,false,true,true}",
        '{true,false,false,true,false,false,true,true}',
        "{10,30,3,1,2,2,6,true,true}",
        "{true,true,true,true}",
    ]
    for src_bad, needle in [
        ("def f():\n    1 < \"a\"\n", "bad_compare"),
        ("def f():\n    [1][5]\n", "bad_index"),
        ("def f():\n    {\"a\": 1}[\"b\"]\n", "badkey"),
    ]:
        code, _out, err = eval_module(src_bad, ["m:f()"])
        assert code != 0 and needle in err


@needs_erl
def test_range_zip_enumerate_len_print():
    src = """
def seq():
    (range(3), range(1, 4), range(1, 6, 2), range(3, 0, -1),
     zip([1, 2, 3], [4, 5]), enumerate(["a", "b"]), enumerate(["a"], 5))

def printing():
    r = print("hi")
    r

def length():
    len([1, 2]) + len((1, 2, 3)) + len("abc")
"""
    assert squeeze("".join(run_module(src, [
        "m:seq()", "m:printing()", "m:length()",
    ]))) == squeeze(
        "{[0,1,2],[1,2,3],[1,3,5],[3,2,1],[{1,4},{2,5}],"
        '[{0,<<"a">>},{1,<<"b">>}],[{5,<<"a">>}]}'
        "hinil8"
    )
    with pytest.raises(EelError, match="print takes exactly one"):
        compile_source("def f():\n    print(1, 2)\n", "src/m.eel", "m")


@needs_erl
def test_repr_builtin_is_python_style():
    src = r'''
def values():
    (repr(Ok) == "Ok",
     repr(MyError) == "MyError",
     repr(True) == "True",
     repr(None) == "None",
     repr("hello") == "'hello'",
     repr("it's") == '"it\'s"',
     repr([1, "a", Ok]) == "[1, 'a', Ok]",
     repr((1,)) == "(1,)",
     repr({"a": 1}) == "{'a': 1}",
     repr("a\nb") == "'a\\nb'")
'''
    assert run_module(src, ["m:values()"]) == [
        "{true,true,true,true,true,true,true,true,true,true}"
    ]
    with pytest.raises(EelError, match="repr takes one"):
        compile_source("def f():\n    repr(1, 2)\n", "src/m.eel", "m")


@needs_erl
def test_repr_uses_unicode_eel_atom_spelling():
    src = """
def values():
    (repr(Привет) == "Привет",
     repr(Привет_Мир) == "Привет_Мир",
     repr(Œuvre) == "Œuvre")
"""
    assert run_module(src, ["m:values()"]) == ["{true,true,true}"]


@needs_erl
def test_short_circuit_and_operator_with_side_effects():
    src = """
def tick(v):
    print(v)
    v

def f():
    (tick(0) and tick(1), tick(1) or tick(2), tick(0) or tick(3))

def g():
    tick(0) and tick(1)
"""
    assert run_module(src, ["m:f()"]) == ["0", "1", "0", "3", "{0,1,3}"]
    assert run_module(src, ["m:g()"]) == ["0", "0"]


@needs_erl
def test_truthiness_runtime():
    src = """
def t(v):
    if v:
        "T"
    else:
        "F"
"""
    calls = []
    expected = []
    for value, result in [
        ("false", "F"), ("nil", "F"), ("0", "F"), ("0.0", "F"), ("1", "T"),
        ("-1", "T"), ("0.5", "T"), ("<<>>", "F"), ('<<"x">>', "T"),
        ("[]", "F"), ("[0]", "T"), ("{}", "F"), ("{0}", "T"), ("#{}", "F"),
        ("#{a => 1}", "T"), ("ok", "T"),
    ]:
        calls.append(f"m:t({value})")
        expected.append(f'<<"{result}">>')
    assert run_module(src, calls) == expected


def test_rejected_operators_and_syntax():
    cases = [
        ("def f():\n    ~1\n", "operator"),
        ("def f():\n    1 & 2\n", "operator"),
        ("def f():\n    1 << 2\n", "operator"),
        ("def f():\n    1 is 1\n", "identity"),
        ("def f():\n    1 is not 2\n", "identity"),
        ("def f():\n    1 < 2 < 3\n", "comparison chains"),
        ("def f():\n    (x := 1)\n", "walrus"),
        ("def f():\n    b\"x\"\n", "bytes"),
        ("def f():\n    {1, 2}\n", "sets"),
        ("def f():\n    {x for x in [1]}\n", "set comprehension"),
        ("def f():\n    (x for x in [1])\n", "generator"),
        ("def f():\n    a, *b = [1, 2]\n    a\n", "tuple pattern"),
        ("def f():\n    [a, **b] = [1]\n    a\n", None),
    ]
    for source, message in cases:
        with pytest.raises(EelError):
            compile_source(source, "src/m.eel", "m")
        if message:
            try:
                compile_source(source, "src/m.eel", "m")
            except EelError as exc:
                import re

                assert re.search(message, str(exc), re.I), (message, str(exc))
