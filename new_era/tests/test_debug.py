"""Tests for the eel DAP bridge (`eel/debug.py`) and the debug hooks in `eel/kernel.py`.

The bridge proxies Jupyter DAP requests to `edb dap` over stdio. Here the edb side is
stubbed (`EelDebugBridge._request` is monkeypatched), so the request-handling logic is
covered without edb/Erlang; the end-to-end scenarios against the real edb are one smoke
test at the bottom (skipped when edb/escript are unavailable) — everything else the
`eel-review` harness drives.
"""

from __future__ import annotations

import os
import pathlib
import shutil
import threading
import time

import pytest

from eel.debug import EelDebugBridge
from eel.kernel import _kernel_class


# --- fakes -----------------------------------------------------------------


class _FakeKernel:
    def __init__(self) -> None:
        self.events: list = []

    def _publish_debug_event(self, event) -> None:
        self.events.append(event)


class _FakeRepl:
    def __init__(self) -> None:
        self.node_name = "eel-1@127.0.0.1"
        self.cookie = "cookie"
        self._cell = 0

    def reserve_cell(self) -> int:
        self._cell += 1
        return self._cell


class _FakeRunner:
    def __init__(self) -> None:
        self.repl = _FakeRepl()


@pytest.fixture
def bridge() -> EelDebugBridge:
    kernel = _FakeKernel()
    runner = _FakeRunner()
    return EelDebugBridge(kernel, runner, runner.repl.node_name, runner.repl.cookie)


def _msg(command: str, arguments=None, seq: int = 1) -> dict:
    return {"type": "request", "seq": seq, "command": command,
            "arguments": arguments or {}}


# --- dumpCell --------------------------------------------------------------


def test_dump_cell_reserves_a_stable_unique_source_path(bridge):
    first = bridge.process_request(_msg("dumpCell", {"code": "x = 1\n"}))
    assert first["success"]
    assert pathlib.Path(first["body"]["sourcePath"]).name == "eel_cell_1.eel"

    again = bridge.process_request(_msg("dumpCell", {"code": "x = 1\n"}))
    assert again["body"]["sourcePath"] == first["body"]["sourcePath"]  # same code -> same path

    other = bridge.process_request(_msg("dumpCell", {"code": "y = 2\n"}))
    assert other["body"]["sourcePath"] != first["body"]["sourcePath"]
    assert pathlib.Path(other["body"]["sourcePath"]).name == "eel_cell_2.eel"


# --- setBreakpoints --------------------------------------------------------


def test_set_breakpoints_assigns_stable_ids(bridge):
    reply = bridge.process_request(_msg("setBreakpoints", {
        "source": {"path": "/tmp/eel_cell_1.eel"},
        "breakpoints": [{"line": 3}, {"line": 4}],
    }))
    bps = reply["body"]["breakpoints"]
    assert [b["line"] for b in bps] == [3, 4]
    assert [b["id"] for b in bps] == [1, 2]
    assert all(b["verified"] for b in bps)


def test_set_breakpoints_rejects_conditions_and_logpoints(bridge):
    reply = bridge.process_request(_msg("setBreakpoints", {
        "source": {"path": "/tmp/eel_cell_1.eel"},
        "breakpoints": [{"line": 2, "condition": "x == 1"},
                        {"line": 3, "logMessage": "hit"},
                        {"line": 4, "hitCondition": "3"}],
    }))
    for b in reply["body"]["breakpoints"]:
        assert b["verified"] is False
        assert "id" not in b  # rejected breakpoints get no id (nothing to update later)
        assert "not supported" in b["message"]


# --- setExceptionBreakpoints -----------------------------------------------


def test_set_exception_breakpoints_answers_success(bridge):
    # edb has no exception filters and rejects non-empty ones; an error here would be
    # fatal to the platform client's sendConfiguration.
    reply = bridge.process_request(_msg("setExceptionBreakpoints", {"filters": ["userUnhandled"]}))
    assert reply["success"] is True
    assert reply["body"] == {"breakpoints": []}


# --- configurationDone -----------------------------------------------------


def test_configuration_done_is_forwarded_once_then_answered_locally(bridge, monkeypatch):
    calls = []
    monkeypatch.setattr(bridge, "_request",
                        lambda cmd, args=None, **kw: calls.append(cmd) or {"success": True})
    bridge._attached = True
    first = bridge.process_request(_msg("configurationDone"))
    second = bridge.process_request(_msg("configurationDone"))
    assert first["success"] and second["success"]
    assert calls == ["configurationDone"]  # the repeat is not forwarded to edb
    assert bridge._config_done is True


