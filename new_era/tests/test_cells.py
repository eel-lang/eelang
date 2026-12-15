"""Notebook cells through the real `Runner` (new era).

A cell is a function of the session names it mentions; only names bound on every path are
exported, assignments to an existing name are matches, and a top-level def in a later
cell replaces the earlier binding.
"""

from __future__ import annotations

import pytest

from platform_support import needs_erl

pytestmark = needs_erl


@pytest.fixture
def runner():
    from eel.kernel import Runner

    r = Runner()
    try:
        yield r
    finally:
        r.close()


def _cells(runner, *cells: str) -> list[tuple[str, str, str]]:
    results = [runner.run(cell) for cell in cells]
    for cell, (status, _, value) in zip(cells, results):
        assert status == "ok", (cell, value)
    return results


# --- values and state -----------------------------------------------------------------------


def test_state_flows_between_cells(runner):
    assert runner.run("x = 41") == ("ok", "", "41")
    assert runner.run("x + 1") == ("ok", "", "42")
    assert runner.run("if True:\n    y = 2\nelse:\n    y = 3") == ("ok", "", "2")
    assert runner.run("y")[2] == "2"


def test_the_value_of_a_cell_is_the_value_of_its_last_statement(runner):
    assert runner.run("y = 5")[2] == "5"
    assert runner.run('{"k": z} = {"k": 7}')[2] == '#{<<"k">> => 7}'
    assert runner.run("z")[2] == "7"
    assert runner.run('print("hi")\n(Ok, 1)') == ("ok", "hi\n", "{ok,1}")


def test_an_empty_cell_and_a_pass_do_nothing(runner):
    _cells(runner, "x = 1")
    assert runner.run("") == ("ok", "", "")
    assert runner.run("   \n\n") == ("ok", "", "")
    assert runner.run("pass") == ("ok", "", "")
    assert runner.run("x")[2] == "1"


def test_a_definition_prints_nothing(runner):
    assert runner.run("def f(x):\n    x + 1") == ("ok", "", "")
    assert runner.run("f(1)")[2] == "2"


# --- no versions: assignment is a match ------------------------------------------------------


def test_reassignment_is_a_match(runner):
    assert runner.run("x = 1")[2] == "1"
    assert runner.run("x = 1")[2] == "1"
    status, printed, value = runner.run("x = 2")
    assert status == "error"
    assert "badmatch" in value
    assert runner.run("x")[2] == "1"


def test_a_branch_may_keep_the_old_value_on_the_untouched_path(runner):
    _cells(runner, "x = 5")
    assert runner.run("if False:\n    x = 1") == ("ok", "", "")
    assert runner.run("x")[2] == "5"
    assert runner.run("if True:\n    x = 5")[2] == "5"
    assert runner.run("x")[2] == "5"


# --- export only definitely-bound names -----------------------------------------------------


def test_a_trailing_branch_exports_its_binding(runner):
    assert runner.run("if True:\n    y = 1\nelse:\n    y = 2")[2] == "1"
    assert runner.run("y")[2] == "1"


def test_a_trailing_nested_branch_exports_its_binding(runner):
    _cells(runner, "a = True", "b = False")
    assert runner.run("if a:\n    if b:\n        r = 1\n    else:\n        r = 2\nelse:\n    r = 3")[2] == "2"
    assert runner.run("r")[2] == "2"


def test_a_name_bound_in_only_some_branches_is_not_exported(runner):
    assert runner.run("if True:\n    z = 1")[2] == "1"
    status, _, value = runner.run("z")
    assert status == "error"
    assert value == "eel: 1: name 'z' is not defined"
    assert runner.run("40 + 2")[2] == "42"


def test_a_maybe_bound_name_read_after_a_branch_is_refused(runner):
    _cells(runner, "c = True")
    status, _, value = runner.run("if c:\n    v = 1\nv")
    assert status == "error"
    assert value == "eel: 3: unsafe variable 'v'"
    assert runner.run("c")[2] == "true"


def test_a_match_case_binds_and_exports_on_all_paths(runner):
    result = runner.run(
        "match 2:\n    case 1:\n        r = 'one'\n    case _:\n        r = 'other'"
    )
    assert result[0] == "ok"
    assert runner.run("r")[2] == '<<"other">>'
    _cells(runner, "match (Error, 4):\n    case (Ok, n):\n        q = n\n"
                   "    case (Error, n) if n > 3:\n        q = n * 10")
    assert runner.run("q")[2] == "40"


