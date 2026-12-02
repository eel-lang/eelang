"""Notebook cells through the real `Runner` (REVIEW-MASTER §1.1в, §3.2; HANDOFF §4).

A cell is the body of a function that the next cells continue: the names it reads come in
as parameters, the names it assigns go out as `{Name, Value}` pairs, and a branch that is
the last statement of the cell keeps its bindings exactly like any other. A cell that
dies at runtime leaves the session as it was.
"""

from __future__ import annotations

import pytest

from eel.term import Atom

ERL = __import__("shutil").which("erl")

pytestmark = pytest.mark.skipif(not ERL, reason="erl is not in PATH")


@pytest.fixture
def runner():
    from eel.kernel import Runner

    r = Runner()
    try:
        yield r
    finally:
        r.close()


def _cells(runner, *cells: str) -> list[tuple[str, str, str]]:
    """Run the cells in order; every one of them must come back without an error."""
    results = [runner.run(cell) for cell in cells]
    for cell, (status, _, value) in zip(cells, results):
        assert status == "ok", (cell, value)
    return results


# --- REVIEW §1.1в: a binding made in the last branch of a cell survives it ---


def test_a_trailing_branch_keeps_its_binding(runner):
    assert _cells(runner, "x = 1", "if True:\n    x = 2")[1][2] == "2"
    assert runner.run("x") == ("ok", "", "2")            # the next cell sees the new value


def test_a_trailing_elif_keeps_its_binding(runner):
    cells = ["y = 0",
             "if False:\n    y = 1\nelif True:\n    y = 2\nelse:\n    y = 3",
             "if False:\n    y = 10\nelif False:\n    y = 20\nelse:\n    y = 30"]
    assert [r[2] for r in _cells(runner, *cells)] == ["0", "2", "30"]
    assert runner.run("y")[2] == "30"


def test_a_trailing_nested_if_keeps_its_binding(runner):
    a, b = "a = True", "b = False"
    _cells(runner, a, b)
    _cells(runner, "if a:\n    if b:\n        r = 1\n    else:\n        r = 2\nelse:\n    r = 3")
    assert runner.run("r")[2] == "2"


def test_a_trailing_match_keeps_its_binding(runner):
    _cells(runner, "match 5:\n    case 1:\n        r = 'one'\n    case _:\n        r = 'other'")
    assert runner.run("r") == ("ok", "", '<<"other">>')
    _cells(runner, "match (Error, 4):\n    case (Ok, n):\n        r = n\n"
                   "    case (Error, n) if n > 3:\n        r = n * 10")
    assert runner.run("r")[2] == "40"


def test_a_name_bound_before_keeps_the_old_value_on_the_untouched_path(runner):
    _cells(runner, "x = 5", "if False:\n    x = 1")
    assert runner.run("x")[2] == "5"
    _cells(runner, "if True:\n    x = 1")
    assert runner.run("x")[2] == "1"


def test_the_value_of_a_trailing_branch_is_the_branchs_value(runner):
    assert runner.run("if True:\n    10\nelse:\n    20") == ("ok", "", "10")
    assert runner.run("if False:\n    10\nelse:\n    20") == ("ok", "", "20")
    assert runner.run("match 2:\n    case 1:\n        'one'\n    case _:\n        'other'") == (
        "ok", "", '<<"other">>')


# --- REVIEW §1.0 in a cell: reading after a branch ---


def test_a_name_read_through_an_index_after_a_branch(runner):
    _cells(runner, "xs = [1, 5]", "if True:\n    xs = [2, 7]")
    assert runner.run("xs[1]")[2] == "7"
    assert _cells(runner, "if False:\n    xs = [0, 0]", "xs[1]")[1][2] == "7"


def test_a_closure_reassigned_in_a_cell_is_the_new_one(runner):
    _cells(runner, "f = lambda n: n", "if True:\n    f = lambda n: n + 1")
    assert runner.run("f(1)")[2] == "2"


def test_an_elif_inside_a_def_in_a_cell(runner):
    _cells(runner, "def sign(n):\n    if n > 0:\n        r = 1\n"
                   "    elif n < 0:\n        r = -1\n    else:\n        r = 0\n    (r, 3)")
    assert [runner.run(f"sign({n})")[2] for n in (5, -5, 0)] == ["{1,3}", "{-1,3}", "{0,3}"]


def test_a_join_in_the_middle_of_a_cell(runner):
    _cells(runner, "c = True", "if c:\n    v = 1\nelse:\n    v = 2\nv * 10")
    assert runner.run("v")[2] == "1"


def test_a_name_assigned_in_some_branches_only_is_refused(runner):
    status, _, value = runner.run("if False:\n    w = 1")
    assert status == "error"
    assert value == "eel: 1: 'w' is assigned only in some branches and may be unbound after"
    assert runner.run("w")[0] == "error"                   # nothing was bound
    assert runner.run("40 + 2")[2] == "42"                 # the session is alive


# --- the cell protocol: what comes in, what goes out ---


