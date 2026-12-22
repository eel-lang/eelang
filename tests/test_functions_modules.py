"""Functions, nested defs, function references, modules, imports, decorators."""

from __future__ import annotations

import pathlib

import pytest

from eel.compiler import build, compile_source
from eel.errors import EelError
from eel.term import Atom
from platform_support import eval_module, needs_erl, run_module


def _function_forms(source: str, name: str):
    forms = compile_source(source, "src/m.eel", "m")
    return next(
        f for f in forms
        if f[0] == Atom("function") and f[2] == Atom(name)
    )


def test_overloading_and_duplicates():
    source = (
        "def f(x):\n    x\n\n"
        "def f(x, y):\n    x + y\n"
    )
    forms = compile_source(source, "src/m.eel", "m")
    export = next(f for f in forms if f[0] == Atom("attribute") and f[2] == Atom("export"))
    assert export[3] == [(Atom("f"), 1), (Atom("f"), 2)]
    with pytest.raises(EelError, match="duplicate definition"):
        compile_source("def f(x):\n    x\n\ndef f(y):\n    y\n", "src/m.eel", "m")
    with pytest.raises(EelError, match="at least one function"):
        compile_source("", "src/m.eel", "m")
    with pytest.raises(EelError, match="capitalized"):
        compile_source("def F():\n    1\n", "src/m.eel", "m")
    with pytest.raises(EelError, match="reserved"):
        compile_source("def eel_on_load():\n    1\n", "src/m.eel", "m")


def test_top_level_is_only_def_and_import():
    for source in [
        "x = 1\ndef f():\n    1\n",
        "1\n",
        "if True:\n    pass\ndef f():\n    1\n",
        "match 1:\n    case 1:\n        pass\ndef f():\n    1\n",
        "class C:\n    pass\n",
    ]:
        with pytest.raises(EelError):
            compile_source(source, "src/m.eel", "m")


@needs_erl
def test_function_values_need_an_explicit_arity():
    src = """
def add(a, b):
    a + b

def use_local(n):
    f = add/2
    f(n, 1)

def use_remote(xs):
    f = Lists.map/2
    f(lambda x: x * 2, xs)

def divide(f):
    f / 2

def divide_var():
    x = 8
    x / 2

def capture_arity_zero():
    f = use_self/0
    f()

def use_self():
    42
"""
    assert run_module(src, [
        "m:use_local(4)", "m:use_remote([1, 2])", "m:divide(8)",
        "m:divide_var()", "m:capture_arity_zero()",
    ]) == ["5", "[2,4]", "4.0", "4.0", "42"]
    for source, message in [
        ("def f(x):\n    x\ndef g():\n    h = f\n    h\n", "not a value"),
        ("def g():\n    h = print\n    h\n", "not a value"),
        ("def g():\n    h = print/1\n    h\n", "builtin"),
        ("def f(x):\n    x\ndef g():\n    h = f/2\n    h\n", "not defined"),
        ("def g():\n    h = Lists.map\n    h\n", "arity"),
        ("def g(xs):\n    nope(xs)\n", "not defined"),
    ]:
        with pytest.raises(EelError, match=message):
            compile_source(source, "src/m.eel", "m")


@needs_erl
def test_direct_calls_and_arity():
    src = """
def f(x):
    x + 1

def f(x, y):
    x + y

def g():
    f(1) + f(1, 2)
"""
    assert run_module(src, ["m:g()"]) == ["5"]
    with pytest.raises(EelError, match="not defined"):
        compile_source(
            "def f(x):\n    x\ndef g():\n    f(1, 2)\n", "src/m.eel", "m"
        )


@needs_erl
def test_imports_aliases_and_calls():
    src = """
from Lists import map

def twice(xs):
    map(lambda x: x * 2, xs)
"""
    assert run_module(src, ["m:twice([1, 2])"]) == ["[2,4]"]

    src2 = """
from Lists import map as m, reverse as rev

def go(xs):
    f = m/2
    (m(lambda x: x + 1, rev(xs)), f(lambda x: x, rev(xs)))
"""
    assert run_module(src2, ["m:go([1, 2])"]) == ["{[3,2],[2,1]}"]
    # classes: map/2 via an explicit fun ref
    src3 = """
from Lists import map as m

def go(xs):
    f = m/2
    f(lambda x: x * 3, xs)
"""
    assert run_module(src3, ["m:go([1, 2, 3])"]) == ["[3,6,9]"]


