"""try/except/else/finally: error kinds, handler order, paths and cleanup."""

from __future__ import annotations

import ast

import pytest

from eel.cell import cell_defs
from eel.compiler import compile_source
from eel.errors import EelError
from eel.notebook import scan_declarations
from platform_support import eval_module, needs_erl, run_module


@needs_erl
def test_handlers_select_error_kinds_and_expose_the_reason():
    src = """
def bare():
    try:
        1 / 0
    except:
        "caught"

def typed():
    try:
        [1, 2][5]
    except BadIndex as e:
        e

def alternatives():
    try:
        [1][3]
    except (Badarith, BadIndex) as e:
        e

def or_alternatives():
    try:
        {"a": 1}["b"]
    except Badarith | Badkey as e:
        e

def catch_all():
    try:
        {}["missing"]
    except Error as e:
        e

def joined(flag):
    try:
        if flag:
            1 / 0
        x = 1
    except Badarith:
        x = 2
    x

def alias_both():
    try:
        e = 1
        [1][2]
    except BadIndex as e:
        e
    e

def same_name_in_both_branches():
    try:
        x = 1
        1 / 0
    except Badarith:
        x = 2
    "done"
"""
    assert run_module(src, [
        "m:bare()", "m:typed()", "m:alternatives()", "m:or_alternatives()",
        "m:catch_all()", "m:joined(false)", "m:joined(true)",
        "m:alias_both()", "m:same_name_in_both_branches()",
    ]) == [
        '<<"caught">>', "{bad_index,5}", "{bad_index,3}",
        '{badkey,<<"b">>}', '{badkey,<<"missing">>}', "1", "2",
        "{bad_index,2}", '<<"done">>',
    ]


@needs_erl
def test_camel_case_error_kind_aliases_are_resolved():
    src = """
def slash():
    try:
        1 / 0
    except BadArith:
        "caught"

def missing():
    try:
        [1].index(9)
    except Notfound as e:
        e
"""
    assert run_module(src, ["m:slash()", "m:missing()"]) == [
        '<<"caught">>', "{not_found,9}",
    ]


@needs_erl
def test_handlers_are_checked_in_order_and_unmatched_errors_escape():
    src = """
def ordered():
    try:
        [1][2]
    except Badarith:
        "arithmetic"
    except BadIndex:
        "index"
    except Error:
        "error"

def falls_through():
    try:
        [1][2]
    except Badarith:
        "arithmetic"
    except Error as e:
        e

def unmatched():
    try:
        1 / 0
    except BadIndex:
        "index"
"""
    assert run_module(src, ["m:ordered()", "m:falls_through()"]) == [
        '<<"index">>', "{bad_index,2}",
    ]
    code, _out, err = eval_module(src, ["m:unmatched()"])
    assert code != 0 and "badarith" in err


@needs_erl
def test_else_runs_only_after_normal_completion_and_is_not_handled_by_the_same_try():
    src = """
def branch(flag):
    try:
        print("try")
        if flag:
            1 / 0
        a = 1
    except Badarith:
        print("handler")
        a = 2
    else:
        print("else")
        a + 10

def else_error():
    try:
        try:
            1
        except:
            "inner"
        else:
            1 / 0
    except Badarith as e:
        e

def full(flag):
    try:
        print("try")
        if flag:
            1 / 0
        a = 1
    except Badarith:
        print("except")
        a = 2
    else:
        print("else")
        a + 10
    finally:
        print("finally")
"""
    assert run_module(src, ["m:branch(false)"]) == ["try", "else", "11"]
    assert run_module(src, ["m:branch(true)"]) == ["try", "handler", "2"]
    assert run_module(src, ["m:else_error()"]) == ["badarith"]
    assert run_module(src, ["m:full(false)"]) == ["try", "else", "finally", "11"]
    assert run_module(src, ["m:full(true)"]) == ["try", "except", "finally", "2"]


