"""The Python-style builtins `map`, `filter` and `reduce`.

They are ordinary names: a variable, parameter, local `def`, module function or
import with the same name wins over the builtin.
"""

from __future__ import annotations

import pytest

from eel.compiler import compile_source
from eel.errors import EelError
from platform_support import eval_module, needs_erl, run_module


@needs_erl
def test_map_returns_a_list_over_every_iterable():
    src = """
def values():
    (map(lambda x: x * 2, [1, 2, 3]),
     map(lambda x: x + 1, (1, 2)),
     map(lambda c: c.upper(), "ab"),
     map(lambda k: k, {"a": 1}))

def empties():
    (map(lambda x: x, []), map(lambda x: x, ()))
"""
    assert run_module(src, ["m:values()", "m:empties()"]) == [
        '{[2,4,6],[2,3],[<<"A">>,<<"B">>],[<<"a">>]}',
        "{[],[]}",
    ]


@needs_erl
def test_filter_is_a_python_style_eager_builtin():
    src = """
def values():
    (filter(lambda x: x > 1, [1, 2, 3]),
     filter(lambda x: x > 1, (1, 2, 3)),
     filter(lambda c: c != "a", "aba"),
     filter(lambda k: k == "a", {"a": 1, "b": 2}))

def none_predicate():
    (filter(None, [0, 1, False, True, None, "", "x", [], [0]]),
     filter(None, (0, 2, 3)),
     filter(None, []))

def empties():
    (filter(lambda x: x, []), filter(lambda x: x, ()))
"""
    assert run_module(src, ["m:values()", "m:none_predicate()", "m:empties()"]) == [
        '{[2,3],[2,3],[<<"b">>],[<<"a">>]}',
        '{[1,true,<<"x">>,[0]],[2,3],[]}',
        "{[],[]}",
    ]


@needs_erl
def test_reduce_folds_left_with_an_optional_initial_value():
    src = """
def folds():
    (reduce(lambda acc, x: acc + x, [1, 2, 3]),
     reduce(lambda acc, x: acc + x, [], 10),
     reduce(lambda acc, x: acc * 10 + x, [1, 2, 3]),
     reduce(lambda acc, ch: acc + ch, "ab", ""),
     reduce(lambda acc, x: acc + x, (1, 2), 3))
"""
    assert run_module(src, ["m:folds()"]) == ['{6,10,123,<<"ab">>,6}']


@needs_erl
def test_map_filter_and_reduce_bad_arguments():
    for source in [
        "def f():\n    map(1, [1])\n",
        "def f():\n    map(lambda x: x, 1)\n",
        "def f():\n    filter(1, [1])\n",
        "def f():\n    filter(lambda x: x, 1)\n",
        "def f():\n    filter(None, 1)\n",
        "def f():\n    reduce(1, [1])\n",
        "def f():\n    reduce(lambda a, b: a, [])\n",
    ]:
        code, _out, err = eval_module(source, ["m:f()"])
        assert code != 0, source
        assert "bad_argument" in err, (source, err)


def test_map_filter_and_reduce_arity_is_checked_at_compile_time():
    for source, message in [
        ("def f():\n    map(lambda x: x)\n", "map takes exactly two"),
        ("def f():\n    map(lambda x: x, [1], [2])\n", "map takes exactly two"),
        ("def f():\n    filter(lambda x: x)\n", "filter takes exactly two"),
        ("def f():\n    filter(lambda x: x, [1], [2])\n", "filter takes exactly two"),
        ("def f():\n    g = filter\n    g\n", "builtin 'filter' is not a value"),
        ("def f():\n    g = filter/2\n    g\n", "builtin 'filter' is not a value"),
        ("def f():\n    reduce(lambda a, b: a)\n", "reduce takes two or three"),
        (
            "def f():\n    reduce(lambda a, b: a, [1], 0, 1)\n",
            "reduce takes two or three",
        ),
        ("def f():\n    g = map\n    g\n", "builtin 'map' is not a value"),
        ("def f():\n    g = reduce/2\n    g\n", "builtin 'reduce' is not a value"),
    ]:
        with pytest.raises(EelError, match=message):
            compile_source(source, "src/m.eel", "m")


