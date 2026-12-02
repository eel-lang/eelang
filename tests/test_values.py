"""Plain stage-2 tests: forms and semantics of constructs with no Gleam counterpart
(//, %, **, /, ==, dict, atom) — see specs/architecture.md."""

from __future__ import annotations

import pathlib
import shutil
import subprocess
import sys
import tempfile

from eel.compiler import compile_source
from eel.term import Atom

from platform_support import BUILD_FLAGS, cli_build, needs_erl

ERL = shutil.which("erl")
ROOT = pathlib.Path(__file__).resolve().parent.parent


def _remote(form):
    """(module, function) of a remote call form, or None."""
    if isinstance(form, tuple) and form and form[0] == "call" and form[2][0] == "remote":
        return form[2][2][2], form[2][3][2]
    return None


def _body(source: str, name: str = "m"):
    """The module's only function and its body (the last expression of the clause)."""
    forms = compile_source(source, "src/m.eel", name)
    fn = [f for f in forms if f[0] == Atom("function")][0]
    return fn[4][0][4][0]


def test_mod_uses_runtime():
    body = _body("def m(a, b):\n    a % b\n")
    assert body[0] == Atom("call")
    assert body[2] == (Atom("remote"), 2,
                       (Atom("atom"), 2, Atom("eel_rt")), (Atom("atom"), 2, Atom("mod")))


def test_floordiv_uses_runtime():
    body = _body("def m(a, b):\n    a // b\n")
    assert body[0] == Atom("call")
    assert body[2] == (Atom("remote"), 2,
                       (Atom("atom"), 2, Atom("eel_rt")), (Atom("atom"), 2, Atom("floordiv")))


def test_pow_uses_runtime():
    forms = compile_source("def m(a, b):\n    a ** b\n", "src/m.eel", "m")
    names = [f[2] for f in forms if f[0] == Atom("function")]
    assert names == [Atom("m")]  # no helpers are generated into the module


def test_dict_string_keys():
    body = _body("def m():\n    {'a': 1}\n")
    assert body == (Atom("map"), 2, [(Atom("map_field_assoc"), 2, (Atom("bin"), 2, [(Atom("bin_element"), 2, (Atom("string"), 2, "a"), Atom("default"), [Atom("utf8")])]), (Atom("integer"), 2, 1))])

    # both quote styles are strings; an atom key is a capitalized name
    body = _body("def m():\n    {\"a\": 1}\n")
    key = body[2][0][2]
    assert key[0] == Atom("bin")

    body = _body("def m():\n    {Ok: 1}\n")
    key = body[2][0][2]
    assert key == (Atom("atom"), 2, Atom("ok"))


def test_eq_form():
    body = _body("def m(a, b):\n    a == b\n")
    assert body == (Atom("op"), 2, Atom("=="), (Atom("var"), 2, Atom("A")), (Atom("var"), 2, Atom("B")))


@needs_erl
def test_semantics_in_erl():
    tmp = pathlib.Path(tempfile.mkdtemp())
    src = tmp / "src"
    src.mkdir()
    (src / "vals.eel").write_text(
        "def mod(a, b):\n    a % b\n"
        "def floordiv(a, b):\n    a // b\n"
        "def power(a, b):\n    a ** b\n"
        "def fdiv(a, b):\n    a / b\n"
        "def eq(a, b):\n    a == b\n"
        "def d1():\n    {'a': 1}\n"
        "def d2():\n    {\"a\": 1}\n"
        "def atom():\n    Ok\n"
    )
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"

    calls = [
        ("mod(-7,2)", "1"),
        ("floordiv(-7,2)", "-4"),
        ("power(2,10)", "1024"),
        ("power(2,-1)", "0.5"),
        ("fdiv(7,2)", "3.5"),
        ("eq(1,1.0)", "true"),
        ("d1()", '#{<<"a">> => 1}'),
        ("d2()", '#{<<"a">> => 1}'),
        ("atom()", "ok"),
    ]
    expr = ", ".join(f'io:format("~p ", [vals:{c}])' for c, _ in calls) + ", io:format(\"~n\"), halt()."
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval", expr],
        capture_output=True, text=True, check=True,
    )
    for _, expected in calls:
        assert expected in out.stdout, f"{expected} not in {out.stdout!r}"


def _clause_body(source: str, name: str = "m"):
    forms = compile_source(source, "src/m.eel", name)
    fn = [f for f in forms if f[0] == Atom("function")][0]
    return fn[4][0][4]


