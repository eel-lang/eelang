"""The notebook kernel: a cell stays Python text, execution goes through eel.

Form-level and session-level tests for `eel.kernel.Runner`; the ipykernel subclass itself is
thin enough to be read (it only turns the runner's result into Jupyter messages).  The kernel
reads the saved `.ipynb` named by `EEL_NOTEBOOK` (or by the launcher's explicit config).
"""

from __future__ import annotations

import json
import os
import sys
import time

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


def _kernel_with(runner):
    """A kernel object with just the state `do_execute` touches (no ipykernel machinery)."""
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
    kernel.debug_bridge = SimpleNamespace(
        cell_for=lambda code, cell_id=None: None, _log=lambda text: None
    )
    kernel.runner = runner
    return kernel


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


@needs_erl
def test_print_shows_the_same_text_as_the_cell_result(tmp_path, start_runner):
    """`print(x)` and `f"{x}"` show a value exactly as the cell result does, as in
    Python: only a string by itself is shown without quotes."""
    nb = _notebook(
        tmp_path,
        ("a", "Ok"),
        ("b", '(Ok, "a")'),
        ("c", '{"a": 1}'),
        ("d", "[1, 'a', True, None]"),
        ("p", 'print(Ok)\nprint((Ok, "a"))\nprint({"a": 1})\n'
              "print([1, 'a', True, None])\nprint(\"hello\")"),
        ("f", "f\"{(Ok, 'a')}\""),
    )
    runner = start_runner(nb)
    shown = [run_cell(runner, nb, cell)[2] for cell in "abcd"]
    assert shown == ["Ok", "(Ok, 'a')", "{'a': 1}", "[1, 'a', True, None]"]
    status, printed, value = run_cell(runner, nb, "p")
    assert (status, value) == ("ok", "")
    assert printed == "\n".join(shown + ["hello"]) + "\n"
    # an f-string field shows the same text; the resulting string is itself quoted
    assert run_cell(runner, nb, "f")[2] == "\"(Ok, 'a')\""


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
    kernel.debug_bridge = SimpleNamespace(cell_for=lambda code, cell_id=None: None, _log=lambda text: None)

    def broken_run(code, cell_id=None, *, execution_count=None, save_wait=None):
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
        run=lambda code, cell_id=None, *, execution_count=None, save_wait=None: ("ok", "", "2")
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
    kernel.debug_bridge = SimpleNamespace(cell_for=lambda code, cell_id=None: None, _log=lambda text: None)
    seen = []

    def run(code, cell_id=None, *, execution_count=None, save_wait=None):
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
        # the notice went to a stream; the error that stays in the notebook tells of the wait
        assert "after waiting 0.05 s for the notebook to be saved" in value
        assert runner.session.names == set()

        # without a grace period there was no wait to speak of
        runner.save_wait = 0.0
        _status, _printed, value = runner.run("never_saved = 1")
        assert "after waiting" not in value
    finally:
        runner.close()


