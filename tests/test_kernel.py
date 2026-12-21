"""The notebook kernel: a cell stays Python text, execution goes through eel.

Form-level and session-level tests for `eel.kernel.Runner`; the ipykernel subclass itself is
thin enough to be read (it only turns the runner's result into Jupyter messages).  The kernel
reads the saved `.ipynb` named by `EEL_NOTEBOOK` (or by the launcher's explicit config).
"""

from __future__ import annotations

import json
import sys

import pytest

from platform_support import needs_erl
from notebook_support import Notebook, run_cell, run_ok


@pytest.fixture(autouse=True)
def _no_ambient_notebook(monkeypatch):
    monkeypatch.delenv("EEL_NOTEBOOK", raising=False)
    monkeypatch.delenv("JPY_SESSION_NAME", raising=False)


@pytest.fixture
def start_runner():
    opened = []

    def start(notebook=None):
        from eel.kernel import Runner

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


@needs_erl
def test_a_cell_returns_its_value(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "1 + 2"))
    runner = start_runner(nb)
    assert run_cell(runner, nb, "a") == ("ok", "", "3")


@needs_erl
def test_state_flows_between_cells(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 41"), ("b", "x + 1"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "41")
    run_ok(runner, nb, "b", "42")


@needs_erl
def test_an_empty_cell_does_nothing(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("e", ""), ("w", "   \n\n"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "1")
    assert run_cell(runner, nb, "e") == ("ok", "", "")
    assert run_cell(runner, nb, "w") == ("ok", "", "")


@needs_erl
def test_a_definition_prints_nothing(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "def f(x):\n    x + 1"), ("b", "f(1)"))
    runner = start_runner(nb)
    assert run_cell(runner, nb, "a") == ("ok", "", "")
    assert run_cell(runner, nb, "b") == ("ok", "", "2")


@needs_erl
def test_print_output_is_captured(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", 'print("hi")\nprint([1, 2])'))
    runner = start_runner(nb)
    status, printed, value = run_cell(runner, nb, "a")
    assert status == "ok"
    assert printed == "hi\n[1, 2]\n"
    assert value == ""  # print returns nil, and nil is not shown


@needs_erl
def test_a_compile_error_is_reported_and_the_session_survives(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "for x in [1]:\n    x"),
        ("b", "40 + 2"),
    )
    runner = start_runner(nb)
    status, _, value = run_cell(runner, nb, "a")
    assert status == "error"
    assert value.startswith("eel: ") and "loop" in value
    run_ok(runner, nb, "b", "42")


@needs_erl
def test_a_runtime_error_is_reported(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "1 / 0"), ("b", "1 + 1"))
    runner = start_runner(nb)
    status, _, value = run_cell(runner, nb, "a")
    assert status == "error"
    assert "eel runtime error" in value
    run_ok(runner, nb, "b", "2")


@needs_erl
def test_values_display_in_python_repr(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "Ok"),
        ("b", "(Ok, 1)"),
        ("c", '{"a": 1}'),
        ("d", '"hello"'),
        ("e", '[1, "a", True, None]'),
        ("f", "None"),
    )
    runner = start_runner(nb)
    assert run_cell(runner, nb, "a")[2] == "Ok"
    assert run_cell(runner, nb, "b")[2] == "(Ok, 1)"
    assert run_cell(runner, nb, "c")[2] == "{'a': 1}"
    assert run_cell(runner, nb, "d")[2] == "'hello'"
    assert run_cell(runner, nb, "e")[2] == "[1, 'a', True, None]"
    assert run_cell(runner, nb, "f")[2] == ""


def test_the_kernel_declares_python_as_its_language():
    ipykernel = pytest.importorskip("ipykernel")
    assert ipykernel is not None
    from eel.kernel import _kernel_class

    kernel = _kernel_class()
    # the front-ends pick highlighting, completion and the LSP by this field
    assert kernel.language_info["name"] == "python"
    assert kernel.implementation == "eel"


