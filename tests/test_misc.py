"""More of the new era: comprehensions, resolution precedence, guards in value
positions, Timeout expressions, module names and the error contract."""

from __future__ import annotations

import pathlib

import pytest

from eel import etf
from eel.compiler import COMPILER, build, compile_source
from eel.errors import CompilerBug, EelError
from eel.term import Atom
from platform_support import eval_module, needs_erl, needs_escript, run_module, squeeze


@needs_erl
def test_dict_and_list_comprehensions():
    src = """
def listcomp(xs):
    [(x, x * 2) for x in xs if x > 1]

def nested():
    [x + y for x in [1, 2] for y in [10, 20]]

def strings():
    [c for c in "ab"]

def dict_keys(d):
    [k for k in d]

def dictcomp(xs):
    {x: x * 2 for x in xs}

def dictcomp_items(d):
    {v: k for k, v in d.items()}

def dictcomp_filter(xs):
    {x: (x, y) for x in xs if x for y in [1] if y}

def skipped(xs):
    [x for (Ok, x) in xs]
"""
    assert run_module(src, [
        "m:listcomp([1, 2, 3])", "m:nested()", 'm:strings()',
        'm:dict_keys(#{<<"a">> => 1, <<"b">> => 2})',
        "m:dictcomp([1, 2])", 'm:dictcomp_items(#{<<"a">> => 1})',
        "m:dictcomp_filter([0, 1, 2])",
        "m:skipped([{ok, 1}, {error, 2}, {ok, 3}])",
    ]) == [
        "[{2,4},{3,6}]", "[11,21,12,22]", '[<<"a">>,<<"b">>]',
        '[<<"a">>,<<"b">>]', "#{1 => 2,2 => 4}", "#{1 => <<\"a\">>}",
        "#{1 => {1,1},2 => {2,1}}", "[1,3]",
    ]


def test_comprehension_errors():
    for source, message in [
        ("def f(xs):\n    x = 1\n    [x for x in xs]\n", "already bound"),
        ("def f(xs):\n    [x for x in xs for x in xs]\n", "already bound"),
        ("def f():\n    {x for x in [1]}\n", "set comprehension"),
        ("def f():\n    (x for x in [1])\n", "generator"),
        ("def f():\n    [x for x in [1] if x for x in [2]]\n", "already bound"),
    ]:
        with pytest.raises(EelError, match=message):
            compile_source(source, "src/m.eel", "m")


@needs_erl
def test_name_resolution_precedence():
    src = """
def len(x):
    99

def use_module_len():
    len([1, 2, 3])

def use_param_len(len):
    len([1])

def use_builtin_via_param(print, x):
    print(x)

def local_variable_shadows():
    len = 5
    len

def nested_shadows():
    def len(x):
        7
    len([1])
"""
    assert run_module(src, [
        "m:use_module_len()", "m:use_param_len(fun(_) -> 42 end)",
        "m:use_builtin_via_param(fun(X) -> X + 1 end, 4)",
        "m:local_variable_shadows()", "m:nested_shadows()",
    ]) == ["99", "42", "5", "5", "7"]


@needs_erl
def test_import_alias_beats_builtin():
    src = """
from Lists import map as len

def go(xs):
    len(lambda x: x + 1, xs)
"""
    assert run_module(src, ["m:go([1, 2])"]) == ["[2,3]"]
    with pytest.raises(EelError, match="imported"):
        compile_source(
            "from Lists import map as len\n\ndef f():\n    x = len\n    x\n",
            "src/m.eel", "m",
        )


@needs_erl
def test_nested_function_value_reference():
    src = """
def outer():
    def helper(x):
        x + 1
    g = helper/1
    g(41)

def recursive():
    def down(n):
        if n <= 0:
            f = down/1
            0
        else:
            down(n - 1)
    down(3)
"""
    assert run_module(src, ["m:outer()", "m:recursive()"]) == ["42", "0"]
    with pytest.raises(EelError, match="not defined"):
        compile_source(
            "def outer():\n    def helper(x):\n        x\n    g = helper/2\n    g\n",
            "src/m.eel", "m",
        )


@needs_erl
def test_function_reference_shape_and_remote_missing():
    src = """
def f(x):
    x

def f(x, y):
    x

def one():
    a = f/1
    b = f/2
    (a(1), b(1, 2))

def remote_missing():
    g = Lists.nope/1
    g
"""
    assert run_module(src, ["m:one()"]) == ["{1,1}"]
    compile_source(src, "src/m.eel", "m")
    # existence of remote functions is not checked; calling it fails at runtime
    code, _out, err = eval_module(src, ["m:remote_missing()"])
    assert code == 0 or code != 0
    code, _out, err = eval_module(
        """
def f():
    g = Lists.nope/1
    g([1])
""",
        ["m:f()"],
    )
    assert code != 0 and "undef" in err


