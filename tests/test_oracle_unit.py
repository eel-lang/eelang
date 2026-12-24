"""Unit tests for the CPython differential oracle (spec.md §9.2, §26 (43))."""

from __future__ import annotations

import pathlib
import subprocess

from platform_support import ERL, needs_erl

from oracle import Atom, run_cpython


def test_atom_is_strict_and_distinct_from_str_int_bool_in_cpython():
    assert Atom("Ok") != "ok"
    assert Atom("Ok") != 1
    src = (
        "def main():\n"
        '    print(Ok == "ok")\n'
        "    print(Ok != 1)\n"
        "    print(True == 1)\n"
        '    print(len({Ok: 1, "ok": 2}))\n'
    )
    # All four expected lines exactly as norm §9.2 (BEAM check below matches too).
    expected = "False\nTrue\nFalse\n2\n"
    assert run_cpython(src) == expected


@needs_erl
def test_atom_strictness_and_atom_keys_match_on_beam(tmp_path):
    from eel.compiler import build

    src = (
        "def main():\n"
        '    print(Ok == "ok")\n'
        "    print(Ok != 1)\n"
        "    print(True == 1)\n"
        '    print(len({Ok: 1, "ok": 2}))\n'
    )
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "m.eel").write_text(src, encoding="utf-8")
    build(tmp_path)
    ebin = tmp_path / "build" / "dev" / "erlang" / tmp_path.name / "ebin"
    proc = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval", "m:main(), halt()."],
        cwd=str(tmp_path), capture_output=True, text=True,
        encoding="utf-8", timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.replace("\r\n", "\n") == "False\nTrue\nFalse\n2\n"


def test_from_lists_import_map_works_without_module_not_found():
    src = (
        "from Lists import map\n"
        "from Lists import map as lmap\n"
        "\n"
        "def main():\n"
        "    xs = [1, 2, 3]\n"
        "    print(map(lambda a: a + 1, xs))\n"
        "    print(lmap(lambda b: b * 2, xs))\n"
        "    print(Lists.map(lambda c: c - 1, [5, 6, 7]))\n"
    )
    assert run_cpython(src) == "[2, 3, 4]\n[2, 4, 6]\n[4, 5, 6]\n"


def test_repr_and_zip_and_range_shims_in_oracle():
    assert run_cpython("def main():\n    print(repr((1,)))\n    print(repr(()))\n") == "(1,)\n()\n"
    src = "def main():\n    print(zip())\n    print(zip([1, 2]))\n    print(range(0, 4, 2))\n"
    assert run_cpython(src) == "[]\n[(1,), (2,)]\n[0, 2]\n"


@needs_erl
def test_filter_shim_matches_beam(tmp_path):
    from eel.compiler import build

    src = (
        "def main():\n"
        "    print(filter(lambda x: x > 1, [1, 2, 3]))\n"
        "    print(filter(None, [0, 2, None, 3]))\n"
        "    print(filter(lambda x: x < 4, (1, 3, 4)))\n"
    )
    expected = "[2, 3]\n[2, 3]\n[1, 3]\n"
    assert run_cpython(src) == expected

    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "m.eel").write_text(src, encoding="utf-8")
    build(tmp_path)
    ebin = tmp_path / "build" / "dev" / "erlang" / tmp_path.name / "ebin"
    proc = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval", "m:main(), halt()."],
        cwd=str(tmp_path), capture_output=True, text=True,
        encoding="utf-8", timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.replace("\r\n", "\n") == expected
