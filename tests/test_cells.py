"""Notebook cells through the real `Runner` (new era).

The runtime's successfully executed cells are the source of truth; a cell sees every
successfully executed cell regardless of position; declarations are fresh; a live
name has one owner and a new cell cannot declare a name held by another executed cell.
An owning cell may re-run at any time, whether or not it is `last`: re-executing it
replaces its record with its new `D(C)` only after success.  See `spec.md` part II.
"""

from __future__ import annotations

import json
import pathlib

import pytest

from platform_support import needs_erl
from notebook_support import Notebook, repl_has_binding, run_cell, run_ok

pytestmark = needs_erl


@pytest.fixture(autouse=True)
def _no_ambient_notebook(monkeypatch):
    monkeypatch.delenv("EEL_NOTEBOOK", raising=False)
    monkeypatch.delenv("JPY_SESSION_NAME", raising=False)


@pytest.fixture
def start_runner():
    opened = []

    def start(notebook=None):
        from eel.kernel import Runner

        if notebook is None:
            runner = Runner()
        elif hasattr(notebook, "path"):
            runner = Runner(notebook=str(notebook.path))
        else:
            runner = Runner(notebook=str(notebook))
        opened.append(runner)
        return runner

    yield start
    for runner in opened:
        runner.close()


def _notebook(tmp_path, *cells):
    name = f"nb{len(list(tmp_path.iterdir()))}.ipynb"
    return Notebook(tmp_path / name, cells)


def _error(result, *fragments):
    status, _printed, value = result
    assert status == "error", result
    for fragment in fragments:
        assert fragment in value, (fragment, value)
    return value


# --- 1. no position: the executed workspace is the whole notebook ---------------------------


def test_position_does_not_matter(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "x + 1"))
    runner = start_runner(nb)
    _error(run_cell(runner, nb, "b"), "name 'x' is not defined")
    run_ok(runner, nb, "a", "1")
    run_ok(runner, nb, "b", "2")

    nb.move("b", 0)
    run_ok(runner, nb, "b", "2")

    # a fresh kernel on the moved document also works: order is not semantic
    runner2 = start_runner(nb)
    _error(run_cell(runner2, nb, "b"), "name 'x' is not defined")
    run_ok(runner2, nb, "a", "1")
    run_ok(runner2, nb, "b", "2")


# --- 2. no automatic execution of dependencies -----------------------------------------------


def test_no_autoexecution_of_the_owner(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "x"))
    runner = start_runner(nb)
    _error(run_cell(runner, nb, "b"), "name 'x' is not defined")
    run_ok(runner, nb, "a", "1")
    run_ok(runner, nb, "b", "1")


# --- 3. unexecuted cells do not take part in ownership --------------------------------------


def test_unexecuted_declarations_do_not_conflict(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "x = 2"), ("c", "1 + 1"))
    runner = start_runner(nb)
    run_ok(runner, nb, "c", "2")
    # b is the first to declare x, so it owns the name
    run_ok(runner, nb, "b", "2")
    message = _error(run_cell(runner, nb, "a"), "name 'x'", "already defined",
                     "cell 2", "id b")
    assert "declared in" not in message