def test_silent_helper_cells_do_not_wait_for_a_save():
    """Helper strings answer instantly; silent with cellId passes save_wait=0; silent
    without cellId goes to run_service (no save_wait at all); runner.save_wait unchanged."""
    pytest.importorskip("ipykernel")
    import logging
    from types import SimpleNamespace

    from eel.kernel import _kernel_class

    kernel_class = _kernel_class()
    kernel = kernel_class.__new__(kernel_class)
    kernel.execution_count = 7
    kernel.log = logging.getLogger("eel.test.kernel")
    kernel.log.disabled = True
    kernel.send_response = lambda socket, kind, content: None
    kernel.iopub_socket = None

    class FakeRunner:
        save_wait = 30.0

        def __init__(self, cell):
            self.seen = []
            self.cell = cell

        def run(self, code, cell_id=None, *, execution_count=None, save_wait=None):
            self.seen.append(("plain", save_wait, cell_id))
            return "ok", "", ""

        def run_debug(self, code, cell, bridge, cell_id=None, *, execution_count=None,
                      save_wait=None):
            self.seen.append(("debug", save_wait, cell_id))
            return "ok", "", ""

        def run_service(self, code):
            self.seen.append(("service", None, None))
            return "ok", "", ""

    def bridge_of(runner):
        return SimpleNamespace(
            cell_for=lambda code, cell_id=None: runner.cell, _log=lambda text: None
        )

    for path, cell in (("plain", None), ("debug", "a cell")):
        runner = FakeRunner(cell)
        kernel.debug_bridge = bridge_of(runner)
        kernel.runner = runner

        # 1) The two debug helper strings are swallowed without touching runner at all.
        assert kernel.do_execute("pass", silent=True)["status"] == "ok"
        assert kernel.do_execute(
            "import debugpy\ndebugpy.debug_this_thread()", silent=True
        )["status"] == "ok"
        assert runner.seen == []

        # 2) Silent with a cellId runs with save_wait=0 through the normal cell path.
        assert kernel.do_execute("helper()", silent=True, cell_id="c1")["status"] == "ok"
        assert runner.seen == [(path, 0.0, "c1")]

        # 3) Non-silent leaves save_wait=None (runner's own setting) and does not touch it.
        assert kernel.do_execute("1 + 1", silent=False, cell_id="c1")["status"] == "ok"
        assert runner.seen[-1] == (path, None, "c1")
        assert runner.save_wait == 30.0

        # 4) Silent without cellId is a service run without prepare/save_wait.
        before = list(runner.seen)
        assert kernel.do_execute("helper()", silent=True)["status"] == "ok"
        assert runner.seen == before + [("service", None, None)]
        assert runner.save_wait == 30.0
        assert kernel.execution_count == 7


def test_a_real_pass_cell_is_not_swallowed_as_a_debug_helper():
    class FakeRunner:
        def __init__(self):
            self.seen = []
            self.save_wait = 0.0

        def run(self, code, cell_id=None, *, execution_count=None, save_wait=None):
            self.seen.append((code, cell_id, save_wait))
            return "ok", "", ""

        def run_debug(self, code, cell, bridge, cell_id=None, *, execution_count=None,
                      save_wait=None):  # pragma: no cover - debugging is not the subject
            raise AssertionError("the debug path is not expected here")

    runner = FakeRunner()
    kernel = _kernel_with(runner)
    assert kernel.do_execute("pass", silent=False, cell_id="p")["status"] == "ok"
    assert runner.seen == [("pass", "p", None)]
    # the debugger's helper request is silent and never reaches the runner
    assert kernel.do_execute("pass", silent=True)["status"] == "ok"
    assert kernel.do_execute(
        "import debugpy\ndebugpy.debug_this_thread()", silent=True
    )["status"] == "ok"
    assert runner.seen == [("pass", "p", None)]


@needs_erl
def test_a_real_pass_cell_becomes_the_last_cell_through_the_kernel(
    tmp_path, start_runner
):
    nb = _notebook(tmp_path, ("a", "x = 1"), ("p", "pass"))
    runner = start_runner(nb)
    kernel = _kernel_with(runner)
    assert kernel.do_execute("x = 1", silent=False, cell_id="a")["status"] == "ok"
    assert runner.session.last == "a"
    assert kernel.do_execute("pass", silent=False, cell_id="p")["status"] == "ok"
    assert runner.session.last == "p"
    # `pass` became last, but `a` still reassigns its own live `x` without restart.
    reply = kernel.do_execute("x = 2", silent=False, cell_id="a")
    assert reply["status"] == "ok"
    assert runner.session.last == "a"
    assert runner.run_service("x") == ("ok", "", "2")


