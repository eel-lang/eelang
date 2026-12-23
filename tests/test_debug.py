"""Tests for the eel DAP bridge (`eel/debug.py`) and the debug hooks in `eel/kernel.py`.

The bridge proxies Jupyter DAP requests to `edb dap` over stdio. Here the edb side is
stubbed (`EelDebugBridge._request` is monkeypatched), so the request-handling logic is
covered without edb/Erlang; the end-to-end scenarios against the real edb are one smoke
test at the bottom (skipped only when edb/escript are unavailable and EEL_REQUIRE_EDB is not "1") — everything else the
`eel-review` harness drives. The e2e tests are skipped only when edb/escript are unavailable and EEL_REQUIRE_EDB is not set to 1.
"""

from __future__ import annotations

import io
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


# --- module versions: everything the IDE sees is on the stable dumpCell path -----


def test_retarget_source_carries_breakpoints_and_remembers_the_version(bridge):
    stable = "/tmp/eel-cells-x/eel_cell_1.eel"
    version = "/tmp/eel-cells-x/eel_cell_2.eel"
    bridge._pending_breakpoints[stable] = [{"line": 3}]
    bridge._bp_ids[stable] = {3: 7}

    bridge.retarget_source(stable, version)

    assert bridge._pending_breakpoints[version] == [{"line": 3}]
    assert bridge._bp_ids[version] == {3: 7}
    # the IDE's path stays where its breakpoints are recorded
    assert bridge._pending_breakpoints[stable] == [{"line": 3}]


def test_sources_are_reported_on_the_dump_cell_path(bridge, monkeypatch):
    """Every execution is a new module version with a source path of its own; the IDE
    resolves a frame by the exact path `dumpCell` gave it and finds nothing otherwise."""
    stable = bridge.process_request(_msg("dumpCell", {"code": "x = 1"}))["body"]["sourcePath"]
    version = str(pathlib.Path(stable).with_name("eel_cell_2.eel"))
    bridge.retarget_source(stable, version)

    def edb(cmd, args=None, **kw):
        assert cmd == "stackTrace"
        return {"success": True, "body": {"stackFrames": [
            {"id": 1, "line": 2, "name": "eel_cell_2:run/0",
             "source": {"name": "eel_cell_2.eel", "path": version}},
            {"id": 2, "line": 9, "name": "repl:run_loaded/4"},  # the REPL itself: no source
        ]}}

    monkeypatch.setattr(bridge, "_request", edb)
    bridge.proc = object()
    frames = bridge.process_request(_msg("stackTrace", {"threadId": 3}))["body"]["stackFrames"]
    assert frames[0]["source"] == {"name": "eel_cell_1.eel", "path": stable}
    assert (frames[0]["line"], frames[0]["name"]) == (2, "eel_cell_2:run/0")
    assert "source" not in frames[1]

    # events take the same road
    bridge._handle_event({"type": "event", "event": "output", "seq": 1, "body": {
        "category": "stdout", "output": "hi",
        "source": {"name": "eel_cell_2.eel", "path": version}}})
    assert bridge.kernel.events[-1]["body"]["source"]["path"] == stable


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
    bridge._stable_sources["/tmp/eel_cell_2.eel"] = "/tmp/eel_cell_1.eel"
    bridge._attached = True
    bridge._debugger_paused = True
    cells_dir = bridge.cells_dir
    bridge.terminate()  # proc is None here: no real edb to kill
    assert bridge._code_to_cell == {}
    assert bridge._pending_breakpoints == {}
    assert bridge._bp_ids == {}
    assert bridge._stable_sources == {}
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
    from eel.debug import find_edb
    from eel.errors import EelError
    from eel.toolchain import find_escript

    if find_escript() is None:
        return False
    try:
        find_edb()
    except EelError:
        return False
    return True


def _require_edb_or_skip() -> None:
    if _edb_available():
        return
    if os.environ.get("EEL_REQUIRE_EDB") == "1":
        pytest.fail("EEL_REQUIRE_EDB=1 is set, but edb/escript is not available")
    pytest.skip("edb/escript not available")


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


class _DebugCellSession:
    """A real bridge and edb attached to a REPL, with a breakpoint on one line of a cell."""

    def __init__(self, tmp_path, code: str, *, line: int):
        from notebook_support import Notebook
        from eel.kernel import Runner

        self.kernel = _EventKernel()
        self.code = code
        notebook = Notebook(tmp_path / "debug.ipynb", [("cell", code)])
        self.runner = Runner(notebook=str(notebook.path))
        self.bridge = EelDebugBridge(
            self.kernel, self.runner, self.runner.repl.node_name, self.runner.repl.cookie
        )
        self.request("initialize", {"adapterID": "JupyterPythonDap", "pathFormat": "path"})
        self.request("attach", {"justMyCode": True, "request": "attach"})
        assert self.kernel.wait_event("initialized") is not None
        # the stable path the IDE resolves the cell's frames by
        self.path = self.request("dumpCell", {"code": code})["body"]["sourcePath"]
        self.request("setBreakpoints", {
            "source": {"name": "eel_cell.eel", "path": self.path},
            "breakpoints": [{"line": line}],
        })
        self.request("configurationDone")

    def request(self, command, arguments=None):
        return self.bridge.process_request(_msg(command, arguments))

    def run_to_the_breakpoint(self):
        """Start the cell on a thread; answer (thread, result, stopped) once it stopped."""
        result = {}

        def run():
            try:
                result["value"] = self.runner.run_debug(
                    self.code, self.bridge.cell_for(self.code), self.bridge, cell_id="cell"
                )
            except BaseException as exc:  # noqa: BLE001 — propagate it to the test
                result["error"] = exc

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        return thread, result, self.kernel.wait_event("stopped")

    def close(self) -> None:
        self.bridge.terminate()
        self.runner.close()


