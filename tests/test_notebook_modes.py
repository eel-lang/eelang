from __future__ import annotations

import json
import os
import queue
import logging
import pathlib
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from eel.kernel import Runner, _kernel_class, run_notebook_file
from notebook_support import Notebook, repl_has_binding, run_cell, run_ok
from platform_support import needs_escript

pytestmark = needs_escript


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("EEL_NOTEBOOK", raising=False)
    monkeypatch.delenv("JPY_SESSION_NAME", raising=False)


@pytest.fixture
def start_runner():
    opened = []

    def start(notebook=None):
        if notebook is None:
            runner = Runner()
        elif hasattr(notebook, "path"):
            runner = Runner(notebook=str(notebook.path))
        else:
            runner = Runner(notebook=str(notebook))
        opened.append(runner)
        return runner

    yield start
    for runner in opened:
        runner.close()


def _notebook(tmp_path, *cells):
    name = f"nb{len(list(tmp_path.iterdir()))}.ipynb"
    return Notebook(tmp_path / name, cells)


def _kernel_with(runner):
    """Kernel instance on __new__ with only the state do_execute touches (and sent list)."""
    kernel_class = _kernel_class()
    kernel = kernel_class.__new__(kernel_class)
    kernel.execution_count = 0
    kernel.log = logging.getLogger("eel.test.kernel")
    kernel.log.disabled = True
    sent = []
    kernel.send_response = lambda socket, kind, content: sent.append((kind, content))
    kernel.iopub_socket = None
    kernel.debug_bridge = SimpleNamespace(
        cell_for=lambda code, cell_id=None: None, _log=lambda text: None
    )
    kernel.runner = runner
    kernel._test_sent = sent
    return kernel



def _start_jupyter_runner(nb, tmp_path, monkeypatch):
    from jupyter_client.manager import KernelManager

    from platform_support import ROOT

    monkeypatch.setenv("JUPYTER_DATA_DIR", str(tmp_path / "jupyter"))
    from eel.kernel import install_kernelspec

    install_kernelspec()
    environ = dict(os.environ, PYTHONPATH=str(ROOT), EEL_NOTEBOOK=str(nb.path))
    environ.pop("JPY_SESSION_NAME", None)
    km = KernelManager(kernel_name="eel")
    km.start_kernel(env=environ)
    kc = km.client()
    kc.start_channels()

    def collect(msg_id, timeout=30):
        import time as _time

        messages = []
        deadline = _time.monotonic() + timeout
        while _time.monotonic() < deadline:
            try:
                msg = kc.get_iopub_msg(timeout=5)
            except queue.Empty:
                continue
            if msg["parent_header"].get("msg_id") != msg_id:
                continue
            kind = msg["msg_type"]
            if kind == "stream":
                messages.append(("stream", msg["content"]["name"], msg["content"]["text"]))
            elif kind == "execute_result":
                messages.append(("result", msg["content"]["data"]["text/plain"]))
            elif kind == "status" and msg["content"]["execution_state"] == "idle":
                return messages
        return messages

    def run_with_metadata(code, metadata):
        content = {
            "code": code,
            "silent": False,
            "store_history": True,
            "user_expressions": {},
            "allow_stdin": False,
            "stop_on_error": True,
        }
        msg = kc.session.msg("execute_request", content)
        if metadata is not None:
            msg["metadata"] = metadata
        kc.shell_channel.send(msg)
        return collect(msg["header"]["msg_id"])

    kc.wait_for_ready(timeout=120)
    return km, kc, collect, run_with_metadata


def test_read_only_cell_becomes_last_without_blocking_owner_rerun(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("A", "x = 1"), ("B", "x"), ("C", "x"))
    runner = start_runner(nb)
    assert run_cell(runner, nb, "A") == ("ok", "", "1") and runner.session.last == "A"
    assert run_cell(runner, nb, "B") == ("ok", "", "1") and runner.session.last == "B"
    nb.put("A", "x = 2")
    assert runner.run("x = 2", cell_id="A") == ("ok", "", "2")
    assert runner.session.last == "A" and runner.session.values["x"].origin == "A"
    assert run_cell(runner, nb, "C") == ("ok", "", "2")