# --- defs: top-level definitions replace earlier bindings -----------------------------------


def test_a_definition_is_kept(runner):
    assert runner.run("def twice(n):\n    n * 2") == ("ok", "", "")
    assert runner.run("twice(21)")[2] == "42"


def test_redefining_a_def_replaces_it(runner):
    _cells(runner, "def f(x):\n    x")
    assert runner.run("def f(x):\n    x + 1") == ("ok", "", "")
    assert runner.run("f(1)")[2] == "2"


def test_a_redefinition_is_used_by_the_code_after_it_in_the_same_cell(runner):
    _cells(runner, "def add(a, b):\n    a - b")
    assert runner.run("def add(a, b):\n    a + b\nadd(3, 4)") == ("ok", "", "7")


def test_a_redefinition_replaces_the_old_arity(runner):
    _cells(runner, "def f(x):\n    x")
    assert runner.run("def f(x, y):\n    x + y")[0] == "ok"
    assert runner.session.functions == {"f": 2}
    status, _, value = runner.run("f/1")
    assert status == "error"
    assert "function f/1 is not defined (nested f/2)" in value
    assert runner.run("f(1, 2)")[2] == "3"


def test_a_redefining_cell_does_not_see_the_old_value_before_the_def(runner):
    _cells(runner, "def f(x):\n    x")
    status, _, value = runner.run("f(1)\ndef f(x):\n    x + 1")
    assert status == "error"
    assert "name 'f' is not defined" in value
    assert runner.run("f(1)")[2] == "1"


def test_a_failed_cell_keeps_the_old_def(runner):
    _cells(runner, "def f(x):\n    x")
    status, _, value = runner.run("def f(x):\n    x + 1\n1 / 0")
    assert status == "error" and "eel runtime error" in value
    assert runner.run("f(1)")[2] == "1"


def test_a_def_inside_a_branch_cannot_replace_a_def(runner):
    _cells(runner, "def f(x):\n    x")
    status, _, value = runner.run("if True:\n    def f(x):\n        x + 1")
    assert status == "error"
    assert "only a top-level def can replace it" in value
    assert runner.run("f(1)")[2] == "1"


def test_two_defs_of_the_same_name_in_a_cell_are_refused(runner):
    status, _, value = runner.run("def f(x):\n    x\ndef f(y):\n    y")
    assert status == "error"
    assert "already defined in this cell" in value


def test_function_references_reach_a_function_from_an_earlier_cell(runner):
    _cells(runner, "def f(x):\n    x * 2")
    assert runner.run("h = f/1")[0] == "ok"
    assert runner.run("h(21)")[2] == "42"
    status, _, value = runner.run("f/2")
    assert status == "error"
    assert "function f/2 is not defined (nested f/1)" in value


# --- imports are compile-time aliases -------------------------------------------------------


def test_imports_are_kept_and_idempotent(runner):
    assert runner.run("from Lists import map") == ("ok", "", "")
    assert runner.run("from Lists import map") == ("ok", "", "")
    assert runner.run("map(lambda x: x + 1, [1, 2])")[2] == "[2,3]"
    status, _, value = runner.run("from Maps import map")
    assert status == "error"
    assert "duplicate import of 'map' (already from lists import map)" in value


# --- errors: the session is exactly as it was -----------------------------------------------


def test_a_runtime_error_rolls_the_cell_back(runner):
    _cells(runner, "x = 1")
    status, _, value = runner.run("y = 2\n1 / 0")
    assert status == "error" and "eel runtime error" in value
    assert runner.run("x")[2] == "1"
    assert runner.run("y")[0] == "error"
    assert runner.run("len(range(5))")[2] == "5"


def test_a_compile_error_changes_nothing(runner):
    _cells(runner, "x = 1")
    assert runner.run("x = (1")[0] == "error"
    assert runner.run("y = z")[0] == "error"
    assert runner.run("x")[2] == "1"
    assert runner.run("y")[0] == "error"


def test_a_def_below_its_use_in_the_same_cell_is_pointed_at(runner):
    status, _, value = runner.run("f(1)\ndef f(x):\n    x")
    assert status == "error"
    assert "name 'f' is not defined" in value


def test_session_names_describe_the_bindings(runner):
    _cells(runner, "a = 1", "def twice(x):\n    x * 2")
    assert runner.session.names == {"a", "twice"}
    assert runner.session.functions == {"twice": 1}