def test_first_executed_cell_owns_the_name(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "x = 2"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    _error(run_cell(runner, nb, "b"), "name 'x'", "already defined in cell 1", "id a")
    # editing the new cell to use another name works without touching a
    nb.put("b", "y = 2")
    run_ok(runner, nb, "b", "2")


def test_conflicting_imports_are_resolved_by_executing_the_owner(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "from Lists import map"),
        ("b", "from Lists import map"),
        ("c", "1 + 1"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "c", "2")
    run_ok(runner, nb, "a", "")
    _error(run_cell(runner, nb, "b"), "name 'map'", "already defined in cell 2", "id a")

    # freeing the alias means re-executing a without the import, then b again
    nb.put("a", "x = 1")
    run_ok(runner, nb, "a", "1")
    run_ok(runner, nb, "b", "")


def test_new_cell_cannot_define_a_live_function_or_variable(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "f = 1"), ("b", "def f(x):\n    x"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    _error(run_cell(runner, nb, "b"), "name 'f'", "already defined in cell 1", "id a")


def test_any_owner_cell_can_redeclare_its_names(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "x + 1"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    run_ok(runner, nb, "b", "2")  # b is now the last cell; a is not last

    nb.put("a", "x = 2")
    assert run_cell(runner, nb, "a") == ("ok", "", "2")
    assert runner.session.last == "a"
    assert runner.session.values["x"].origin == "a"
    assert runner.run_service("x") == ("ok", "", "2")
    run_ok(runner, nb, "b", "3")  # explicit re-read sees the new x

    # the last cell itself can still be edited and executed with its names
    nb.put("b", "x + 2")
    run_ok(runner, nb, "b", "4")

    # a kernel restart still starts from a clean runtime in document order
    restarted = start_runner(nb)
    run_ok(restarted, nb, "a", "2")
    run_ok(restarted, nb, "b", "4")


def test_a_new_cell_cannot_take_an_earlier_cells_name(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "y = 2"), ("c", "x = 3"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    run_ok(runner, nb, "b", "2")
    value = _error(run_cell(runner, nb, "c"),
                   "name 'x' is already defined in cell 1 (id a); "
                   "change it in that cell or use another name")
    assert "restart the kernel" not in value
    assert "the last executed cell" not in value
    assert runner.session.last == "b"
    assert runner.session.values["x"].origin == "a"


def test_a_new_cell_cannot_take_the_last_cells_name(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("c", "x = 3"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")  # a is the last cell
    message = _error(run_cell(runner, nb, "c"),
                     "name 'x' is already defined in cell 1 (id a); "
                     "change it in that cell or use another name")
    assert "restart the kernel" not in message
    assert "the last executed cell" not in message
    nb.put("a", "y = 1")
    run_ok(runner, nb, "a", "1")
    run_ok(runner, nb, "c", "3")


def test_non_last_cell_can_drop_its_names(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "1 + 1"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    run_ok(runner, nb, "b", "2")
    nb.put("a", "y = 1")  # x is dropped while a is not the last cell
    assert run_cell(runner, nb, "a") == ("ok", "", "1")
    assert "x" not in runner.session.values and runner.session.values["y"].origin == "a"
    assert not repl_has_binding(runner.repl, "x") and repl_has_binding(runner.repl, "y")
    assert runner.session.last == "a"


def test_failed_execution_does_not_change_the_last_cell(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "1 / 0"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    assert runner.session.last == "a"
    _error(run_cell(runner, nb, "b"), "badarith")  # b fails and is not the last
    assert runner.session.last == "a"
    nb.put("a", "x = 2")
    run_ok(runner, nb, "a", "2")  # a is still the last successfully executed cell
    assert runner.session.last == "a"


def test_compile_and_syntax_errors_do_not_change_the_last_cell(
    tmp_path, start_runner
):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "y = 2"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    run_ok(runner, nb, "b", "2")
    assert runner.session.last == "b"

    nb.put("b", "y = nosuch")
    _error(run_cell(runner, nb, "b"), "name 'nosuch' is not defined")  # compile error
    assert runner.session.last == "b"

    nb.put("b", "y = (")
    _error(run_cell(runner, nb, "b"), "was never closed")  # syntax error
    assert runner.session.last == "b"

    nb.put("b", "y = 4")
    run_ok(runner, nb, "b", "4")
    # failed runs of b never blocked a either: a reassigns its own x without restart
    nb.put("a", "x = 2")
    assert run_cell(runner, nb, "a") == ("ok", "", "2")
    assert runner.session.last == "a"


def test_empty_and_import_only_cells_become_the_last_cell(
    tmp_path, start_runner
):
    nb = _notebook(
        tmp_path,
        ("a", "x = 1"),
        ("e", ""),
        ("i", "from Lists import map"),
        ("w", "   \n"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    assert run_cell(runner, nb, "e") == ("ok", "", "")
    assert runner.session.last == "e"
    nb.put("a", "x = 2")
    assert run_cell(runner, nb, "a") == ("ok", "", "2")
    assert runner.session.last == "a"
    run_ok(runner, nb, "i", "")  # imports only: no forms, but a successful cell
    assert runner.session.last == "i"
    assert run_cell(runner, nb, "w") == ("ok", "", "")
    assert runner.session.last == "w"


def test_any_successful_cell_becomes_last_without_freezing_owner(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "1 + 1"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    run_ok(runner, nb, "b", "2")
    assert runner.session.last == "b"
    nb.put("a", "x = 2")
    assert run_cell(runner, nb, "a") == ("ok", "", "2")
    assert runner.session.last == "a"
    assert runner.run_service("x") == ("ok", "", "2")


def test_non_last_cell_without_live_names_can_declare_fresh_names(
    tmp_path, start_runner
):
    nb = _notebook(tmp_path, ("a", "1 + 1"), ("b", "y = 2"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "2")
    run_ok(runner, nb, "b", "2")
    nb.put("a", "x = 1")
    run_ok(runner, nb, "a", "1")  # fresh name, so a may run and becomes last
    # b is not last, but b owns its live y and re-runs its own declaration freely
    run_ok(runner, nb, "b", "2")
    assert runner.session.last == "b" and runner.session.values["y"].origin == "b"


def test_a_cell_that_dropped_all_its_names_can_run_new_ones_later(
    tmp_path, start_runner
):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "y = 2"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    nb.put("a", "")
    assert run_cell(runner, nb, "a") == ("ok", "", "")
    assert "x" not in runner.session.names
    assert runner.session.last == "a"
    run_ok(runner, nb, "b", "2")  # a, now without live names, is no longer last
    nb.put("a", "z = 3")
    run_ok(runner, nb, "a", "3")  # nothing to re-declare or drop: a may become last
    assert runner.session.last == "a"
    nb.put("b", "y = 20")
    run_ok(runner, nb, "b", "20")
    assert runner.session.last == "b" and runner.session.values["y"].origin == "b"


# --- 4. only definitely-bound names are declarations -----------------------------------------


def test_only_definitely_bound_names_are_declared(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "if flag:\n    x = 1"), ("b", "x = 2"))
    runner = start_runner(nb)
    run_ok(runner, nb, "b", "2")  # D(a) is empty, so b owns x
    _error(run_cell(runner, nb, "a"), "name 'flag' is not defined")

    nb.put("a", "if flag:\n    x = 1\nelse:\n    x = 2")
    _error(run_cell(runner, nb, "a"), "name 'x'", "already defined in cell 1", "id b")


def test_branch_binding_is_not_exported_but_all_branch_binding_is():
    from eel.notebook import scan_declarations

    assert scan_declarations("if flag:\n    x = 1").names == frozenset()
    assert scan_declarations(
        "if flag:\n    x = 1\nelse:\n    x = 2"
    ).names == frozenset({"x"})
    assert scan_declarations(
        "match 1:\n    case 1:\n        x = 1\n    case _:\n        x = 2"
    ).names == frozenset({"x"})


def test_constructs_outside_the_language_contribute_no_declarations():
    from eel.notebook import scan_declarations

    assert scan_declarations("for x in [1]:\n    y = x").names == frozenset()
    assert scan_declarations("x = 1\nfor y in [1]:\n    z = y").names == frozenset({"x"})
    assert scan_declarations("f = [y for y in [1]]").names == frozenset({"f"})
    assert scan_declarations("x = y = 1").names == frozenset()
    # an as-pattern is outside the language: its name is not a declaration, so `b` is
    # bound in one branch only
    assert scan_declarations(
        "match p:\n    case [q] as b:\n        0\n    case _:\n        b = 0"
    ).names == frozenset()


def test_a_stray_reserved_marker_hides_only_its_own_statement(tmp_path, start_runner):
    """A user call of the compiler's marker is a language error of that statement; the
    declarations of the cell's other statements still count for the scan."""
    from eel.notebook import scan_declarations

    assert scan_declarations("x = 1\ny = 2\n__eel_match__(1)").names == frozenset({"x", "y"})

    nb = _notebook(tmp_path, ("a", "x = 1\n__eel_match__(1)"), ("b", "x"))
    runner = start_runner(nb)
    _error(run_cell(runner, nb, "a"), "reserved by the compiler")
    # the cell failed: nothing of it became a runtime binding
    _error(run_cell(runner, nb, "b"), "name 'x' is not defined")
    nb.put("c", "x = 9")
    run_ok(runner, nb, "c", "9")
    run_ok(runner, nb, "b", "9")


# --- 5/6. re-executing an owner is fresh; old value is not readable --------------------------


def test_redeclaring_owner_is_fresh_and_replaces_other_cells_view(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "x"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    nb.put("a", "x = 2")
    run_ok(runner, nb, "a", "2")  # a is still the last cell
    run_ok(runner, nb, "b", "2")
    # once b has run, a is not last, yet reassigning its own x works without restart
    nb.put("a", "x = 3")
    run_ok(runner, nb, "a", "3")
    assert runner.session.last == "a"
    run_ok(runner, nb, "b", "3")


def test_owner_cannot_read_its_old_value(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "x"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    nb.put("a", "x = x + 1")
    _error(run_cell(runner, nb, "a"),
           "name 'x' cannot be read in the cell that declares it")
    # the failed execution leaves the old live binding in place
    run_ok(runner, nb, "b", "1")


def test_owner_cannot_read_a_name_it_no_longer_declares(tmp_path, start_runner):
    """Re-executing a cell removes its old names from its own inputs too."""
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "x"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    nb.put("a", "x")  # no longer a declaration of a
    _error(run_cell(runner, nb, "a"), "name 'x' is not defined")
    run_ok(runner, nb, "b", "1")  # the failed run kept the old binding


def test_owner_does_not_read_builtin_it_declares(tmp_path, start_runner):
    nb = _notebook(
        tmp_path, ("a", 'print("x")\nprint = 5'), ("b", "1 + 1")
    )
    runner = start_runner(nb)
    _error(run_cell(runner, nb, "a"),
           "name 'print' cannot be read in the cell that declares it")
    run_ok(runner, nb, "b", "2")


def test_a_guard_reads_a_declared_name_only_after_its_binding(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "match 1:\n    case n if x > 0:\n        n\n    case _:\n        0\nx = 1"),
    )
    runner = start_runner(nb)
    _error(run_cell(runner, nb, "a"),
           "name 'x' cannot be read in the cell that declares it")


# --- 7. an edit without execution leaves the live binding alone -------------------------------


def test_edit_without_execution_keeps_the_old_value(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "x"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    nb.put("a", "x = 2")  # saved, not executed
    run_ok(runner, nb, "b", "1")
    # b has run, so a is not last — yet executing the saved edit of a applies it directly
    assert run_cell(runner, nb, "a") == ("ok", "", "2")
    run_ok(runner, nb, "b", "2")

    restarted = start_runner(nb)
    run_ok(restarted, nb, "a", "2")
    run_ok(restarted, nb, "b", "2")


# --- 8. removing a declaration removes the live binding only after execution -----------------


def test_removing_a_declaration_without_execution_keeps_it(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "x"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    run_ok(runner, nb, "b", "1")

    nb.put("a", "y = 1")  # x disappeared from the code, a was not executed
    run_ok(runner, nb, "b", "1")  # x is still live: runtime is the source of truth
    assert repl_has_binding(runner.repl, "x")
    assert not repl_has_binding(runner.repl, "y")
    # a is no longer the last cell, yet its run without x drops x everywhere atomically
    assert run_cell(runner, nb, "a") == ("ok", "", "1")
    assert "x" not in runner.session.values and runner.session.values["y"].origin == "a"
    assert not repl_has_binding(runner.repl, "x") and repl_has_binding(runner.repl, "y")


def test_deleting_the_owner_keeps_its_names_until_reexecution(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "x"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    nb.delete("a")
    run_ok(runner, nb, "b", "1")
    assert repl_has_binding(runner.repl, "x")

    nb.put("c", "x = 5")
    _error(run_cell(runner, nb, "c"), "name 'x'", "already defined in cell 1", "id a")


def test_reexecution_removes_old_names_new_code_does_not_declare(tmp_path, start_runner):
    nb = _notebook(
        tmp_path, ("a", "x = 1\ny = 2"), ("b", "x"), ("c", "y")
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "2")
    nb.put("a", "y = 3")
    run_ok(runner, nb, "a", "3")
    _error(run_cell(runner, nb, "b"), "name 'x' is not defined")
    run_ok(runner, nb, "c", "3")


def test_an_empty_execution_clears_all_names_of_the_cell(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "x"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    nb.put("a", "")
    assert run_cell(runner, nb, "a") == ("ok", "", "")
    assert not repl_has_binding(runner.repl, "x")
    _error(run_cell(runner, nb, "b"), "name 'x' is not defined")


def test_old_value_is_removed_when_its_name_becomes_a_builtin_again(
    tmp_path, start_runner
):
    nb = _notebook(tmp_path, ("a", "print = 5"), ("b", 'print(7)'))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "5")
    assert repl_has_binding(runner.repl, "print")
    nb.put("a", 'print("hi")')  # no longer declares print: the builtin is back
    status, printed, value = run_cell(runner, nb, "a")
    assert (status, printed, value) == ("ok", "hi\n", "")
    assert not repl_has_binding(runner.repl, "print")
    assert run_cell(runner, nb, "b") == ("ok", "7\n", "")


# --- 9. changing the owner does not inherit the old value ------------------------------------


def test_a_new_owner_starts_from_scratch(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "x"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    # a new cell cannot take x while a's record is live
    nb.put("c", "x = 5")
    _error(run_cell(runner, nb, "c"), "name 'x'", "already defined in cell 1", "id a")
    # restarting the kernel clears the record; the new cell may own x
    restarted = start_runner(nb)
    _error(run_cell(restarted, nb, "b"), "name 'x' is not defined")
    run_ok(restarted, nb, "c", "5")
    nb.put("c", "x = x + 1")
    _error(run_cell(restarted, nb, "c"),
           "name 'x' cannot be read in the cell that declares it")
    run_ok(restarted, nb, "b", "5")


# --- 10. imports ------------------------------------------------------------------------------


def test_imports_are_fixed_only_after_successful_execution(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "from Lists import reverse"),
        ("b", "reverse([1, 2])"),
    )
    runner = start_runner(nb)
    _error(run_cell(runner, nb, "b"), "name 'reverse' is not defined")
    run_ok(runner, nb, "a", "")
    run_ok(runner, nb, "b", "[2, 1]")


def test_import_target_edit_keeps_the_live_alias_until_execution(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "from Lists import map as rev"),
        ("b", "rev(lambda x: x + 1, [1, 2])"),
        ("c", "rev([1, 2, 3])"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "")
    run_ok(runner, nb, "b", "[2, 3]")

    # same alias, new target; a is saved but not executed
    nb.put("a", "from Lists import reverse as rev")
    run_ok(runner, nb, "b", "[2, 3]")

    # b has run (a is not last), yet executing a updates its own alias target
    run_ok(runner, nb, "a", "")
    assert run_cell(runner, nb, "c") == ("ok", "", "[3, 2, 1]")
    restarted = start_runner(nb)
    _error(run_cell(restarted, nb, "c"), "name 'rev' is not defined")
    run_ok(restarted, nb, "a", "")
    run_ok(restarted, nb, "c", "[3, 2, 1]")


def test_import_alias_disappearing_is_removed_only_by_execution(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "from Lists import reverse as rev"),
        ("b", "rev([1, 2])"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "")
    nb.put("a", "x = 1")  # the alias declaration is gone, a was not executed
    assert "rev" in runner.session.imports  # the saved edit alone changes nothing
    run_ok(runner, nb, "a", "1")
    assert "rev" not in runner.session.imports
    _error(run_cell(runner, nb, "b"), "name 'rev' is not defined")


def test_reexecution_replaces_a_value_with_an_import_alias_and_back(
    tmp_path, start_runner
):
    nb = _notebook(
        tmp_path,
        ("a", "x = 1"),
        ("b", "x"),
        ("c", "x(lambda y: y + 1, [1, 2])"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")

    nb.put("a", "from Lists import map as x")
    run_ok(runner, nb, "a", "")
    assert not repl_has_binding(runner.repl, "x")  # the old value binding is gone
    assert "x" in runner.session.imports

    nb.put("a", "x = 5")
    run_ok(runner, nb, "a", "5")
    assert "x" not in runner.session.imports
    run_ok(runner, nb, "b", "5")


# --- 11. functions ----------------------------------------------------------------------------


def test_functions_own_the_whole_name(tmp_path, start_runner):
    nb = _notebook(
        tmp_path, ("a", "def f(x):\n    x"), ("b", "def f(x, y):\n    x + y"),
        ("c", "1 + 1"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "")
    _error(run_cell(runner, nb, "b"), "name 'f'", "already defined in cell 1", "id a")
    run_ok(runner, nb, "c", "2")


def test_two_defs_of_one_name_in_a_cell_are_a_compile_error(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "def f(x):\n    x\ndef f(y):\n    y"),
        ("b", "1 + 1"),
    )
    runner = start_runner(nb)
    _error(run_cell(runner, nb, "a"), "already defined in this cell")
    run_ok(runner, nb, "b", "2")


def test_function_arity_is_replaced_only_by_successful_execution(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "def f(x):\n    x"),
        ("b", "f/1"),
        ("c", "f(1)"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "")

    # change the arity in the saved document but do not run it
    nb.put("a", "def f(x, y):\n    x + y")
    run_ok(runner, nb, "b")  # f/1 is still the old function value
    run_ok(runner, nb, "c", "1")

    # a is not last, but as the owner of f it replaces f/1 with f/2 on re-run
    run_ok(runner, nb, "a", "")
    _error(run_cell(runner, nb, "b"), "function f/1 is not defined")
    _error(run_cell(runner, nb, "c"), "badarity")

    restarted = start_runner(nb)
    run_ok(restarted, nb, "a", "")
    _error(run_cell(restarted, nb, "b"), "function f/1 is not defined")
    _error(run_cell(restarted, nb, "c"), "badarity")


def test_executing_cell_does_not_read_the_old_function(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "def f(x):\n    x"),
        ("b", "f(1)"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "")
    nb.put("a", "f(1)\ndef f(x):\n    x + 1")
    _error(run_cell(runner, nb, "a"), "name 'f' cannot be read")
    run_ok(runner, nb, "b", "1")


def test_deleting_a_function_owner_keeps_its_arities_until_reexecution(
    tmp_path, start_runner
):
    nb = _notebook(
        tmp_path,
        ("a", "def f(x):\n    x"),
        ("b", "f(1)"),
        ("c", "f/1"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "")
    nb.delete("a")
    assert repl_has_binding(runner.repl, "f")  # deleting the cell alone keeps f
    # replacing the same cell id while a is still the last cell removes the old name
    nb.put("a", "x = 1")
    run_ok(runner, nb, "a", "1")
    assert not repl_has_binding(runner.repl, "f")
    _error(run_cell(runner, nb, "b"), "name 'f' is not defined")
    _error(run_cell(runner, nb, "c"), "function f/1 is not defined")


# --- 12. builtins -----------------------------------------------------------------------------


def test_builtin_is_shadowed_only_after_execution(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "def print(x):\n    x * 2"),
        ("b", "print(3)"),
    )
    runner = start_runner(nb)
    assert run_cell(runner, nb, "b") == ("ok", "3\n", "")
    run_ok(runner, nb, "a", "")
    assert run_cell(runner, nb, "b") == ("ok", "", "6")

    nb.put("a", "x = 1")  # the declaration of print disappeared, a not executed
    assert run_cell(runner, nb, "b") == ("ok", "", "6")
    # b has run (a is not last), but re-running a drops its shadow and restores builtin
    run_ok(runner, nb, "a", "1")
    assert not repl_has_binding(runner.repl, "print")
    assert run_cell(runner, nb, "b") == ("ok", "3\n", "")


def test_builtin_returns_when_the_last_cell_drops_its_shadow(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "def print(x):\n    x * 2"),
        ("b", "print(3)"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "")
    nb.put("a", "x = 1")  # a is still the last cell
    run_ok(runner, nb, "a", "1")
    assert not repl_has_binding(runner.repl, "print")
    assert run_cell(runner, nb, "b") == ("ok", "3\n", "")


def test_map_and_reduce_can_be_shadowed_by_cells(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        (
            "a",
            "def map(f, xs):\n    [f(x) + 1 for x in xs]\n\n"
            "def reduce(f, xs):\n    len(xs)",
        ),
        ("b", "(map(lambda x: x * 2, [1, 2]), reduce(lambda a, b: a + b, [1, 2]))"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "b", "([2, 4], 3)")
    run_ok(runner, nb, "a", "")
    run_ok(runner, nb, "b", "([3, 5], 2)")


# --- 13. stale values -------------------------------------------------------------------------


def test_earlier_cell_rerun_updates_x_but_derived_y_can_go_stale(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "x = 1"),
        ("b", "y = x + 1"),
        ("c", "y"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    run_ok(runner, nb, "b", "2")
    run_ok(runner, nb, "c", "2")

    nb.put("a", "x = 2")
    assert run_cell(runner, nb, "a") == ("ok", "", "2")
    assert runner.session.last == "a"
    assert runner.session.values["x"].origin == "a"
    assert runner.session.values["y"].origin == "b"
    # derived y is not recomputed automatically: live x is 2 while live y stays 2
    assert runner.run_service("(x, y)") == ("ok", "", "(2, 2)")
    # explicit re-run of b updates y even though b is not last
    run_ok(runner, nb, "b", "3")
    assert run_cell(runner, nb, "c") == ("ok", "", "3")

    restarted = start_runner(nb)
    run_ok(restarted, nb, "a", "2")
    run_ok(restarted, nb, "b", "3")
    run_ok(restarted, nb, "c", "3")


# --- 14. execution errors fix nothing ---------------------------------------------------------


def test_runtime_error_fixes_no_declarations_and_keeps_old_ones(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("c", "x"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")

    nb.put("a", "x = 2\nz = 3\n1 / 0")  # keeps x, adds z, fails
    _error(run_cell(runner, nb, "a"), "badarith")
    run_ok(runner, nb, "c", "1")       # old x stays
    _error(runner.run("z", cell_id="e"), "name 'z' is not defined")
    assert not repl_has_binding(runner.repl, "z")


# --- 15. processes keep their snapshot and code version --------------------------------------


def test_process_keeps_old_values_and_code(tmp_path, start_runner):
    process_cell = (
        "x = 1\n"
        "def worker():\n"
        "    if whereis(OldWorker) == None:\n"
        "        self().register(OldWorker)\n"
        "    match receive():\n"
        '        case (who, "get"):\n'
        "            send(who, (Ok, x))\n"
        "            worker()\n"
        "        case _:\n"
        "            worker()\n"
        "pid = spawn(worker)\n"
        "sleep(50)\n"
        "pid"
    )
    receive_cell = (
        "send(whereis(OldWorker), (self(), \"get\"))\n"
        "match receive():\n"
        "    case (Ok, n):\n"
        "        n"
    )
    nb = _notebook(
        tmp_path,
        ("a", process_cell),
        ("b", receive_cell),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a")

    nb.put("a", process_cell.replace("x = 1", "x = 2"))
    run_ok(runner, nb, "a")  # a is still the last cell
    run_ok(runner, nb, "b", "1")  # the old process still has x = 1

    nb.delete("a")
    run_ok(runner, nb, "b", "1")  # deleting the cell did not kill the process


# --- 16. functions as values keep their code version ------------------------------------------


def test_function_value_keeps_its_old_code_version(tmp_path, start_runner):
    f_cell = (
        "x = 1\n"
        "def f(y):\n"
        "    x + y\n"
        "def worker():\n"
        "    if whereis(OldFWorker) == None:\n"
        "        self().register(OldFWorker)\n"
        "    match receive():\n"
        '        case (who, "get"):\n'
        "            send(who, (Ok, f(1)))\n"
        "            worker()\n"
        "        case _:\n"
        "            worker()\n"
        "saved = spawn(worker)\n"
        "sleep(50)\n"
        "saved"
    )
    query_cell = (
        'send(whereis(OldFWorker), (self(), "get"))\n'
        "match receive():\n"
        "    case (Ok, n):\n"
        "        n"
    )
    nb = _notebook(tmp_path, ("a", f_cell), ("b", query_cell))
    runner = start_runner(nb)
    run_ok(runner, nb, "a")

    nb.put("a", f_cell.replace("x = 1", "x = 10").replace("x + y", "x * y"))
    run_ok(runner, nb, "a")  # a is still the last cell
    run_ok(runner, nb, "b", "2")  # the old process still calls the old code version

    # the new f is live for new cells; the old worker keeps its own snapshot
    nb.put("d", "f(1)")
    run_ok(runner, nb, "d", "10")


# --- 17. target identification and the saved document -----------------------------------------


def test_missing_notebook_path_is_needed_only_for_code_identification(
    monkeypatch, start_runner
):
    runner = start_runner(None)
    _error(runner.run("1 + 1"), "notebook path is not configured")
    # with an explicit cell id the saved notebook is not consulted at all
    assert runner.run("x = 1", cell_id="a") == ("ok", "", "1")
    assert runner.run("x", cell_id="b") == ("ok", "", "1")


def test_notebook_path_sources_and_priority(tmp_path, monkeypatch, start_runner):
    first = _notebook(tmp_path, ("a", "x = 1"))
    second = _notebook(tmp_path, ("a", "x = 2"))

    monkeypatch.setenv("EEL_NOTEBOOK", str(first.path))
    runner = start_runner(second)  # EEL_NOTEBOOK has priority over explicit config
    assert runner.run("x = 1") == ("ok", "", "1")
    _error(runner.run("x = 2"), "cannot identify")

    monkeypatch.delenv("EEL_NOTEBOOK")
    monkeypatch.setenv("JPY_SESSION_NAME", str(second.path))
    runner2 = start_runner(None)
    assert runner2.run("x = 2") == ("ok", "", "2")

    monkeypatch.delenv("JPY_SESSION_NAME")
    runner3 = start_runner(second)
    assert runner3.run("x = 2") == ("ok", "", "2")


def test_document_errors(tmp_path, start_runner):
    missing = tmp_path / "missing.ipynb"
    _error(start_runner(missing).run("1 + 1"), "cannot read notebook")

    invalid = tmp_path / "invalid.ipynb"
    invalid.write_text("{not json", encoding="utf-8")
    _error(start_runner(invalid).run("1 + 1"), "invalid notebook")

    empty = tmp_path / "empty.ipynb"
    empty.write_text(
        json.dumps({"cells": [], "metadata": {}, "nbformat": 4, "nbformat_minor": 5}),
        encoding="utf-8",
    )
    _error(start_runner(empty).run("1 + 1"), "no code cells")

    # a notebook an editor saved in a single-byte encoding: an error, like any other
    # unreadable file (an exception here would leave the front-end without a reply)
    legacy = tmp_path / "legacy.ipynb"
    legacy.write_bytes(json.dumps(
        {"cells": [{"cell_type": "code", "id": "a", "source": "1 + 1", "metadata": {}}],
         "metadata": {"tags": ["примечание"]}, "nbformat": 4, "nbformat_minor": 5},
        ensure_ascii=False,
    ).encode("cp1251"))
    _error(start_runner(legacy).run("1 + 1"), "cannot read notebook", "not UTF-8")


def test_code_cell_id_is_required_only_for_fallback_identification(tmp_path, start_runner):
    path = tmp_path / "no-id.ipynb"
    path.write_text(
        json.dumps({
            "cells": [{"cell_type": "code", "source": "x = 1", "metadata": {}}],
            "metadata": {}, "nbformat": 4, "nbformat_minor": 5,
        }),
        encoding="utf-8",
    )
    _error(start_runner(path).run("x = 1"), "has no id")
    # with the frontend's cellId there is nothing to identify
    assert start_runner(path).run("x = 1", cell_id="a") == ("ok", "", "1")


def test_duplicate_ids_in_the_document_do_not_block_execution(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("dup", "1 + 1"), ("dup", "2 + 2"))
    runner = start_runner(nb)
    assert runner.run("1 + 1") == ("ok", "", "2")
    assert runner.run("2 + 2", cell_id="dup") == ("ok", "", "4")


def test_source_may_be_a_string_list_and_newlines_are_normalized(tmp_path, start_runner):
    path = tmp_path / "list.ipynb"
    path.write_text(
        json.dumps({
            "cells": [
                {
                    "cell_type": "code", "id": "a",
                    "source": ["x = 1\r\n", "x + 1"],
                    "metadata": {},
                },
                {"cell_type": "markdown", "source": "# title", "metadata": {}},
            ],
            "metadata": {}, "nbformat": 4, "nbformat_minor": 5,
        }),
        encoding="utf-8",
    )
    runner = start_runner(path)
    assert runner.run("x = 1\nx + 1", cell_id="a") == ("ok", "", "2")


def test_unsaved_edits_execute_with_a_cell_id_and_fallback_still_needs_a_match(
    tmp_path, start_runner
):
    nb = _notebook(tmp_path, ("a", "x = 1\n"), ("b", "y = 2\n"))
    runner = start_runner(nb)
    # trailing newline is not a difference for the code-based fallback
    assert runner.run("x = 1") == ("ok", "", "1")
    # with cellId the executed code wins over the saved text, even if unsaved
    assert runner.run("x = 9", cell_id="a") == ("ok", "", "9")
    # without cellId the saved document is still the only way to know the identity
    _error(runner.run("y = 1"), "cannot identify")
    # a cell id that is not in the saved notebook is accepted too
    assert runner.run("z = 3", cell_id="not-in-doc") == ("ok", "", "3")
    assert runner.run("z", cell_id="reader") == ("ok", "", "3")


def test_ambiguous_code_without_cell_id_and_cell_id_overrides(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "1 + 1"), ("b", "1 + 1"))
    runner = start_runner(nb)
    _error(runner.run("1 + 1"), "cannot identify", "cell 1", "cell 2")
    assert runner.run("1 + 1", cell_id="a") == ("ok", "", "2")
    # the id need not be in the document when the code is not saved
    assert runner.run("2 + 2", cell_id="new-cell") == ("ok", "", "4")

    two_empty = _notebook(tmp_path, ("e1", ""), ("e2", ""))
    runner2 = start_runner(two_empty)
    _error(runner2.run(""), "cannot identify")
    assert runner2.run("", cell_id="e1") == ("ok", "", "")


# --- 18. insertion/deletion while the kernel runs ---------------------------------------------


def test_insertion_does_not_reserve_names_before_execution(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "y"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    nb.put("c", "y = 5")  # inserted, not executed
    _error(run_cell(runner, nb, "b"), "name 'y' is not defined")
    run_ok(runner, nb, "c", "5")
    run_ok(runner, nb, "b", "5")

    # a conflicting insertion does not invalidate anything until it is executed
    nb.put("d", "x = 3")
    run_ok(runner, nb, "b", "5")
    _error(run_cell(runner, nb, "d"), "name 'x'", "already defined in cell 1", "id a")


# --- 19. numbering and restart ----------------------------------------------------------------


def test_saved_execution_count_and_restart_do_not_change_semantics(tmp_path, start_runner):
    path = tmp_path / "counts.ipynb"
    path.write_text(
        json.dumps({
            "cells": [
                {"cell_type": "code", "id": "a", "source": "x = 1",
                 "metadata": {}, "execution_count": 7, "outputs": []},
            ],
            "metadata": {}, "nbformat": 4, "nbformat_minor": 5,
        }),
        encoding="utf-8",
    )
    runner = start_runner(path)
    assert runner.run("x = 1", cell_id="a") == ("ok", "", "1")
    runner.close()

    restarted = start_runner(path)
    assert restarted.run("x = 1", cell_id="a") == ("ok", "", "1")


def test_owner_diagnostics_use_the_last_execution_number(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "x"), ("c", "x = 3"),
                   ("d", "x = 4"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")           # execution 1
    nb.put("a", "x = 2")
    run_ok(runner, nb, "a", "2")           # execution 2 replaces the binding

    _error(run_cell(runner, nb, "c"),
           "name 'x'", "already defined in cell 2", "id a")  # execution 3
    # execution 4 failed, but the cell keeps its Jupyter number; its old bindings stay
    nb.put("a", "x = 2\n1 / 0")
    _error(run_cell(runner, nb, "a"), "badarith")
    _error(run_cell(runner, nb, "d"), "name 'x'", "already defined in cell 4", "id a")
    run_ok(runner, nb, "b", "2")           # the failed run kept x = 2


def test_restart_clears_the_runtime_but_keeps_cell_ids(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "x"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    run_ok(runner, nb, "b", "1")

    restarted = start_runner(nb)
    _error(run_cell(restarted, nb, "b"), "name 'x' is not defined")
    run_ok(restarted, nb, "a", "1")
    run_ok(restarted, nb, "b", "1")


# --- 20. empty and definitions-only cells -----------------------------------------------------


def test_empty_and_definition_only_cells(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("empty", ""),
        ("a", "def f(x):\n    x"),
        ("b", "f(1)"),
    )
    runner = start_runner(nb)
    assert runner.run("", cell_id="empty") == ("ok", "", "")
    _error(run_cell(runner, nb, "b"), "name 'f' is not defined")
    run_ok(runner, nb, "a", "")
    run_ok(runner, nb, "b", "1")


# --- 21/22/23. syntax and language errors ----------------------------------------------------


def test_syntax_error_in_another_cell_does_not_block(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "y = 1"),
        ("b", "z = 1"),
        ("c", "y"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    run_ok(runner, nb, "c", "1")
    nb.put("b", "z = (")
    run_ok(runner, nb, "c", "1")
    _error(run_cell(runner, nb, "b"), "was never closed")
    nb.put("b", "z = 2")
    run_ok(runner, nb, "c", "1")


def test_language_error_in_another_cell_does_not_block(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "y = 1"),
        ("b", "x + 1"),
        ("c", "for i in [1]:\n    i"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    _error(run_cell(runner, nb, "b"), "name 'x' is not defined")
    _error(run_cell(runner, nb, "c"), "loop For is forbidden")
    run_ok(runner, nb, "a", "1")


def test_language_error_in_target_keeps_its_old_bindings(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "x = 1"),
        ("b", "y = 1"),
        ("c", "x"),
        ("d", "y"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    run_ok(runner, nb, "b", "1")
    nb.put("b", "for i in [1]:\n    i")
    _error(run_cell(runner, nb, "b"), "loop For is forbidden")
    run_ok(runner, nb, "d", "1")
    run_ok(runner, nb, "c", "1")


# --- 24/25. interrupts and failed cells -------------------------------------------------------


def test_interrupt_does_not_fix_declarations(tmp_path, start_runner):
    import threading
    import time

    blocking = (
        "x = 2\n"
        "match receive():\n"
        "    case 1:\n"
        "        1\n"
        "    case _:\n"
        "        0"
    )
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "x"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    assert runner.session.last == "a"
    nb.put("a", blocking)

    result = {}

    def evaluate():
        result["reply"] = run_cell(runner, nb, "a")

    thread = threading.Thread(target=evaluate)
    thread.start()
    time.sleep(0.5)
    runner.repl.interrupt()
    thread.join(30)
    assert not thread.is_alive()
    assert result["reply"][0] == "error"
    assert "interrupted" in result["reply"][2]
    assert runner.session.last == "a"  # the interrupted run did not move `last`
    run_ok(runner, nb, "b", "1")


def test_process_started_by_a_failed_cell_keeps_running(tmp_path, start_runner):
    broker_cell = (
        "def broker(n):\n"
        "    match receive():\n"
        '        case (who, "report"):\n'
        "            send(who, (Ok, n))\n"
        "            broker(n)\n"
        '        case (Ok, "child-alive"):\n'
        "            broker(n + 1)\n"
        "        case _:\n"
        "            broker(n)\n"
        "broker_pid = spawn(lambda: broker(0))\n"
        "broker_pid"
    )
    failing_cell = (
        "def child():\n"
        '    send(broker_pid, (Ok, "child-alive"))\n'
        "    0\n"
        "spawn(child)\n"
        "1 / 0"
    )
    query_cell = (
        "match receive():\n"
        "    case Timeout(100):\n"
        "        0\n"
        'send(broker_pid, (self(), "report"))\n'
        "match receive():\n"
        "    case (Ok, n):\n"
        "        n"
    )
    nb = _notebook(
        tmp_path,
        ("broker", broker_cell),
        ("failing", failing_cell),
        ("query", query_cell),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "broker")
    _error(run_cell(runner, nb, "failing"), "badarith")
    nb.put("check", "child")
    _error(run_cell(runner, nb, "check"), "name 'child' is not defined")
    # the child process started before the error is still alive
    run_ok(runner, nb, "query", "1")


# --- 26. def in a branch at a live name -------------------------------------------------------


def test_def_in_a_branch_cannot_replace_a_live_function(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "def f(x):\n    x"),
        ("b", "if True:\n    def f(x):\n        x + 1"),
        ("c", "f(1)"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "")
    _error(run_cell(runner, nb, "b"),
           "already defined — only a top-level def can replace it")
    run_ok(runner, nb, "c", "1")


# --- 27. cellId and code fallback -------------------------------------------------------------


def test_cell_id_beats_code_fallback(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "1 + 1"), ("b", "1 + 1"))
    runner = start_runner(nb)
    assert runner.run("1 + 1", cell_id="b") == ("ok", "", "2")
    _error(runner.run("1 + 1"), "cannot identify")


# --- 28. decorators and local definitions -----------------------------------------------------


def test_decorated_cell_def_works_and_owns_the_name(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("d", "def dec(f):\n    lambda x: f(x) + 1"),
        ("a", "@dec\ndef g(x):\n    x * 2"),
        ("b", "g(2)"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "d", "")
    run_ok(runner, nb, "a", "")
    run_ok(runner, nb, "b", "5")

    nb.put("c", "g = 1")
    _error(run_cell(runner, nb, "c"), "name 'g'", "already defined in cell 2", "id a")


def test_decorated_cell_def_is_replaced_and_a_failed_decorator_rolls_back(
    tmp_path, start_runner
):
    nb = _notebook(
        tmp_path,
        ("d", "def dec(f):\n    lambda x: f(x) + 1"),
        ("a", "@dec\ndef g(x):\n    x * 2"),
        ("b", "g(2)"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "d")
    run_ok(runner, nb, "a")

    # a is the last cell, so it can be edited and executed with the same name
    nb.put("a", "@dec\ndef g(x):\n    x * 3")
    run_ok(runner, nb, "a")

    nb.put("a", "bad = lambda a, b: a\n@bad\ndef g(x):\n    x")
    _error(run_cell(runner, nb, "a"), "badarity")
    # the cell's earlier live binding of g stays in place after the failed run
    run_ok(runner, nb, "b", "7")

    # a failed decorator on a new name fixes nothing either
    nb2 = _notebook(
        tmp_path,
        ("d", "bad = lambda a, b: a"),
        ("e", "@bad\ndef h(x):\n    x"),
        ("f", "h(1)"),
    )
    runner2 = start_runner(nb2)
    run_ok(runner2, nb2, "d")
    _error(run_cell(runner2, nb2, "e"), "badarity")
    _error(run_cell(runner2, nb2, "f"), "name 'h'")


def test_decorated_recursive_cell_def_is_rejected(tmp_path, start_runner):
    """The rule of a decorated local `def` holds for a cell-level `def` too; the message
    names the cell and says where a recursive decorated function is allowed."""
    nb = _notebook(
        tmp_path,
        ("d", "def dec(f):\n    f"),
        (
            "a",
            "@dec\n"
            "def fact(n):\n"
            "    if n > 0:\n"
            "        fact(n - 1)\n"
            "    else:\n"
            "        1",
        ),
        ("b", "fact(1)"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "d")
    _error(
        run_cell(runner, nb, "a"),
        "a decorated function cannot be recursive in a cell",
        "move it to a module",
    )
    _error(run_cell(runner, nb, "b"), "name 'fact'")

    # the same def in a branch of the cell is still a cell-level function
    nb2 = _notebook(
        tmp_path,
        ("d", "def dec(f):\n    f"),
        ("a", "if True:\n    @dec\n    def fact(n):\n        fact(n - 1)\nelse:\n    0"),
    )
    runner2 = start_runner(nb2)
    run_ok(runner2, nb2, "d")
    _error(run_cell(runner2, nb2, "a"), "cannot be recursive in a cell")

    # inside a function of a cell it is an ordinary local def: the local message
    nb3 = _notebook(
        tmp_path,
        ("d", "def dec(f):\n    f"),
        ("a", "def outer():\n    @dec\n    def fact(n):\n        fact(n - 1)\n    0"),
    )
    runner3 = start_runner(nb3)
    run_ok(runner3, nb3, "d")
    _error(
        run_cell(runner3, nb3, "a"),
        "decorated local function cannot be recursive",
    )


# --- 29. diagnostics --------------------------------------------------------------------------


def test_conflict_diagnostics_include_owner_number_and_id(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("first", "x = 1"),
        ("second", "y = 2"),
        ("third", "x = 3\ny = 4"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "first", "1")   # execution 1
    run_ok(runner, nb, "second", "2")  # execution 2
    message = _error(run_cell(runner, nb, "third"),
                     "name 'x'", "cell 1 (id first)",
                     "name 'y'", "cell 2 (id second)")
    assert "declared in" not in message


# --- 30. repeated executions get fresh code versions ------------------------------------------


def test_repeated_execution_gets_a_fresh_code_version(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "x = 1\ndef f(y):\n    x + y"),
        ("b", "saved = f"),
        ("c", "saved(1)"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a")
    run_ok(runner, nb, "a")  # the same last code again: a new module/version
    run_ok(runner, nb, "b")
    run_ok(runner, nb, "c", "2")


def test_debug_path_also_gets_a_new_module_each_execution(tmp_path, start_runner):
    class FakeBridge:
        def __init__(self, cells_dir):
            self.cells_dir = cells_dir
            self.cells_dir.mkdir(parents=True, exist_ok=True)
            self.paths = []
            self.retargets = []

        def retarget_source(self, old_path, new_path):
            self.retargets.append((old_path, new_path))

        def apply_breakpoints(self, path):
            self.paths.append(path)

    nb = _notebook(
        tmp_path,
        ("a", "x = 1\ndef f(y):\n    x + y"),
        ("b", "saved = f"),
        ("c", "saved(1)"),
    )
    runner = start_runner(nb)
    bridge = FakeBridge(tmp_path / 'fake_dbg_cells')
    source_path = str(tmp_path / "eel_cell_1.eel")

    def debug_run(cell_id):
        return runner.run_debug(
            nb.code(cell_id), (0, "eel_cell_1.eel", source_path), bridge,
            cell_id=cell_id,
        )

    assert debug_run("a")[0] == "ok"
    nb.put("a", "x = 10\ndef f(y):\n    x * y")
    assert debug_run("a")[0] == "ok"
    assert debug_run("b")[0] == "ok"
    # Debug Cell follows the same ownership model: `a` is not `last` now, yet it can
    # re-run and reassign its own live `x` and `f`.
    nb.put("a", "x = 100\ndef f(y):\n    x + y")
    assert debug_run("a")[0] == "ok"
    assert runner.session.last == "a"
    assert runner.run_service("f(1)") == ("ok", "", "101")
    # `b`'s saved closure still runs its captured code and values
    assert run_cell(runner, nb, "c") == ("ok", "", "10")
    versions = [pathlib.Path(p).name for p in bridge.paths]
    assert len(versions) == 4 and len(set(versions)) == 4 and all(v.endswith(".eel") for v in versions)
    # the IDE's breakpoints live on the stable path; each version gets its own
    assert [(old, pathlib.Path(new).name) for old, new in bridge.retargets] == [
        (source_path, name) for name in versions
    ]


def test_def_in_branch_live_runtime_name_keeps_old_binding(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("owner", "def f(a):\n    a\n"),
        ("other", "x = 1"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "owner")
    # Live f from another cell cannot be redefined by a branch def; model and f stay unchanged.
    status, _printed, value = runner.run(
        "if True:\n    def f(a):\n        a + 1\nf(1)", cell_id="other"
    )
    assert status == "error"
    assert "already defined" in value
    # Old f still works: new cell with no declarations reading f does not hit freeze rules.
    st, _p, val = runner.run("f(41)", cell_id="reader")
    assert st == "ok" and val == "41"


def test_single_branch_match_in_cell_exports_and_case_clause_rollback(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "x = 99"),
        ("b", "match 7:\n    case y:\n        z = y + 1\ny + z"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a")
    value = run_ok(runner, nb, "b")
    assert value == "15"
    assert "y" in runner.session.values  # captured in single clause -> in D(C)

    # A new single-branch match whose pattern does NOT match fails with case_clause
    # and changes neither old bindings, nor live runtime names, nor last cell.
    code_c = "match 1:\n    case 2:\n        never_bound_q = 1\nnever_bound_q"
    st, _pr, err = runner.run(code_c, cell_id="c")
    assert st == "error"
    assert "case_clause" in err
    assert runner.session.last == "b"
    assert "never_bound_q" not in runner.session.values
    assert repl_has_binding(runner.repl, "never_bound_q") is False



# --- acceptance scenarios §26 (45)–(51), (53)–(54): reassignment by owner without freeze ---


def test_s45_owner_reassignment_and_manual_stale_refresh(tmp_path, start_runner):
    nb = _notebook(
        tmp_path, ("a", "x = 1"), ("b", "y = x + 1"), ("c", "x"),
        ("d", "x"), ("e", "(x, y)"), ("f", "(x, y)"),
    )
    runner = start_runner(nb)
    assert runner.run("x = 1", cell_id="a", execution_count=1) == ("ok", "", "1")
    assert runner.run("y = x + 1", cell_id="b", execution_count=2) == ("ok", "", "2")
    assert runner.run("x", cell_id="c", execution_count=3) == ("ok", "", "1")
    assert runner.session.last == "c"

    assert runner.run("x = 10", cell_id="a", execution_count=4) == ("ok", "", "10")
    assert runner.session.last == "a" and runner.session.numbers["a"] == 4
    assert runner.session.values["x"].origin == "a"
    assert runner.session.values["y"].origin == "b"

    assert runner.run("x", cell_id="d", execution_count=5) == ("ok", "", "10")
    # b's derived y is still stale (2) until b itself is re-run
    assert runner.run("(x, y)", cell_id="e", execution_count=6) == ("ok", "", "(10, 2)")
    assert runner.session.last == "e"

    # b is not last now, yet it owns its live y and updates it explicitly
    assert runner.run("y = x + 1", cell_id="b", execution_count=7) == ("ok", "", "11")
    assert runner.session.last == "b"
    assert runner.run("(x, y)", cell_id="f", execution_count=8) == ("ok", "", "(10, 11)")


def test_s46_identity_is_cell_id_not_position_or_number(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "1 + 1"), ("b", "x = 5"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "2")
    run_ok(runner, nb, "b", "5")
    assert runner.session.values["x"].origin == "b"

    nb.put("b", "x = 7")
    assert runner.run(nb.code("b"), cell_id="b", execution_count=50) == ("ok", "", "7")
    assert runner.session.values["x"].origin == "b"
    assert runner.session.numbers["b"] == 50

    # same source or new source with a brand-new cell_id is a different cell
    value = _error(runner.run("x = 2", cell_id="b2", execution_count=99),
                   "name 'x' is already defined in cell ", "(id b); "
                   "change it in that cell or use another name")
    assert "restart the kernel" not in value
    assert runner.session.values["x"].origin == "b"
    assert runner.session._owned_live_names("b2") == set()
    assert runner.session.names == {"x"}
    assert runner.run_service("x") == ("ok", "", "7")


def test_s47_taken_name_exact_message_and_sorted_conflicts(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "1 + 1"), ("c", "pass"))
    runner = start_runner(nb)
    assert runner.run("x = 1", cell_id="a", execution_count=1) == ("ok", "", "1")
    assert runner.run("1 + 1", cell_id="b", execution_count=2) == ("ok", "", "2")
    assert runner.run("pass", cell_id="c", execution_count=3) == ("ok", "", "")

    # owner `a` is not last: exact Runner output text
    assert runner.run("x = 3", cell_id="d", execution_count=4) == (
        "error", "",
        "eel: name 'x' is already defined in cell 1 (id a); "
        "change it in that cell or use another name",
    )
    assert runner.session.last == "c" and runner.session.numbers["d"] == 4
    assert runner.session.numbers["a"] == 1 and runner.session.numbers["b"] == 2

    # owner `a` becomes last: still no "the last executed cell" branch
    assert runner.run("x = 1", cell_id="a", execution_count=5) == ("ok", "", "1")
    assert runner.session.last == "a" and runner.session.numbers["a"] == 5
    assert runner.run("x = 3", cell_id="d", execution_count=6) == (
        "error", "",
        "eel: name 'x' is already defined in cell 5 (id a); "
        "change it in that cell or use another name",
    )

    # multiple foreign names: sorted by name, joined with "; "
    assert runner.run("y = 2", cell_id="y1", execution_count=10) == ("ok", "", "2")
    assert runner.run("pass", cell_id="c", execution_count=11) == ("ok", "", "")
    assert runner.run("y = 9\nx = 8", cell_id="d", execution_count=12) == (
        "error", "",
        "eel: name 'x' is already defined in cell 5 (id a); "
        "change it in that cell or use another name; "
        "name 'y' is already defined in cell 10 (id y1); "
        "change it in that cell or use another name",
    )


def test_s48_non_last_owner_failures_keep_old_runtime(tmp_path, start_runner):
    import threading
    import time

    nb = _notebook(
        tmp_path, ("a", "x = 1\ny = 10"), ("b", "42"), ("z", "z = 77"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a")
    run_ok(runner, nb, "b", "42")
    run_ok(runner, nb, "z", "77")
    assert runner.session.last == "z"
    run_ok(runner, nb, "b", "42")  # b is last again

    before_history = list(runner.session.result_history)
    before_numbers_b = runner.session.numbers["b"]

    def check_untouched(target_numbers_a):
        assert runner.run_service("(x, y)") == ("ok", "", "(1, 10)")
        assert runner.run_service("z") == ("ok", "", "77")
        assert runner.session.last == "b"
        assert runner.session.values["x"].origin == "a"
        assert runner.session.values["y"].origin == "a"
        assert runner.session.values["z"].origin == "z"
        assert runner.session.numbers["b"] == before_numbers_b
        assert runner.session.numbers["a"] == target_numbers_a
        assert list(runner.session.result_history) == before_history

    target_numbers_a = 5
    cases = [
        ("x = (", ("was never closed",)),
        ("x = nosuch", ("name 'nosuch' is not defined",)),
        ("x = x + 1", ("name 'x' cannot be read in the cell that declares it",)),
        ("x = 2\n1 / 0", ("badarith",)),
        ('print("MUST_NOT_PRINT")\nx = 2\nz = 3', ("name 'z'", "already defined in", "(id z)")),
    ]
    for code, fragments in cases:
        target_numbers_a += 1
        status, printed, value = runner.run(code, cell_id="a", execution_count=target_numbers_a)
        assert status == "error" and printed == "", (status, printed, value)
        for frag in fragments:
            assert frag in value, (frag, value)
        check_untouched(target_numbers_a)

    # interrupt on non-last owner: old bindings survive and session stays usable
    blocking = "x = 2\nmatch receive():\n    case 1:\n        1\n    case _:\n        0"
    target_numbers_a += 1
    box = {}

    def evaluate():
        box["reply"] = runner.run(blocking, cell_id="a", execution_count=target_numbers_a)

    thread = threading.Thread(target=evaluate)
    thread.start()
    time.sleep(0.5)
    runner.repl.interrupt()
    thread.join(30)
    assert not thread.is_alive() and "reply" in box
    assert box["reply"][0] == "error" and "interrupted" in box["reply"][2]
    assert runner.run_service("(x, y)") == ("ok", "", "(1, 10)")
    assert runner.session.last == "b" and runner.session.numbers["a"] == target_numbers_a
    assert list(runner.session.result_history) == before_history
    assert runner.session.numbers["b"] == before_numbers_b
    assert runner.run("21 * 2", cell_id="b") == ("ok", "", "42")


def test_s49_last_and_result_history_after_non_last_rerun(tmp_path, start_runner):
    runner = start_runner()
    assert runner.run("10", cell_id="a", execution_count=1) == ("ok", "", "10")
    assert runner.run("20", cell_id="b", execution_count=2) == ("ok", "", "20")
    assert runner.session.last == "b" and runner.session.result_history == [1, 2]

    assert runner.run("30", cell_id="a", execution_count=3) == ("ok", "", "30")
    assert runner.session.last == "a" and runner.session.numbers["a"] == 3
    assert runner.session.result_history == [1, 2, 3]
    assert runner.run("(_, __, _1, _2, _3)", cell_id="c", execution_count=4) == (
        "ok", "", "(30, 20, 10, 20, 30)"
    )


def test_s50_full_replace_drop_and_transfer_ownership_without_restart(tmp_path, start_runner):
    nb = _notebook(
        tmp_path, ("a", "x = 1\ny = 10"), ("b", "1 + 1"), ("c", "w = 99"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "10")
    run_ok(runner, nb, "b", "2")
    assert runner.session.last == "b"
    assert runner.session._owned_live_names("a") == {"x", "y"}

    # one run drops x and y and adds z while `a` is not last
    nb.put("a", "z = 5")
    assert run_cell(runner, nb, "a") == ("ok", "", "5")
    assert runner.session.last == "a"
    assert runner.session._owned_live_names("a") == {"z"}
    assert "x" not in runner.session.names and "y" not in runner.session.names
    assert not repl_has_binding(runner.repl, "x") and not repl_has_binding(runner.repl, "y")
    assert repl_has_binding(runner.repl, "z")

    # drop remaining live `z` via empty code while `a` is not last
    run_ok(runner, nb, "b", "2")
    assert runner.session.last == "b" and runner.session._owned_live_names("a") == {"z"}
    nb.put("a", "")
    assert run_cell(runner, nb, "a") == ("ok", "", "")
    assert runner.session._owned_live_names("a") == set() and not repl_has_binding(runner.repl, "z")

    # ownership transfer in two runs without kernel restart: `pass` frees `w` at `a`
    nb.put("a", "w = 1")
    run_ok(runner, nb, "a", "1")
    run_ok(runner, nb, "b", "2")
    assert runner.session.last == "b"
    nb.put("a", "pass")
    assert run_cell(runner, nb, "a") == ("ok", "", "")
    assert "w" not in runner.session.names and not repl_has_binding(runner.repl, "w")
    run_ok(runner, nb, "c", "99")
    assert runner.session.values["w"].origin == "c"
    assert runner.run_service("w") == ("ok", "", "99")


def test_s51_all_binding_kinds_and_kind_switch_for_non_last_owner(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "def f(x):\n    x + 1"),
        ("k", "0"),
        ("n", "f(2, 3)"),
        ("r", "rev([1, 2, 3])"),
        ("x1", "x + 1"),
        ("nx", "x()"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "")

    def make_not_last():
        run_ok(runner, nb, "k", "0")
        assert runner.session.last == "k"

    # step 1: function arity/body replacement in non-last `a`
    make_not_last()
    nb.put("a", "def f(x, y):\n    x + y")
    run_ok(runner, nb, "a", "")
    assert runner.session.values["f"].arity == 2
    assert runner.session.values["f"].origin == "a"
    run_ok(runner, nb, "n", "5")
    make_not_last()

    # step 2: import target change under same alias `rev` on cell `ai`
    nb.put("ai", "from Lists import map as rev")
    run_ok(runner, nb, "ai", "")
    make_not_last()
    nb.put("ai", "from Lists import reverse as rev")
    run_ok(runner, nb, "ai", "")
    entry = runner.session.imports["rev"].entry
    assert runner.session.imports["rev"].origin == "ai"
    assert entry.module == "lists" and entry.function == "reverse" and entry.alias == "rev"
    assert "rev" not in runner.session.values
    run_ok(runner, nb, "r", "[3, 2, 1]")

    # step 3: value -> import on same name `x` (old f of `a` is dropped by full replace)
    make_not_last()
    nb.put("a", "x = 1")
    run_ok(runner, nb, "a", "1")
    make_not_last()
    nb.put("a", "from Lists import map as x")
    run_ok(runner, nb, "a", "")
    assert "x" in runner.session.imports and runner.session.imports["x"].origin == "a"
    assert "x" not in runner.session.values
    assert not repl_has_binding(runner.repl, "x")

    # step 4: import -> value on `x`
    make_not_last()
    nb.put("a", "x = 3")
    run_ok(runner, nb, "a", "3")
    assert "x" in runner.session.values and "x" not in runner.session.imports
    assert runner.session.values["x"].arity is None
    assert repl_has_binding(runner.repl, "x")
    run_ok(runner, nb, "x1", "4")
    make_not_last()

    # step 5: variable -> function (arity 0) on `x` inside `values`
    nb.put("a", "x = 1")
    run_ok(runner, nb, "a", "1")
    make_not_last()
    nb.put("a", "def x():\n    9")
    run_ok(runner, nb, "a", "")
    assert "x" in runner.session.values and runner.session.values["x"].arity == 0
    assert "x" not in runner.session.imports
    run_ok(runner, nb, "nx", "9")


def test_s53_builtins_and_imports_for_non_last_owner(tmp_path, start_runner):
    nb = _notebook(
        tmp_path, ("a", "print = 5"), ("b", "1"), ("p", 'print("hi")'), ("m2", "m"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "5")
    run_ok(runner, nb, "b", "1")
    assert runner.session.last == "b"

    nb.put("a", "print = 6")
    run_ok(runner, nb, "a", "6")
    assert runner.session.values["print"].origin == "a"

    run_ok(runner, nb, "b", "1")
    nb.put("a", "1 + 1")
    assert run_cell(runner, nb, "a") == ("ok", "", "2")
    assert "print" not in runner.session.names and not repl_has_binding(runner.repl, "print")
    assert run_cell(runner, nb, "p") == ("ok", "hi\n", "")

    nb.put("ai", "from Lists import map as m")
    run_ok(runner, nb, "ai", "")
    run_ok(runner, nb, "b", "1")
    nb.put("ai", "from Lists import reverse as m")
    run_ok(runner, nb, "ai", "")
    assert runner.session.imports["m"].entry.function == "reverse"
    nb.put("m3", "from Lists import map as m")
    value = _error(run_cell(runner, nb, "m3"), "name 'm'", "already defined", "(id ai)")
    assert "change it in that cell or use another name" in value


def test_s54_process_and_closure_keep_snapshot_after_non_last_owner_rerun(tmp_path, start_runner):
    process_a = (
        "x = 1\n"
        "def g():\n"
        "    x\n"
        "def worker():\n"
        "    if whereis(SnapOwnerWorker) == None:\n"
        "        self().register(SnapOwnerWorker)\n"
        "    match receive():\n"
        '        case (who, "get"):\n'
        "            send(who, (Ok, x))\n"
        "            worker()\n"
        "        case _:\n"
        "            worker()\n"
        "pid = spawn(worker)\n"
        "sleep(50)\n"
        "x"
    )
    query_worker = (
        'send(whereis(SnapOwnerWorker), (self(), "get"))\n'
        "match receive():\n"
        "    case (Ok, n):\n"
        "        n"
    )
    nb = _notebook(
        tmp_path, ("a", process_a), ("h_owner", "h = g"), ("b", "1"), ("w_q", query_worker),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    run_ok(runner, nb, "h_owner")
    run_ok(runner, nb, "w_q", "1")
    run_ok(runner, nb, "b", "1")
    assert runner.session.last == "b" and runner.session.last != "a"

    new_a = process_a.replace("x = 1", "x = 2").replace("    x\n", "    x + 100\n")
    nb.put("a", new_a)
    run_ok(runner, nb, "a", "2")

    # new `g` sees new x, old captured `h` and the old process keep their snapshot
    assert runner.run_service("g()") == ("ok", "", "102")
    assert runner.run_service("h()") == ("ok", "", "1")
    run_ok(runner, nb, "w_q", "1")
    assert runner.session.values["x"].origin == "a"
    assert runner.run_service("x") == ("ok", "", "2")
