"""Variables: one binding per name, pattern match `=`, all-paths binding, shadowing."""

from __future__ import annotations

import pytest

from eel.compiler import compile_source
from eel.errors import EelError
from platform_support import eval_module, needs_erl, run_module


def test_single_binding_and_last_assignment_value():
    src = """
def one():
    x = 1
    x

def assign_value():
    x = 5
"""
    assert run_module(src, ["m:one()", "m:assign_value()"]) == ["1", "5"]


@needs_erl
def test_rebinding_is_a_runtime_badmatch():
    src = """
def same():
    x = 1
    x = 1
    x

def differ():
    x = 1
    x = 2
    x
"""
    assert run_module(src, ["m:same()"]) == ["1"]
    code, _out, err = eval_module(src, ["m:differ()"])
    assert code != 0 and "badmatch" in err


@needs_erl
def test_pattern_match_on_the_left():
    src = """
def ok():
    x = 1
    1 = x
    x

def reversed():
    x = 1
    x = 1
    x

def atom_match():
    Ok = Ok
    Ok

def tuple_match():
    (x, y) = (1, 2)
    x + y

def list_target():
    [h, *t] = [1, 2, 3]
    (h, t)

def literal_match_ok():
    x = 1
    Ok = Ok
    1 = x
    "s" = "s"
    True = True
    None = None
    x

def literal_match_bad():
    x = 2
    1 = x
    x

def tuple_from_list_is_badmatch():
    a, b = [1, 2]
    a

def repeated_equality():
    (x, x) = (1, 1)
    x

def repeated_mismatch():
    (x, x) = (1, 2)
    x
"""
    assert run_module(src, [
        "m:ok()", "m:reversed()", "m:atom_match()", "m:tuple_match()",
        "m:list_target()", "m:literal_match_ok()", "m:repeated_equality()",
    ]) == ["1", "1", "ok", "3", "{1,[2,3]}", "1", "1"]
    for call in ["m:literal_match_bad()", "m:tuple_from_list_is_badmatch()",
                 "m:repeated_mismatch()"]:
        code, _out, err = eval_module(src, [call])
        assert code != 0 and "badmatch" in err, call


@needs_erl
def test_unbound_read_and_x_equals_x_plus_one():
    with pytest.raises(EelError, match="not defined"):
        compile_source("def f():\n    x\n", "src/m.eel", "m")
    with pytest.raises(EelError, match="not defined"):
        compile_source("def f():\n    x = x + 1\n    x\n", "src/m.eel", "m")
    src = """
def x_plus_one_bound():
    x = 1
    x = x + 1
    x
"""
    code, _out, err = eval_module(src, ["m:x_plus_one_bound()"])
    assert code != 0 and "badmatch" in err


@needs_erl
def test_parameters_are_bound_and_assignment_is_a_match():
    src = """
def param(x):
    x = 1
    x

def param_same(x):
    x = x
    x
"""
    assert run_module(src, ["m:param(1)", "m:param_same(9)"]) == ["1", "9"]
    code, _out, err = eval_module(src, ["m:param(2)"])
    assert code != 0 and "badmatch" in err


@needs_erl
def test_wildcard_and_underscore_name():
    src = """
def wildcard():
    _ = 1
    _x = 2
    _x

def wildcard_tuple():
    (_, y) = (1, 2)
    y
"""
    assert run_module(src, ["m:wildcard()", "m:wildcard_tuple()"]) == ["2", "2"]


@needs_erl
def test_unsafe_variable_after_if_without_else():
    bad = """
def f(c):
    if c:
        x = 1
    x
"""
    with pytest.raises(EelError, match="unsafe variable"):
        compile_source(bad, "src/m.eel", "m")
    bad2 = """
def f(c):
    if c:
        x = 1
    x = 2
    x
"""
    with pytest.raises(EelError, match="unsafe variable"):
        compile_source(bad2, "src/m.eel", "m")
    bad3 = """
def f(c):
    if c:
        x = 1
    print(x)
"""
    with pytest.raises(EelError, match="unsafe variable"):
        compile_source(bad3, "src/m.eel", "m")


@needs_erl
def test_all_paths_binding_and_branch_local_name():
    src = """
def both(c):
    if c:
        x = 1
    else:
        x = 2
    x

def local(c):
    if c:
        tmp = 10
    else:
        tmp = 20
    1

def elif_chain(n):
    if n > 0:
        v = "pos"
    elif n < 0:
        v = "neg"
    else:
        v = "zero"
    v

def branch_def(c):
    if c:
        def f(x):
            x + 1
    else:
        def f(x):
            x + 2
    f(0)
"""
    assert run_module(src, [
        "m:both(true)", "m:both(false)", "m:local(true)",
        'm:elif_chain(1)', 'm:elif_chain(-1)', 'm:elif_chain(0)',
        "m:branch_def(true)", "m:branch_def(false)",
    ]) == ["1", "2", "1", '<<"pos">>', '<<"neg">>', '<<"zero">>',
           "1", "2"]


