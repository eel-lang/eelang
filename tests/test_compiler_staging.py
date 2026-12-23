from __future__ import annotations

import hashlib
import pathlib
import threading

import pytest

from eel import __version__, compiler
from eel.compiler import CompilerProcess
from eel.errors import CompilerBug, EelError
from platform_support import needs_escript


@needs_escript
def test_compiler_process_reuses_single_process_and_parallel_pp(tmp_path):
    proc = CompilerProcess()
    try:
        src = "def f(x):\n    x + 1\n"
        forms = compiler.compile_source(src, "src/m.eel", "m")
        blob = tmp_path / "forms.etf"
        from eel import etf
        blob.write_bytes(etf.encode(forms))
        for _ in range(5):
            out = proc.pp(blob)
            assert "f" in out
            proc.runtime(str(compiler._runtime_path()), str(tmp_path))
            (tmp_path / "m.beam").exists()
        assert proc.starts == 1
        pid = proc._proc.pid
        assert pid is not None

        blob_a = tmp_path / "a.etf"
        blob_b = tmp_path / "b.etf"
        forms_a = compiler.compile_source("def fa():\n    1\n", "src/a.eel", "a")
        forms_b = compiler.compile_source("def fb():\n    2\n", "src/b.eel", "b")
        blob_a.write_bytes(etf.encode(forms_a))
        blob_b.write_bytes(etf.encode(forms_b))
        texts_a = [i for i, f in enumerate(forms_a) if isinstance(f, tuple) and len(f) == 5 and str(f[2]) == "fa"]
        texts_b = [i for i, f in enumerate(forms_b) if isinstance(f, tuple) and len(f) == 5 and str(f[2]) == "fb"]
        assert texts_a and texts_b

        out_a, out_b = proc.pp(blob_a), proc.pp(blob_b)
        assert "fa" in out_a and "fb" not in out_a
        assert "fb" in out_b and "fa" not in out_b

        results = []
        errors = []

        def worker(blob_p, marker, other):
            try:
                for _ in range(10):
                    t = proc.pp(blob_p)
                    assert marker in t and other not in t
                    results.append(t)
            except Exception as exc:
                errors.append(exc)

        threads = [
            threading.Thread(target=worker, args=(blob_a, "fa", "fb")),
            threading.Thread(target=worker, args=(blob_b, "fb", "fa")),
            threading.Thread(target=worker, args=(blob_a, "fa", "fb")),
            threading.Thread(target=worker, args=(blob_b, "fb", "fa")),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
        assert not errors
        assert len(results) == 40
        assert proc._proc.pid == pid
        assert proc.starts == 1
    finally:
        proc.close()


@needs_escript
def _make_project(tmp_path, files):
    (tmp_path / "src").mkdir(exist_ok=True)
    for name, text in files.items():
        (tmp_path / "src" / name).write_text(text, encoding="utf-8")
    compiler.build(tmp_path)
    return tmp_path / "build" / "dev" / "erlang" / tmp_path.name / "ebin"


def _snapshot(ebin: pathlib.Path):
    snap = {}
    for p in sorted(ebin.iterdir()):
        if p.is_file():
            snap[p.name] = (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
    return snap


@needs_escript
def test_staging_atomic_on_language_error_and_compiler_bug(tmp_path, monkeypatch):
    ebin = _make_project(tmp_path, {"m1.eel": "def f():\n    1\n"})
    before = _snapshot(ebin)
    assert before and (ebin / "m1.beam") in {ebin / k for k in before}

    (tmp_path / "src" / "bad_mod.eel").write_text("def broken(:\n", encoding="utf-8")
    with pytest.raises(EelError):
        compiler.build(tmp_path)
    assert _snapshot(ebin) == before
    artefacts = tmp_path / "build" / "dev" / "erlang" / tmp_path.name / "_eel_artefacts"
    assert not (artefacts / "stage").exists()

    (tmp_path / "src" / "bad_mod.eel").unlink()
    (tmp_path / "src" / "m1.eel").write_text("def f():\n    2\n", encoding="utf-8")

    def boom(path, flag):
        raise CompilerBug("forced compiler bug", 1)

    monkeypatch.setattr(compiler.COMPILER, "compile", boom)
    with pytest.raises(EelError):
        compiler.build(tmp_path)
    assert _snapshot(ebin) == before
    assert not (artefacts / "stage").exists()
    monkeypatch.undo()
    compiler.build(tmp_path)
    assert _snapshot(ebin) != before


@needs_escript
def test_staging_removes_stale_beams_and_versions(tmp_path):
    from eel import etf  # noqa: F401
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "m1.eel").write_text("def f():\n    1\n", encoding="utf-8")
    (tmp_path / "src" / "m2.eel").write_text("def g():\n    2\n", encoding="utf-8")
    compiler.build(tmp_path, erl=True)
    app = tmp_path.name
    out = tmp_path / "build" / "dev" / "erlang" / app / "ebin"
    assert (out / "m2.beam").exists() and (out / "m2.erl").exists()

    (tmp_path / "src" / "m2.eel").unlink()
    compiler.build(tmp_path, erl=True)
    assert (out / "m1.beam").exists()
    assert not (out / "m2.beam").exists() and not (out / "m2.erl").exists()
    assert (out / "eel_rt.beam").exists() and (out / "eel_rt.app").exists() and (out / f"{app}.app").exists()

    assert __version__ == "0.5.0"
    for text_name in (f"{app}.app", "eel_rt.app"):
        assert f'{{vsn,"{__version__}"}}' in (out / text_name).read_text(encoding="utf-8").replace(" ", "")
