"""The build graph: imports in the manifest, transitive rebuilds, the export index."""

from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import tempfile

import pytest

from eel.compiler import build
from eel.errors import EelError
from eel.term import Atom

from platform_support import BUILD_FLAGS, cli_build, needs_escript

ERL = shutil.which("erl")


def _project(files: dict) -> pathlib.Path:
    root = pathlib.Path(tempfile.mkdtemp())
    (root / "src").mkdir()
    for name, body in files.items():
        path = root / "src" / f"{name}.eel"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
    return root


def _manifest(root: pathlib.Path) -> dict:
    path = root / "build" / "dev" / "erlang" / root.name / "_eel_artefacts" / "build.json"
    return json.loads(path.read_text())["modules"]


def _mtime(root: pathlib.Path, name: str) -> float:
    return (root / "build" / "dev" / "erlang" / root.name / "ebin" / f"{name}.beam").stat().st_mtime_ns


@needs_escript
def test_manifest_records_imports_and_exports():
    root = _project({
        "a": "def f(x):\n    x\n\ndef g(x, y):\n    x\n",
        "b": "from a import f\ndef h(x):\n    f(x)\n",
    })
    build(root, daemon=False)
    manifest = _manifest(root)
    assert manifest["a"]["exports"] == {"f": [1], "g": [2]}
    assert manifest["a"]["imports"] == []
    assert manifest["b"]["imports"] == ["a"]


@needs_escript
def test_changed_module_rebuilds_dependents():
    root = _project({
        "a": "def f(x):\n    x\n",
        "b": "from a import f\ndef h(x):\n    f(x)\n",
        "c": "def other():\n    1\n",
    })
    build(root, daemon=False)
    before = {n: _mtime(root, n) for n in "abc"}

    src = root / "src" / "a.eel"
    src.write_text("def f(x):\n    x\n\ndef f2(y):\n    y\n")
    build(root, daemon=False)
    after = {n: _mtime(root, n) for n in "abc"}
    assert after["a"] != before["a"]
    assert after["b"] != before["b"]     # b imports a
    assert after["c"] == before["c"]     # c depends on nothing


@needs_escript
def test_transitive_rebuild():
    root = _project({
        "a": "def f(x):\n    x\n",
        "b": "from a import f\ndef h(x):\n    f(x)\n",
        "c": "from b import h\ndef k(x):\n    h(x)\n",
    })
    build(root, daemon=False)
    before = {n: _mtime(root, n) for n in "abc"}
    (root / "src" / "a.eel").write_text("def f(x):\n    x\n\ndef other():\n    2\n")
    build(root, daemon=False)
    after = {n: _mtime(root, n) for n in "abc"}
    assert all(after[n] != before[n] for n in "abc")


def test_cross_module_call_is_checked():
    root = _project({
        "a": "def f(x):\n    x\n",
        "b": "from a import f\ndef h(x):\n    f(x, x)\n",
    })
    with pytest.raises(EelError, match=r"module a has no function f/2 \(has: f/1\)"):
        build(root, daemon=False)


@needs_escript
def test_call_of_a_missing_function_is_checked():
    root = _project({
        "a": "def f(x):\n    x\n",
        "b": "from a import f\ndef h(x):\n    f(x)\n",
    })
    build(root, daemon=False)
    (root / "src" / "a.eel").write_text("def renamed(x):\n    x\n")
    with pytest.raises(EelError, match="module a has no function f/1"):
        build(root, daemon=False)


@needs_escript
def test_arity_overloading_is_recorded():
    root = _project({
        "a": "def f(x):\n    x\n\ndef f(x, y):\n    x\n",
        "b": "from a import f\ndef h(x):\n    (f(x), f(x, x))\n",
    })
    build(root, daemon=False)
    assert _manifest(root)["a"]["exports"] == {"f": [1, 2]}


@needs_escript
def test_erlang_module_import_is_not_a_project_dep():
    root = _project({"a": "from lists import reverse\ndef f(x):\n    reverse(x)\n"})
    build(root, daemon=False)
    assert _manifest(root)["a"]["imports"] == []


@pytest.mark.skipif(not ERL, reason="erl is not in PATH")
def test_two_module_build_after_rename():
    root = _project({
        "a": "def f():\n    42\n",
        "b": "from a import f\ndef g():\n    f()\n",
    })
    cli_build(root)
    ebin = root / "build" / "dev" / "erlang" / root.name / "ebin"
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval", 'io:format("~p~n", [b:g()]), halt().'],
        capture_output=True, text=True, check=True,
    )
    assert out.stdout.strip() == "42"


def test_module_alias_call_is_checked():
    root = _project({
        "a": "def f(x):\n    x\n",
        "b": "import a as u\ndef g(x):\n    u.f(x, x)\n",
    })
    with pytest.raises(EelError, match=r"module a has no function f/2 \(has: f/1\)"):
        build(root, daemon=False)


@needs_escript
def test_module_alias_call_with_right_arity_passes():
    root = _project({
        "a": "def f(x):\n    x\n",
        "b": "import a as u\ndef g(x):\n    u.f(x)\n",
    })
    build(root, daemon=False)  # no error