def test_destructure_list_form():
    body = _clause_body("def m(l):\n    head, *rest = l\n    head\n")
    assert body[0] == (
        Atom("match"), 2,
        (Atom("cons"), 2, (Atom("var"), 2, Atom("Head")), (Atom("var"), 2, Atom("Rest"))),
        (Atom("var"), 2, Atom("L")),
    )
    assert body[1] == (Atom("var"), 3, Atom("Head"))


def test_merge_form():
    body = _clause_body("def m(d):\n    d |= {'k': 1}\n    d\n")
    assert body[0][0] == Atom("match")
    assert body[0][2] == (Atom("var"), 2, Atom("D@1"))
    call = body[0][3]
    assert call[0] == Atom("call")
    assert call[2] == (Atom("remote"), 2, (Atom("atom"), 2, Atom("maps")), (Atom("atom"), 2, Atom("merge")))


def test_forbidden_constructs():
    import pytest
    from eel.errors import EelError
    for source in [
        "def f():\n    for x in [1]:\n        x\n",
        "def f():\n    while True:\n        pass\n",
        "def f():\n    x = 1\n    del x\n",
        "def f(x):\n    x += 1\n",
        "def f(x):\n    x[0] = 1\n",
    ]:
        with pytest.raises(EelError):
            compile_source(source, "src/m.eel", "m")


@needs_erl
def test_assignment_semantics_in_erl():
    tmp = pathlib.Path(tempfile.mkdtemp())
    src = tmp / "src"
    src.mkdir()
    (src / "v.eel").write_text(
        "def reassign():\n    x = 1\n    x = x + 1\n    x\n"
        "def destructure(l):\n    head, *rest = l\n    head\n"
        "def tupd(t):\n    a, b = t\n    a + b\n"
        "def merge(m):\n    m |= {Ok: 1}\n    m\n"
    )
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    expr = (
        'io:format("~p ~p ~p ~p ~p~n", [v:reassign(), v:destructure([1,2,3]), '
        'v:tupd({10,20}), maps:get(ok, v:merge(#{a => 9})), maps:get(a, v:merge(#{a => 9}))]), '
        'halt().'
    )
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval", expr],
        capture_output=True, text=True, check=True,
    )
    assert out.stdout.strip() == "2 1 30 1 9"


def test_if_form():
    body = _clause_body("def f(c):\n    if c:\n        v = 1\n    else:\n        v = 2\n    v\n")
    # a branch in the middle of a body joins: {match, V@2, {case, …}}
    assert body[0][0] == Atom("match")
    assert body[0][2] == (Atom("var"), 2, Atom("V@2"))
    case = body[0][3]
    assert case[0] == Atom("case") and len(case[3]) == 2
    assert case[3][0][2] == [(Atom("atom"), 2, Atom("true"))]
    assert case[3][1][2] == [(Atom("atom"), 2, Atom("false"))]
    # each branch ends with its own (unique) version of the live name
    assert case[3][0][4][-1][2] == Atom("V")
    assert case[3][1][4][-1][2] == Atom("V@1")


def test_match_no_fallthrough():
    body = _clause_body("def f(v):\n    match v:\n        case 1:\n            r = 'a'\n        case 2:\n            r = 'b'\n    r\n")
    case = body[0][3]
    assert len(case[3]) == 2  # no fallthrough


def test_or_pattern_expands():
    body = _clause_body("def f(v):\n    match v:\n        case 1 | 2:\n            r = 'a'\n        case _:\n            r = 'b'\n    r\n")
    case = body[0][3]
    assert len(case[3]) == 3
    assert case[3][0][2] == [(Atom("integer"), 3, 1)]
    assert case[3][1][2] == [(Atom("integer"), 3, 2)]


def test_capture_pattern():
    body = _clause_body("def f(v):\n    match v:\n        case n:\n            r = n\n        case _:\n            r = 0\n    r\n")
    case = body[0][3]
    assert case[3][0][2] == [(Atom("var"), 3, Atom("N"))]