def test_debug_smoke_happy_path(tmp_path):
    _require_edb_or_skip()
    session = _DebugCellSession(tmp_path, "x = 20\ny = 3\nprint(x + y)\nx * y\n", line=3)
    try:
        thread, result, stopped = session.run_to_the_breakpoint()
        assert stopped is not None, "the cell did not stop on the breakpoint"
        assert stopped["body"]["reason"] == "breakpoint"
        session.request("continue", {"threadId": stopped["body"]["threadId"]})
        thread.join(30)
        assert not thread.is_alive(), "the cell did not finish after continue"
        assert result["value"][0] == "ok"
        assert result["value"][2] == "60"
    finally:
        session.close()


def test_debug_frames_stay_on_the_dump_cell_path_across_executions(tmp_path):
    """Every execution is a new module version (spec.md §21), but the frame the IDE
    resolves stays on the path `dumpCell` returned."""
    _require_edb_or_skip()
    code = "x = 20\ny = 3\nprint(x + y)\nx * y\n"
    session = _DebugCellSession(tmp_path, code, line=3)
    try:
        versions = []
        for _ in range(2):
            thread, result, stopped = session.run_to_the_breakpoint()
            assert stopped is not None, "the cell did not stop on the breakpoint"
            assert stopped["body"]["reason"] == "breakpoint"
            (top, *_rest) = session.request(
                "stackTrace", {"threadId": stopped["body"]["threadId"]}
            )["body"]["stackFrames"]
            versions.append(top["name"].split(":")[0])  # the module version that runs
            assert top["line"] == 3
            assert top["source"]["path"] == session.path
            session.request("continue", {"threadId": stopped["body"]["threadId"]})
            thread.join(30)
            assert not thread.is_alive(), "the cell did not finish after continue"
            assert result["value"][0] == "ok"
        assert len(set(versions)) == 2  # the same code twice: two versions, one path
    finally:
        session.close()


class _UnitProc:
    def __init__(self, stdout):
        self.stdin = io.BytesIO()
        self.stdout = stdout

    def poll(self):
        return None


def _make_unit_bridge(tmp_path, stdout_stream=None):
    import threading
    from types import SimpleNamespace

    b = EelDebugBridge.__new__(EelDebugBridge)
    b._cond = threading.Condition(threading.RLock())
    b._seq = 0
    b._reader_gen = 1
    b._pending = {}
    b.active_seq = set()
    b._transport_error = None
    b._closed = False
    b._next_bp_id = 0
    b._code_to_cell = {}
    b._cell_id_to_entry = {}
    b._stable_sources = {}
    b._pending_breakpoints = {}
    b._bp_ids = {}
    b._stopped_thread = None
    b._attached = False
    b._config_done = False
    b._pending_config = False
    b._debugger_paused = False
    b._log = lambda text: None
    b._handle_event = lambda msg: None
    b.cells_dir = tmp_path / "cells-unit"
    b.cells_dir.mkdir(parents=True, exist_ok=True)
    counter = {"n": 0}

    def reserve_cell():
        counter["n"] += 1
        return counter["n"]

    b.runner = SimpleNamespace(repl=SimpleNamespace(reserve_cell=reserve_cell))
    b.proc = None if stdout_stream is None else _UnitProc(stdout_stream)
    return b


def test_cell_for_lookup_by_cell_id_and_attached_miss_rules(tmp_path):
    bridge = _make_unit_bridge(tmp_path)
    code1 = "x = 1\nx\n"
    first = bridge._dump_cell(_msg("dumpCell", {"code": code1}))
    assert first["success"] is True
    path1 = first["body"]["sourcePath"]

    entry = bridge.cell_for(code1, "cid1")
    assert entry is not None
    n, rel, full = entry
    assert isinstance(n, int) and rel == "eel_cell_1.eel"
    assert rel == pathlib.Path(full).name and full == path1

    edited = "x = 2\nx\n"
    again = bridge.cell_for(edited, "cid1")
    assert again == entry
    assert edited not in bridge._code_to_cell
    assert bridge._cell_id_to_entry["cid1"] == entry

    bridge._attached = False
    code_to_before = dict(bridge._code_to_cell)
    ids_to_before = dict(bridge._cell_id_to_entry)
    assert bridge.cell_for("miss_code_unattached = 1\n", "cid_miss_1") is None
    assert bridge._code_to_cell == code_to_before
    assert bridge._cell_id_to_entry == ids_to_before

    bridge._attached = True
    e3 = bridge.cell_for("miss_code_attached = 2\n", "cid_miss_2")
    assert e3 is not None and isinstance(e3, tuple) and len(e3) == 3
    n3, rel3, full3 = e3
    assert isinstance(n3, int) and rel3.startswith("eel_cell_") and rel3.endswith(".eel")
    assert full3 == str(bridge.cells_dir / rel3) and rel3 != rel
    assert bridge.cell_for("miss_code_attached = 2\n", "cid_miss_2") == e3
    assert bridge.cell_for("totally_other_code_text = 3\n", "cid_miss_2") == e3