@needs_erl
def test_silent_with_cell_id_is_fixed_and_follows_ownership_rules(tmp_path, start_runner):
    """silent=True with cellId commits by the ownership rules (independent of last),
    suppresses IOPub and never increments kernel execution_count (§15.2)."""
    nb = _notebook(tmp_path, ("a", "x = 1"))
    runner = start_runner(nb)
    kernel = _kernel_with(runner)
    sent = []
    kernel.send_response = lambda socket, kind, content: sent.append(kind)
    assert kernel.do_execute("x = 1", silent=False, cell_id="a")["status"] == "ok"
    kernel.execution_count = 5
    sent.clear()
    assert kernel.do_execute("1 + 1", silent=True, cell_id="h")["status"] == "ok"
    assert runner.session.last == "h"
    assert kernel.execution_count == 5
    assert sent == []

    # `a` is not last (`h` is), yet `silent=True` with `a`'s cellId reassigns `a`'s own x.
    reply = kernel.do_execute("x = 2", silent=True, cell_id="a")
    assert reply["status"] == "ok"
    assert runner.session.last == "a" and kernel.execution_count == 5 and sent == []
    assert runner.run_service("x") == ("ok", "", "2")

    # And for non-silent on a not-last owner:
    assert kernel.do_execute("x = 3", silent=False, cell_id="a")["status"] == "ok"
    assert runner.session.values["x"].origin == "a"

    # A different cell's live `x` is still a conflict with the exact ownership text:
    sent.clear()
    conflict = kernel.do_execute("x = 9", silent=True, cell_id="h")
    assert conflict["status"] == "error"
    expected = (
        "eel: name 'x' is already defined in cell "
        f"{runner.session.numbers['a']} (id a); change it in that cell or use another name"
    )
    assert conflict["evalue"] == expected and sent == []


@needs_erl
def test_silent_without_cell_id_is_service_only_and_not_fixed(tmp_path, start_runner):
    """silent=True without cellId and not a helper never changes values/imports/numbers/last,
    never touches REPL Bindings and suppresses IOPub (§15.2, §26 (37))."""
    nb = _notebook(tmp_path, ("a", "x = 10"))
    runner = start_runner(nb)
    kernel = _kernel_with(runner)
    sent = []
    kernel.send_response = lambda socket, kind, content: sent.append(kind)

    assert kernel.do_execute("x = 10", silent=False, cell_id="a")["status"] == "ok"
    kernel.execution_count = 3
    snapshot_values = dict(runner.session.values)
    snapshot_imports = dict(runner.session.imports)
    snapshot_numbers = dict(runner.session.numbers)
    snapshot_last = runner.session.last
    sent.clear()

    for code in ("x + 5", "z_new = 99", "x = 77"):
        reply = kernel.do_execute(code, silent=True)
        assert reply["status"] == "ok", (code, reply)
        assert reply["execution_count"] == 3

    assert runner.session.values.keys() == snapshot_values.keys()
    for name, binding in snapshot_values.items():
        assert runner.session.values[name].origin == binding.origin
    assert runner.session.imports == snapshot_imports
    assert runner.session.numbers == snapshot_numbers
    assert runner.session.last == snapshot_last
    assert kernel.execution_count == 3
    assert sent == []
    assert runner.eval_user_expressions({"cur": "x"})["cur"]["data"]["text/plain"] == "10"


@needs_erl
def test_a_call_may_pass_its_own_save_wait(tmp_path):
    """`save_wait` of the call overrides the runner's setting for that one cell only."""
    import threading
    import time

    from eel.kernel import Runner

    nb = _notebook(tmp_path, ("a", "x = 1"), ("b", "y = 2"), ("reader", "x + 1"))
    runner = Runner(notebook=str(nb.path))  # no wait of its own
    try:
        def save_edited_cell():
            time.sleep(0.1)
            nb.put("a", "x = 41")

        saver = threading.Thread(target=save_edited_cell)
        saver.start()
        try:
            assert runner.run("x = 41", save_wait=5.0) == ("ok", "", "41")
        finally:
            saver.join(5)
        # without the argument the runner does not wait: an unsaved cell fails at once
        saver = threading.Thread(target=save_edited_cell)
        saver.start()
        try:
            assert runner.run("x = 42")[0] == "error"
        finally:
            saver.join(5)
        assert runner.save_wait == 0.0
    finally:
        runner.close()