def test_signed_literal_pattern():
    """`case -1:` is the integer -1 — a pattern holds literals only, there is nothing to
    compute in it. CPython's AST gives it as a negation of `1`; the compiler used to crash
    on that with a CompilerBug (found by the fuzzer in test_fuzz.py)."""
    body = _clause_body(
        "def f(v):\n    match v:\n        case -1 | +2:\n            'a'\n"
        "        case (-3, 0.5):\n            'b'\n        case _:\n            'c'\n")
    minus_one, plus_two, pair = body[0][3][:3]
    assert minus_one[2] == [(Atom("integer"), 3, -1)]
    assert plus_two[2] == [(Atom("integer"), 3, 2)]
    assert pair[2] == [(Atom("tuple"), 5, [(Atom("integer"), 5, -3), (Atom("float"), 5, 0.5)])]

    if ERL:
        tmp = pathlib.Path(tempfile.mkdtemp())
        (tmp / "src").mkdir()
        (tmp / "src" / "t.eel").write_text(
            "def f(v):\n    match v:\n        case -1 | +2:\n            'a'\n"
            "        case (-3, 0.5):\n            'b'\n        case _:\n            'c'\n")
        cli_build(tmp)
        ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
        out = subprocess.run(
            [ERL, "-noshell", "-pa", str(ebin), "-eval",
             'io:format("~p ~p ~p ~p ~p~n", [t:f(-1), t:f(2), t:f(1), t:f({-3, 0.5}), t:f(5)]), halt().'],
            capture_output=True, text=True, check=True)
        assert out.stdout.split() == ['<<"a">>', '<<"a">>', '<<"c">>', '<<"b">>', '<<"c">>']


def test_branch_errors():
    import pytest
    from eel.errors import EelError
    for source, message in [
        # a live name assigned in only some branches and unbound before
        ("def f(c):\n    if c:\n        a = 1\n    else:\n        b = 2\n    a\n", "may be unbound after"),
        ("def f(v):\n    match v:\n        case 1:\n            a = 1\n        case 2:\n            b = 2\n    a\n", "may be unbound after"),
        # a name read after the branch but never assigned anywhere is simply not defined
        ("def f(c):\n    if c:\n        print(1)\n    z\n", "name 'z' is not defined"),
    ]:
        with pytest.raises(EelError, match=message):
            compile_source(source, "src/m.eel", "m")


def test_if_without_else_is_allowed():
    # mid-body, nothing live after it: the case is a plain statement, no join needed
    body = _clause_body("def f(c):\n    if c:\n        print('yes')\n    None\n")
    assert body[0][0] == Atom("case")
    assert body[1] == (Atom("atom"), 4, Atom("nil"))  # the tail value
    # the missing else path falls through: the false clause is just nil
    assert body[0][3][1][4] == [(Atom("atom"), 2, Atom("nil"))]

    body = _clause_body("def f(c):\n    if c:\n        1\n")
    case = body[0]
    assert case[0] == Atom("case")
    assert case[3][1][4] == [(Atom("atom"), 2, Atom("nil"))]


@needs_erl
def test_branching_semantics_and_crash():
    tmp = pathlib.Path(tempfile.mkdtemp())
    src = tmp / "src"
    src.mkdir()
    (src / "branch.eel").write_text(
        "def iflike(c, a, b):\n    if c:\n        value = a\n    else:\n        value = b\n    value\n"
        "def mc(v, x, y):\n    match v:\n        case 1:\n            value = x\n        case 2:\n            value = x\n        case _:\n            value = y\n    value\n"
        "def guarded(v):\n    match v:\n        case n if n > 0:\n            value = n\n        case _:\n            value = 0\n    value\n"
        "def orp(v, x):\n    match v:\n        case 1 | 2:\n            value = x\n        case _:\n            value = 0\n    value\n"
        "def cap(v):\n    match v:\n        case n:\n            value = n\n        case _:\n            value = 0\n    value\n"
        "def crashy(v):\n    match v:\n        case 1:\n            value = 'ok'\n        case 2:\n            value = 'no'\n    value\n"
    )
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    expr = (
        'io:format("~p ~p ~p ~p ~p ~p ~p ~p~n", [branch:iflike(true,10,20), '
        'branch:iflike(false,10,20), branch:mc(1,5,9), branch:mc(3,5,9), '
        'branch:guarded(5), branch:guarded(-5), branch:orp(2,7), branch:cap(42)]), halt().'
    )
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval", expr],
        capture_output=True, text=True, check=True,
    )
    assert out.stdout.strip() == "10 20 5 9 5 0 7 42"

    crash = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval",
         'io:format("~p~n", [branch:crashy(3)]), halt().'],
        capture_output=True, text=True,
    )
    assert crash.returncode != 0
    assert "case_clause" in crash.stderr


