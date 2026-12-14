"""Guards (real Erlang guards with Python truthiness) and receive/Timeout."""

from __future__ import annotations

import pytest

from eel.compiler import compile_source
from eel.errors import EelError
from platform_support import eval_module, needs_erl, run_module

GUARD_SOURCE = """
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

def arithmetic(v):
    match v:
        case x if x * 2 > 10 and x < 20:
            "in range"
        case _:
            "out"

def an_exception_is_false(v):
    match v:
        case x if x + 1 > 0:
            "number"
        case _:
            "other"

def and_guard(v):
    match v:
        case x if x and 1:
            "taken"
        case _:
            "no"

def or_guard(v):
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

def arithmetic_truth(v):
    match v:
        case x if x * 2:
            "truthy"
        case _:
            "falsy"

def with_type_pattern(v):
    match v:
        case int() if v > 0:
            "positive int"
        case int():
            "other int"
        case list() if not v:
            "empty list"
        case _:
            "other"

def container_guard(v):
    match v:
        case x if (1, 2):
            "tuple"
        case _:
            "no"

def dict_guard(x):
    match x:
        case d if {"k": 1}:
            "dict"
        case _:
            "no"
"""


@needs_erl
def test_guard_term_order_and_truthiness():
    assert run_module(GUARD_SOURCE, [
        "m:term_order(5)", 'm:term_order(<<"aaa">>)', "m:atom_gt(ok)",
        "m:atom_gt(5)", "m:arithmetic(7)", "m:arithmetic(25)",
        "m:an_exception_is_false(5)", 'm:an_exception_is_false(<<"s">>)',
        "m:and_guard(1)", "m:and_guard(0)", 'm:and_guard(<<"x">>)',
        "m:or_guard(0)", 'm:or_guard(<<"x">>)',
        "m:name_guard(0)", 'm:name_guard(<<"">>)', "m:name_guard(0.0)",
        "m:name_guard([0])", "m:name_guard(ok)",
        "m:not_guard(0)", "m:not_guard(ok)",
        "m:arithmetic_truth(0)", "m:arithmetic_truth(0.0)",
        "m:arithmetic_truth(1)",
        "m:with_type_pattern(3)", "m:with_type_pattern(-3)",
        'm:with_type_pattern(<<"s">>)', "m:with_type_pattern([])",
        "m:container_guard(0)", "m:dict_guard(ok)",
    ]) == [
        '<<"less">>', '<<"less">>', '<<"greater">>', '<<"not greater">>',
        '<<"in range">>', '<<"out">>', '<<"number">>', '<<"other">>',
        '<<"taken">>', '<<"no">>', '<<"taken">>', '<<"no">>', '<<"taken">>',
        '<<"falsy">>', '<<"falsy">>', '<<"falsy">>', '<<"truthy">>',
        '<<"truthy">>', '<<"falsy">>', '<<"truthy">>',
        '<<"falsy">>', '<<"falsy">>', '<<"truthy">>',
        '<<"positive int">>', '<<"other int">>', '<<"other">>',
        '<<"empty list">>', '<<"tuple">>', '<<"dict">>',
    ]


@needs_erl
def test_body_of_guard_has_python_ordering_outside():
    src = "def f(a, b):\n    a < b\n"
    assert run_module(src, ["m:f([1, 2], [1, 3])"]) == ["true"]
    code, _out, err = eval_module(src, ['m:f(1, <<"a">>)'])
    assert code != 0 and "bad_compare" in err


def test_guard_rejections():
    for source in [
        "def pos(n):\n    n > 0\ndef f(n):\n    match n:\n        case k if pos(k):\n            1\n        case _:\n            0\n",
        "def f(xs):\n    match xs:\n        case x if 1 in x:\n            1\n        case _:\n            0\n",
        "def f(xs):\n    match xs:\n        case x if xs[0] > 0:\n            1\n        case _:\n            0\n",
        "def f(c):\n    match c:\n        case x if 1 if x else 2:\n            1\n        case _:\n            0\n",
        "def f(x):\n    match x:\n        case n if n % 2 == 0:\n            1\n        case _:\n            0\n",
        "def f(x):\n    match x:\n        case n if n // 2:\n            1\n        case _:\n            0\n",
        "def f(x):\n    match x:\n        case n if n ** 2:\n            1\n        case _:\n            0\n",
        "def f(x):\n    match x:\n        case n if 1 < n < 3:\n            1\n        case _:\n            0\n",
        "def f(x):\n    match x:\n        case n if (lambda: 1)():\n            1\n        case _:\n            0\n",
    ]:
        with pytest.raises(EelError):
            compile_source(source, "src/m.eel", "m")