def test_configuration_done_before_attach_is_queued(bridge, monkeypatch):
    calls = []
    monkeypatch.setattr(bridge, "_request",
                        lambda cmd, args=None, **kw: calls.append(cmd) or {"success": True})
    reply = bridge.process_request(_msg("configurationDone"))
    assert reply["success"] is True
    assert calls == []  # not attached yet: don't forward (edb would reject it)
    assert bridge._pending_config is True

    # the attach handler flushes the queued configurationDone
    bridge.proc = object()  # bypass _ensure_started
    bridge.process_request(_msg("attach", {"justMyCode": True}))
    assert calls == ["attach", "configurationDone"]
    assert bridge._config_done is True


# --- initialize / attach ---------------------------------------------------


def test_initialize_adds_capability_and_emits_no_event(bridge, monkeypatch):
    monkeypatch.setattr(bridge, "_request", lambda cmd, args=None, **kw:
                        {"success": True, "body": {"capabilities": {}}})
    bridge.proc = object()
    reply = bridge.process_request(_msg("initialize", {"adapterID": "JupyterPythonDap"}))
    assert reply["success"] is True
    assert reply["body"]["capabilities"]["supportsConfigurationDoneRequest"] is True
    assert bridge.kernel.events == []  # no synthetic initialized (flow A)


def test_attach_rewrites_arguments_and_marks_attached(bridge, monkeypatch):
    calls = []
    monkeypatch.setattr(bridge, "_request",
                        lambda cmd, args=None, **kw: calls.append((cmd, args)) or {"success": True})
    bridge.proc = object()
    reply = bridge.process_request(_msg("attach", {"justMyCode": True, "request": "attach"}))
    assert reply["success"] is True
    assert bridge._attached is True
    assert calls[0][0] == "attach"
    assert calls[0][1]["config"]["node"] == bridge.node_name
    assert calls[0][1]["config"]["cookie"] == bridge.cookie


def test_attach_retries_until_the_node_is_up(bridge, monkeypatch):
    calls = []
    replies = [{"success": False, "body": {"error": {"format": "Node not found"}}},
               {"success": True}]
    monkeypatch.setattr(bridge, "_request",
                        lambda cmd, args=None, **kw: calls.append(cmd) or replies[len(calls) - 1])
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    monkeypatch.setattr(time, "monotonic", lambda: 0.0)  # never hits the deadline
    bridge.proc = object()
    reply = bridge.process_request(_msg("attach", {}))
    assert reply["success"] is True
    assert bridge._attached is True
    assert calls == ["attach", "attach"]  # retried once


def test_attach_marks_unattached_and_surfaces_the_error_when_the_node_never_comes_up(bridge, monkeypatch):
    monkeypatch.setattr(bridge, "_request", lambda cmd, args=None, **kw:
                        {"success": False, "body": {"error": {"format": "Node not found"}}})
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    clock = {"t": 0.0}
    monkeypatch.setattr(time, "monotonic", lambda: clock["t"])

    def advance(_s):
        clock["t"] += 10.0  # jump past the deadline on the first sleep

    monkeypatch.setattr(time, "sleep", advance)
    bridge.proc = object()
    reply = bridge.process_request(_msg("attach", {}))
    assert reply["success"] is False
    assert bridge._attached is False
    assert reply["message"] == "Node not found"


# --- threads (breakpoint + pause reordering) -------------------------------


def test_threads_puts_the_stopped_thread_first(bridge, monkeypatch):
    monkeypatch.setattr(bridge, "_request", lambda cmd, args=None, **kw:
                        {"success": True, "body": {"threads": [{"id": 1}, {"id": 2}, {"id": 3}]}})
    bridge.proc = object()
    bridge._stopped_thread = 2
    reply = bridge.process_request(_msg("threads"))
    assert [t["id"] for t in reply["body"]["threads"]] == [2, 1, 3]


def test_pause_finds_the_cell_thread_and_puts_it_first(bridge, monkeypatch):
    def fake(cmd, args=None, **kw):
        if cmd == "threads":
            return {"success": True, "body": {"threads": [{"id": 1}, {"id": 2}, {"id": 3}]}}
        if cmd == "stackTrace":
            name = "eel_cell_1:run/0" if args["threadId"] == 3 else "repl:session/5"
            return {"success": True, "body": {"stackFrames": [{"name": name}]}}
        raise AssertionError(cmd)

    monkeypatch.setattr(bridge, "_request", fake)
    bridge.proc = object()
    bridge._debugger_paused = True  # a pause: no threadId on the stopped event
    reply = bridge.process_request(_msg("threads"))
    assert [t["id"] for t in reply["body"]["threads"]] == [3, 1, 2]
    assert bridge._stopped_thread == 3


# --- the honest-verified correction event ----------------------------------


def test_report_unverified_emits_a_breakpoint_event(bridge):
    bridge._bp_ids["/tmp/eel_cell_1.eel"] = {4: 2}
    bridge._report_unverified(
        {"body": {"breakpoints": [
            {"line": 3, "verified": True},
            {"line": 4, "verified": False, "message": "Line is not executable"},
        ]}},
        "/tmp/eel_cell_1.eel",
    )
    (event,) = bridge.kernel.events
    assert event["event"] == "breakpoint"
    assert event["body"]["reason"] == "changed"
    assert event["body"]["breakpoint"] == {
        "id": 2, "line": 4, "verified": False, "message": "Line is not executable"}


