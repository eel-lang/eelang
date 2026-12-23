"""Differential corpus tests: batch build and single `erl` per run (spec.md §9.2)."""

from __future__ import annotations

import ast
import pathlib
import subprocess

import pytest

from eel import compiler
from eel.toolchain import find_erl

from oracle import run_cpython
from platform_support import needs_erl

PROGRAMS = pathlib.Path(__file__).parent / "differential_programs"


def test_corpus_composition_has_required_constructs():
    files = sorted(PROGRAMS.glob("*.eel"))
    assert len(files) >= 19, f"expected expanded corpus, got {len(files)} files"
    has_comp = has_guard_case = has_single_case = False
    has_lists_import = has_zip_or_enum = False
    for p in files:
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.ListComp, ast.DictComp)):
                has_comp = True
            elif isinstance(node, ast.Match):
                if any(c.guard is not None for c in node.cases):
                    has_guard_case = True
                if len(node.cases) == 1:
                    has_single_case = True
            elif isinstance(node, ast.ImportFrom) and node.module == "Lists":
                has_lists_import = True
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id in ("zip", "enumerate"):
                    has_zip_or_enum = True
    assert has_comp, "corpus lacks comprehensions"
    assert has_guard_case, "corpus lacks case guards"
    assert has_single_case, "corpus lacks single-branch match"
    assert has_lists_import, "corpus lacks `from Lists import ...`"
    assert has_zip_or_enum, "corpus lacks zip/enumerate"


@needs_erl
def test_corpus_batch_matches_cpython_in_one_erl(tmp_path):
    erl = find_erl()
    assert erl is not None
    files = sorted(PROGRAMS.glob("*.eel"))
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    sources = []
    for p in files:
        src = p.read_text(encoding="utf-8")
        (src_dir / p.name).write_text(src, encoding="utf-8")
        sources.append(src)

    # One compiler.build for the whole corpus batch.
    compiler.build(tmp_path)
    ebin = tmp_path / "build" / "dev" / "erlang" / tmp_path.name / "ebin"
    assert ebin.is_dir()

    stems = [p.stem for p in files]
    parts = []
    for idx, stem in enumerate(stems):
        parts.append(
            f'io:format("~cBEGIN m~w~n", [30, {idx}]), '
            f'(fun() -> try {stem}:main() catch C:R -> io:format("EEL_CRASH ~p ~p~n", [C, R]) end end)(), '
            f'io:format("~cEND m~w~n", [30, {idx}])'
        )
    script = ", ".join(parts) + ", halt(0)."
    proc = subprocess.run(
        [erl, "-noshell", "-pa", str(ebin), "-eval", script],
        cwd=str(tmp_path), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120,
    )
    out = proc.stdout
    problems = []
    for idx, (name, src) in enumerate(zip(stems, sources)):
        begin_b = f"\x1eBEGIN m{idx}\n".encode("utf-8")
        end_b = f"\x1eEND m{idx}\n".encode("utf-8")
        b = out.find(begin_b)
        e = out.find(end_b, b + len(begin_b)) if b >= 0 else -1
        expected = run_cpython(src)
        actual = (
            out[b + len(begin_b):e].decode("utf-8", errors="replace")
            if b >= 0 and e >= 0
            else f"<missing markers, rc={proc.returncode}, stderr={proc.stderr.decode('utf-8', errors='replace')[-500:]}>"
        )
        if actual != expected or "EEL_CRASH" in actual:
            problems.append(
                f"corpus file {name}.eel:\nexpected={expected!r}\nactual={actual!r}\nsource:\n{src}"
            )
    assert proc.returncode == 0 and not problems, "\n\n".join(problems[:5])
