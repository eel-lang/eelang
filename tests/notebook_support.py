"""A small `.ipynb` builder for the notebook tests."""

from __future__ import annotations

import json
import pathlib

from eel.emit import variable_name
from eel.forms import atom, call_, clause, fun_, var


class Notebook:
    """A saved `.ipynb` whose code cells a test can edit, move or delete."""

    def __init__(self, path, cells=()):
        self.path = pathlib.Path(path)
        self.cells: list[tuple[str, str]] = list(cells)
        self.save()

    def save(self) -> None:
        document = {
            "cells": [
                {
                    "cell_type": "code",
                    "id": cell_id,
                    "source": source,
                    "metadata": {},
                    "execution_count": None,
                    "outputs": [],
                }
                for cell_id, source in self.cells
            ],
            "metadata": {},
            "nbformat": 4,
            "nbformat_minor": 5,
        }
        self.path.write_text(json.dumps(document), encoding="utf-8")

    def put(self, cell_id: str, source: str) -> None:
        for index, (existing, _source) in enumerate(self.cells):
            if existing == cell_id:
                self.cells[index] = (cell_id, source)
                break
        else:
            self.cells.append((cell_id, source))
        self.save()

    def delete(self, cell_id: str) -> None:
        self.cells = [(i, s) for i, s in self.cells if i != cell_id]
        self.save()

    def move(self, cell_id: str, index: int) -> None:
        for position, (existing, source) in enumerate(self.cells):
            if existing == cell_id:
                self.cells.pop(position)
                self.cells.insert(index, (cell_id, source))
                break
        self.save()

    def code(self, cell_id: str) -> str:
        for existing, source in self.cells:
            if existing == cell_id:
                return source
        raise KeyError(cell_id)

    def runner(self):
        from eel.kernel import Runner

        return Runner(notebook=str(self.path))


def run_cell(runner, notebook: Notebook, cell_id: str):
    """Execute a saved cell by id (the way the kernel does for a saved document)."""
    return runner.run(notebook.code(cell_id), cell_id=cell_id)


def run_ok(runner, notebook: Notebook, cell_id: str, value=None):
    status, printed, text = run_cell(runner, notebook, cell_id)
    assert status == "ok", (cell_id, text)
    if value is not None:
        assert text == value
    return text


def repl_has_binding(repl, name: str) -> bool:
    """Whether the REPL itself still holds the binding of `name`.

    The model (`NotebookSession`) decides which names a cell sees, so a binding left in
    the REPL by mistake is invisible to the cells.  This looks at the REPL directly: a
    raw cell whose only argument is the variable evaluates while the binding exists and
    fails with `unbound_var` once it is gone.
    """
    probe = var(1, variable_name(name))
    forms = [call_(1, fun_(1, [clause(1, [probe], [], [atom(1, "nil")])]), [probe])]
    status, _value = repl.eval_forms(forms)
    return status == "ok"