def _model_snapshot(session):
    return (
        dict(session.values),
        {k: v.origin for k, v in session.values.items()},
        dict(session.imports),
        dict(session.numbers),
        session.last,
    )


def test_silent_helpers_are_instant_and_outside_model(tmp_path, start_runner):
    runner = start_runner()
    k = _kernel_with(runner)
    assert k.do_execute("x = 10", silent=False, cell_id="a")["status"] == "ok"
    assert runner.session.last == "a"
    k.execution_count = 3
    sent = k._test_sent
    sent.clear()
    snap = _model_snapshot(runner.session)
    for code in ("pass", "import debugpy\ndebugpy.debug_this_thread()"):
        for kwargs in ({}, {"cell_id": "helper1"}):
            t0 = time.monotonic()
            reply = k.do_execute(code, silent=True, **kwargs)
            dt = time.monotonic() - t0
            assert reply == {"status": "ok", "execution_count": 3, "payload": [], "user_expressions": {}}
            assert dt < 1.0
            assert runner.session.last == "a"
            assert _model_snapshot(runner.session)[1:] == snap[1:]
            assert set(runner.session.values) == set(snap[0])
            assert all(runner.session.values[n] is snap[0][n] for n in snap[0])
            assert sent == []
            assert repl_has_binding(runner.repl, "x") is True
            assert runner.session.values["x"].origin == "a"
            assert k.execution_count == 3


def test_silent_without_cell_id_is_service_only(tmp_path):
    runner = Runner(notebook=None)
    try:
        k = _kernel_with(runner)
        assert k.do_execute("x = 10", silent=False, cell_id="a")["status"] == "ok"
        assert k.do_execute("print('old_mark')", silent=False, cell_id="pa")["status"] == "ok"
        sent = k._test_sent
        sent.clear()
        k.execution_count = 4
        snap = _model_snapshot(runner.session)
        sent.clear()

        reply = k.do_execute("x + 5", silent=True)
        assert reply["status"] == "ok" and sent == [] and reply["user_expressions"] == {}
        reply2 = k.do_execute("z = 99", silent=True)
        assert reply2["status"] == "ok" and sent == []
        assert "z" not in runner.session.values and repl_has_binding(runner.repl, "z") is False
        reply3 = k.do_execute("x = 5", silent=True)
        assert reply3["status"] == "ok" and sent == []
        assert runner.eval_user_expressions({"cur_x": "x"})["cur_x"]["data"]["text/plain"] == "10"
        reply4 = k.do_execute("z2 = z2 + 1", silent=True)
        assert reply4["status"] == "error"
        assert "z2" not in runner.session.values and sent == []

        assert _model_snapshot(runner.session)[1:] == snap[1:]
        assert set(runner.session.values) == set(snap[0])
        assert all(runner.session.values[n].origin == o for n, o in snap[1].items())
        assert k.execution_count == 4
    finally:
        runner.close()


def test_silent_with_cell_id_commits_by_ownership_rules(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("h", "1 + 1"))
    runner = start_runner(nb)
    k = _kernel_with(runner)
    sent = k._test_sent
    assert k.do_execute("x = 1", silent=False, cell_id="a")["status"] == "ok"
    assert runner.session.last == "a"
    k.execution_count = 5
    sent.clear()
    reply = k.do_execute("1 + 1", silent=True, cell_id="h")
    assert reply["status"] == "ok" and runner.session.last == "h"
    assert k.execution_count == 5 and sent == []

    # Non-silent run makes `a` not last; `silent=True` with cellId on the non-last owner
    # still reassigns its own live `x`, commits and makes `a` `last` (§15.2, §15.3).
    sent.clear()
    k.execution_count = 7
    reply_ok = k.do_execute("x = 3", silent=True, cell_id="a")
    assert reply_ok["status"] == "ok"
    assert runner.session.last == "a" and k.execution_count == 7 and sent == []
    ue = k.do_execute("1 + 1", silent=False, cell_id="h", user_expressions={"v": "x"})
    assert ue["status"] == "ok" and ue["user_expressions"]["v"]["data"]["text/plain"] == "3"

    # Another cell's live name is still rejected with the exact ownership message.
    reply_err = k.do_execute("x = 2", silent=True, cell_id="h")
    assert reply_err["status"] == "error"
    assert reply_err["evalue"] == (
        "eel: name 'x' is already defined in cell 7 (id a); "
        "change it in that cell or use another name"
    )
    assert runner.session.values["x"].origin == "a"
    assert runner.eval_user_expressions({"v": "x"})["v"]["data"]["text/plain"] == "3"