@pytest.mark.parametrize("raw, expected, reported", [
    (None, 20.0, False),
    ("0", 0.0, False),
    ("3.5", 3.5, False),
    ("-1", 0.0, False),
    ("inf", 20.0, True),       # would wait forever
    ("nan", 20.0, True),       # would turn the wait off without a word
    ("1e999", 20.0, True),     # parses as inf
    ("abc", 20.0, True),
])
def test_the_save_wait_setting_must_be_a_finite_number(monkeypatch, caplog, raw, expected, reported):
    import logging

    from eel.kernel import _save_wait_seconds

    if raw is None:
        monkeypatch.delenv("EEL_SAVE_WAIT", raising=False)
    else:
        monkeypatch.setenv("EEL_SAVE_WAIT", raw)
    with caplog.at_level(logging.WARNING, logger="eel.kernel"):
        assert _save_wait_seconds() == expected
    assert bool(caplog.records) is reported
    if reported:
        assert f"EEL_SAVE_WAIT={raw!r}" in caplog.text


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
    runner.repl.interrupt()          # fire-and-forget interrupt; reply matched by ReqId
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
    runner.repl.interrupt()          # fire-and-forget interrupt; reply matched by ReqId
    time.sleep(0.15)                 # let the self-pipe wake thread enqueue the interrupt frame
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
    pytest.importorskip("jupyter_client")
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
    assert "broken launcher or trampoline" in captured.err


def test_install_kernel_tells_an_environment_without_jupyter_apart(
    tmp_path, monkeypatch, capsys
):
    """No Jupyter in the target environment is not a broken launcher: the advice is
    to install it there, not to reinstall what is not present."""
    from types import SimpleNamespace

    from eel import kernel
    from eel.__main__ import main

    python = tmp_path / "venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("", encoding="utf-8")
    seen = []

    def no_jupyter(command, **kwargs):
        seen.append(command)
        return SimpleNamespace(
            returncode=1, stdout="",
            stderr=f"{python}: No module named jupyter\n",
        )

    monkeypatch.setattr(kernel.subprocess, "run", no_jupyter)
    prefix = tmp_path / "venv"
    assert main(["install-kernel", "--prefix", str(prefix)]) == 1
    captured = capsys.readouterr()
    assert f"`jupyter kernelspec list` failed (exit 1)" in captured.err
    assert "Jupyter is not installed in that environment" in captured.err
    assert f"{python} -m pip install jupyterlab" in captured.err
    assert "trampoline" not in captured.err
    # the command that failed is the target environment's own `jupyter`
    assert seen[0][0] == str(python)


def _fake_jupyter(monkeypatch, prefix, jupyterlab):
    """A target environment with its own interpreter that answers the JupyterLab
    question with `jupyterlab` and lists the kernelspec just installed."""
    from types import SimpleNamespace

    from eel import kernel

    python = prefix / "bin" / "python"
    python.parent.mkdir(parents=True, exist_ok=True)
    python.write_text("", encoding="utf-8")
    seen = []

    def run(command, **kwargs):
        seen.append(command)
        if "-c" in command:
            return SimpleNamespace(returncode=0, stdout=f"{jupyterlab}\n", stderr="")
        listing = {
            "kernelspecs": {"eel": {
                "resource_dir": str(prefix / "share" / "jupyter" / "kernels" / "eel"),
            }},
        }
        return SimpleNamespace(returncode=0, stdout=json.dumps(listing), stderr="")

    monkeypatch.setattr(kernel.subprocess, "run", run)
    return python, seen


