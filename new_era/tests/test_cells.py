"""Notebook cells through the real `Runner` (new era).

The saved `.ipynb` is the source of truth; a cell sees every successfully executed
cell regardless of position; declarations are unique and fresh; the runtime is
synchronized with the document before every execution.  See `cells-spec.md`.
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


# --- 3. ownership is unique -----------------------------------------------------------------


def test_duplicate_declaration_invalidates_the_document(tmp_path, start_runner):
    nb = _notebook(
        tmp_path, ("a", "x = 1"), ("b", "x = 2"), ("c", "1 + 1")
    )
    runner = start_runner(nb)
    message = _error(run_cell(runner, nb, "c"), "name 'x'", "cell 1", "id a",
                     "cell 2", "id b")
    assert "declared in" in message

    # after removing one declaration the document works again
    nb.put("b", "y = 2")
    run_ok(runner, nb, "c", "2")
    run_ok(runner, nb, "b", "2")


def test_identical_imports_in_two_cells_conflict(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "from Lists import map"),
        ("b", "from Lists import map"),
        ("c", "1 + 1"),
    )
    runner = start_runner(nb)
    _error(run_cell(runner, nb, "c"), "name 'map'", "declared in")
    nb.delete("b")
    run_ok(runner, nb, "c", "2")


# --- 4. only definitely-bound names are declarations -----------------------------------------


def test_only_definitely_bound_names_are_declared(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "if flag:\n    x = 1"), ("b", "x = 2"))
    runner = start_runner(nb)
    # D(a) is empty, so b may declare x even though a mentions it
    run_ok(runner, nb, "b", "2")
    _error(run_cell(runner, nb, "a"), "name 'flag' is not defined")

    nb.put("a", "if flag:\n    x = 1\nelse:\n    x = 2")
    _error(run_cell(runner, nb, "b"), "name 'x'", "cell 1", "cell 2")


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
    declarations of the cell's other statements still count for ownership."""
    from eel.notebook import scan_declarations

    assert scan_declarations("x = 1\ny = 2\n__eel_match__(1)").names == frozenset({"x", "y"})

    nb = _notebook(
        tmp_path, ("a", "x = 1\n__eel_match__(1)"), ("b", "x = 9"), ("c", "1 + 1")
    )
    runner = start_runner(nb)
    _error(run_cell(runner, nb, "c"), "name 'x'", "cell 1", "id a", "cell 2", "id b")

    # on its own the cell is still rejected by the language
    alone = _notebook(tmp_path, ("a", "x = 1\n__eel_match__(1)"), ("c", "x"))
    runner2 = start_runner(alone)
    _error(run_cell(runner2, alone, "a"), "reserved by the compiler")
    _error(run_cell(runner2, alone, "c"), "name 'x' is not defined")


# --- 5/6. re-executing an owner is fresh; old value is not readable --------------------------