def test_s55_no_cell_id_matches_saved_owner_and_reassigns(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "1 + 1"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    run_ok(runner, nb, "b", "2")
    assert runner.session.last == "b"

    # Edit saved on disk and run without cellId by exact unique code while `a` is not last.
    nb.put("a", "x = 2")
    assert runner.run("x", cell_id="c0", execution_count=50, save_wait=0) == ("ok", "", "1")
    result = runner.run("x = 2", cell_id=None, save_wait=0)
    assert result == ("ok", "", "2"), result
    assert runner.session.last == "a"
    assert runner.session.values["x"].origin == "a"
    assert runner.session.numbers["b"] == 2


def test_s55_run_notebook_cli_still_enforces_unique_owner(tmp_path):
    ok_nb = tmp_path / "ok_unique.ipynb"
    Notebook(ok_nb, (("c1", "u1 = 1"), ("c2", "u2 = u1 + 1")))
    raw_before = ok_nb.read_bytes()
    proc_ok = subprocess.run(
        [sys.executable, "-m", "eel", "run-notebook", str(ok_nb)],
        cwd=str(tmp_path), capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    assert proc_ok.returncode == 0, (proc_ok.stdout, proc_ok.stderr)
    assert ok_nb.read_bytes() == raw_before
    assert "2" in proc_ok.stdout.splitlines()

    dup_nb = tmp_path / "dup_owner.ipynb"
    Notebook(dup_nb, (("c1", "x = 1"), ("c2", "x = 2")))
    raw_dup = dup_nb.read_bytes()
    proc_dup = subprocess.run(
        [sys.executable, "-m", "eel", "run-notebook", str(dup_nb)],
        cwd=str(tmp_path), capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    assert proc_dup.returncode == 1, (proc_dup.stdout, proc_dup.stderr)
    assert "already defined in cell" in proc_dup.stderr
    assert "change it in that cell or use another name" in proc_dup.stderr
    assert dup_nb.read_bytes() == raw_dup


def test_user_expressions_success_error_and_no_commit(tmp_path, start_runner):
    runner = start_runner()
    k = _kernel_with(runner)
    sent = k._test_sent
    assert k.do_execute("x = 10", silent=False, cell_id="u0")["status"] == "ok"
    sent.clear()
    ue = {"val": "x * 2", "bad": "1 / 0", "stmt": "y = 2", "p": 'print("inside_ue")'}
    reply = k.do_execute("y_main = 3", silent=False, cell_id="u1", user_expressions=ue)
    assert reply["status"] == "ok" and set(reply["user_expressions"]) == {"val", "bad", "stmt", "p"}
    ue_r = reply["user_expressions"]
    assert ue_r["val"] == {"status": "ok", "data": {"text/plain": "20"}, "metadata": {}}
    for key in ("bad", "stmt"):
        d = ue_r[key]
        assert d["status"] == "error" and d["ename"] and d["evalue"] and isinstance(d["traceback"], list) and d["traceback"]
    assert ue_r["p"]["status"] == "ok"
    assert all("inside_ue" not in str(content) for _kind, content in sent)
    for _kind, content in sent:
        if _kind == "execute_result":
            assert "inside_ue" not in str(content["data"]["text/plain"])

    reply_err = k.do_execute("1 / 0", silent=False, cell_id="u2", user_expressions={"a": "1 + 1"})
    assert reply_err["status"] == "error" and reply_err["user_expressions"] == {}
    reply_h = k.do_execute("pass", silent=True, cell_id="u3", user_expressions={"a": "1+1"})
    assert reply_h["status"] == "ok" and reply_h["user_expressions"] == {}

    _vals = dict(runner.session.values)
    origins = {k: v.origin for k, v in runner.session.values.items()}
    last_before = runner.session.last
    res = runner.eval_user_expressions({"x_new": "x + 100", "bad2": "1 / 0"})
    assert res["x_new"] == {"status": "ok", "data": {"text/plain": "110"}, "metadata": {}}
    assert res["bad2"]["status"] == "error"
    assert runner.session.last == last_before
    assert {k: v.origin for k, v in runner.session.values.items()} == origins
    assert repl_has_binding(runner.repl, "x") is True
    assert runner.eval_user_expressions({"again": "x"})["again"]["data"]["text/plain"] == "10"


def test_cell_id_metadata_from_jupyter_client_executes_unsaved_code(tmp_path, monkeypatch):
    pytest.importorskip("jupyter_client")
    nb = _notebook(tmp_path, ("c1", "x = 1"))
    raw_before = nb.path.read_bytes()
    assert b"unsaved_var_9" not in raw_before
    km, kc, collect, run_with_metadata = _start_jupyter_runner(nb, tmp_path, monkeypatch)
    try:
        messages = run_with_metadata("unsaved_var_9 = 5\nunsaved_var_9 + 1", {"cellId": "c1"})
        assert ("result", "6") in messages
        assert not any(m[0] == "stream" and m[1] == "stderr" for m in messages), messages
        assert nb.path.read_bytes() == raw_before
    finally:
        kc.stop_channels()
        km.shutdown_kernel(now=True)


def test_run_notebook_cli_by_id_and_no_file_rewrite(tmp_path, monkeypatch):
    pytest.importorskip("jupyter_client")
    nb_path = tmp_path / "dup.ipynb"
    doc = {
        "cells": [
            {"cell_type": "code", "id": "c1", "source": "1 + 1", "metadata": {}, "outputs": [], "execution_count": None},
            {"cell_type": "markdown", "id": "m1", "source": "# md", "metadata": {}},
            {"cell_type": "code", "id": "c2", "source": "1 + 1", "metadata": {}, "outputs": [], "execution_count": None},
        ],
        "metadata": {}, "nbformat": 4, "nbformat_minor": 5,
    }
    nb_path.write_text(json.dumps(doc), encoding="utf-8")
    raw_before = nb_path.read_bytes()
    proc = subprocess.run(
        [sys.executable, "-m", "eel", "run-notebook", str(nb_path)],
        cwd=str(tmp_path), capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert nb_path.read_bytes() == raw_before
    assert proc.stdout.splitlines().count("2") == 2

    km, kc, collect, run_with_metadata = _start_jupyter_runner(SimpleNamespace(path=nb_path), tmp_path, monkeypatch)
    try:
        amb = collect(kc.execute("1 + 1"))
        assert not any(m[0] == "result" for m in amb)
        assert any(m[0] == "stream" and m[1] == "stderr" and "cannot identify" in m[2] for m in amb)
        assert ("result", "2") in run_with_metadata("1 + 1", {"cellId": "c1"})
        assert ("result", "2") in run_with_metadata("1 + 1", {"cellId": "c2"})
    finally:
        kc.stop_channels()
        km.shutdown_kernel(now=True)
    assert nb_path.read_bytes() == raw_before

    p2 = tmp_path / "noid.ipynb"
    doc2 = {
        "cells": [
            {"cell_type": "code", "id": "d1", "source": "1 + 1", "metadata": {}, "outputs": [], "execution_count": None},
            {"cell_type": "code", "source": "2 + 2", "metadata": {}, "outputs": [], "execution_count": None},
            {"cell_type": "code", "id": "d3", "source": "3 + 3", "metadata": {}, "outputs": [], "execution_count": None},
        ],
        "metadata": {}, "nbformat": 4, "nbformat_minor": 5,
    }
    p2.write_text(json.dumps(doc2), encoding="utf-8")
    raw2 = p2.read_bytes()
    proc2 = subprocess.run(
        [sys.executable, "-m", "eel", "run-notebook", str(p2)],
        cwd=str(tmp_path), capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    assert proc2.returncode == 1
    assert "executed cell (code cell 2) has no id" in proc2.stderr
    assert p2.read_bytes() == raw2


def test_notebook_run_report_stops_at_missing_id_or_runtime_error(tmp_path):
    p1 = tmp_path / "r1.ipynb"
    d1 = {
        "cells": [
            {"cell_type": "code", "id": "d1", "source": "1 + 1", "metadata": {}},
            {"cell_type": "markdown", "source": "md", "metadata": {}},
            {"cell_type": "code", "source": "2 + 2", "metadata": {}},
            {"cell_type": "code", "id": "d3", "source": "3 + 3", "metadata": {}},
        ],
        "metadata": {}, "nbformat": 4, "nbformat_minor": 5,
    }
    p1.write_text(json.dumps(d1), encoding="utf-8")
    b1 = p1.read_bytes()
    report = run_notebook_file(p1)
    assert report.exit_code == 1 and report.error is None and len(report.entries) == 2
    assert report.entries[0][0] == "d1" and report.entries[0][1] == "ok"
    assert report.entries[1][1] == "error" and "executed cell (code cell 2) has no id" in report.entries[1][3]
    assert p1.read_bytes() == b1

    p2 = tmp_path / "r2.ipynb"
    d2 = {
        "cells": [
            {"cell_type": "code", "id": "q1", "source": "1 + 1", "metadata": {}},
            {"cell_type": "code", "id": "q2", "source": "2 + 2", "metadata": {}},
            {"cell_type": "code", "id": "q3", "source": "1 / 0", "metadata": {}},
            {"cell_type": "code", "id": "q4", "source": "3 + 3", "metadata": {}},
        ],
        "metadata": {}, "nbformat": 4, "nbformat_minor": 5,
    }
    p2.write_text(json.dumps(d2), encoding="utf-8")
    report2 = run_notebook_file(p2)
    assert report2.exit_code == 1 and len(report2.entries) == 3
    assert [e[1] for e in report2.entries] == ["ok", "ok", "error"]
    assert "badarith" in report2.entries[2][3]

    p3 = tmp_path / "r3.ipynb"
    d3 = {
        "cells": [
            {"cell_type": "code", "id": "c1", "source": "1 + 1", "metadata": {}},
            {"cell_type": "code", "id": "c2", "source": "1 + 1", "metadata": {}},
        ],
        "metadata": {}, "nbformat": 4, "nbformat_minor": 5,
    }
    p3.write_text(json.dumps(d3), encoding="utf-8")
    b3 = p3.read_bytes()
    report3 = run_notebook_file(p3)
    assert report3.exit_code == 0 and len(report3.entries) == 2 and [e[1] for e in report3.entries] == ["ok", "ok"]
    assert p3.read_bytes() == b3


def test_target_id_immediate_errors_and_wait_format(tmp_path):
    r = Runner(notebook=None, save_wait=5.0)
    try:
        t0 = time.monotonic()
        status, _pr, value = r.run("never_saved = 1")
        dt = time.monotonic() - t0
        assert status == "error" and "notebook path is not configured" in value and dt < 1.0
    finally:
        r.close()

    nb = _notebook(tmp_path, ("c1", "pass"), ("c2", "pass"))
    r2 = Runner(notebook=str(nb.path), save_wait=5.0)
    try:
        t0 = time.monotonic()
        status, _, value = r2.run("pass", cell_id=None, save_wait=5.0)
        dt = time.monotonic() - t0
        assert status == "error" and "cannot identify the executed cell" in value and dt < 1.0
    finally:
        r2.close()

    r3 = Runner(notebook=str(nb.path), save_wait=0.05)
    try:
        t0 = time.monotonic()
        status, _, value = r3.run("not_in_saved_doc_777 = 1", cell_id=None, save_wait=0.05)
        dt = time.monotonic() - t0
        assert status == "error" and "after waiting 0.05 s" in value and "after waiting 0 s" not in value
        assert dt >= 0.04
    finally:
        r3.close()