def test_install_kernel_looks_for_jupyterlab_in_the_target_environment(
    tmp_path, monkeypatch, capsys
):
    from eel.__main__ import main

    prefix = tmp_path / "venv"
    python, seen = _fake_jupyter(monkeypatch, prefix, jupyterlab=False)
    assert main(["install-kernel", "--prefix", str(prefix)]) == 0
    captured = capsys.readouterr()
    assert "jupyterlab is not installed in" in captured.err
    assert f"jupyterlab is not installed in {str(prefix)!r}" in captured.err
    # asked of the environment's interpreter, not of the one running eel
    probe = [command for command in seen if command[1:2] == ["-c"]]
    assert len(probe) == 1 and probe[0][0] == str(python)
    assert "find_spec('jupyterlab')" in probe[0][2]
    # the IDE-specific advice is not given outside a JetBrains IDE
    assert "IDE-Managed Server" not in captured.err

    # the same environment with JupyterLab: nothing to say
    python, _seen = _fake_jupyter(monkeypatch, tmp_path / "other", jupyterlab=True)
    assert main(["install-kernel", "--prefix", str(tmp_path / "other")]) == 0
    assert capsys.readouterr().err == ""


def test_the_pycharm_advice_is_given_inside_a_jetbrains_ide_only(tmp_path, monkeypatch, capsys):
    from eel.__main__ import main

    prefix = tmp_path / "venv"
    _fake_jupyter(monkeypatch, prefix, jupyterlab=False)
    for name in ("PYCHARM_HOSTED", "TERMINAL_EMULATOR", "IDEA_INITIAL_DIRECTORY"):
        monkeypatch.delenv(name, raising=False)

    assert main(["install-kernel", "--prefix", str(prefix)]) == 0
    assert "IDE-Managed Server" not in capsys.readouterr().err

    monkeypatch.setenv("TERMINAL_EMULATOR", "JetBrains-JediTerm")
    assert main(["install-kernel", "--prefix", str(prefix)]) == 0
    err = capsys.readouterr().err
    assert "IDE-Managed Server must use the JupyterLab execution mode" in err


def test_install_kernel_creates_nothing_while_checking_the_runtime_dir(
    tmp_path, monkeypatch, capsys
):
    from eel.__main__ import main

    prefix = tmp_path / "venv"
    _fake_jupyter(monkeypatch, prefix, jupyterlab=True)
    runtime = tmp_path / "runtime" / "jupyter"
    monkeypatch.setenv("JUPYTER_RUNTIME_DIR", str(runtime))

    assert main(["install-kernel", "--prefix", str(prefix)]) == 0
    assert capsys.readouterr().err == ""
    assert not runtime.exists()       # Jupyter creates it when it needs it

    # a directory that exists but cannot be written is reported, and left alone
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o500)
    monkeypatch.setenv("JUPYTER_RUNTIME_DIR", str(locked))
    if os.access(locked, os.W_OK):    # root is allowed everything
        locked.chmod(0o700)
        return
    try:
        assert main(["install-kernel", "--prefix", str(prefix)]) == 0
        err = capsys.readouterr().err
        assert f"the Jupyter runtime directory {locked} is not writable" in err
        assert "JUPYTER_RUNTIME_DIR" in err
        assert list(locked.iterdir()) == []
    finally:
        locked.chmod(0o700)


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
def test_kernel_sigint_interrupts_a_blocked_cell(tmp_path, monkeypatch):
    """A real SIGINT to the kernel process kills the running cell, not the kernel."""
    pytest.importorskip("jupyter_client")
    import os
    import queue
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
    nb = _notebook(tmp_path, ("x", "x = 5"), ("a", blocking), ("c", "x"), ("b", "21 * 2"))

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
        assert ("result", "5") in drain(kc.execute("x = 5"))
        msg_id = kc.execute(blocking)
        time.sleep(1.0)
        km.interrupt_kernel()
        messages = drain(msg_id)
        assert any(m[0] == "stream" and "interrupted" in m[2] for m in messages), messages
        assert km.is_alive()
        assert ("result", "5") in drain(kc.execute("x"))
        assert ("result", "42") in drain(kc.execute("21 * 2"))
    finally:
        kc.stop_channels()
        km.shutdown_kernel(now=True)


