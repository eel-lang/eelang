"""Slices: Python's ``start:stop:step`` over lists, tuples and strings."""

from __future__ import annotations

from platform_support import eval_module, needs_erl, run_module, squeeze


@needs_erl
def test_slices_of_lists():
    src = """
def slices():
    xs = [0, 1, 2, 3, 4, 5]
    (xs[1:4] == [1, 2, 3], xs[:3] == [0, 1, 2], xs[3:] == [3, 4, 5],
     xs[:] == [0, 1, 2, 3, 4, 5], xs[::-1] == [5, 4, 3, 2, 1, 0],
     xs[::2] == [0, 2, 4], xs[1::2] == [1, 3, 5],
     xs[4:1:-1] == [4, 3, 2], xs[-3:] == [3, 4, 5],
     xs[:-2] == [0, 1, 2, 3], xs[-100:100] == xs, xs[100:] == [],
     xs[:-100] == [], xs[1:4:-1] == [], xs[-1::-2] == [5, 3, 1],
     xs[5:0:-2] == [5, 3, 1], xs[:1:-1] == [5, 4, 3, 2],
     xs[::-2] == [5, 3, 1], xs[:-1:-1] == [], xs[::100] == [0],
     xs[::-100] == [5], xs[None:4:None] == xs[:4],
     xs[::None] == xs)

def empty():
    ([][:] == [], [][::-1] == [], [][1:2] == [])
"""
    assert squeeze("".join(run_module(src, ["m:slices()", "m:empty()"]))) == (
        "{true,true,true,true,true,true,true,true,true,true,true,true,true,"
        "true,true,true,true,true,true,true,true,true,true}{true,true,true}"
    )


@needs_erl
def test_slices_of_tuples_and_strings():
    src = """
def tuples():
    t = (0, 1, 2, 3, 4)
    (t[1:4] == (1, 2, 3), t[::-1] == (4, 3, 2, 1, 0),
     t[::2] == (0, 2, 4), t[-2:] == (3, 4), t[0:0] == (),
     t[5:0:-2] == (4, 2))

def strings():
    s = "привет"
    (s[1:4] == "рив", s[::-1] == "тевирп", s[::2] == "пие",
     s[-2:] == "ет", s[:0] == "", s[5:1:-2] == "тв",
     s[1:4:2] == "рв", s[-4:-1] == "иве", s[None:2] == "пр")
"""
    assert run_module(src, ["m:tuples()", "m:strings()"]) == [
        "{true,true,true,true,true,true}",
        "{true,true,true,true,true,true,true,true,true}",
    ]


@needs_erl
def test_slice_evaluates_value_and_bounds_once_left_to_right():
    src = """
def tick(x):
    print(x)
    x

def get():
    print("get")
    [0, 1, 2, 3, 4]

def f():
    get()[tick(1):tick(4):tick(2)]
"""
    assert run_module(src, ["m:f()"]) == ["get", "1", "4", "2", "[1,3]"]


@needs_erl
def test_bad_slices_are_runtime_errors():
    for source in [
        "def f():\n    [1, 2][::0]\n",
        "def f():\n    {\"a\": 1}[0:1]\n",
        "def f():\n    [1, 2][\"x\":]\n",
        "def f():\n    \"abc\"[0:1:1.5]\n",
    ]:
        code, _out, err = eval_module(source, ["m:f()"])
        assert code != 0, source
        assert "bad_argument" in err, (source, err)