def test_the_front_end_always_gets_a_reply_even_on_an_internal_error():
    """An exception escaping `do_execute` would leave the front-end waiting on a kernel
    that is in fact idle: it gets the `idle` status, but no `execute_reply`."""
    pytest.importorskip("ipykernel")
    import logging
    from types import SimpleNamespace

    from eel.kernel import _kernel_class

    kernel_class = _kernel_class()
    # no ipykernel machinery: only what `do_execute` touches (`log` is a trait: a Logger)
    kernel = kernel_class.__new__(kernel_class)
    kernel.execution_count = 5
    kernel.log = logging.getLogger("eel.test.kernel")
    kernel.log.disabled = True  # the error is asserted below, not printed
    sent = []
    kernel.send_response = lambda socket, kind, content: sent.append((kind, content))
    kernel.iopub_socket = None
    kernel.debug_bridge = SimpleNamespace(cell_for=lambda code: None, _log=lambda text: None)

    def broken_run(code, cell_id=None, *, execution_count=None):
        raise RuntimeError("repl process exited")

    kernel.runner = SimpleNamespace(run=broken_run)
    reply = kernel.do_execute("1 + 1", silent=False)
    assert reply["status"] == "error"
    assert "eel: internal error" in reply["evalue"]
    assert "repl process exited" in reply["evalue"]
    assert reply["execution_count"] == 5
    assert ("stream", {"name": "stderr", "text": reply["evalue"] + "\n"}) in sent

    # the kernel itself is alive: the next cell goes the usual way
    kernel.runner = SimpleNamespace(
        run=lambda code, cell_id=None, *, execution_count=None: ("ok", "", "2")
    )
    sent.clear()
    assert kernel.do_execute("1 + 1", silent=False) == {
        "status": "ok", "execution_count": 5, "payload": [], "user_expressions": {}}
    assert ("execute_result", {"execution_count": 5, "data": {"text/plain": "2"},
                               "metadata": {}}) in sent


def test_the_kernel_passes_its_execution_number_to_the_runner():
    pytest.importorskip("ipykernel")
    import logging
    from types import SimpleNamespace

    from eel.kernel import _kernel_class

    kernel_class = _kernel_class()
    kernel = kernel_class.__new__(kernel_class)
    kernel.execution_count = 17
    kernel.log = logging.getLogger("eel.test.kernel")
    kernel.log.disabled = True
    kernel.send_response = lambda socket, kind, content: None
    kernel.iopub_socket = None
    kernel.debug_bridge = SimpleNamespace(cell_for=lambda code: None, _log=lambda text: None)
    seen = []

    def run(code, cell_id=None, *, execution_count=None):
        seen.append(execution_count)
        return "ok", "", "2"

    kernel.runner = SimpleNamespace(run=run)
    reply = kernel.do_execute("1 + 1", silent=False)
    assert reply["status"] == "ok"
    assert seen == [17]


@needs_erl
def test_the_kernel_runs_a_cell_over_the_jupyter_protocol(tmp_path, monkeypatch):
    """End to end: the kernelspec, a real kernel process, and the messages it sends back."""
    pytest.importorskip("jupyter_client")
    import os
    import queue

    from jupyter_client.manager import KernelManager

    from platform_support import ROOT

    nb = _notebook(
        tmp_path,
        ("a", "x = 21\nx * 2"),
        ("b", 'print("hi")\n(Ok, x)'),
        ("c", "for i in [1]:\n    i"),
        ("d", ""),
        ("e", "1 + 1"),
        ("dup1", "6 * 7"),
        ("dup2", "6 * 7"),
    )

    monkeypatch.setenv("JUPYTER_DATA_DIR", str(tmp_path / "jupyter"))
    from eel.kernel import install_kernelspec

    install_kernelspec()

    environ = dict(os.environ, PYTHONPATH=str(ROOT), EEL_NOTEBOOK=str(nb.path))
    environ.pop("JPY_SESSION_NAME", None)
    km = KernelManager(kernel_name="eel")
    km.start_kernel(env=environ)
    kc = km.client()
    kc.start_channels()

    def collect(msg_id):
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

    def run(code):
        kc.wait_for_ready(timeout=120)
        return collect(kc.execute(code))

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
        msg["metadata"] = metadata
        kc.shell_channel.send(msg)
        return collect(msg["header"]["msg_id"])

    try:
        kc.wait_for_ready(timeout=120)
        assert ("result", "42") in run("x = 21\nx * 2")
        assert ("stream", "stdout", "hi\n") in run('print("hi")\n(Ok, x)')
        assert any(m[0] == "stream" and m[1] == "stderr" for m in run("for i in [1]:\n    i"))
        assert run("") == []                       # an empty cell does nothing
        assert ("result", "2") in run("1 + 1")     # the session survived the error
        # ipykernel passes metadata.cellId through do_execute; it selects one of two
        # cells with identical code, which the code-only fallback cannot do
        assert ("result", "42") in run_with_metadata("6 * 7", {"cellId": "dup2"})
        ambiguous = run("6 * 7")
        assert any(m[0] == "stream" and "cannot identify" in m[2] for m in ambiguous)
    finally:
        kc.stop_channels()
        km.shutdown_kernel(now=True)


