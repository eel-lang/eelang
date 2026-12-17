"""The stdlib examples notebook runs top to bottom through the real kernel runner."""

from __future__ import annotations

import json
import pathlib

from platform_support import needs_erl

ROOT = pathlib.Path(__file__).resolve().parent.parent
NOTEBOOK = ROOT / "stdlib-examples.ipynb"


@needs_erl
def test_stdlib_examples_notebook_executes():
    from eel.kernel import Runner

    document = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    code_cells = [
        cell for cell in document["cells"] if cell.get("cell_type") == "code"
    ]
    assert code_cells
    runner = Runner(notebook=str(NOTEBOOK))
    try:
        for cell in code_cells:
            source = "".join(cell["source"])
            status, _printed, value = runner.run(source, cell_id=cell["id"])
            assert status == "ok", (cell["id"], value)
    finally:
        runner.close()
