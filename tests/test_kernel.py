"""The notebook kernel: a cell stays Python text, execution goes through eel.

Form-level and session-level tests for `eel.kernel.Runner`; the ipykernel subclass itself is
thin enough to be read (it only turns the runner's result into Jupyter messages).
"""

from __future__ import annotations

import shutil

import pytest

ERL = shutil.which("erl")

needs_erl = pytest.mark.skipif(not ERL, reason="erl is not in PATH")


@pytest.fixture
def runner():
    from eel.kernel import Runner

    r = Runner()
    try:
        yield r
    finally:
        r.close()


@needs_erl
def test_a_cell_returns_its_value(runner):
    assert runner.run("1 + 2") == ("ok", "", "3")


@needs_erl
def test_state_flows_between_cells(runner):
    assert runner.run("x = 41")[2] == "41"
    assert runner.run("x + 1")[2] == "42"


@needs_erl
def test_an_empty_cell_does_nothing(runner):
    assert runner.run("x = 1")[2] == "1"
    # an empty cell must not repeat the previous one (REVIEW §6)
    assert runner.run("") == ("ok", "", "")
    assert runner.run("   \n\n") == ("ok", "", "")


@needs_erl
def test_a_definition_prints_nothing(runner):
    status, printed, value = runner.run("def f(x):\n    x + 1")
    assert status == "ok" and value == "" and printed == ""
    assert runner.run("f(1)")[2] == "2"


@needs_erl
def test_print_output_is_captured(runner):
    status, printed, value = runner.run('print("hi")\nprint([1, 2])')
    assert status == "ok"
    assert printed == "hi\n[1, 2]\n"
    assert value == ""  # print returns nil, and nil is not shown


@needs_erl
def test_a_compile_error_is_reported_and_the_session_survives(runner):
    status, _, value = runner.run("for x in [1]:\n    x")
    assert status == "error"
    assert value.startswith("eel: ") and "loop" in value
    assert runner.run("40 + 2")[2] == "42"


@needs_erl
def test_a_runtime_error_is_reported(runner):
    status, _, value = runner.run("1 / 0")
    assert status == "error"
    assert "eel runtime error" in value
    assert runner.run("1 + 1")[2] == "2"


@needs_erl
def test_atoms_and_containers_display_in_eel_syntax(runner):
    assert runner.run("Ok")[2] == "ok"
    assert runner.run("(Ok, 1)")[2] == "{ok,1}"
    assert runner.run('{"a": 1}')[2] == '#{<<"a">> => 1}'


def test_the_kernel_declares_python_as_its_language():
    ipykernel = pytest.importorskip("ipykernel")
    assert ipykernel is not None
    from eel.kernel import _kernel_class

    kernel = _kernel_class()
    # the front-ends pick highlighting, completion and the LSP by this field
    assert kernel.language_info["name"] == "python"
    assert kernel.implementation == "eel"


@needs_erl
def test_the_kernel_runs_a_cell_over_the_jupyter_protocol(tmp_path, monkeypatch):
    """End to end: the kernelspec, a real kernel process, and the messages it sends back."""
    pytest.importorskip("jupyter_client")
    import os
    import queue

    from jupyter_client.manager import KernelManager

    from platform_support import ROOT

    monkeypatch.setenv("JUPYTER_DATA_DIR", str(tmp_path / "jupyter"))
    from eel.kernel import install_kernelspec

    install_kernelspec()

    environ = dict(os.environ, PYTHONPATH=str(ROOT))
    km = KernelManager(kernel_name="eel")
    km.start_kernel(env=environ)
    kc = km.client()
    kc.start_channels()

    def run(code):
        kc.wait_for_ready(timeout=120)
        msg_id = kc.execute(code)
        messages = []
        while True:
            try:
                msg = kc.get_iopub_msg(timeout=60)
            except queue.Empty:
                return messages
            if msg["parent_header"].get("msg_id") != msg_id:
                continue
            kind = msg["msg_type"]
            if kind == "stream":
                messages.append(("stream", msg["content"]["name"], msg["content"]["text"]))
            elif kind == "execute_result":
                messages.append(("result", msg["content"]["data"]["text/plain"]))
            elif kind == "status" and msg["content"]["execution_state"] == "idle":
                return messages

    try:
        assert ("result", "42") in run("x = 21\nx * 2")
        assert ("stream", "stdout", "hi\n") in run('print("hi")\n(Ok, x)')
        assert any(m[0] == "stream" and m[1] == "stderr" for m in run("for i in [1]:\n    i"))
        assert run("") == []                       # an empty cell does nothing (REVIEW §6)
        assert ("result", "2") in run("1 + 1")     # the session survived the error
    finally:
        kc.stop_channels()
        km.shutdown_kernel(now=True)