@needs_erl
def test_cell_result_last_previous_and_number(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "40"), ("b", "_ + 2"), ("c", "__ + _"))
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "40")
    run_ok(runner, nb, "b", "42")
    run_ok(runner, nb, "c", "82")
    assert runner.run("_ + _", cell_id="extra")[2] == "164"
    assert runner.run("_1 * 2", cell_id="by-num", execution_count=12)[2] == "80"
    assert runner.run("_12", cell_id="prev-count", execution_count=13)[2] == "80"
    # `_` follows execution order, not position in the document or `last` ownership
    assert runner.run("7", cell_id="other", execution_count=20)[2] == "7"
    assert runner.run("_20", cell_id="by20", execution_count=21)[2] == "7"
    assert runner.run("_", cell_id="by-last", execution_count=22)[2] == "7"
    # re-executing the last cell gives `_` its new value and keeps counts unique
    run_ok(runner, nb, "a", "40")
    assert runner.session.result_history.count(
        runner.session.numbers["a"]
    ) == 1
    assert runner.run("_", cell_id="after-rerun")[2] == "40"
    # `_N` survives for any earlier successful run, not only the last cell's count
    assert runner.run("_1", cell_id="by-one")[2] == "40"
    ue = runner.eval_user_expressions({"last": "_", "first": "_1"})
    assert ue["last"]["status"] == "ok" and ue["last"]["data"]["text/plain"] == "40"
    assert ue["first"]["status"] == "ok" and ue["first"]["data"]["text/plain"] == "40"


@needs_erl
def test_cell_result_unavailable_failed_and_silent_runs(tmp_path, start_runner):
    nb = _notebook(tmp_path, ("a", "10"), ("b", "20"), ("c", "1 / 0"))
    runner = start_runner(nb)
    status, _p, err = runner.run("_", cell_id="early")
    assert status == "error" and "cannot read '_'" in err
    assert runner.run("10", cell_id="a", execution_count=5)[0] == "ok"
    status, _p, err = runner.run("__", cell_id="early2")
    assert status == "error" and "cannot read '__'" in err
    assert runner.run("_5 + 1", cell_id="after5", execution_count=6) == ("ok", "", "11")
    # failed cell (run 7) does not update `_`, `__` or make `_7` readable
    failed = runner.run(nb.code("c"), cell_id="c", execution_count=7)
    assert failed[0] == "error"
    assert runner.run("_", cell_id="still-b")[2] == "11"
    status, _p, err = runner.run("_7", cell_id="no7", execution_count=8)
    assert status == "error" and "_7" in err and "cell 7" in err
    # compile error also leaves results alone
    status, _p, _err = runner.run("_9", cell_id="compile-fail", execution_count=9)
    assert status == "error"
    assert runner.run("_", cell_id="still-b2")[2] == "11"
    # service execution (commit=False) reads `_` without changing the result history
    before = list(runner.session.result_history)
    assert runner.run_service("_") == ("ok", "", "11")
    assert runner.run_service("123") == ("ok", "", "123")
    assert runner.session.result_history == before
    assert runner.run("_", cell_id="still-b3")[2] == "11"