@needs_erl
def test_runner_waits_for_a_lazily_saved_cell(tmp_path):
    """PyCharm sends no cellId and saves the edited cell after execute_request.

    With a save grace period the runner re-reads the notebook and still identifies the
    target by an exact, unique match once the frontend writes its source to disk.
    """
    import threading
    import time

    from eel.kernel import Runner

    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "y = 2"), ("reader", "x + 1"))
    runner = Runner(notebook=str(nb.path), save_wait=5.0)
    wait_notices = []
    runner.on_save_wait = wait_notices.append
    try:
        def save_edited_cell():
            time.sleep(0.1)
            nb.put("a", "x = 41")

        saver = threading.Thread(target=save_edited_cell)
        saver.start()
        try:
            assert runner.run("x = 41") == ("ok", "", "41")
        finally:
            saver.join(5)
        assert len(wait_notices) == 1
        assert 0 < wait_notices[0] <= 5
        assert runner.run("x + 1") == ("ok", "", "42")
    finally:
        runner.close()


@needs_erl
def test_runner_save_wait_does_not_guess_a_target(tmp_path):
    import time

    from eel.kernel import Runner

    nb = _notebook(tmp_path, ("a", "x = 1"))
    runner = Runner(notebook=str(nb.path), save_wait=0.05)
    try:
        started = time.monotonic()
        status, _printed, value = runner.run("never_saved = 1")
        assert status == "error"
        assert "cannot identify the executed cell" in value
        assert time.monotonic() - started >= 0.04
        assert runner.session.names == set()
    finally:
        runner.close()


def test_silent_helper_cells_do_not_wait_for_a_save():
    """PyCharm's variable-view helpers are not notebook cells and must not be stalled."""
    pytest.importorskip("ipykernel")
    import logging
    from types import SimpleNamespace

    from eel.kernel import _kernel_class

    kernel_class = _kernel_class()
    kernel = kernel_class.__new__(kernel_class)
    kernel.execution_count = 0
    kernel.log = logging.getLogger("eel.test.kernel")
    kernel.log.disabled = True
    kernel.send_response = lambda socket, kind, content: None
    kernel.iopub_socket = None
    kernel.debug_bridge = SimpleNamespace(cell_for=lambda code: None, _log=lambda text: None)

    class FakeRunner:
        save_wait = 30.0

        def __init__(self):
            self.seen = []

        def run(self, code, cell_id=None, *, execution_count=None):
            self.seen.append(self.save_wait)
            return "ok", "", ""

    runner = FakeRunner()
    kernel.runner = runner
    assert kernel.do_execute("helper()", silent=True)["status"] == "ok"
    assert runner.seen == [0.0]
    assert runner.save_wait == 30.0
    assert kernel.do_execute("1 + 1", silent=False)["status"] == "ok"
    assert runner.seen == [0.0, 30.0]
    assert runner.save_wait == 30.0


@needs_erl
def test_interrupt_kills_the_cell_but_not_the_session(tmp_path, start_runner):
    import threading
    import time

    blocking = (
        "match receive():\n"
        "    case 1:\n"
        "        'one'\n"
        "    case _:\n"
        "        0\n"
    )
    nb = _notebook(tmp_path, ("a", blocking), ("b", "40 + 2"))
    runner = start_runner(nb)
    result = {}

    def evaluate():
        result["reply"] = run_cell(runner, nb, "a")

    thread = threading.Thread(target=evaluate)
    thread.start()
    time.sleep(0.5)
    runner.repl.interrupt()          # like the kernel's SIGINT handler: write, no drain
    thread.join(30)
    assert not thread.is_alive()
    assert result["reply"][0] == "error"
    assert "interrupted" in result["reply"][2]
    # the session survived: a fresh cell still evaluates
    run_ok(runner, nb, "b", "42")


@needs_erl
def test_interrupt_with_no_cell_running_is_harmless(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "1 + 1"))
    runner = start_runner(nb)
    runner.repl.interrupt()          # the reply is drained by the next evaluation
    run_ok(runner, nb, "a", "2")


