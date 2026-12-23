from __future__ import annotations

import time

import pytest

from eel import compiler, emit, etf
from eel.errors import EelError
from platform_support import needs_erl, run_module


def _guard_module(k: int, mixed: bool) -> str:
    names = ", ".join(f"a{i}" for i in range(k))
    if not mixed:
        g = " and ".join(f"a{i} == {i}" for i in range(k))
    else:
        parts = [f"a{i} == {i}" for i in range(k)]
        g = parts[0]
        for i in range(1, k):
            g = g + (" and " if i % 2 else " or ") + parts[i]
    return (
        f"def f({names}):\n"
        f"    match a0:\n"
        f"        case _ if {g}:\n"
        f"            1\n"
        f"        case _:\n"
        f"            0\n"
    )


def test_guard_bool_chain_form_growth_is_linear():
    for mixed in (False, True):
        counts = {}
        sizes = {}
        for k in (10, 12, 20, 24):
            src = _guard_module(k, mixed)
            t0 = time.monotonic()
            forms = compiler.compile_source(src, "src/grow_g.eel", "GrowG")
            elapsed = time.monotonic() - t0
            if k == 24:
                assert elapsed < 3.0
            counts[k] = emit._count_form_nodes(forms)
            sizes[k] = len(etf.encode(forms))
        assert counts[20] / counts[10] < 8
        assert counts[24] / counts[12] < 8
        assert sizes[20] / sizes[10] < 8
        assert sizes[24] / sizes[12] < 8


def test_or_pattern_tuple_form_growth_is_linear():
    def measure(n):
        pat = "(" + ", ".join(f"{i} | {i + 100}" for i in range(n)) + ")"
        src = f"def f(v):\n    match v:\n        case {pat}:\n            1\n        case _:\n            0\n"
        forms = compiler.compile_source(src, "src/or_grow.eel", "OrGrow")
        return emit._count_form_nodes(forms), len(etf.encode(forms))

    n4, b4 = measure(4)
    n8, b8 = measure(8)
    n16, b16 = measure(16)
    assert n16 / n8 < 8
    assert b16 / b8 < 8
    assert n8 / n4 < 8
    assert b8 / b4 < 8


@needs_erl
def test_guard_value_pos_bool_op_rejected_and_not_allowed():
    for g in ["(x and 1) == 1", "1 + (a or b)", "-(a and b)", "[(a and b)]", "[a and b]"]:
        src = (
            f"def f(x, a, b):\n"
            f"    match x:\n"
            f"        case _ if {g}:\n"
            f"            1\n"
            f"        case _:\n"
            f"            0\n"
        )
        with pytest.raises(EelError) as ei:
            compiler.compile_source(src, "src/g.eel", "G")
        assert "a guard cannot compute" in ei.value.message
        assert ei.value.line is not None

    for g in ["(a and b) or not c", "not (a and b)", "not (a or b) and (a or c)"]:
        compiler.compile_source(
            f"def f(x, a, b, c):\n    match x:\n        case _ if {g}:\n            1\n        case _:\n            0\n",
            "src/g2.eel", "G2",
        )
    compiler.compile_source(
        "def f(x, a, b):\n    match x:\n        case _ if 1 + (not b):\n            1\n        case _:\n            0\n",
        "src/g3.eel", "G3",
    )

    src = (
        "def f(x, a, b, c):\n"
        "    match x:\n"
        "        case _ if (a and b) or not c:\n"
        "            10\n"
        "        case _:\n"
        "            20\n"
    )
    assert run_module(src, ["m:f(0, 1, 0, 0)", "m:f(0, 1, 1, 1)", "m:f(0, 0, 1, 0)", "m:f(0, 0, 1, 1)"]) == ["10", "10", "10", "20"]


def test_ast_nesting_over_500_rejected_with_line():
    expr = "1" + " ** 1" * 600
    with pytest.raises(EelError) as ei:
        compiler.compile_source(f"def f():\n    {expr}\n", "src/deep.eel", "Deep")
    assert "nested too deeply" in str(ei.value)
    assert isinstance(ei.value.line, int) and ei.value.line >= 1


def test_form_node_ceiling_rejects_2m_plus_nodes_early(monkeypatch):
    t0 = time.monotonic()
    assert emit._count_form_nodes([(1, 2)] * 2_000_001) > 2_000_000
    assert time.monotonic() - t0 < 2.0
    assert emit._count_form_nodes([(1, 2)] * 100) == 100
    monkeypatch.setattr("eel.emit._count_form_nodes", lambda root, limit=2_000_000: limit + 1)
    with pytest.raises(EelError) as ei:
        compiler.compile_source("def f():\n    1\n", "src/cap.eel", "Cap")
    assert "generated code is too large" in str(ei.value)
    assert ei.value.line == 1