def test_error_message_has_file_and_line():
    from eel.errors import EelError
    try:
        compile_source("def f():\n    for x in [1]:\n        x\n", "src/m.eel", "m")
    except EelError as e:
        assert str(e).startswith("src/m.eel:2:")
        return
    assert False, "expected EelError"


def test_cli_error_exit_code():
    tmp = pathlib.Path(tempfile.mkdtemp())
    src = tmp / "src"
    src.mkdir()
    (src / "bad.eel").write_text("def f():\n    for x in [1]:\n        x\n")
    r = cli_build(tmp, check=False)
    assert r.returncode == 1
    # the source path relative to the project, in the platform's own spelling
    assert r.stderr.startswith(f"eel: {pathlib.Path('src') / 'bad.eel'}:2:")
    assert "Traceback" not in r.stderr


_SRC_TAG = "def make():\n    (Ok, 1, 2)\ndef total(v):\n    match v:\n        case (Ok, a, b):\n            r = a + b\n        case _:\n            r = 0\n    r\n"


@needs_erl
def test_tagged_tuple_semantics_in_erl():
    tmp = pathlib.Path(tempfile.mkdtemp())
    src = tmp / "src"
    src.mkdir()
    (src / "m.eel").write_text(_SRC_TAG)
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval",
         'io:format("~p ~p~n", [m:make(), m:total(m:make())]), halt().'],
        capture_output=True, text=True, check=True,
    )
    assert out.stdout.strip() == "{ok,1,2} 3"


def _expr_form(source: str):
    return _clause_body(source)[0]


# --- stage 6: lambdas and comprehensions ---


def test_lambda_form():
    body = _expr_form("def f():\n    lambda x: x + 1\n")
    assert body[0] == Atom("fun")
    clause = body[2][1][0]
    assert clause[2] == [(Atom("var"), 2, Atom("X"))]
    assert _remote(clause[4][0]) == ("eel_rt", "add")  # `+` goes through the runtime


def test_lambda_two_params():
    body = _expr_form("def f():\n    lambda x, y: x + y\n")
    clause = body[2][1][0]
    assert len(clause[2]) == 2


def test_call_bound_lambda():
    body = _clause_body("def f():\n    g = lambda x: x + 1\n    g(2)\n")
    call = body[1]
    assert call[2] == (Atom("var"), 3, Atom("G"))  # a variable call, not an atom call


def test_listcomp_basic():
    body = _expr_form("def f(l):\n    [x for x in l]\n")
    assert body[0] == Atom("lc")
    gen = body[3][0]
    assert gen[0] == Atom("generate")
    assert gen[2] == (Atom("var"), 2, Atom("X"))
    assert _remote(gen[3]) == ("eel_rt", "iter")


def test_listcomp_expr():
    body = _expr_form("def f(l):\n    [x * 2 for x in l]\n")
    assert body[2][2] == Atom("*")  # the element is x * 2


def test_listcomp_filter():
    body = _expr_form("def f(l):\n    [x for x in l if x > 0]\n")
    # a comparison in a filter goes through the runtime (Python's mixed-type crash)
    assert _remote(body[3][1]) == ("eel_rt", "gt")


def test_listcomp_two_filters():
    body = _expr_form("def f(l, c1, c2):\n    [x for x in l if c1 if c2]\n")
    assert len(body[3]) == 3  # generate + 2 filters


def test_listcomp_nested():
    body = _expr_form("def f(l, m):\n    [x + y for x in l for y in m]\n")
    assert [q[0] for q in body[3]] == [Atom("generate"), Atom("generate")]


def test_listcomp_pattern_target():
    body = _expr_form("def f(pairs):\n    [a for (a, b) in pairs]\n")
    gen = body[3][0]
    assert gen[2][0] == Atom("tuple")  # the pattern is {A, B}


def test_dictcomp_keys():
    forms = compile_source("def f(m):\n    {k: 1 for k in m}\n", "src/m.eel", "m")
    fn = [f for f in forms if f[0] == Atom("function")][0]
    body = fn[4][0][4][0]
    assert body[0] == Atom("mc")
    gen = body[3][0]
    assert _remote(gen[3]) == ("eel_rt", "iter")
    assert not any(f[2] == Atom("iter") for f in forms if f[0] == Atom("function"))


def test_dictcomp_items():
    body = _expr_form("def f(m):\n    {k: v for k, v in m.items()}\n")
    assert body[0] == Atom("mc")
    gen = body[3][0]
    assert gen[0] == Atom("m_generate")
    assert gen[2][0] == Atom("map_field_exact")


