"""Patterns: tuples, lists, dicts, atoms, type patterns, or-patterns, strict literals."""

from __future__ import annotations

import pytest

from eel.compiler import compile_source
from eel.errors import EelError
from platform_support import eval_module, needs_erl, run_module


@needs_erl
def test_single_branch_match_is_allowed_and_behaves_like_case():
    simple = "def f(v):\n    match v:\n        case 1:\n            99\n"
    for src in [
        simple,
        "def f(v):\n    match v:\n        case x:\n            x\n",
        "def f(v):\n    match v:\n        case x if x > 0:\n            x\n",
        "def f(v):\n    match v:\n        case int():\n            1\n",
        "def f(v):\n    match v:\n        case 1 | 2:\n            1\n",
        "def f(v):\n    match v:\n        case (a, b):\n            a + b\n",
        "def f(v):\n    match v:\n        case Ok:\n            7\n",
        "def f(v):\n    match v:\n        case 1:\n            1\n        case _:\n            2\n",
    ]:
        compile_source(src, "src/m.eel", "m")
    assert run_module(
        simple,
        ["m:f(1)", "(try m:f(5) catch C:R -> {C, R} end)"],
    ) == ["99", "{error,case_clause}"]
    assert run_module(
        "def f(v):\n    x = 0\n    match v:\n        case 1 if x > 0:\n            99\n",
        ["(try m:f(1) catch C:R -> {C, R} end)"],
    ) == ["{error,case_clause}"]
    assert run_module(
        "def f(v):\n    match v:\n        case y:\n            y + 1\n    y\n",
        ["m:f(10)"],
    ) == ["10"]


@needs_erl
def test_single_branch_match_declarations_and_or_prebound():
    from eel import notebook
    code = "match 7:\n    case y:\n        z = y + 1\ny + z"
    sc = notebook.scan_declarations(code)
    assert "y" in sc.names
    assert run_module(
        "def f(v):\n    x = 5\n    match v:\n        case x | 10:\n            z = 1\n        case _:\n            z = 2\n    (z, x)\n",
        ["m:f(5)", "m:f(10)", "m:f(7)"],
    ) == ["{1,5}", "{1,5}", "{2,5}"]
    assert run_module(
        "def f(v):\n    match v:\n        case (1, x) | (2, x):\n            x * 10\n        case _:\n            0\n",
        ["m:f({2, 3})", "m:f({4, 3})"],
    ) == ["30", "0"]


@needs_erl
def test_atoms_literals_and_strict_equality():
    src = """
def atom(x):
    match x:
        case Ok:
            "ok"
        case MyError:
            "error"
        case True:
            "true"
        case None:
            "none"
        case _:
            "other"

def strict(x):
    match x:
        case 1:
            "int one"
        case 1.0:
            "float one"
        case -1 | +2:
            "signed"
        case _:
            "other"

def signed_pair(x):
    match x:
        case (-3, 0.5):
            "pair"
        case _:
            "no"
"""
    assert run_module(src, [
        "m:atom(ok)", "m:atom(my_error)", "m:atom(true)", "m:atom(nil)",
        "m:atom(1)", "m:strict(1)", "m:strict(1.0)", "m:strict(-1)",
        "m:strict(2)", "m:signed_pair({-3, 0.5})",
    ]) == [
        '<<"ok">>', '<<"error">>', '<<"true">>', '<<"none">>',
        '<<"other">>', '<<"int one">>', '<<"float one">>', '<<"signed">>',
        '<<"signed">>', '<<"pair">>',
    ]


@needs_erl
def test_tuples_lists_and_dicts_in_patterns():
    src = """
def tuple_pattern(v):
    match v:
        case (a, b):
            a + b
        case _:
            0

def list_pattern(v):
    match v:
        case [h, *t]:
            (h, t)
        case []:
            "empty"

def dict_pattern(v):
    match v:
        case {"k": x, Ok: y}:
            (x, y)
        case _:
            "miss"

def dict_assign(v):
    {"k": [x, y]} = v
    (x, y)

def nested_assign(v):
    ({Ok: [a, b]}, c) = v
    (a, b, c)
"""
    assert run_module(src, [
        "m:tuple_pattern({1, 2})", "m:tuple_pattern([1, 2])",
        "m:list_pattern([1, 2, 3])", "m:list_pattern([])",
        'm:dict_pattern(#{<<"k">> => 1, ok => 2})', "m:dict_pattern(#{})",
        'm:dict_assign(#{<<"k">> => [1, 2]})',
        "m:nested_assign({#{ok => [1, 2]}, 3})",
    ]) == [
        "3", "0", "{1,[2,3]}", '<<"empty">>', "{1,2}", '<<"miss">>',
        "{1,2}", "{1,2,3}",
    ]
    code, _out, err = eval_module(src, ["m:dict_pattern(#{})"])
    assert code == 0  # returns miss above; malformed dict key mismatches
    code, _out, err = eval_module(
        "def f(d):\n    {\"k\": x} = d\n    x\n", ["m:f(#{})"]
    )
    assert code != 0 and "badmatch" in err


