"""The Python-style builtins `map` and `reduce`.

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
def test_map_and_reduce_bad_arguments():
    for source in [
        "def f():\n    map(1, [1])\n",
        "def f():\n    map(lambda x: x, 1)\n",
        "def f():\n    reduce(1, [1])\n",
        "def f():\n    reduce(lambda a, b: a, [])\n",
    ]:
        code, _out, err = eval_module(source, ["m:f()"])
        assert code != 0, source
        assert "bad_argument" in err, (source, err)


def test_map_and_reduce_arity_is_checked_at_compile_time():
    for source, message in [
        ("def f():\n    map(lambda x: x)\n", "map takes exactly two"),
        ("def f():\n    map(lambda x: x, [1], [2])\n", "map takes exactly two"),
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