def test_dictcomp_pairs_list():
    body = _expr_form("def f(pairs):\n    {k: v for k, v in pairs}\n")
    gen = body[3][0]
    assert gen[0] == Atom("generate")
    assert gen[2][0] == Atom("tuple")  # {K, V} <- eel_iter(Pairs)


def test_items_expression():
    body = _clause_body("def f(m):\n    p = m.items()\n")
    call = body[0][3]
    assert call[2] == (Atom("remote"), 2, (Atom("atom"), 2, Atom("maps")), (Atom("atom"), 2, Atom("to_list")))


def test_setcomp_and_genexpr_errors():
    import pytest
    from eel.errors import EelError
    for source in [
        "def f(l):\n    {x for x in l}\n",
        "def f(l):\n    (x for x in l)\n",
    ]:
        with pytest.raises(EelError):
            compile_source(source, "src/m.eel", "m")


@needs_erl
def test_comprehension_semantics_in_erl():
    tmp = pathlib.Path(tempfile.mkdtemp())
    src = tmp / "src"
    src.mkdir()
    (src / "comp.eel").write_text(
        "def lc(l):\n    [x * 2 for x in l]\n"
        "def lcf(l):\n    [x for x in l if x > 1]\n"
        "def dc(m):\n    {k: 1 for k in m}\n"
        "def dci(m):\n    {k: v for k, v in m.items()}\n"
        "def nested(l, m):\n    [x + y for x in l for y in m]\n"
        "def pat(pairs):\n    [a for (a, b) in pairs]\n"
        "def lam(y):\n    f = lambda x: x + y\n    f(1)\n"
    )
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    expr = (
        'io:format("~p ~p ~p ~p ~p ~p ~p ~p~n", [comp:lc([1,2,3]), comp:lcf([1,2,3]), '
        'maps:get(a, comp:dc(#{a => 1, b => 2})), maps:get(b, comp:dc(#{a => 1, b => 2})), '
        'maps:get(a, comp:dci(#{a => 9})), comp:nested([1,2],[10,20]), '
        'comp:pat([{1,2},{3,4}]), comp:lam(10)]), halt().'
    )
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval", expr],
        capture_output=True, text=True, check=True,
    )
    assert out.stdout.strip() == "[2,4,6] [2,3] 1 1 9 [11,21,12,22] [1,3] 11"


@needs_erl
def test_filter_non_bool_skips():
    tmp = pathlib.Path(tempfile.mkdtemp())
    src = tmp / "src"
    src.mkdir()
    (src / "f.eel").write_text("def f(l):\n    [x for x in l if 1]\n")
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval", 'io:format("~p~n",[f:f([1,2])]), halt().'],
        capture_output=True, text=True, check=True,
    )
    assert out.stdout.strip() == "[1,2]"  # a constant 1 is truthy in Python


def test_import_remote_form():
    call = _expr_form("from a.b.c import f\ndef g():\n    f(1)\n")
    assert call[0] == Atom("call")
    assert call[2] == (Atom("remote"), 3, (Atom("atom"), 0, Atom("a@b@c")), (Atom("atom"), 0, Atom("f")))
    assert call[3] == [(Atom("integer"), 3, 1)]


def test_import_multiple_and_as():
    src = "from a.b import f, g as h\ndef x():\n    f()\ndef y():\n    h()\n"
    forms = compile_source(src, "src/m.eel", "m")
    fns = {f[2]: f for f in forms if f[0] == Atom("function")}
    fx = fns[Atom("x")][4][0][4][0]
    hy = fns[Atom("y")][4][0][4][0]
    assert fx[2] == (Atom("remote"), 3, (Atom("atom"), 0, Atom("a@b")), (Atom("atom"), 0, Atom("f")))
    assert hy[2] == (Atom("remote"), 5, (Atom("atom"), 0, Atom("a@b")), (Atom("atom"), 0, Atom("g")))


def test_import_errors():
    import pytest
    from eel.errors import EelError
    for source in [
        "from a.b import *\ndef f():\n    1\n",
        "from .a import b\ndef f():\n    1\n",
    ]:
        with pytest.raises(EelError):
            compile_source(source, "src/m.eel", "m")