@needs_erl
def test_type_patterns_and_bool():
    src = """
def kind(v):
    match v:
        case int():
            "int"
        case float():
            "float"
        case bool():
            "bool"
        case str():
            "str"
        case list():
            "list"
        case tuple():
            "tuple"
        case dict():
            "dict"
        case _:
            "other"

def guarded(v):
    match v:
        case int() if v > 0:
            "pos"
        case int():
            "nonpos"
        case _:
            "other"

def list_or_tuple(v):
    match v:
        case list() | tuple():
            "seq"
        case _:
            "other"
"""
    assert run_module(src, [
        "m:kind(1)", "m:kind(1.0)", "m:kind(true)", 'm:kind(<<"s">>)',
        "m:kind([])", "m:kind({})", "m:kind(#{})", "m:kind(ok)",
        "m:guarded(1)", "m:guarded(-1)", 'm:guarded(<<"s">>)',
        "m:list_or_tuple([1])", "m:list_or_tuple({1})", "m:list_or_tuple(1)",
    ]) == [
        '<<"int">>', '<<"float">>', '<<"bool">>', '<<"str">>',
        '<<"list">>', '<<"tuple">>', '<<"dict">>', '<<"other">>',
        '<<"pos">>', '<<"nonpos">>', '<<"other">>',
        '<<"seq">>', '<<"seq">>', '<<"other">>',
    ]


@needs_erl
def test_or_patterns_with_bindings_and_guards():
    src = """
def unwrap(v):
    match v:
        case (Ok, r) | (Error, r):
            r
        case _:
            "none"

def guarded(v):
    match v:
        case (Ok, x) | (Some, x) if x > 0:
            x
        case _:
            0
"""
    assert run_module(src, [
        "m:unwrap({ok, 5})", "m:unwrap({error, 6})", "m:unwrap(other)",
        "m:guarded({ok, 5})", "m:guarded({some, 5})", "m:guarded({ok, -1})",
    ]) == ["5", "6", '<<"none">>', "5", "5", "0"]

    with pytest.raises(EelError, match="same names"):
        compile_source(
            "def f(v):\n    match v:\n        case (Ok, x) | (Error, y):\n            x\n",
            "src/m.eel", "m",
        )


@needs_erl
def test_multi_subject_match_evaluates_once_left_to_right():
    src = """
def tick(v):
    print(v)
    v

def f():
    match tick(1), tick(2):
        case 1, b:
            b
        case _, _:
            0

def g():
    match (tick(3), tick(4)):
        case a, 4:
            a
        case _, _:
            0
"""
    assert run_module(src, ["m:f()"]) == ["1", "2", "2"]
    assert run_module(src, ["m:g()"]) == ["3", "4", "3"]


@needs_erl
def test_dict_target_rewrite_and_nonliteral_keys():
    compile_source('def f(d):\n    {"a": x} = d\n    x\n', "src/m.eel", "m")
    compile_source('def f(d):\n    {Ok: x} = d\n    x\n', "src/m.eel", "m")
    compile_source('def f(d):\n    ({Ok: x}, y) = d\n    x\n', "src/m.eel", "m")
    with pytest.raises(EelError, match="literal"):
        compile_source("def f(d, k):\n    {k: x} = d\n    x\n", "src/m.eel", "m")
    with pytest.raises(EelError):
        compile_source(
            'def f(d):\n    match d:\n        case {"a" + "b": x}:\n            x\n',
            "src/m.eel", "m",
        )