# --- disconnect -------------------------------------------------------------


def test_disconnect_never_terminates_the_debuggee(bridge, monkeypatch):
    # The debuggee node is the kernel's REPL: `terminateDebuggee: true` from the IDE
    # would kill it and every later cell, so the bridge must force it to false.
    calls = []
    monkeypatch.setattr(bridge, "_request",
                        lambda cmd, args=None, **kw: calls.append((cmd, args)) or {"success": True})
    bridge.proc = object()
    reply = bridge.process_request(_msg("disconnect", {"terminateDebuggee": True, "restart": False}))
    assert reply["success"] is True
    assert calls == [("disconnect", {"terminateDebuggee": False, "restart": False})]


# --- terminate -------------------------------------------------------------


def test_terminate_clears_state_and_removes_cells_dir(bridge):
    bridge._code_to_cell["x = 1"] = (1, "eel_cell_1.eel", "/tmp/eel_cell_1.eel")
    bridge._pending_breakpoints["/tmp/eel_cell_1.eel"] = [{"line": 3}]
    bridge._bp_ids["/tmp/eel_cell_1.eel"] = {3: 1}
    bridge._attached = True
    bridge._debugger_paused = True
    cells_dir = bridge.cells_dir
    bridge.terminate()  # proc is None here: no real edb to kill
    assert bridge._code_to_cell == {}
    assert bridge._pending_breakpoints == {}
    assert bridge._bp_ids == {}
    assert bridge._attached is False
    assert bridge._config_done is False
    assert bridge._debugger_paused is False
    assert not cells_dir.exists()


# --- the silent-cell heuristic (kernel.py) ---------------------------------


@pytest.mark.parametrize("code, swallowed", [
    ("pass", True),
    ("import debugpy\ndebugpy.debug_this_thread()", True),
    ("import debugpy", False),
    ("import debugpy\nx = 1\nprint('real user code')", False),
    ("x = 1  # mention debugpy debug_this_thread", False),
    ("x = 1", False),
])
def test_silent_debug_cell_swallows_only_the_two_known_cells(code, swallowed):
    pytest.importorskip("ipykernel")
    assert _kernel_class()._is_silent_debug_cell(code) is swallowed


# --- end-to-end smoke against the real edb (skipped without it) ------------


def _edb_available() -> bool:
    from eel.toolchain import find_escript

    return find_escript() is not None and \
        bool(os.environ.get("EEL_EDB") or shutil.which("edb"))


class _EventKernel:
    def __init__(self) -> None:
        self._cond = threading.Condition()
        self.events: list = []

    def _publish_debug_event(self, event) -> None:
        with self._cond:
            self.events.append(event)
            self._cond.notify_all()

    def wait_event(self, name, timeout=15):
        with self._cond:
            end = time.monotonic() + timeout
            while True:
                for i, event in enumerate(self.events):
                    if event.get("event") == name:
                        del self.events[i]
                        return event
                left = end - time.monotonic()
                if left <= 0:
                    return None
                self._cond.wait(left)


@pytest.mark.skipif(not _edb_available(), reason="edb/escript not available")
def test_debug_smoke_happy_path():
    from eel.kernel import Runner

    kernel = _EventKernel()
    runner = Runner()
    bridge = EelDebugBridge(kernel, runner, runner.repl.node_name, runner.repl.cookie)
    code = "x = 20\ny = 3\nprint(x + y)\nx * y\n"

    def request(command, arguments=None):
        return bridge.process_request(_msg(command, arguments))

    try:
        request("initialize", {"adapterID": "JupyterPythonDap", "pathFormat": "path"})
        request("attach", {"justMyCode": True, "request": "attach"})
        assert kernel.wait_event("initialized") is not None
        path = request("dumpCell", {"code": code})["body"]["sourcePath"]
        request("setBreakpoints", {"source": {"name": "eel_cell.eel", "path": path},
                                   "breakpoints": [{"line": 3}]})
        request("configurationDone")

        result = {}
        cell = bridge.cell_for(code)

        def run():
            try:
                result["value"] = runner.run_debug(code, cell, bridge)
            except BaseException as exc:  # noqa: BLE001 — propagate to the test
                result["error"] = exc

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        stopped = kernel.wait_event("stopped")
        assert stopped is not None, "the cell did not stop on the breakpoint"
        assert stopped["body"]["reason"] == "breakpoint"
        request("continue", {"threadId": stopped["body"]["threadId"]})
        thread.join(30)
        assert not thread.is_alive(), "the cell did not finish after continue"
        assert result["value"][0] == "ok"
    finally:
        bridge.terminate()
        runner.close()
