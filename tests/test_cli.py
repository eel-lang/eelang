"""The CLI: eel compile (--forms / --erl / -o), eel build, eel run."""

from __future__ import annotations

import pathlib
import subprocess
import sys

import pytest

from eel import etf
from eel.compiler import compile_source
from platform_support import (
    BUILD_FLAGS, ERL, ROOT, cli, cli_build, needs_erl, needs_escript,
)


def test_compile_forms_is_exactly_one_etf_term(tmp_path):
    source_file = tmp_path / "hello.eel"
    source = 'def main():\n    "hi"\n'
    source_file.write_text(source)
    out = subprocess.run(
        [sys.executable, "-m", "eel", "compile", str(source_file), "--forms"],
        cwd=ROOT, capture_output=True,
    )
    assert out.returncode == 0, out.stderr
    expected = etf.encode(compile_source(source, str(source_file), "Hello"))
    assert out.stdout == expected
    assert out.stderr == b""


@needs_escript
def test_compile_erl_prints_erlang():
    out = subprocess.run(
        [sys.executable, "-m", "eel", "compile", str(pathlib.Path(ROOT) / "examples" / "hello" / "src" / "hello.eel"), "--erl"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert out.returncode == 0, out.stderr
    assert "-module(hello)." in out.stdout
    assert "main()" in out.stdout


@needs_erl
def test_compile_to_beam(tmp_path):
    project = tmp_path / "p"
    (project / "src").mkdir(parents=True)
    source_file = project / "src" / "hello.eel"
    source_file.write_text('def answer():\n    42\n')
    out_beam = tmp_path / "hello.beam"
    out = subprocess.run(
        [sys.executable, "-m", "eel", "compile", str(source_file), "-o", str(out_beam)],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert out.returncode == 0, out.stderr
    assert out_beam.exists()
    assert out.stdout == ""
    # load the beam and call answer/0
    result = subprocess.run(
        [ERL, "-noshell", "-eval", 'code:add_patha("' + str(tmp_path).replace("\\", "/") + '"), io:format("~p~n", [hello:answer()]), halt().'],
        capture_output=True, text=True, check=True,
    )
    assert result.stdout.strip() == "42"


def test_compile_option_errors(tmp_path):
    source_file = tmp_path / "m.eel"
    source_file.write_text("def f():\n    1\n")
    cases = [
        [str(source_file)],
        [str(source_file), "--forms", "--erl"],
        [str(source_file), "--forms", "-o", str(tmp_path / "m.beam")],
        [str(source_file), "--erl", "-o", str(tmp_path / "m.beam")],
    ]
    for args in cases:
        out = subprocess.run(
            [sys.executable, "-m", "eel", "compile", *args],
            cwd=ROOT, capture_output=True, text=True,
        )
        assert out.returncode == 1
        assert out.stderr.startswith("eel: ")


def test_compile_error_contract(tmp_path):
    source_file = tmp_path / "bad.eel"
    source_file.write_text("def f():\n    x =\n")
    out = subprocess.run(
        [sys.executable, "-m", "eel", "compile", str(source_file), "--forms"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert out.returncode == 1
    assert out.stderr.startswith("eel: ")
    assert "Traceback" not in out.stderr
    assert "SyntaxError" not in out.stderr
    assert ":2:" in out.stderr


def test_build_and_run(tmp_path):
    project = tmp_path / "app"
    (project / "src").mkdir(parents=True)
    (project / "src" / "hello.eel").write_text(
        'def hello():\n    "hi"\n\ndef echo(name):\n    name\n'
    )
    out = cli_build(project)
    ebin = project / "build" / "dev" / "erlang" / "app" / "ebin"
    assert (ebin / "hello.beam").exists()
    assert (ebin / "eel_rt.beam").exists()
    run = cli("run", str(project), "hello", "hello")
    assert run.returncode == 0
    assert run.stdout.strip() == "'hi'"
    run2 = cli("run", str(project), "hello", "echo", "привет")
    assert run2.returncode == 0
    assert "привет" in run2.stdout and "<<" not in run2.stdout
    # --force and --no-daemon are accepted no-ops
    assert cli("build", str(project), "--force", "--no-daemon").returncode == 0


@needs_erl
def test_run_reports_a_runtime_error_and_leaves_no_crash_dump(tmp_path):
    """A failing function ends `eel run` with a message and exit code 1: no Erlang
    "Runtime terminating" banner, no `erl_crash.dump` in the current directory."""
    import os
    import subprocess
    import sys

    project = tmp_path / "app"
    (project / "src").mkdir(parents=True)
    (project / "src" / "m.eel").write_text(
        "def boom():\n"
        "    x = 10.0 ** 400\n"
        '    print(x)\n'
        "    x\n"
        "\n"
        "def bye():\n"
        "    exit(1)\n"
    )
    cli_build(project)
    here = tmp_path / "cwd"
    here.mkdir()
    environ = dict(
        os.environ,
        PYTHONPATH=os.pathsep.join([str(ROOT)] + [os.environ["PYTHONPATH"]] if os.environ.get("PYTHONPATH") else []),
    )

    def run(function):
        return subprocess.run(
            [sys.executable, "-m", "eel", "run", str(project), "m", function, *BUILD_FLAGS],
            cwd=here, env=environ, capture_output=True, text=True,
        )

    failed = run("boom")
    assert failed.returncode == 1
    assert failed.stdout == ""
    assert failed.stderr.startswith("eel: runtime error: {error,badarith}")
    # where the error passed last in the module that was run
    assert " in m:boom/0 (" in failed.stderr
    assert failed.stderr.rstrip().endswith("m.eel:2)")
    assert "Runtime terminating" not in failed.stderr
    assert "erl_crash" not in failed.stderr
    assert list(here.iterdir()) == []

    exited = run("bye")
    assert (exited.returncode, exited.stdout, exited.stderr) == (
        1, "", "eel: runtime error: {exit,1}\n",
    )
    assert list(here.iterdir()) == []


def test_build_errors(tmp_path):
    out = cli("build", str(tmp_path / "missing"), check=False)
    assert out.returncode == 1
    assert out.stderr.startswith("eel: ")
    assert "src/" in out.stderr
    assert "Traceback" not in out.stderr
    project = tmp_path / "badapp"
    (project / "src").mkdir(parents=True)
    (project / "src" / "m.eel").write_text("def f():\n    for x in [1]:\n        x\n")
    out = cli_build(project, check=False)
    assert out.returncode == 1
    assert out.stderr.startswith("eel: src/m.eel:")
    assert "Traceback" not in out.stderr


def test_run_validates_names(tmp_path):
    project = tmp_path / "app"
    (project / "src").mkdir(parents=True)
    (project / "src" / "m.eel").write_text("def f():\n    1\n")
    assert cli("run", str(project), "Bad", "f", check=False).returncode == 1
    assert cli("run", str(project), "m", "Bad", check=False).returncode == 1
    assert cli("run", str(project), "missing", "f", check=False).returncode == 1


def test_deep_nesting_error_has_a_place(tmp_path):
    project = tmp_path / "deep"
    (project / "src").mkdir(parents=True)
    expr = "1" + " ** 1" * 600
    source = f"def heavy():\n    {expr}\n"
    (project / "src" / "m.eel").write_text(source)
    out = cli_build(project, check=False)
    assert out.returncode == 1
    import re
    err = out.stderr.strip()
    assert err.startswith("eel: src/m.eel:") and err.endswith(": the code is nested too deeply"), err
    assert re.fullmatch(r"eel: src/m\.eel:\d+: the code is nested too deeply", err) is not None


def test_compile_accepts_utf8_bom_and_forms_is_exact_etf(tmp_path):
    f = tmp_path / "bom.eel"
    source = "def main():\n    6 * 7\n"
    f.write_bytes(b"\xef\xbb\xbf" + source.encode("utf-8"))
    proc = subprocess.run(
        [sys.executable, "-m", "eel", "compile", str(f), "--forms"],
        capture_output=True, timeout=60,
    )
    assert proc.returncode == 0
    assert proc.stderr == b""
    assert proc.stdout[0] == 131
    forms = etf.decode(proc.stdout)
    assert isinstance(forms, list) and forms