def test_set_breakpoints_empty_clears_bp_ids(tmp_path):
    bridge = _make_unit_bridge(tmp_path)
    path = "/tmp/eel_cell_1.eel"
    r1 = bridge._set_breakpoints(_msg("setBreakpoints", {
        "source": {"path": path}, "breakpoints": [{"line": 3}],
    }))
    assert r1["success"] is True
    assert path in bridge._bp_ids and bridge._bp_ids[path]

    r2 = bridge._set_breakpoints(_msg("setBreakpoints", {
        "source": {"path": path}, "breakpoints": [],
    }))
    assert r2["success"] is True
    assert path not in bridge._bp_ids


def test_request_pending_and_active_seq_cleanup_and_eof_wakeup(tmp_path):
    import threading
    import time

    # (а) успешный ответ через _dispatch из другого потока, пока _request ждёт в _cond.wait
    b = _make_unit_bridge(tmp_path / "a", io.BytesIO())

    def responder():
        deadline = time.monotonic() + 2.0
        seq = None
        while time.monotonic() < deadline:
            with b._cond:
                if b.active_seq:
                    seq = next(iter(b.active_seq))
                    break
            time.sleep(0.005)
        assert seq is not None
        b._dispatch({
            "type": "response", "request_seq": seq, "seq": 999,
            "success": True, "command": "threads", "body": {"threads": []},
        })

    t = threading.Thread(target=responder)
    t.start()
    t0 = time.monotonic()
    resp = b._request("threads", {}, timeout=2.0)
    elapsed = time.monotonic() - t0
    t.join(2.0)
    assert not t.is_alive()
    assert resp["success"] is True and resp["body"] == {"threads": []}
    assert elapsed < 1.0
    assert b.active_seq == set() and b._pending == {}

    # поздний/чужой ответ с request_seq не из active_seq не кладётся в _pending
    b._dispatch({"type": "response", "request_seq": 999999, "success": True})
    assert b._pending == {}

    # (б) таймаут очищает active_seq и _pending
    b2 = _make_unit_bridge(tmp_path / "b", io.BytesIO())
    t0 = time.monotonic()
    with pytest.raises(TimeoutError):
        b2._request("threads", {}, timeout=0.05)
    dt_timeout = time.monotonic() - t0
    assert 0.04 <= dt_timeout < 1.0
    assert b2.active_seq == set() and b2._pending == {}

    # (в) EOF в stdout будит ожидающий _request(timeout=30) быстрее чем за 2.0 с
    rfd, wfd = os.pipe()
    rstream = os.fdopen(rfd, "rb")
    w_closed = False
    try:
        b3 = _make_unit_bridge(tmp_path / "c", rstream)
        gen = b3._reader_gen
        reader = threading.Thread(target=b3._read_loop, args=(b3.proc, gen), daemon=True)
        reader.start()
        time.sleep(0.05)
        assert reader.is_alive() and b3._transport_error is None
        t0 = time.monotonic()
        os.close(wfd)
        w_closed = True
        with pytest.raises(RuntimeError):
            b3._request("threads", {}, timeout=30.0)
        dt_eof = time.monotonic() - t0
        assert dt_eof < 2.0, dt_eof
        reader.join(2.0)
        assert not reader.is_alive()
        assert b3.active_seq == set() and b3._pending == {}
    finally:
        if not w_closed:
            os.close(wfd)
        rstream.close()


def test_find_edb_env_must_exist_no_silent_path_fallback(monkeypatch, tmp_path):
    import eel.debug as debug_mod
    from eel.errors import EelError

    fake_path_edb = tmp_path / "fake_edb_in_path"
    fake_path_edb.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setattr(shutil, "which", lambda name: str(fake_path_edb) if name == "edb" else None)
    monkeypatch.setenv("EEL_EDB", str(tmp_path / "no_such_edb"))
    with pytest.raises(EelError) as ei:
        debug_mod.find_edb()
    assert "EEL_EDB" in str(ei.value)

    real_edb = tmp_path / "edb"
    real_edb.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setenv("EEL_EDB", str(real_edb))
    assert debug_mod.find_edb() == str(real_edb)

    monkeypatch.delenv("EEL_EDB", raising=False)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(EelError) as ei2:
        debug_mod.find_edb()
    msg = str(ei2.value)
    assert "WhatsApp/edb" in msg and "rebar3 escriptize" in msg and "main" in msg