def test_assignment_to_a_bound_name_is_a_match_even_in_a_branch():
    src = """
def f(c):
    i = 100
    if c:
        i = 1
    i
"""
    assert run_module(src, ["m:f(false)"]) == ["100"]
    code, _out, err = eval_module(src, ["m:f(true)"])
    assert code != 0 and "badmatch" in err


@needs_erl
def test_branch_local_name_unused_is_fine():
    src = """
def f(c):
    if c:
        tmp = 1
    else:
        tmp = 2
    "ok"
"""
    assert run_module(src, ["m:f(true)"]) == ['<<"ok">>']


@needs_erl
def test_nested_def_shadowing_and_capture():
    src = """
def outer():
    x = 10
    def inner(x):
        x + 1
    inner(1) + x

def captured_match():
    x = 10
    def inner():
        x = 10
        x
    inner()

def captured_bad():
    x = 10
    def inner():
        x = 11
        x
    inner()

def own_recursion():
    def f(n):
        if n <= 0:
            0
        else:
            1 + f(n - 1)
    f(3)

def second_nested_def_bad():
    def f(x):
        x
    def f(x):
        x
    f(0)

def lambda_shadow():
    x = 10
    f = lambda x: x + 1
    f(1) + x
"""
    assert run_module(src, [
        "m:outer()", "m:captured_match()", "m:own_recursion()",
        "m:lambda_shadow()",
    ]) == ["12", "10", "3", "12"]
    for call in ["m:captured_bad()", "m:second_nested_def_bad()"]:
        code, _out, err = eval_module(src, [call])
        assert code != 0 and "badmatch" in err, call


@needs_erl
def test_comprehension_target_must_be_fresh():
    bad = """
def f(xs):
    x = 1
    [x for x in xs]
"""
    with pytest.raises(EelError, match="already bound"):
        compile_source(bad, "src/m.eel", "m")
    bad2 = """
def f(xs):
    [x + y for x in xs for x in xs]
"""
    with pytest.raises(EelError, match="already bound"):
        compile_source(bad2, "src/m.eel", "m")
    src = """
def ok(xs):
    x = 100
    ([y for y in xs], x)

def target_skip(xs):
    [x for (Ok, x) in xs]
"""
    assert run_module(src, [
        "m:ok([1, 2])", r"m:target_skip([{ok, 1}, {error, 2}])",
    ]) == ["{[1,2],100}", "[1]"]


def test_reserved_and_annotations():
    for source, message in [
        ("def f():\n    receive = 1\n", "reserved"),
        ("def f():\n    eel_rt = 1\n", "reserved"),
        ("def f():\n    __eel_match__ = 1\n", "reserved"),
        ("def f(Ok):\n    Ok\n", "capitalized"),
        ("def f():\n    x: int\n    x\n", "annotation without a value"),
        ("def f():\n    x += 1\n", "augmented"),
        ("def f():\n    x |= {}\n", "augmented"),
        ("def f():\n    for x in [1]:\n        x\n", "forbidden"),
        ("def f():\n    assert True\n", "assert"),
        ("def f():\n    x = 1\n    x = 1\n    pass\n", None),
    ]:
        if message is None:
            compile_source(source, "src/m.eel", "m")
        else:
            with pytest.raises(EelError, match=message):
                compile_source(source, "src/m.eel", "m")


@needs_erl
def test_annotations_are_ignored_and_pass_is_nil():
    src = """
def annotated(x: int, y: str) -> bool:
    z: int = x
    (z, y)

def just_pass():
    pass

def pass_tail():
    x = 1
    pass
"""
    assert run_module(src, [
        "m:annotated(2, <<\"a\">>)", "m:just_pass()", "m:pass_tail()",
    ]) == ["{2,<<\"a\">>}", "nil", "nil"]


def test_return_only_in_tail_position():
    with pytest.raises(EelError, match="return is allowed only in tail position"):
        compile_source("def f():\n    return 1\n    x\n", "src/m.eel", "m")
    with pytest.raises(EelError, match="return is allowed only in tail position"):
        compile_source(
            "def f(c):\n    if c:\n        return 1\n    print(1)\n", "src/m.eel", "m"
        )
    # a branch of the last statement is tail
    compile_source(
        "def f(c):\n    if c:\n        return 1\n    else:\n        return 2\n",
        "src/m.eel", "m",
    )