def test_redeclaring_owner_is_fresh_and_replaces_other_cells_view(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "x"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    run_ok(runner, nb, "b", "1")
    nb.put("a", "x = 2")
    run_ok(runner, nb, "a", "2")
    run_ok(runner, nb, "b", "2")


def test_owner_cannot_read_its_old_value(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "x"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    nb.put("a", "x = x + 1")
    _error(run_cell(runner, nb, "a"),
           "name 'x' cannot be read in the cell that declares it")
    # the failed execution leaves the old live binding in place
    run_ok(runner, nb, "b", "1")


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
    run_ok(runner, nb, "a", "2")
    run_ok(runner, nb, "b", "2")


# --- 8. removing a declaration removes the live binding --------------------------------------


def test_removing_a_declaration_removes_it_from_the_runtime(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "x"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    run_ok(runner, nb, "b", "1")

    nb.put("a", "y = 1")  # the declaration of x disappeared; a was not executed
    _error(run_cell(runner, nb, "b"), "name 'x' is not defined")


def test_deleting_the_owner_removes_its_names(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "x"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    nb.delete("a")
    _error(run_cell(runner, nb, "b"), "name 'x' is not defined")


def test_synchronization_removes_the_binding_from_the_repl_too(tmp_path, start_runner):
    """The document sync removes the runtime binding itself (cells-spec.md §3.3, step 6):
    a value the model no longer shows must not linger in the REPL until the kernel stops."""
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "y = 2"), ("c", "x"), ("d", "y"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    run_ok(runner, nb, "b", "2")
    assert repl_has_binding(runner.repl, "x")
    assert repl_has_binding(runner.repl, "y")

    nb.put("a", "z = 1")  # x lost its owner; a was not executed
    _error(run_cell(runner, nb, "c"), "name 'x' is not defined")
    assert not repl_has_binding(runner.repl, "x")
    assert repl_has_binding(runner.repl, "y")  # the other bindings stay
    run_ok(runner, nb, "d", "2")

    run_ok(runner, nb, "a", "1")               # z is fixed in the REPL
    assert repl_has_binding(runner.repl, "z")
    nb.delete("a")
    run_ok(runner, nb, "d", "2")               # a successful cell synchronizes as well
    assert not repl_has_binding(runner.repl, "z")


# --- 9. changing the owner does not inherit the old value ------------------------------------


def test_changing_the_owner_does_not_inherit_the_old_value(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "x"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    nb.delete("a")
    nb.put("c", "x = 5")
    _error(run_cell(runner, nb, "b"), "name 'x' is not defined")
    run_ok(runner, nb, "c", "5")
    run_ok(runner, nb, "b", "5")

    # even a new owner that tries to read x does not get the old value
    nb.put("c", "x = x + 1")
    _error(run_cell(runner, nb, "c"),
           "name 'x' cannot be read in the cell that declares it")


# --- 10. imports ------------------------------------------------------------------------------


def test_imports_are_fixed_only_after_successful_execution(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "from Lists import map"),
        ("b", "map(lambda x: x + 1, [1, 2])"),
    )
    runner = start_runner(nb)
    _error(run_cell(runner, nb, "b"), "name 'map' is not defined")
    run_ok(runner, nb, "a", "")
    run_ok(runner, nb, "b", "[2,3]")


def test_import_target_edit_keeps_the_live_alias_until_execution(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "from Lists import map"),
        ("b", "map(lambda x: x + 1, [1, 2])"),
        ("c", "map([1, 2, 3])"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "")
    run_ok(runner, nb, "b", "[2,3]")

    # same alias, new target; a is saved but not executed
    nb.put("a", "from Lists import reverse as map")
    run_ok(runner, nb, "b", "[2,3]")

    # executing a fixes the new target: map is now lists:reverse/1
    run_ok(runner, nb, "a", "")
    run_ok(runner, nb, "c", "[3,2,1]")


def test_import_alias_disappearing_is_removed_at_synchronization(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "from Lists import map"),
        ("b", "map(lambda x: x + 1, [1, 2])"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "")
    run_ok(runner, nb, "b", "[2,3]")
    nb.put("a", "x = 1")  # the alias declaration is gone, a was not executed
    _error(run_cell(runner, nb, "b"), "name 'map' is not defined")


# --- 11. functions ----------------------------------------------------------------------------


def test_functions_own_the_whole_name(tmp_path, start_runner):
    nb = _notebook(
        tmp_path, ("a", "def f(x):\n    x"), ("b", "def f(x, y):\n    x + y"),
        ("c", "1 + 1"),
    )
    runner = start_runner(nb)
    _error(run_cell(runner, nb, "c"), "name 'f'", "declared in")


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
    run_ok(runner, nb, "b")  # f/1 is a function value
    run_ok(runner, nb, "c", "1")

    # change the arity in the saved document but do not run it
    nb.put("a", "def f(x, y):\n    x + y")
    run_ok(runner, nb, "b")  # old arity stays live
    run_ok(runner, nb, "c", "1")

    run_ok(runner, nb, "a", "")
    _error(run_cell(runner, nb, "b"), "function f/1 is not defined")
    _error(run_cell(runner, nb, "c"), "badarity")


def test_executing_cell_does_not_read_the_old_function(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "def f(x):\n    x"),
        ("b", "f(1)"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "")
    run_ok(runner, nb, "b", "1")
    nb.put("a", "f(1)\ndef f(x):\n    x + 1")
    _error(run_cell(runner, nb, "a"), "name 'f' cannot be read")
    run_ok(runner, nb, "b", "1")  # old f is still live


def test_deleting_function_owner_removes_all_arities(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "def f(x):\n    x"),
        ("b", "f(1)"),
        ("c", "f/1"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "")
    run_ok(runner, nb, "b", "1")
    nb.delete("a")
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

    nb.put("a", "x = 1")  # the builtin declaration disappeared
    assert run_cell(runner, nb, "b") == ("ok", "3\n", "")


# --- 13. stale values -------------------------------------------------------------------------


def test_stale_values_are_not_invalidated(tmp_path, start_runner):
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
    run_ok(runner, nb, "a", "2")
    run_ok(runner, nb, "c", "2")
    run_ok(runner, nb, "b", "3")
    run_ok(runner, nb, "c", "3")

    nb.put("a", "z = 1")
    run_ok(runner, nb, "c", "3")  # x is gone, y is untouched
    _error(run_cell(runner, nb, "b"), "name 'x' is not defined")


# --- 14. execution errors fix nothing ---------------------------------------------------------


def test_runtime_error_fixes_no_declarations_but_keeps_sync_removals(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "x = 1"),
        ("b", "y = 2"),
        ("c", "x"),
        ("d", "y"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    run_ok(runner, nb, "b", "2")
    run_ok(runner, nb, "c", "1")
    run_ok(runner, nb, "d", "2")

    nb.put("a", "x = 2\nz = 3\n1 / 0")  # keeps x, adds z, fails
    _error(run_cell(runner, nb, "a"), "badarith")
    run_ok(runner, nb, "c", "1")       # old x stays
    nb.put("c", "z")
    _error(run_cell(runner, nb, "c"), "name 'z' is not defined")

    nb.put("b", "w = 1")               # y disappeared from b, b is not run
    nb.put("d", "y")
    _error(run_cell(runner, nb, "d"), "name 'y' is not defined")


# --- 15. processes keep their snapshot and code version --------------------------------------


def test_process_keeps_old_values_and_code(tmp_path, start_runner):
    process_cell = (
        "x = 1\n"
        "def worker():\n"
        "    match receive():\n"
        '        case (who, "get"):\n'
        "            send(who, (Ok, x))\n"
        "            worker()\n"
        "        case _:\n"
        "            worker()\n"
        "pid = spawn(worker)\n"
        "pid"
    )
    receive_cell = (
        "send(saved, (self(), \"get\"))\n"
        "match receive():\n"
        "    case (Ok, n):\n"
        "        n"
    )
    nb = _notebook(
        tmp_path,
        ("a", process_cell),
        ("b", "saved = pid"),
        ("c", receive_cell),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a")
    run_ok(runner, nb, "b")
    run_ok(runner, nb, "c", "1")

    nb.put("a", process_cell.replace("x = 1", "x = 2"))
    run_ok(runner, nb, "a")
    run_ok(runner, nb, "c", "1")  # the old process still has x = 1

    nb.delete("a")
    run_ok(runner, nb, "c", "1")  # deleting the cell did not kill the process


# --- 16. functions as values keep their code version ------------------------------------------


def test_function_value_keeps_its_old_code_version(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "x = 1\ndef f(y):\n    x + y"),
        ("b", "saved = f"),
        ("c", "saved(1)"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a")
    run_ok(runner, nb, "b")
    run_ok(runner, nb, "c", "2")

    nb.put("a", "x = 10\ndef f(y):\n    x * y")
    run_ok(runner, nb, "a")
    run_ok(runner, nb, "c", "2")
    nb.put("d", "f(1)")
    run_ok(runner, nb, "d", "10")


# --- 17. saved document and target errors -----------------------------------------------------


def test_missing_notebook_path_is_an_error(monkeypatch, start_runner):
    runner = start_runner(None)
    _error(runner.run("1 + 1"), "notebook path is not configured")


def test_notebook_path_sources_and_priority(tmp_path, monkeypatch, start_runner):
    first = _notebook(tmp_path, ("a", "x = 1"))
    second = _notebook(tmp_path, ("a", "x = 2"))

    monkeypatch.setenv("EEL_NOTEBOOK", str(first.path))
    runner = start_runner(second)  # EEL_NOTEBOOK has priority over explicit config
    run_ok(runner, first, "a", "1")
    _error(runner.run("x = 2", cell_id="a"), "does not match")

    monkeypatch.delenv("EEL_NOTEBOOK")
    monkeypatch.setenv("JPY_SESSION_NAME", str(second.path))
    runner2 = start_runner(None)
    run_ok(runner2, second, "a", "2")

    monkeypatch.delenv("JPY_SESSION_NAME")
    runner3 = start_runner(second)
    run_ok(runner3, second, "a", "2")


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


def test_code_cell_ids_are_required_and_unique(tmp_path, start_runner):
    path = tmp_path / "no-id.ipynb"
    path.write_text(
        json.dumps({
            "cells": [{"cell_type": "code", "source": "x = 1", "metadata": {}}],
            "metadata": {}, "nbformat": 4, "nbformat_minor": 5,
        }),
        encoding="utf-8",
    )
    _error(start_runner(path).run("x = 1"), "has no id")

    duplicate = _notebook(tmp_path, ("dup", "1 + 1"), ("dup", "2 + 2"))
    _error(start_runner(duplicate).run("1 + 1", cell_id="dup"),
           "duplicate cell id 'dup'", "cells 1 and 2")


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


def test_target_errors_and_trailing_newline(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1\n"), ("b", "y = 2\n"))
    runner = start_runner(nb)
    # trailing newline is not a difference
    assert runner.run("x = 1", cell_id="a") == ("ok", "", "1")
    # a different saved text is rejected, never replaced by the request — and the
    # message says what to do, since an unsaved edit is the everyday case
    _error(runner.run("x = 9", cell_id="a"), "does not match", "save the notebook")
    _error(runner.run("x = 1", cell_id="nope"), "not in the saved notebook",
           "save the notebook")
    _error(runner.run("y = 1", cell_id=None), "cannot identify", "save the notebook")


def test_ambiguous_code_without_cell_id_and_cell_id_overrides(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "1 + 1"), ("b", "1 + 1"))
    runner = start_runner(nb)
    _error(runner.run("1 + 1"), "cannot identify", "cell 1", "cell 2")
    assert runner.run("1 + 1", cell_id="a") == ("ok", "", "2")

    two_empty = _notebook(tmp_path, ("e1", ""), ("e2", ""))
    runner2 = start_runner(two_empty)
    _error(runner2.run(""), "cannot identify")
    assert runner2.run("", cell_id="e1") == ("ok", "", "")


# --- 18. insertion/deletion/reordering while the kernel runs ---------------------------------


def test_insertion_reserves_names_before_execution(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "y"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    nb.put("c", "y = 5")  # inserted, not executed
    _error(run_cell(runner, nb, "b"), "name 'y' is not defined")
    run_ok(runner, nb, "c", "5")
    run_ok(runner, nb, "b", "5")

    # a conflicting insertion makes the whole document invalid
    nb.put("d", "x = 3")
    _error(run_cell(runner, nb, "b"), "name 'x'", "declared in")
    nb.delete("d")
    run_ok(runner, nb, "b", "5")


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


def test_syntax_error_in_another_cell_blocks_everything(tmp_path, start_runner):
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
    _error(run_cell(runner, nb, "c"), "cell 2", "id b")
    nb.put("b", "z = 2")
    run_ok(runner, nb, "c", "1")  # the runtime did not change meanwhile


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


def test_language_error_in_target_keeps_synchronization_removals(tmp_path, start_runner):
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
    _error(run_cell(runner, nb, "d"), "name 'y' is not defined")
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
    _error(run_cell(runner, nb, "c"), "name 'g'", "declared in")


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
    run_ok(runner, nb, "b", "5")

    nb.put("a", "@dec\ndef g(x):\n    x * 3")
    run_ok(runner, nb, "a")
    run_ok(runner, nb, "b", "7")

    nb.put("d", "bad = lambda a, b: a")
    nb.put("a", "@bad\ndef g(x):\n    x")
    run_ok(runner, nb, "d")
    _error(run_cell(runner, nb, "a"), "badarity")
    # the cell's earlier live binding of g stays in place after the failed run
    run_ok(runner, nb, "b", "7")

    nb.put("e", "@bad\ndef h(x):\n    x")
    nb.put("f", "h(1)")
    _error(run_cell(runner, nb, "e"), "badarity")
    _error(run_cell(runner, nb, "f"), "name 'h'")


# --- 29. diagnostics --------------------------------------------------------------------------


def test_ownership_diagnostics_include_positions_and_ids(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("first", "1 + 1"),
        ("second", "dup = 1"),
        ("third", "dup = 2"),
    )
    runner = start_runner(nb)
    message = _error(run_cell(runner, nb, "first"),
                     "name 'dup'", "cell 2 (id second)", "cell 3 (id third)")
    assert "cell 1" not in message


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
    run_ok(runner, nb, "b")
    run_ok(runner, nb, "a")  # the same code again: a new module/version
    run_ok(runner, nb, "c", "2")


def test_debug_path_also_gets_a_new_module_each_execution(tmp_path, start_runner):
    class FakeBridge:
        def __init__(self):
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
    bridge = FakeBridge()
    source_path = str(tmp_path / "eel_cell_1.eel")

    def debug_run(cell_id):
        return runner.run_debug(
            nb.code(cell_id), (0, "eel_cell_1.eel", source_path), bridge,
            cell_id=cell_id,
        )

    assert debug_run("a")[0] == "ok"
    assert debug_run("b")[0] == "ok"
    nb.put("a", "x = 10\ndef f(y):\n    x * y")
    assert debug_run("a")[0] == "ok"
    assert run_cell(runner, nb, "c") == ("ok", "", "2")
    versions = ["eel_cell_1.eel", "eel_cell_2.eel", "eel_cell_3.eel"]
    assert [pathlib.Path(path).name for path in bridge.paths] == versions
    # the IDE's breakpoints live on the stable path; each version gets its own
    assert [(old, pathlib.Path(new).name) for old, new in bridge.retargets] == [
        (source_path, name) for name in versions
    ]