@needs_erl
def test_imports_are_idempotent_and_conflicts_rejected():
    src = """
from Lists import map
from Lists import map
from Lists import map as m
from Lists import map as m

def f(xs):
    (map(lambda x: x, xs), m(lambda x: x, xs))
"""
    assert run_module(src, ["m:f([1])"]) == ["{[1],[1]}"]
    for source in [
        "from Lists import map\nfrom Maps import map\n",
        "from Lists import map\nfrom Lists import reverse as map\n",
        "from Lists import map\ndef map(x):\n    x\n",
        "from Lists import map\ndef f(map):\n    map\n",
        "from Lists import map\ndef f():\n    map = 1\n    map\n",
        "from Lists import map\ndef f(xs):\n    [map for map in xs]\n",
        "from Lists import map\ndef f():\n    def map():\n        1\n    map()\n",
        "from Lists import map\ndef f():\n    x = map\n    x\n",
        "import Lists\n",
        "from lists import map\n",
        "from Lists.Map import x\n",
        "from Lists import *\n",
        "from .Lists import map\n",
        "from HTTPServer import x\n",
        "from EelRt import x\n",
        "from Timeout import x\n",
    ]:
        with pytest.raises(EelError):
            compile_source(source + ("" if "def f" in source else "def f():\n    1\n"),
                           "src/m.eel", "m")


@needs_erl
def test_module_references_are_canonical_capwords():
    src = """
def go(xs):
    Lists.map(lambda x: x + 1, xs)

def g():
    Lists.map/2
"""
    compile_source(src, "src/m.eel", "m")
    assert run_module(src, ["m:go([1])"]) == ["[2]"]
    for source in [
        "def f():\n    HTTPServer.start()\n",
        "def f():\n    HTTP_SERVER.start()\n",
        "def f():\n    My_Module.start()\n",
        "def f():\n    EelRt.foo()\n",
        "def f():\n    Timeout.foo()\n",
        "def f():\n    Receive.foo()\n",
    ]:
        with pytest.raises(EelError):
            compile_source(source, "src/m.eel", "m")


@needs_erl
def test_decorators_apply_at_load_bottom_up():
    src = """
def dec(f):
    def wrapped(x):
        f(x) + 1
    wrapped

def dec2(f):
    def wrapped(x):
        f(x) * 2
    wrapped

@dec
def g(x):
    x * 10

@dec
@dec2
def h(x):
    x + 1

def factory(n):
    def deco(f):
        def wrapped(x):
            f(x) + n
        wrapped
    deco

@factory(100)
def k(x):
    x

def go():
    (g(1), h(1), k(1))
"""
    assert run_module(src, ["m:go()"]) == ["{11,5,101}"]

    forms = compile_source(src, "src/m.eel", "m")
    names = [f[2] for f in forms if f[0] == Atom("function")]
    assert Atom("g@impl") in names and Atom("h@impl") in names
    assert Atom("g") in names and Atom("h") in names
    assert Atom("eel_on_load") in names
    on_load = [f for f in forms if f[0] == Atom("attribute") and f[2] == Atom("on_load")]
    assert on_load and on_load[0][3] == (Atom("eel_on_load"), 0)
    export = next(f for f in forms if f[0] == Atom("attribute") and f[2] == Atom("export"))
    arities = {n: [] for n, _a in export[3]}
    for name, arity in export[3]:
        arities[str(name)].append(arity)
    assert 1 in arities["g"] and 1 in arities["h"] and 1 in arities["k"]
    assert "g@impl" not in arities


def test_decorator_errors():
    with pytest.raises(EelError, match="1 argument"):
        compile_source(
            "def d(a, b):\n    a\n@d\ndef f():\n    1\n", "src/m.eel", "m"
        )
    with pytest.raises(EelError, match="not defined"):
        compile_source("@nope\ndef f():\n    1\n", "src/m.eel", "m")
    with pytest.raises(EelError, match="1 argument"):
        compile_source(
            "def outer():\n"
            "    def d(a, b):\n"
            "        a\n"
            "    @d\n"
            "    def g():\n"
            "        1\n"
            "    g()\n",
            "src/m.eel", "m",
        )
    with pytest.raises(EelError, match="not defined"):
        compile_source(
            "def outer():\n"
            "    @nope\n"
            "    def g():\n"
            "        1\n"
            "    g()\n",
            "src/m.eel", "m",
        )
    with pytest.raises(EelError):
        compile_source("@print\ndef f():\n    1\n", "src/m.eel", "m")