def test_bad_pattern_shapes():
    cases = [
        ("def f(d):\n    {**d} = d\n    d\n", "pattern"),
        ("def f(v):\n    match v:\n        case (a, *b):\n            a\n        case _:\n            0\n",
         None),
        ("def f(v):\n    match v:\n        case [a, *b, c]:\n            a\n        case _:\n            0\n",
         "star|SyntaxError|only one"),
        ("def f(v):\n    a, *b = v\n    a\n", "tuple pattern"),
        ("def f(v):\n    match v:\n        case [**rest]:\n            rest\n        case _:\n            0\n",
         None),
        ("def f(v):\n    match v:\n        case (a, b) as c:\n            a\n        case _:\n            0\n",
         "as-pattern"),
        ("def f(v):\n    match v:\n        case int(1):\n            1\n        case _:\n            0\n",
         "takes no arguments"),
        ("def f(v):\n    match v:\n        case time(1):\n            1\n        case _:\n            0\n",
         "type patterns"),
        ("def f(v):\n    match v:\n        case Ok(1):\n            1\n        case _:\n            0\n",
         "capitalized"),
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


def test_type_pattern_not_in_assignment():
    # a type pattern cannot even be parsed as a Python target, but the marker rewrite
    # must still reject it
    with pytest.raises(EelError):
        compile_source('def f(d):\n    {"a": int()} = d\n    d\n', "src/m.eel", "m")


def test_def_in_branch_over_already_bound_names_rules():
    import pytest
    from eel import compiler, notebook
    from eel.errors import EelError

    # Parameter already bound in enclosing scope; branch def cannot replace it.
    with pytest.raises(EelError, match="name 'x' is already defined"):
        compiler.parse_source(
            "def f(x, c):\n    if c:\n        def x():\n            1\n    x\n",
            "src/c26a.eel", "C26a",
        )
    # Local name bound earlier in the same function/module scope.
    with pytest.raises(EelError, match="name 'x' is already defined"):
        compiler.parse_source(
            "def f(c):\n    x = 1\n    if c:\n        def x():\n            1\n    x\n",
            "src/c26b.eel", "C26b",
        )
    # Captured from enclosing function scope (outer local name).
    with pytest.raises(EelError, match="name 'x' is already defined"):
        compiler.parse_source(
            "def outer(c):\n"
            "    x = 1\n"
            "    def inner():\n"
            "        if c:\n"
            "            def x():\n"
            "                2\n"
            "        x\n"
            "    inner()\n",
            "src/c26c.eel", "C26c",
        )
    # Fresh def in a branch on all paths is allowed.
    compiler.parse_source(
        "def f(c):\n    if c:\n        def g(a):\n            1\n    else:\n        def g(a):\n            2\n    g()\n",
        "src/c26d.eel", "C26d",
    )
    # Language pass of cell also rejects branch def over earlier local name.
    code = "x = 1\nif x:\n    def x():\n        1\nx\n"
    sc = notebook.scan_declarations(code)
    with pytest.raises(EelError, match="name 'x' is already defined"):
        notebook.compile_cell_language(code, sc.names, {}, {})


@needs_erl
def test_big_int_literal_1100_digits_and_lone_surrogate_rules(tmp_path):
    import subprocess
    import pytest
    from eel import compiler, notebook
    from eel.compiler import build
    from eel.errors import EelError
    from platform_support import ERL

    # 1100+ decimal digit integer literal compiles and evaluates on BEAM.
    big_pos = int("9" * 1100)
    big_neg = -int("8" * 1200)
    nl = chr(10)
    src = (
        "def main():" + nl
        + f"    print({big_pos})" + nl
        + f"    print({big_neg})" + nl
        + f"    print(({big_pos}) + ({big_neg}))" + nl
    )
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "m.eel").write_text(src, encoding="utf-8")
    build(tmp_path)
    ebin = tmp_path / "build" / "dev" / "erlang" / tmp_path.name / "ebin"
    proc = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval", "m:main(), halt()."],
        cwd=str(tmp_path), capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    expected = f"{big_pos}\n{big_neg}\n{big_pos + big_neg}\n"
    assert proc.stdout.replace("\r\n", "\n") == expected

    # Lone surrogate escape in source string literal rejected at compile time
    # (EelError with line, never a runtime badarg).
    esc = chr(92) + "ud800"
    bad_mod = "def f():" + nl + '    s = "' + esc + '"' + nl + "    s" + nl
    assert esc in bad_mod
    with pytest.raises(EelError) as ei:
        compiler.compile_source(bad_mod, "src/sur.eel", "Sur")
    assert ei.value.line is not None

    cell_src = 's = "' + esc + '"' + nl + "s" + nl
    sc = notebook.scan_declarations(cell_src)
    with pytest.raises(EelError):
        notebook.compile_cell_language(cell_src, sc.names, {}, {})
