"""Repository notebooks and examples stay consistent with spec.md (§9.4)."""

from __future__ import annotations

import ast
import json
import pathlib
import subprocess
import sys

import pytest

from eel.cell import parse_cell
from eel.errors import EelError
from eel.notebook import RuntimeBinding, compile_cell_language, scan_declarations

ROOT = pathlib.Path(__file__).resolve().parent.parent

#: Intentional language-error example cell in examples.ipynb -> expected error substring.
EXPECTED_LANGUAGE_ERRORS = {
    "x = [1]\nx[0] = 2": "unsupported assignment pattern",
}


def _comprehension_target_names(source: str) -> set[str]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.ListComp, ast.DictComp, ast.SetComp, ast.GeneratorExp)):
            for gen in node.generators:
                for n in ast.walk(gen.target):
                    if isinstance(n, ast.Name):
                        names.add(n.id)
    return names


def _check_notebook(path: pathlib.Path, expected_positive_min: int, expected_errors_map: dict | None = None) -> int:
    expected_errors_map = expected_errors_map or {}
    data = json.loads(path.read_text(encoding="utf-8"))
    code_cells = []
    for raw in data["cells"]:
        if raw.get("cell_type") != "code":
            continue
        src = raw.get("source", "")
        if isinstance(src, list):
            src = "".join(src)
        src = src.replace("\r\n", "\n").replace("\r", "\n")
        code_cells.append(src)

    # Union of declarations and imports of OTHER code cells (never read just above).
    all_names: set[str] = set()
    all_imports: dict = {}
    from eel import frontend
    per_cell_names = []
    per_cell_imports = []
    for src in code_cells:
        sc = scan_declarations(src)
        imps = frontend._collect_imports(parse_cell(src)[0])
        per_cell_names.append((sc.names, sc.imports))
        per_cell_imports.append(imps)
        all_names |= (sc.names - sc.imports)
        all_imports.update(imps)

    positives = 0
    expected_errors = 0
    for idx, src in enumerate(code_cells):
        others_names: set[str] = set()
        others_imports: dict = {}
        for j, (nm, imp_names) in enumerate(per_cell_names):
            if j == idx:
                continue
            others_names |= (nm - imp_names)
            others_imports.update(per_cell_imports[j])
        comp_targets = _comprehension_target_names(src)
        # Exclude comprehension targets of THIS cell from external live_values.
        external_values = (others_names - comp_targets)
        own_decls = per_cell_names[idx][0]
        live_values = {
            name: RuntimeBinding("nb", arity=None)
            for name in (external_values - own_decls)
        }
        live_imports = {
            name: imp for name, imp in all_imports.items()
            if name not in own_decls
        }
        normalized = src.rstrip("\n")
        if normalized in expected_errors_map:
            expected_sub = expected_errors_map[normalized]
            with pytest.raises(EelError) as ei:
                compile_cell_language(src, own_decls, live_values, live_imports)
            assert expected_sub in str(ei.value), (str(ei.value), expected_sub)
            expected_errors += 1
        else:
            compile_cell_language(src, own_decls, live_values, live_imports)
            positives += 1

    assert expected_errors == len(expected_errors_map), (
        f"{path.name}: expected {len(expected_errors_map)} intentional errors, "
        f"got {expected_errors}; EXPECTED_LANGUAGE_ERRORS map out of sync with notebook"
    )
    assert positives >= expected_positive_min, (path.name, positives)
    return positives


def test_stdlib_examples_notebook_all_code_cells_pass():
    positives = _check_notebook(ROOT / "stdlib-examples.ipynb", 27, {})
    assert positives >= 27


def test_examples_notebook_cells_match_expected_map():
    positives = _check_notebook(ROOT / "examples.ipynb", 42, EXPECTED_LANGUAGE_ERRORS)
    assert positives >= 42


def test_new_language_capabilities_compile_in_cells():
    # Single-branch match and zip of 0/1/3 arguments in cell language pass.
    for code in (
        "match 1:\n    case y:\n        z = y\nz\n",
        "a = zip()\nb = zip([1, 2])\nc = zip([1], [2], [3])\n(a, b, c)\n",
    ):
        sc = scan_declarations(code)
        compile_cell_language(code, sc.names, {}, {})


def test_hello_example_builds_and_runs_from_copy(tmp_path):
    import shutil

    work = tmp_path / "hello-copy"
    shutil.copytree(ROOT / "examples" / "hello", work)
    b = subprocess.run(
        [sys.executable, "-m", "eel", "build", str(work)],
        cwd=str(tmp_path), capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    assert b.returncode == 0, b.stderr + b.stdout
    r = subprocess.run(
        [sys.executable, "-m", "eel", "run", str(work), "hello", "main"],
        cwd=str(tmp_path), capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    assert r.returncode == 0, r.stderr + r.stdout
    assert "hello, world" in r.stdout