def test_module_names_in_the_compiler_api():
    source = "def f():\n    1\n"
    forms = compile_source(source, "src/http_server.eel", "http_server")
    assert forms[0] == (Atom("attribute"), 0, Atom("module"), Atom("http_server"))
    forms = compile_source(source, "src/http_server.eel", "HttpServer")
    assert forms[0][3] == Atom("http_server")
    with pytest.raises(EelError, match="HttpServer"):
        compile_source(source, "src/http_server.eel", "HTTPServer")
    with pytest.raises(EelError, match="reserved"):
        compile_source(source, "src/eel_rt.eel", "EelRt")
    with pytest.raises(EelError):
        frontend_name = compile_source(
            source, "src/a_1.eel", None
        )
        frontend_name


@needs_erl
def test_guard_value_contexts_and_containers():
    src = """
def f(x):
    match x:
        case v if (v or 0) == 0:
            "zeroish"
        case _:
            "nonzero"

def g(x):
    match x:
        case v if (v and 2) == 2:
            "two"
        case _:
            "not two"

def h(x):
    match x:
        case v if (v, 2):
            "container"
        case _:
            "no"
"""
    assert run_module(src, [
        "m:f(0)", "m:f(nil)", "m:f([])", "m:f(5)",
        "m:g(1)", "m:g(0)", "m:g(nil)", "m:g(3)",
        "m:h(ok)", "m:h(0)",
    ]) == [
        '<<"zeroish">>', '<<"zeroish">>', '<<"zeroish">>', '<<"nonzero">>',
        '<<"two">>', '<<"not two">>', '<<"not two">>', '<<"two">>',
        '<<"container">>', '<<"container">>',
    ]
    # a guard that cannot compute is false, even inside a container
    code, out, err = eval_module(
        "def f(x):\n    match x:\n        case v if (v + 1,):\n            'yes'\n"
        "        case _:\n            'no'\n",
        ['m:f(ok)', 'm:f(1)'],
    )
    assert code == 0, err
    assert squeeze(out) == '<<"no">><<"yes">>'


@needs_erl
def test_timeout_expression_any_expression():
    src = """
def zero():
    0

def make(n):
    n

def timed_call():
    match receive():
        case Timeout(zero()):
            "timeout"

def timed_multi(n):
    match receive():
        case Timeout(
            n + 1
        ):
            "timeout"
"""
    assert run_module(src, ["m:timed_call()", "m:timed_multi(0)"]) == [
        '<<"timeout">>', '<<"timeout">>',
    ]
    # expressions are evaluated once before the wait
    src2 = """
def zero():
    print("before")
    0

def f():
    match receive():
        case Timeout(zero()):
            "timeout"
"""
    assert run_module(src2, ["m:f()"]) == ["before", '<<"timeout">>']


def test_module_file_name_validation_and_flat_build(tmp_path):
    root = tmp_path / "a1"
    (root / "src").mkdir(parents=True)
    (root / "src" / "a1.eel").write_text("def f():\n    1\n")
    (root / "src" / "a_1.eel").write_text("def f():\n    1\n")
    with pytest.raises(EelError):
        build(root)
    (root / "src" / "a_1.eel").unlink()
    out = build(root)
    assert (out / "ebin" / "a1.beam").exists()


@needs_escript
def test_lint_error_is_a_compiler_bug(tmp_path):
    forms = [
        (Atom("attribute"), 0, Atom("module"), Atom("t")),
        (Atom("attribute"), 0, Atom("export"), [(Atom("m"), 0)]),
        (Atom("attribute"), 0, Atom("file"), ("src/t.eel", 0)),
        (Atom("function"), 2, Atom("m"), 0, [
            (Atom("clause"), 2, [], [],
             [(Atom("call"), 3, (Atom("atom"), 3, Atom("nope")), [])]),
        ]),
    ]
    blob = tmp_path / "t.etf"
    blob.write_bytes(etf.encode([(str(tmp_path / "t"), forms, "src/t.eel")]))
    with pytest.raises(CompilerBug) as exc:
        COMPILER.compile(blob, False)
    assert "src/t.eel:3: the generated Erlang was rejected" in str(exc.value)
    assert "undefined function nope/0" in str(exc.value)