@needs_erl
def test_module_defs_shadow_the_builtins():
    src = """
def map(x):
    x * 100

def reduce(a, b):
    a + b

def go():
    (map(2), reduce(3, 4))
"""
    assert run_module(src, ["m:go()"]) == ["{200,7}"]


@needs_erl
def test_filter_is_shadowed_by_module_defs_parameters_and_locals():
    src = """
def filter(x):
    x * 100

def via_param(filter):
    filter(3)

def go():
    local = lambda x: x - 1
    call_with = lambda filter: filter(10)
    (filter(2), via_param(lambda x: x + 1), call_with(local))
"""
    assert run_module(src, ["m:go()"]) == ["{200,4,9}"]


@needs_erl
def test_parameters_and_locals_shadow_the_builtins():
    src = """
def via_params(map, reduce):
    (map(1), reduce(2, 3))

def via_locals():
    map = lambda x: x + 10
    reduce = lambda a, b: a - b
    (map(1), reduce(5, 2))

def via_nested_defs():
    def map(x):
        x * 3

    def reduce(a, b):
        a - b

    (map(4), reduce(9, 2))
"""
    assert run_module(
        src,
        [
            "m:via_params(fun(X) -> X + 1 end, fun(A, B) -> A * B end)",
            "m:via_locals()",
            "m:via_nested_defs()",
        ],
    ) == ["{2,6}", "{11,3}", "{12,7}"]


@needs_erl
def test_an_import_alias_shadows_the_builtins():
    src = """
from Lists import reverse as reduce, map as map

def go(xs):
    (map(lambda x: x + 1, xs), reduce(xs))
"""
    assert run_module(src, ["m:go([1, 2])"]) == ["{[2,3],[2,1]}"]


@needs_erl
def test_bool_uses_if_truthiness():
    src = """
def falsy_values():
    (bool(False), bool(None), bool(0), bool(0.0), bool(""), bool([]), bool(()), bool({}))

def truthy_values():
    (bool(True), bool(1), bool(-2), bool(0.5), bool("a"), bool([0]), bool((0,)), bool({"a": 0}), bool(Ok))

def misc():
    (bool(1 if [] else 0), bool(1 == 1), not bool("x"))
"""
    assert run_module(src, ["m:falsy_values()"]) == [
        "{false,false,false,false,false,false,false,false}"
    ]
    assert run_module(src, ["m:truthy_values()"]) == [
        "{true,true,true,true,true,true,true,true,true}"
    ]
    assert run_module(src, ["m:misc()"]) == ["{false,true,false}"]


@needs_erl
def test_bool_agrees_with_if_condition():
    src = """
def check(x):
    a = bool(x)
    b = True if x else False
    a == b and bool(a) == a
"""
    falsy = ("0", "0.0", "[]", "#{}", "{}", "false", "nil", '<<"">>', "<<>>")
    truthy = ("1", '<<"x">>', "[0]", "true")
    for value in falsy + truthy:
        assert run_module(src, [f"m:check({value})"]) == ["true"], value


def test_bool_arity_and_value_errors():
    for source, message in [
        ("def f():\n    bool()\n", "bool takes one argument, got 0"),
        ("def f():\n    bool(1, 2)\n", "bool takes one argument, got 2"),
        ("def f():\n    g = bool\n    g\n", "builtin 'bool' is not a value"),
    ]:
        with pytest.raises(EelError, match=message):
            compile_source(source, "src/m.eel", "m")


@needs_erl
def test_bool_builtin_is_shadowable_and_coexists_with_type_pattern():
    src = """
def via_local():
    bool = lambda x: "shadowed"
    bool(0)

def via_type_pattern(x):
    match x:
        case bool():
            bool(x)
        case _:
            False
"""
    assert run_module(
        src, ["m:via_local()", "m:via_type_pattern(true)", "m:via_type_pattern(1)"]
    ) == ['<<"shadowed">>', "true", "false"]