def _cell_form(runner, code: str):
    forms, _ = runner.session.compile(code)
    return forms[0]


def test_a_cell_reads_only_the_names_it_uses(runner):
    _cells(runner, "a = 1", "b = 2")
    current = runner.session.scope.vars
    fun = _cell_form(runner, "a + 1")
    params = fun[2][2][1][0][2]                              # the fun's parameters
    assert params == [(Atom("var"), 1, current["a"])]
    assert fun[3] == params                                  # applied to the same versions
    assert _cell_form(runner, "7")[3] == []


def test_a_cell_hands_on_exactly_the_names_it_assigns(runner):
    _cells(runner, "a = 1", "b = 2")
    versions = dict(runner.session.scope.vars)
    _cells(runner, "a = 10")                                 # b is untouched
    assert set(runner.session.scope.vars) == {"a", "b"}
    assert runner.session.scope.vars["a"] != versions["a"]
    assert runner.session.scope.vars["b"] == versions["b"]
    _cells(runner, "c = a + b")
    assert set(runner.session.scope.vars) == {"a", "b", "c"}
    assert runner.run("c")[2] == "12"


def test_a_cell_ending_in_a_branch_hands_on_its_own_version(runner):
    """After a trailing branch every path carries its own version, so the value travels
    through a fresh temp — and the session's version of the name is the pair's name."""
    _cells(runner, "x = 1")
    before = runner.session.scope.vars["x"]
    form = _cell_form(runner, "if True:\n    x = 2")
    cell = form[2][2][1][0][4][-1]                          # {eel_cell, Value, Pairs}
    assert cell[2][0][2] == Atom("eel_cell")
    pair, rest = cell[2][2][2], cell[2][2][3]                # one pair, then the end of the list
    assert rest[0] == Atom("nil")
    assert pair[0] == Atom("tuple")
    name = pair[2][0][2]
    assert str(name).startswith("X@") and name != before
    assert str(pair[2][1][2]).startswith("_eel@x")           # the temp is not a user's name
    runner.run("if True:\n    x = 2")
    assert runner.session.scope.vars["x"] == name


# --- errors: the session is exactly as it was ---


def test_a_runtime_error_rolls_the_cell_back(runner):
    _cells(runner, "x = 1")
    status, _, value = runner.run("x = 2\n1 / 0")
    assert status == "error" and "eel runtime error" in value
    assert runner.run("x") == ("ok", "", "1")
    assert runner.run("len(range(5))")[2] == "5"             # the REPL is alive


def test_a_compile_error_changes_nothing(runner):
    _cells(runner, "x = 1")
    assert runner.run("x = (1")[0] == "error"
    assert runner.run("y = z")[0] == "error"
    assert runner.run("x")[2] == "1"
    assert runner.run("y")[0] == "error"


def test_definitions_and_imports_are_kept(runner):
    status, printed, value = runner.run("def twice(n):\n    n * 2")
    assert (status, printed, value) == ("ok", "", "")
    assert runner.run("twice(21)")[2] == "42"
    assert runner.run("from lists import reverse")[2] == ""
    assert runner.run("reverse([1, 2])")[2] == "[2,1]"
    assert runner.run("twice(1)")[2] == "2"                  # both survive later cells


def test_a_definition_below_its_use_in_the_same_cell_is_pointed_at(runner):
    status, _, value = runner.run("f(1)\ndef f(x):\n    x")
    assert status == "error" and "defined below in this cell — move it up" in value


def test_a_cell_nested_too_deeply_is_an_error_and_changes_nothing(runner):
    """A nesting of about a thousand levels exhausts the compiler's own recursion: an
    error of the cell, like any other — the session goes on."""
    _cells(runner, "x = 1")
    chain = "v = 0\n" + "".join(
        f"{'if' if i == 0 else 'elif'} x > {i}:\n    v = v + {i}\n" for i in range(1500))
    chain += "else:\n    v = 0\n"
    status, _, value = runner.run(chain)
    assert status == "error" and value == "eel: 1: the code is nested too deeply"
    assert runner.run("x")[2] == "1"


def test_an_empty_cell_and_a_pass_do_nothing(runner):
    _cells(runner, "x = 1")
    assert runner.run("") == ("ok", "", "")
    assert runner.run("pass") == ("ok", "", "")
    assert runner.run("x")[2] == "1"


def test_the_value_of_a_cell_is_the_value_of_its_last_statement(runner):
    assert runner.run("y = 5")[2] == "5"
    assert runner.run('{"k": z} = {"k": 7}')[2] == '#{<<"k">> => 7}'
    assert runner.run("z")[2] == "7"
    assert runner.run("print(z)")[1:] == ("7\n", "")


def test_lazy_operators_in_cells(runner):
    _cells(runner, "boom = lambda: 1 / 0")
    assert runner.run("1 or boom()") == ("ok", "", "1")
    assert runner.run("0 and boom()")[2] == "0"
    assert runner.run("0 or boom()")[0] == "error"
    assert runner.run("True and False or None")[2] == ""     # the operand: None, and None is not shown