@needs_erl
def test_nested_module_build():
    tmp = pathlib.Path(tempfile.mkdtemp())
    src = tmp / "src"
    (src / "a" / "b").mkdir(parents=True)
    (src / "a" / "b" / "c.eel").write_text("def f():\n    42\n")
    (src / "main.eel").write_text("from a.b.c import f\ndef g():\n    f()\n")
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    assert (ebin / "a@b@c.beam").exists()
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval", 'io:format("~p~n",[main:g()]), halt().'],
        capture_output=True, text=True, check=True,
    )
    assert out.stdout.strip() == "42"


# --- regressions for fixed bugs ---


def test_term_float_format():
    from eel.term import term_to_erlang
    assert term_to_erlang(1e-5) == "1.0e-5"
    assert term_to_erlang(1e20) == "1.0e20"
    assert term_to_erlang(1.5) == "1.5"
    assert term_to_erlang(3.0) == "3.0"


def test_term_string_escaping():
    from eel.term import term_to_erlang
    assert term_to_erlang("a\rb") == '"a\\rb"'
    assert term_to_erlang("a\x00b") == '"a\\x{0}b"'


@needs_erl
def test_float_scientific_in_erl():
    tmp = pathlib.Path(tempfile.mkdtemp())
    src = tmp / "src"
    src.mkdir()
    (src / "f.eel").write_text("def f():\n    1e-5\ndef g():\n    1e10\n")
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval",
         'io:format("~p ~p~n", [f:f(), f:g()]), halt().'],
        capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "1.0e-5 1.0e10"


@needs_erl
def test_nonascii_string_in_erl():
    tmp = pathlib.Path(tempfile.mkdtemp())
    src = tmp / "src"
    src.mkdir()
    (src / "s.eel").write_text('def f():\n    "привет"\n')
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval",
         'io:format("~p~n", [s:f() =:= <<"привет"/utf8>>]), halt().'],
        capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "true"


def test_items_nonname_receiver():
    body = _expr_form("def f(g):\n    {k: v for k, v in g().items()}\n")
    gen = body[3][0]
    assert gen[0] == Atom("generate")          # not m_generate
    assert gen[2][0] == Atom("tuple")          # {K, V}
    assert _remote(gen[3]) == ("eel_rt", "iter")


def test_bare_tuple_pattern():
    body = _clause_body(
        "def f(v):\n    match v:\n        case 1, 2:\n            r = 1\n        case _:\n            r = 0\n    r\n")
    pat = body[0][3][3][0][2][0]
    assert pat[0] == Atom("tuple")             # not cons


def test_constructor_arity_gone():
    import pytest
    from eel.errors import EelError
    with pytest.raises(EelError, match="take no arguments"):
        compile_source("def f():\n    T(1, 2)\n", "src/m.eel", "m")


def test_duplicate_class_error_gone():
    import pytest
    from eel.errors import EelError
    with pytest.raises(EelError, match="classes are not supported"):
        compile_source(
            "class T(AtomPrefixed):\n    x: int\nclass T(AtomPrefixed):\n    y: int\n",
            "src/m.eel", "m")


def test_no_temp_variables():
    # % and // no longer build an inline begin…end with temporary `_eel@N`
    body = _expr_form("def m(_value, y):\n    _value % y\n")
    assert body[0] == Atom("call")
    assert body[2] == (Atom("remote"), 2,
                       (Atom("atom"), 2, Atom("eel_rt")), (Atom("atom"), 2, Atom("mod")))
    assert body[3][0] == (Atom("var"), 2, Atom("_value"))


@needs_erl
def test_build_default_dir_and_app_file():
    import os
    tmp = pathlib.Path(tempfile.mkdtemp())
    src = tmp / "src"
    src.mkdir()
    (src / "hello.eel").write_text('def hello():\n    "hi"\n')
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    subprocess.run([sys.executable, "-m", "eel", "build", *BUILD_FLAGS],
                   cwd=tmp, env=env, check=True, capture_output=True)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    assert (ebin / "hello.beam").exists()
    assert (ebin / f"{tmp.name}.app").exists()


@needs_erl
def test_listcomp_over_dict_keys():
    tmp = pathlib.Path(tempfile.mkdtemp())
    src = tmp / "src"
    src.mkdir()
    (src / "lc.eel").write_text("def f(m):\n    [k for k in m]\n")
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval",
         'io:format("~p~n", [lc:f(#{a => 1})]), halt().'],
        capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[a]"


def test_builtin_ok_error_gone():
    import pytest
    from eel.errors import EelError
    # capitalized names are atoms and take no arguments
    with pytest.raises(EelError, match="take no arguments"):
        compile_source("def f():\n    Ok(1)\n", "src/m.eel", "m")