@needs_erl
def test_local_decorators_apply_when_the_def_executes():
    src = """
def plus1(f):
    def wrapped(x):
        f(x) + 1
    wrapped

def outer(n):
    def twice(f):
        lambda x: f(f(x))

    def factory(k):
        def deco(f):
            def wrapped(x):
                f(x) + k
            wrapped
        deco

    @twice
    @factory(n)
    def g(x):
        x * 10

    @plus1
    def h(x):
        x

    dec = lambda f: lambda x: f(x) * 2

    @dec
    def k(x):
        x + 1

    (g(1), h(1), k(1))
"""
    # Decorators are applied bottom-up when outer() runs: g = twice(factory(10)(g));
    # k uses a local variable as the decorator.
    assert run_module(src, ["m:outer(10)"]) == ["{210,2,4}"]

    forms = compile_source(src, "src/m.eel", "m")
    names = [f[2] for f in forms if f[0] == Atom("function")]
    assert Atom("eel_on_load") not in names
    on_load = [f for f in forms if f[0] == Atom("attribute") and f[2] == Atom("on_load")]
    assert not on_load


def test_decorated_local_function_cannot_be_recursive():
    for source in [
        "def dec(f):\n"
        "    f\n"
        "def outer():\n"
        "    @dec\n"
        "    def fact(n):\n"
        "        if n > 0:\n"
        "            fact(n - 1)\n"
        "        else:\n"
        "            1\n"
        "    fact(3)\n",
        "def dec(f):\n"
        "    f\n"
        "def outer():\n"
        "    @dec\n"
        "    def fact(n):\n"
        "        g = fact/1\n"
        "        g(n - 1)\n"
        "    fact(3)\n",
        "def dec(f):\n"
        "    f\n"
        "def outer(c):\n"
        "    @dec\n"
        "    def fact(n):\n"
        "        if c:\n"
        "            g = lambda x: fact(x)\n"
        "            g(n - 1)\n"
        "        else:\n"
        "            1\n"
        "    fact(3)\n",
    ]:
        with pytest.raises(
            EelError,
            match="decorated local function cannot be recursive",
        ):
            compile_source(source, "src/m.eel", "m")


@needs_erl
def test_top_level_decorated_recursion_still_goes_through_decorators():
    src = """
def trace(f):
    def wrapped(n):
        print("call")
        f(n)
    wrapped

@trace
def fact(n):
    if n > 0:
        n * fact(n - 1)
    else:
        1

def go():
    fact(3)
"""
    assert run_module(src, ["m:go()"]) == ["call", "call", "call", "call", "6"]


@needs_erl
def test_local_decorators_use_enclosing_scope_names():
    src = """
def outer():
    def twice(fn):
        def wrapped(x):
            fn(fn(x))
        wrapped

    def inner():
        @twice
        def inc(x):
            x + 1
        inc(1)

    def with_parameter(dec):
        @dec
        def g(x):
            x + 2
        g(1)

    (inner(), with_parameter(lambda f: lambda x: f(x) * 2))
"""
    assert run_module(src, ["m:outer()"]) == ["{3,6}"]


@needs_erl
def test_local_decorators_in_branches():
    src = """
def branch(c):
    def dec(f):
        lambda x: f(x) + 1
    if c:
        @dec
        def g(x):
            x * 2
        g(1)
    else:
        @dec
        def g(x):
            x * 3
        g(1)

def via_match(v):
    def dec(f):
        lambda x: f(x) + 1
    match v:
        case 1:
            @dec
            def g(x):
                x + 1
            g(1)
        case _:
            0
"""
    assert run_module(src, [
        "m:branch(true)", "m:branch(false)", "m:via_match(1)", "m:via_match(0)",
    ]) == ["3", "4", "3", "0"]


@needs_erl
def test_local_def_shadows_its_module_decorator_and_fun_reference_is_decorated():
    src = """
def g(f):
    def wrapped(x):
        f(x) + 1
    wrapped

def outer():
    @g
    def g(x):
        x * 2
    h = g/1
    h(2)
"""
    assert run_module(src, ["m:outer()"]) == ["5"]