def test_install_kernel_into_an_environment_puts_it_where_that_environment_reads(tmp_path):
    """`--prefix ENV` writes `<env>/share/jupyter/kernels/eel` — the location a Jupyter server
    started in that environment always reads, which is how a kernel reaches PyCharm."""
    pytest.importorskip("jupyter_client")
    import json

    from jupyter_client.kernelspec import KernelSpecManager

    from eel.kernel import install_kernelspec

    directory = install_kernelspec(prefix=tmp_path)
    assert directory == tmp_path / "share" / "jupyter" / "kernels" / "eel"
    spec = json.loads((directory / "kernel.json").read_text(encoding="utf-8"))
    assert spec["display_name"] == "Eel"
    assert spec["language"] == "python"          # the cells stay Python text
    assert spec["argv"][1:] == ["-m", "eel.kernel", "-f", "{connection_file}"]
    manager = KernelSpecManager(kernel_dirs=[str(tmp_path / "share" / "jupyter" / "kernels")])
    assert "eel" in manager.find_kernel_specs()


def test_install_kernel_verifies_that_jupyter_sees_the_installed_kernel(tmp_path, capsys):
    from eel.__main__ import main

    assert main(["install-kernel", "--prefix", str(tmp_path)]) == 0
    assert f"kernelspec: {tmp_path}" in capsys.readouterr().out


def test_install_kernel_reports_broken_jupyter_launcher(tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace

    from eel import kernel
    from eel.__main__ import main

    commands = []

    def broken_run(command, **kwargs):
        commands.append(command)
        return SimpleNamespace(
            returncode=1,
            stdout="",
            stderr="error: uv trampoline failed to canonicalize script path\n",
        )

    monkeypatch.setattr(kernel.subprocess, "run", broken_run)
    assert main(["install-kernel", "--prefix", str(tmp_path)]) == 1
    captured = capsys.readouterr()
    assert f"kernelspec: {tmp_path}" in captured.out
    assert "uv trampoline failed to canonicalize script path" in captured.err
    assert "jupyter kernelspec list" in captured.err
    assert commands[0][1:] == ["-m", "jupyter", "kernelspec", "list", "--json"]


def test_install_kernel_reports_a_shadowing_eel_kernelspec(tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace

    from eel import kernel
    from eel.__main__ import main

    other = tmp_path / "other-kernel"
    listing = {"kernelspecs": {"eel": {"resource_dir": str(other)}}}
    monkeypatch.setattr(
        kernel.subprocess,
        "run",
        lambda command, **kwargs: SimpleNamespace(
            returncode=0, stdout=json.dumps(listing), stderr=""
        ),
    )
    assert main(["install-kernel", "--prefix", str(tmp_path)]) == 1
    captured = capsys.readouterr()
    assert str(other) in captured.err
    assert "not to the kernelspec just installed" in captured.err


@needs_erl
@pytest.mark.skipif(sys.platform == "win32", reason="SIGINT cannot be delivered to a console child on Windows")
def test_kernel_sigint_interrupts_a_blocked_cell(tmp_path, monkeypatch):
    """A real SIGINT to the kernel process kills the running cell, not the kernel."""
    pytest.importorskip("jupyter_client")
    import os
    import queue
    import signal
    import time

    from jupyter_client.manager import KernelManager

    from platform_support import ROOT

    blocking = (
        "match receive():\n"
        "    case 1:\n"
        "        'one'\n"
        "    case _:\n"
        "        0\n"
    )
    nb = _notebook(tmp_path, ("a", blocking), ("b", "21 * 2"))

    monkeypatch.setenv("JUPYTER_DATA_DIR", str(tmp_path / "jupyter"))
    from eel.kernel import install_kernelspec

    install_kernelspec()
    environ = dict(os.environ, PYTHONPATH=str(ROOT), EEL_NOTEBOOK=str(nb.path))
    environ.pop("JPY_SESSION_NAME", None)
    km = KernelManager(kernel_name="eel")
    km.start_kernel(env=environ)
    kc = km.client()
    kc.start_channels()
    kc.wait_for_ready(timeout=120)

    def drain(msg_id, timeout=30):
        messages = []
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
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

    try:
        msg_id = kc.execute(blocking)
        time.sleep(1.0)
        os.kill(km.provisioner.process.pid, signal.SIGINT)
        messages = drain(msg_id)
        assert any(m[0] == "stream" and "interrupted" in m[2] for m in messages), messages
        assert ("result", "42") in drain(kc.execute("21 * 2"))  # the session survived
    finally:
        kc.stop_channels()
        km.shutdown_kernel(now=True)
