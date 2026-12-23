"""Shared Python/plugin conformance corpus and table checks (spec.md §9.3)."""

from __future__ import annotations

import json
import pathlib
import re

import pytest

from eel import analysis, compiler, frontend, notebook
from eel.cell import parse_cell
from eel.errors import EelError

CONF_DIR = pathlib.Path(__file__).resolve().parent / "conformance"


def _case_files():
    return sorted(p for p in CONF_DIR.glob("*.json") if p.name != "tables.json")


def _all_cases():
    out = []
    for p in _case_files():
        for obj in json.loads(p.read_text(encoding="utf-8")):
            out.append((p.name, obj))
    return out


def test_conformance_files_are_nonempty_and_well_formed():
    files = _case_files()
    assert files, "no conformance json files found"
    for p in files:
        data = json.loads(p.read_text(encoding="utf-8"))
        assert isinstance(data, list) and data, p.name
        for obj in data:
            assert {"name", "source", "context", "expected"} <= set(obj)
            assert obj["context"] in ("module", "cell")
            if obj["context"] == "cell":
                assert obj["source"].strip(), f"{obj['name']}: empty cell source"
            if "notebook_cells" in obj:
                assert isinstance(obj["notebook_cells"], list)


def _run_one_case(obj):
    source = obj["source"]
    ctx = obj["context"]
    try:
        if ctx == "module":
            compiler.parse_source(source, "conformance_case.eel", name="ConformanceCase")
            return []
        # cell language pass only (no ownership `prepare`, no execution)
        declarations = notebook.scan_declarations(source).names
        live_values = {}
        live_imports = {}
        for s in obj.get("notebook_cells", ()):
            sc = notebook.scan_declarations(s)
            for name in (sc.names - sc.imports):
                live_values[name] = notebook.RuntimeBinding("nb", arity=None)
            for alias, imp in frontend._collect_imports(parse_cell(s)[0]).items():
                live_imports[alias] = imp
        notebook.compile_cell_language(source, declarations, live_values, live_imports)
        return []
    except EelError as exc:  # CompilerBug is a subclass of EelError
        return [str(exc)]
    # Any other exception propagates with full pytest traceback — test fails (§9.3).


def test_conformance_cases_match_expected():
    all_cases = _all_cases()
    assert len(all_cases) >= 35
    failures = []
    for fname, obj in all_cases:
        diags = _run_one_case(obj)
        expected = obj["expected"]
        ok = False
        if expected == "ok":
            ok = (diags == [])
        else:
            ok = any(expected in d for d in diags)
            if ok and obj.get("message_regex"):
                rx = obj["message_regex"]
                ok = any(re.search(rx, d) for d in diags)
        if not ok:
            failures.append(
                f"{fname}::{obj['name']}\nsource:\n{obj['source']}\n"
                f"expected: {expected!r}, got diagnostics: {diags}"
            )
    assert not failures, "\n\n".join(failures)


def test_language_tables_match_checked_in_reference():
    data = json.loads((CONF_DIR / "tables.json").read_text(encoding="utf-8"))
    expected_keys = {
        "BUILTINS", "RESERVED_NAMES", "RESERVED_BINDINGS", "ERROR_KINDS",
        "TYPE_CHECKERS", "RESERVED_MODULE_ATOMS", "METHODS",
    }
    assert set(data) == expected_keys
    assert data["BUILTINS"] == sorted(frontend.BUILTINS)
    assert data["RESERVED_NAMES"] == sorted(frontend.RESERVED_NAMES)
    assert data["RESERVED_BINDINGS"] == sorted(frontend.RESERVED_BINDINGS)
    assert data["ERROR_KINDS"] == sorted(frontend.ERROR_KINDS)
    assert data["TYPE_CHECKERS"] == list(frontend.TYPE_CHECKERS)
    assert data["RESERVED_MODULE_ATOMS"] == sorted(frontend.RESERVED_MODULE_ATOMS)
    assert {tuple(p) for p in data["METHODS"]} == set(analysis.KNOWN_METHODS)