def test_rewrite_dict_targets():
    from eel.frontend import rewrite_dict_targets
    assert rewrite_dict_targets("{\"k\": x} = f(1)\n") == "__eel_match__({\"k\": x}, f(1))\n"
    assert rewrite_dict_targets("x = 1\n") == "x = 1\n"
    assert rewrite_dict_targets("a, b = (1, 2)\n") == "a, b = (1, 2)\n"
    assert rewrite_dict_targets("f(x)\n") == "f(x)\n"
    assert rewrite_dict_targets("x = {'a': 1}\n") == "x = {'a': 1}\n"
    assert rewrite_dict_targets("x == {'a': 1}\n") == "x == {'a': 1}\n"


def test_pattern_assign_tagged_tuple():
    body = _clause_body("def f(v):\n    (Ok, x) = v\n    x\n")
    assert body[0][0] == Atom("match")
    assert body[0][2] == (
        Atom("tuple"), 2,
        [(Atom("atom"), 2, Atom("ok")), (Atom("var"), 2, Atom("X"))],
    )
    assert body[1] == (Atom("var"), 3, Atom("X"))


@needs_erl
def test_arity_overloading_in_module():
    tmp = pathlib.Path(tempfile.mkdtemp())
    src = tmp / "src"
    src.mkdir()
    (src / "fib.eel").write_text(
        "def fib(n):\n    fib(n, 0, 1)\n\n"
        "def fib(n, current, next):\n    match n:\n        case 0:\n            ret = current\n"
        "        case _ if n > 0:\n            ret = fib(n - 1, next, current + next)\n    ret\n"
    )
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval",
         'io:format("~p ~p~n", [fib:fib(10), fib:fib(10, 0, 1)]), halt().'],
        capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "55 55"


def test_duplicate_same_arity_rejected():
    import pytest
    from eel.errors import EelError
    with pytest.raises(EelError):
        compile_source("def f(x):\n    x\ndef f(y):\n    y\n", "src/m.eel", "m")


def test_tail_if_returns_value():
    body = _clause_body("def f(c):\n    if c:\n        1\n    else:\n        2\n")
    assert len(body) == 1 and body[0][0] == Atom("case")
    assert _remote(body[0][2]) == ("eel_rt", "truthy")  # the condition checks truthiness


def test_tail_match_returns_value():
    body = _clause_body(
        "def f(v):\n    match v:\n        case 1:\n            'one'\n        case _:\n            'other'\n")
    assert len(body) == 1 and body[0][0] == Atom("case")
    assert len(body[0][3]) == 2


def test_tail_case_with_assignments_is_the_value():
    # in tail position the case itself is the value — no join, no match wrapper
    body = _clause_body("def f(c):\n    if c:\n        v = 1\n    else:\n        v = 2\n")
    assert len(body) == 1 and body[0][0] == Atom("case")
    assert body[0][3][0][4][-1] == (Atom("match"), 3, (Atom("var"), 3, Atom("V")), (Atom("integer"), 3, 1))


@needs_erl
def test_tail_case_semantics_in_erl():
    tmp = pathlib.Path(tempfile.mkdtemp())
    src = tmp / "src"
    src.mkdir()
    (src / "t.eel").write_text(
        "def pick(c):\n    if c:\n        'yes'\n    else:\n        'no'\n"
        "def num(v):\n    match v:\n        case 1:\n            10\n        case _:\n            20\n"
    )
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval",
         'io:format("~p ~p ~p~n", [t:pick(true), t:pick(false), t:num(1)]), halt().'],
        capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "<<\"yes\">> <<\"no\">> 10"


@needs_erl
def test_float_mod_and_floordiv():
    tmp = pathlib.Path(tempfile.mkdtemp())
    src = tmp / "src"
    src.mkdir()
    (src / "f.eel").write_text(
        "def m(a, b):\n    a % b\ndef d(a, b):\n    a // b\n")
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval",
         'io:format("~p ~p ~p ~p~n", [f:m(7.5, 2), f:m(-7.5, 2), f:d(7.5, 2), f:d(-7.5, 2)]), halt().'],
        capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "1.5 0.5 3.0 -4.0"