def test_local_decorator_scope_errors():
    with pytest.raises(EelError, match="1 argument"):
        compile_source(
            "def outer():\n"
            "    def d(a, b):\n"
            "        a\n"
            "    def inner():\n"
            "        @d\n"
            "        def g():\n"
            "            1\n"
            "        g()\n"
            "    inner()\n",
            "src/m.eel", "m",
        )
    with pytest.raises(EelError, match="unsafe variable 'd'"):
        compile_source(
            "def outer(c):\n"
            "    if c:\n"
            "        def d(f):\n"
            "            f\n"
            "    @d\n"
            "    def g():\n"
            "        1\n"
            "    g()\n",
            "src/m.eel", "m",
        )


@needs_erl
def test_local_decorator_factories_evaluate_top_down():
    src = """
def f1(n):
    print("eval f1")
    lambda f: lambda x: f(x) + n

def f2(n):
    print("eval f2")
    lambda f: lambda x: f(x) * n

def outer():
    @f2(2)
    @f1(1)
    def g(x):
        x
    g(3)
"""
    assert run_module(src, ["m:outer()"]) == ["eval f2", "eval f1", "8"]


@needs_erl
def test_control_flow_values_and_truthiness():
    src = """
def pick(c):
    if c:
        "yes"
    else:
        "no"

def no_else(c):
    if c:
        1

def match_value(v):
    match v:
        case 1:
            "one"
        case 2:
            "two"

def and_returns_operand():
    (0 and 5, 1 and 5, 0 or 7, 3 or 7)

def not_returns_bool():
    (not 0, not 1, not [], not [1], not "", not "x")

def choose(c, a, b):
    a if c else b
"""
    assert run_module(src, [
        "m:pick(true)", "m:pick(false)", "m:no_else(true)", "m:no_else(false)",
        "m:match_value(2)", "m:and_returns_operand()", "m:not_returns_bool()",
        "m:choose(true, 1, 2)", "m:choose(false, 1, 2)",
    ]) == [
        '<<"yes">>', '<<"no">>', "1", "nil", '<<"two">>',
        "{0,5,7,3}", "{true,false,true,false,true,false}", "1", "2",
    ]


# --- modules on disk ---


def _project(tmp_path, files: dict, name: str = "app") -> pathlib.Path:
    root = tmp_path / name
    (root / "src").mkdir(parents=True)
    for filename, body in files.items():
        path = root / "src" / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
    return root


def test_build_file_names_and_flat_src(tmp_path):
    root = _project(tmp_path, {
        "http_server.eel": "def main():\n    1\n",
        "hello_app.eel": "def main():\n    2\n",
        "nested/ignored.eel": "def main():\n    3\n",
    })
    out = build(root)
    ebin = out / "ebin"
    assert (ebin / "http_server.beam").exists()
    assert (ebin / "hello_app.beam").exists()
    assert not (ebin / "ignored.beam").exists()
    assert (ebin / "eel_rt.beam").exists()
    for bad in ["a_1.eel", "Eel.eel", "bad-name.eel"]:
        root2 = _project(tmp_path, {bad: "def main():\n    1\n"}, name=f"bad{abs(hash(bad))}")
        with pytest.raises(EelError):
            build(root2)
    root3 = _project(tmp_path, {"eel_rt.eel": "def main():\n    1\n"}, name="reservedmod")
    with pytest.raises(EelError, match="reserved"):
        build(root3)
    root4 = _project(tmp_path, {"empty.eel": "from Lists import map\n"}, name="nomod")
    with pytest.raises(EelError, match="at least one function"):
        build(root4)


@needs_erl
def test_two_modules_call_each_other(tmp_path):
    root = _project(tmp_path, {
        "lists_helper.eel": (
            "def double(xs):\n"
            "    [x * 2 for x in xs]\n"
        ),
        "app.eel": (
            "from ListsHelper import double\n"
            "def main():\n"
            "    double([1, 2])\n"
        ),
    })
    out = build(root)
    ebin = out / "ebin"
    import subprocess
    from platform_support import ERL

    result = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval",
         'io:format("~p~n", [app:main()]), halt().'],
        capture_output=True, text=True, check=True,
    )
    assert result.stdout.strip() == "[2,4]"


def test_file_attribute_is_absolute(tmp_path):
    source = "def f():\n    1\n"
    forms = compile_source(source, "src/m.eel", "m", abs_path=str(tmp_path / "m.eel"))
    file_attr = next(f for f in forms if f[0] == Atom("attribute") and f[2] == Atom("file"))
    assert pathlib.Path(file_attr[3][0]).is_absolute()
    assert file_attr[3][0] == str((tmp_path / "m.eel").resolve())