@needs_erl
def test_finally_runs_on_every_exit_and_preserves_the_result():
    src = """
def normal():
    try:
        print("try")
        5
    finally:
        print("finally")

def handled():
    try:
        try:
            print("try")
            1 / 0
        except Badarith:
            print("handler")
            "handled"
        finally:
            print("finally")
    except:
        "wrong"

def binds():
    try:
        1 / 0
    except Badarith:
        "caught"
    finally:
        z = 42
    z

def ignored():
    try:
        7
    finally:
        99

def together(flag):
    try:
        if flag:
            1 / 0
        x = 1
    except Badarith:
        x = 2
    finally:
        z = 3
    (x, z)

def conditional_finally(c):
    try:
        1
    finally:
        if c:
            y = 2
        else:
            y = 3
    y

def unmasked():
    try:
        try:
            1
        finally:
            1 / 0
    except Badarith as e:
        e
"""
    assert run_module(src, ["m:normal()"]) == ["try", "finally", "5"]
    assert run_module(src, ["m:handled()"]) == [
        "try", "handler", "finally", '<<"handled">>',
    ]
    assert run_module(src, ["m:binds()", "m:ignored()", "m:unmasked()"]) == [
        "42", "7", "badarith",
    ]
    assert run_module(src, [
        "m:together(false)", "m:together(true)", "m:conditional_finally(false)",
        "m:conditional_finally(true)",
    ]) == ["{1,3}", "{2,3}", "3", "2"]


@needs_erl
def test_unhandled_errors_are_reraised_after_finally():
    src = """
def unhandled():
    try:
        print("try")
        1 / 0
    finally:
        print("finally")

def handler_error():
    try:
        try:
            1 / 0
        except Badarith:
            d = {}
            d["x"]
    except Error as e:
        e
"""
    code, out, err = eval_module(src, ["m:unhandled()"])
    assert code != 0
    assert out.splitlines() == ["try", "finally"]
    assert "badarith" in err
    assert run_module(src, ["m:handler_error()"]) == ['{badkey,<<"x">>}']


@needs_erl
def test_except_and_error_do_not_catch_exit_or_throw_but_finally_runs():
    exiting = """
def exiting():
    try:
        exit(Oops)
    except:
        print("handler")
    finally:
        print("finally")
"""
    code, out, err = eval_module(exiting, ["m:exiting()"])
    assert code != 0
    assert out.splitlines() == ["finally"]
    assert "oops" in err.lower()

    throwing = """
from Erlang import throw

def throwing():
    try:
        throw(Oops)
    except Error:
        print("handler")
    finally:
        print("finally")
"""
    code, out, err = eval_module(throwing, ["m:throwing()"])
    assert code != 0
    assert out.splitlines() == ["finally"]
    assert "oops" in err.lower()


def test_try_scope_rules_are_checked_at_compile_time():
    cases = [
        (
            "def f():\n    try:\n        x = 1\n    except:\n        x\n",
            "name 'x' is not defined",
        ),
        (
            "def f(c):\n    try:\n        if c:\n            x = 1\n"
            "    except:\n        pass\n    x\n",
            "unsafe variable 'x'",
        ),
        (
            "def f():\n    try:\n        1\n    except Badarith as e:\n"
            "        e\n    e\n",
            "unsafe variable 'e'",
        ),
        (
            "def f():\n    try:\n        a = 1\n    except:\n        a = 2\n"
            "    else:\n        b = 3\n    b\n",
            "unsafe variable 'b'",
        ),
        (
            "def f():\n    try:\n        x = 1\n    finally:\n        x\n",
            "unsafe variable 'x'",
        ),
        (
            "def f():\n    try:\n        x = 1\n    finally:\n        x = 2\n    x\n",
            "unsafe variable 'x'",
        ),
        (
            "def f():\n    try:\n        x = 1\n    except:\n        x = 2\n"
            "    finally:\n        x = 3\n    x\n",
            "unsafe variable 'x'",
        ),
        (
            "def f():\n    try:\n        return 1\n    except:\n        return 2\n"
            "    else:\n        3\n",
            "return is allowed only in tail position",
        ),
        (
            "def f():\n    try:\n        1\n    finally:\n        return 2\n",
            "return is allowed only in tail position",
        ),
    ]
    for source, message in cases:
        with pytest.raises(EelError, match=message):
            compile_source(source, "src/m.eel", "m")


@needs_erl
def test_try_can_be_in_tail_position_with_return():
    src = """
def tail_return(flag):
    try:
        if flag:
            return 1
        else:
            return 2
    except:
        return 3

def handler_tail():
    try:
        1 / 0
    except Badarith:
        return 5
"""
    assert run_module(src, [
        "m:tail_return(false)", "m:tail_return(true)", "m:handler_tail()",
    ]) == ["2", "1", "5"]