@needs_erl
def test_cell_result_wildcard_and_reserved_names(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("w", "(_, x) = (99, 5)\nmatch x:\n    case _:\n        _x = _\n        _x + 1"),
        ("a", "123"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a", "123")
    run_ok(runner, nb, "w", "124")

    bad_cases = [
        "__ = 1",
        "_12 = 1",
        "def f(__):\n    __",
        "(lambda __: __)(1)",
        "from math import sqrt as _3",
        "_eel_result_1",
        "def g(_eel_result_x):\n    1",
    ]
    for index, code in enumerate(bad_cases):
        status, _p, err = runner.run(code, cell_id=f"bad{index}")
        assert status == "error", code
        assert "reserved" in err, (code, err)
    assert runner.run("_", cell_id="check-last")[2] == "124"



@needs_erl
def test_s52_non_last_owner_debug_cell_and_silent_with_cell_id(tmp_path, start_runner):
    """Scenario §26 (52): Debug Cell and silent=True with cellId obey §15.3 step 4."""
    from types import SimpleNamespace

    class FakeBridge:
        def __init__(self, cells_dir):
            self.cells_dir = cells_dir
            self.cells_dir.mkdir(parents=True, exist_ok=True)
            self.paths = []

        def retarget_source(self, old_path, new_path):
            pass

        def apply_breakpoints(self, path):
            self.paths.append(path)

    code_a1 = "x = 1\ndef f(y):\n    x + y"
    code_a2 = "x = 2\ndef f(y):\n    x + 2"
    nb = _notebook(tmp_path, ("a", code_a1), ("b", "1"), ("z", "q = 5"))
    runner = start_runner(nb)
    kernel = _kernel_with(runner)
    sent = []
    kernel.send_response = lambda socket, kind, content: sent.append(kind)

    bridge = FakeBridge(tmp_path / "s52_cells")
    source_path = str(tmp_path / "eel_cell_1.eel")
    r1 = runner.run_debug(code_a1, (0, "eel_cell_1.eel", source_path), bridge, cell_id="a")
    assert r1[0] == "ok" and runner.session.last == "a"
    r_b = runner.run("1", cell_id="b", execution_count=2)
    assert r_b[0] == "ok" and runner.session.last == "b"

    # Debug Cell on non-last `a` reassigns `x` and `f` and commits both stores.
    r2 = runner.run_debug(code_a2, (0, "eel_cell_1.eel", source_path), bridge, cell_id="a")
    assert r2[0] == "ok"
    assert runner.session.last == "a" and runner.session.values["x"].origin == "a"
    assert runner.run_service("x") == ("ok", "", "2")
    assert runner.run_service("f(1)") == ("ok", "", "4")

    # silent=True with cellId on non-last owner re-runs and commits without IOPub.
    run_cell(runner, nb, "b")  # b runs again: `a` is not last again
    assert runner.session.last == "b"
    kernel.execution_count = 20
    sent.clear()
    code_a3 = "x = 10\ndef f(y):\n    x + 2"
    reply = kernel.do_execute(code_a3, silent=True, cell_id="a")
    assert reply["status"] == "ok"
    assert runner.session.last == "a"
    assert runner.session.values["x"].origin == "a"
    assert kernel.execution_count == 20 and runner.session.numbers["a"] == 20
    assert sent == []
    assert runner.run_service("x") == ("ok", "", "10")
    assert runner.session.last == "a"

    # Ownership conflict on `silent=True` with cellId matches non-silent error text
    # and changes nothing (and emits no IOPub stream on the silent request).
    assert kernel.do_execute("q = 5", silent=False, cell_id="z")["status"] == "ok"
    assert runner.session.last == "z"
    bad_a = code_a3 + "\nq = 1"
    kernel.execution_count = 25
    sent.clear()
    silent_reply = kernel.do_execute(bad_a, silent=True, cell_id="a")
    assert silent_reply["status"] == "error" and sent == []
    assert silent_reply["evalue"] == silent_reply["traceback"][0]
    plain_reply = kernel.do_execute(bad_a, silent=False, cell_id="a")
    assert plain_reply["status"] == "error"
    assert silent_reply["evalue"] == plain_reply["evalue"]
    assert "name 'q'" in silent_reply["evalue"]
    assert "change it in that cell or use another name" in silent_reply["evalue"]
    assert runner.session.values["x"].origin == "a"
    assert runner.run_service("x") == ("ok", "", "10")
    assert runner.session.values["q"].origin == "z" and runner.session.values["q"] is not None
    assert runner.run_service("q") == ("ok", "", "5")
    assert runner.session.last == "z" and kernel.execution_count == 25