RECEIVE_SOURCE = """
def selective():
    match receive():
        case (Ok, v):
            v

def guarded():
    match receive():
        case (Error, e) if e > 0:
            e
        case _:
            0

def timed():
    match receive():
        case (Ok, v):
            v
        case Timeout(50):
            "timeout"

def timed_only():
    match receive():
        case Timeout(0):
            "timeout"

def timed_expr(ms):
    match receive():
        case Timeout(ms + 5):
            "timeout"

def ping():
    parent = self()
    pid = spawn(lambda: send(parent, "hi"))
    match receive():
        case msg:
            (msg, pid)
"""


@needs_erl
def test_receive_forms_and_semantics():
    forms = compile_source(RECEIVE_SOURCE, "src/m.eel", "m")
    from eel.term import Atom

    fn = next(f for f in forms if f[0] == Atom("function") and f[2] == Atom("selective"))
    recv = fn[4][0][4][0]
    assert recv[0] == Atom("receive")
    assert len(recv[2]) == 1
    fn = next(f for f in forms if f[0] == Atom("function") and f[2] == Atom("timed"))
    recv = fn[4][0][4][0]
    assert recv[0] == Atom("receive") and len(recv) == 5
    assert recv[3][0] == Atom("integer") and recv[3][2] == 50  # after 50 ->

    script = """
        Self = self(),
        S = spawn(fun() -> Self ! {s, m:selective()} end),
        S ! {error, 1},
        S ! {ok, 7},
        Sel = receive {s, V} -> V end,
        G = spawn(fun() -> Self ! {g, m:guarded()} end),
        G ! {error, 5},
        Grd = receive {g, V2} -> V2 end,
        T = spawn(fun() -> Self ! {t, m:timed()} end),
        Tim = receive {t, V3} -> V3 end,
        TOnly = m:timed_only(),
        TExpr = m:timed_expr(0),
        {Msg, Pid} = m:ping(),
        io:format("~p ~p ~p ~p ~p ~p ~p~n",
                  [Sel, Grd, Tim, TOnly, TExpr, Msg, is_pid(Pid)])
    """
    code, out, err = eval_module(RECEIVE_SOURCE, [], prelude=script)
    assert code == 0, err
    assert out.strip() == '7 5 <<"timeout">> <<"timeout">> <<"timeout">> <<"hi">> true'


def test_receive_and_timeout_errors():
    cases = [
        ("def f():\n    receive(1000)\n", "receive takes no arguments"),
        ("def f():\n    receive()\n", "only allowed"),
        ("def f(x):\n    match x:\n        case Timeout(5):\n            1\n", "Timeout is only allowed"),
        ("def f():\n    match receive():\n        case Timeout(5):\n            1\n        case _:\n            2\n",
         "last"),
        ("def f():\n    match receive():\n        case Timeout(5) if True:\n            1\n", "no guard"),
        ("def f():\n    Timeout(1)\n", "Timeout is only allowed"),
        ("def f():\n    x = Timeout(1)\n    x\n", "Timeout is only allowed"),
        ("def f():\n    match receive():\n        case Timeout(1, 2):\n            1\n", "Timeout"),
        ("def f():\n    match receive():\n        case Timeout():\n            1\n", "Timeout"),
    ]
    for source, message in cases:
        with pytest.raises(EelError, match=message):
            compile_source(source, "src/m.eel", "m")


def test_single_branch_receive_is_allowed():
    compile_source(
        "def f():\n    match receive():\n        case 1:\n            1\n",
        "src/m.eel", "m",
    )
    compile_source(
        "def f():\n    match receive():\n        case Timeout(0):\n            1\n",
        "src/m.eel", "m",
    )