def test_source_chars_recovers_brackets():
    from eel.frontend import _SourceChars

    src = "def f(v):\n    match v:\n        case [a]:\n            r = 1\n        case (a,):\n            r = 2\n        case _:\n            r = 0\n    r\n"
    chars = _SourceChars(src)
    assert chars.get((3, 13)) == "["
    assert chars.get((5, 13)) == "("


def test_params_must_be_lowercase():
    import pytest
    from eel.errors import EelError
    with pytest.raises(EelError, match="capitalized"):
        compile_source("def f(N, n):\n    (N, n)\n", "src/m.eel", "m")


@needs_erl
def test_decorators_in_module():
    from eel.term import term_to_erlang
    src = ("def twice(fn):\n    lambda x: fn(fn(x))\n\n"
           "@twice\ndef inc(x):\n    x + 1\n")
    forms = compile_source(src, "src/m.eel", "m")
    names = [f[2] for f in forms if f[0] == "function"]
    assert "inc@impl" in names and "inc" in names and "eel_on_load" in names
    wrapper = next(f for f in forms if f[0] == "function" and f[2] == "inc")
    text = term_to_erlang(wrapper)
    assert "persistent_term" in text and "twice" not in text  # applied once, not at the call site

    tmp = pathlib.Path(tempfile.mkdtemp())
    (tmp / "src").mkdir()
    (tmp / "src" / "m.eel").write_text(src)
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval",
         'io:format("~p~n", [m:inc(5)]), halt().'],
        capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "7"


@needs_erl
def test_decorator_chain_and_recursion_in_module():
    tmp = pathlib.Path(tempfile.mkdtemp())
    (tmp / "src").mkdir()
    (tmp / "src" / "r.eel").write_text(
        "def plus1(fn):\n    lambda x: fn(x) + 1\n\n"
        "@plus1\ndef r(n):\n    if n > 0:\n        r(n - 1)\n    else:\n        0\n\n"
        "@plus1\n@plus1\ndef z(x):\n    x\n")
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval",
         'io:format("~p ~p~n", [r:r(3), r:z(1)]), halt().'],
        capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "4 3"


def test_decorator_errors():
    import pytest
    from eel.errors import EelError
    for src in [
        "@(lambda f: f)\ndef g():\n    1\n",              # not a name/module/call
        "@dec\nclass T(AtomPrefixed):\n    x: int\n",  # a class
    ]:
        with pytest.raises(EelError):
            compile_source(src, "src/m.eel", "m")


@needs_erl
def test_decorator_from_another_module():
    tmp = pathlib.Path(tempfile.mkdtemp())
    src = tmp / "src"
    src.mkdir()
    (src / "a.eel").write_text("def dec(f):\n    lambda x: f(x) + 1\n")
    (src / "b.eel").write_text("from a import dec\n\n@dec\ndef g(x):\n    x * 2\n")
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval", 'io:format("~p~n", [b:g(1)]), halt().'],
        capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "3"


@needs_erl
def test_remote_decorator_without_import():
    tmp = pathlib.Path(tempfile.mkdtemp())
    src = tmp / "src"
    src.mkdir()
    (src / "a.eel").write_text("def dec(f):\n    lambda x: f(x) + 1\n")
    (src / "zz.eel").write_text("@a.dec\ndef h(x):\n    x * 3\n")
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval", 'io:format("~p~n", [zz:h(1)]), halt().'],
        capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "4"


def test_decorator_must_be_arity_one():
    import pytest
    from eel.errors import EelError
    for src in [
        "def add(a, b):\n    a + b\n\n@add\ndef g(x):\n    x\n",  # arity 2
        "@nope\ndef g(x):\n    x\n",                              # does not exist
    ]:
        with pytest.raises(EelError, match="decorator"):
            compile_source(src, "src/m.eel", "m")


@needs_erl
def test_in_is_strict():
    """`in` compares strictly (=:= / maps:is_key) — a deliberate deviation from Python
    (specs/goal-and-requirements.md, deviation 11)."""
    tmp = pathlib.Path(tempfile.mkdtemp())
    src = tmp / "src"
    src.mkdir()
    (src / "m.eel").write_text(
        "def f():\n"
        "    (1.0 in [1], 1 in [1.0], 1 in (1.0,), 1 in {1.0: 'a'}, 1 in {1: 'a'}, 'ab' in 'xaby')\n"
    )
    cli_build(tmp)
    ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval", 'io:format("~p~n", [m:f()]), halt().'],
        capture_output=True, text=True, check=True,
    )
    assert out.stdout.strip() == "{false,false,false,false,true,true}"