@needs_erl
def test_local_function_arity_survives_try_and_if():
    src = """
def through_try(c):
    try:
        if c:
            1 / 0
        def h(x):
            x + 1
    except Badarith:
        def h(x):
            x + 2
    g = h / 1
    g(10)

def through_if(c):
    if c:
        def h(x):
            x + 1
    else:
        def h(x):
            x + 2
    g = h / 1
    g(10)
"""
    assert run_module(src, [
        "m:through_try(false)", "m:through_try(true)",
        "m:through_if(true)", "m:through_if(false)",
    ]) == ["11", "12", "11", "12"]


@needs_erl
def test_finally_is_skipped_when_the_process_is_killed():
    src = """
def child(parent):
    try:
        send(parent, Ready)
        sleep(2000)
    finally:
        send(parent, Finally)

def killed():
    me = self()
    p = spawn(lambda: child(me))
    match receive():
        case Ready:
            p.kill()
            match receive():
                case Finally:
                    "ran"
                case Timeout(200):
                    "skipped"
        case Timeout(500):
            "no-ready"
"""
    assert run_module(src, ["m:killed()"]) == ['<<"skipped">>']


def test_except_clause_selectors_aliases_and_except_star_are_validated():
    bad_selectors = [
        "def f():\n    try:\n        1\n    except x:\n        2\n",
        "def f():\n    try:\n        1\n    except 1:\n        2\n",
        "def f():\n    try:\n        1\n    except ():\n        2\n",
        "def f():\n    try:\n        1\n    except _:\n        2\n",
    ]
    for source in bad_selectors:
        with pytest.raises(EelError, match="except expects an error kind atom"):
            compile_source(source, "src/m.eel", "m")
    with pytest.raises(EelError, match="bare except must be last"):
        compile_source(
            "def f():\n    try:\n        1\n    except:\n        2\n"
            "    except Badarith:\n        3\n",
            "src/m.eel", "m",
        )
    with pytest.raises(EelError, match="except\\* is not supported"):
        compile_source(
            "def f():\n    try:\n        1\n    except* Badarith:\n        2\n",
            "src/m.eel", "m",
        )
    with pytest.raises(EelError, match="exception alias is lowercase"):
        compile_source(
            "def f():\n    try:\n        1\n    except Badarith as E:\n        2\n",
            "src/m.eel", "m",
        )
    with pytest.raises(EelError, match="unknown error kind"):
        compile_source(
            "def f():\n    try:\n        1\n    except Oops:\n        2\n",
            "src/m.eel", "m",
        )
    # Parentheses do not turn the atom kind into a variable.
    compile_source(
        "def f():\n    try:\n        1\n    except (Badarith, Error):\n        2\n",
        "src/m.eel", "m",
    )


def test_declaration_scan_and_cell_defs_understand_try():
    assert scan_declarations(
        "try:\n    x = 1\nexcept:\n    x = 2"
    ).names == frozenset({"x"})
    assert scan_declarations(
        "try:\n    x = 1\nexcept Badarith as e:\n    x = 2"
    ).names == frozenset({"x"})
    assert scan_declarations(
        "try:\n    x = 1\nfinally:\n    z = 3"
    ).names == frozenset({"x", "z"})
    assert scan_declarations(
        "try:\n    x = 1\nexcept:\n    y = 2"
    ).names == frozenset()
    assert scan_declarations(
        "try:\n    x = 1\nexcept:\n    x = 2\nelse:\n    y = 3"
    ).names == frozenset({"x"})
    assert scan_declarations(
        "x = 1\ntry:\n    y = 2\nexcept:\n    pass"
    ).names == frozenset({"x"})

    tree = ast.parse(
        "try:\n    def inner():\n        pass\n"
        "except:\n    def fallback():\n        pass\n"
    )
    defs = cell_defs(tree.body)
    assert [(name, top_level) for name, _line, _arity, top_level in defs] == [
        ("inner", False), ("fallback", False),
    ]


@needs_erl
def test_try_exports_values_from_notebook_cells(tmp_path):
    from notebook_support import Notebook, run_cell, run_ok

    nb = Notebook(
        tmp_path / "try.ipynb",
        [("cell", "try:\n    x = 1 / 0\nexcept Badarith:\n    x = 7\nx")],
    )
    runner = nb.runner()
    try:
        run_ok(runner, nb, "cell", "7")
        nb.put("next", "try:\n    y = x + 1\nfinally:\n    z = 2\n(y, z)")
        run_ok(runner, nb, "next", "(8, 2)")
    finally:
        runner.close()
