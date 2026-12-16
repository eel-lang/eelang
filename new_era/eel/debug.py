"""The eel DAP bridge: PyCharm's Jupyter `debug_request` ↔ `edb dap` over stdio.

The platform DAP client in PyCharm is language-agnostic; it wraps plain DAP JSON in the
Jupyter control channel (`debug_request` / `debug_reply` / `debug_event`). This bridge
runs `edb dap` as a subprocess and proxies between the two, with a handful of eel- and
PyCharm-specific adjustments (see specs/architecture.md and HANDOFF-DEBUGGING.md):

* `initialize` / `attach` arguments are rewritten into edb's shape
  (`{"config": {"node", "cookie", "cwd"}}`).
* `dumpCell` is answered here: it maps a cell's code to a stable `sourcePath` (whose
  basename is the module the cell will compile to).
* every execution of that cell is a fresh module version (cells-spec.md §9: old
  processes and function values keep the code they were created with), so it has a
  source path of its own; breakpoints are carried over to it and the sources the IDE
  sees — stack frames above all — are reported on the stable `dumpCell` path, the only
  one the IDE resolves (REVIEW-DEBUGGING.md §6).
* `setBreakpoints` is recorded here, not forwarded: `edb` freezes the whole REPL node
  after `attach`, so the cell's module only exists once the cell *runs*. The breakpoint
  is applied — to the then-loaded module — from `do_execute`, via `apply_breakpoints`.
* `threads` moves the stopped process first (PyCharm reads only `threads[0]`), and
  `stopped` events drop `hitBreakpointIds` (PyCharm auto-continues on unmatched ids).
* everything else is forwarded as-is.

The transport is a plain thread (not asyncio): `do_execute` runs on the shell thread and
`do_debug_request` on the control thread, and both must be able to talk to edb.
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import threading
import time

from .errors import EelError
from .toolchain import find_escript


def find_edb() -> str:
    """The `edb` escript: `EEL_EDB`, or `edb` on PATH."""
    env = os.environ.get("EEL_EDB")
    if env:
        return env
    found = shutil.which("edb")
    if found:
        return found
    raise EelError("edb is not found — set EEL_EDB to the edb escript")


class EelDebugBridge:
    """Proxies the Jupyter debug protocol to `edb dap`."""

    def __init__(self, kernel, runner, node_name: str, cookie: str):
        self.kernel = kernel
        self.runner = runner
        self.node_name = node_name
        self.cookie = cookie
        self.cells_dir = pathlib.Path(tempfile.mkdtemp(prefix="eel-cells-"))
        self.proc = None
        self.reader_thread = None
        self._cond = threading.Condition()
        self._seq = 0
        self._pending: dict[int, dict] = {}
        self._code_to_cell: dict[str, tuple[int, str, str]] = {}  # code -> (n, rel, full)
        self._pending_breakpoints: dict[str, list] = {}  # source path -> breakpoints
        self._bp_ids: dict[str, dict[int, int]] = {}  # source path -> {line: breakpoint id}
        # A module version's source path -> the stable `dumpCell` path of its cell.
        self._stable_sources: dict[str, str] = {}
        self._next_bp_id = 0
        self._stopped_thread = None
        self._closed = False
        # Flow A state (see REVIEW-DEBUGGING.md §2): attach gates configurationDone, and
        # a second configurationDone must not be forwarded to edb (it would reject it).
        self._attached = False
        self._config_done = False
        self._pending_config = False
        # True while the debuggee node is frozen by edb (a stop/pause is active).
        self._debugger_paused = False

    def _log(self, text: str) -> None:
        """Append one line to the DAP log — only when `EEL_DAP_LOG` names a file."""
        path = os.environ.get("EEL_DAP_LOG")
        if not path:
            return
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(text + "\n")
        except Exception:
            pass

    # --- lifecycle ---

    def _ensure_started(self) -> None:
        if self.proc is not None:
            exited = self.proc.poll() if hasattr(self.proc, "poll") else None
            if exited is None:
                return
            # the previous edb process died (crash, EOF on stdin): drop the stale handle
            # so the next request starts a fresh one instead of writing to a dead pipe
            self._log(f"ENSURE stale edb (exit={exited}) -> restart")
            self.proc = None
        edb = find_edb()
        # The official edb install ships a shell launcher (a symlink to a bash wrapper
        # that picks the bundled escript); running that path through `escript` fails.
        # Only an actual escript file goes through `escript`, everything else (the
        # launcher) is executed directly.
        try:
            with open(edb, "rb") as stream:
                first_line = stream.readline(200)
        except OSError:
            first_line = b""
        if b"escript" in first_line:
            escript = find_escript()
            if escript is None:
                raise EelError(
                    "escript is not found — install Erlang/OTP or add its bin to PATH"
                )
            command = [escript, edb, "dap"]
        else:
            command = [edb, "dap"]
        self.proc = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            # A separate session: PyCharm interrupts the kernel (interrupt_request) and
            # ipykernel sends SIGINT to its whole process group — a shared group would kill
            # edb mid-session, leaving the bridge with a dead adapter (the Debug Cell then
            # ran without ever applying its breakpoint).
            start_new_session=True,
        )
        self.reader_thread = threading.Thread(target=self._read_loop, daemon=True)
        self.reader_thread.start()

    def terminate(self) -> None:
        """Synchronous best-effort cleanup (the kernel shutdown path).

        A graceful `disconnect` first: edb's disconnect runs `edb:terminate()`, which
        resumes the debuggee node. Killing edb without it leaves the node's processes
        suspended, so the REPL would time out on close (REVIEW-DEBUGGING.md §3.2).
        """
        self._closed = True
        if self.proc is not None and self._attached:
            self._attached = False
            try:
                self._request("disconnect", {}, timeout=5.0)
            except Exception:
                pass
        proc, self.proc = self.proc, None
        if proc is not None:
            try:
                proc.terminate()
            except Exception:
                pass
            try:
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
                try:
                    proc.wait(timeout=3)
                except Exception:
                    pass
        with self._cond:
            self._cond.notify_all()
        # The deferred-breakpoint cache must not outlive the session (REVIEW-DEBUGGING.md
        # §3.5): a plain Run after disconnect must not take the debug path or spawn edb.
        self._code_to_cell.clear()
        self._pending_breakpoints.clear()
        self._bp_ids.clear()
        self._stable_sources.clear()
        self._stopped_thread = None
        self._attached = False
        self._config_done = False
        self._pending_config = False
        self._debugger_paused = False
        shutil.rmtree(self.cells_dir, ignore_errors=True)

    # --- transport (edb ⇄ DAP JSON over stdio, Content-Length framing) ---

    def _read_loop(self) -> None:
        try:
            while True:
                headers = b""
                while True:
                    line = self.proc.stdout.readline()
                    if not line:
                        return
                    if line in (b"\r\n", b"\n"):
                        break
                    headers += line
                length = 0
                for header in headers.split(b"\r\n"):
                    if header.lower().startswith(b"content-length:"):
                        length = int(header.split(b":")[1].strip())
                body = self.proc.stdout.read(length)
                if len(body) != length:
                    return
                self._dispatch(json.loads(body.decode("utf-8")))
        except Exception:
            return

    def _dispatch(self, msg) -> None:
        if msg.get("type") == "response":
            with self._cond:
                self._pending[msg.get("request_seq")] = msg
                self._cond.notify_all()
        elif msg.get("type") == "event":
            self._handle_event(msg)

    def _handle_event(self, msg) -> None:
        if msg.get("event") == "stopped":
            body = dict(msg.get("body") or {})
            self._stopped_thread = body.get("threadId")
            # A pause freezes the whole node (allThreadsStopped, no threadId): the kernel
            # must know the debugger is holding the node (REVIEW-DEBUGGING.md §3.3).
            self._debugger_paused = True
            body.pop("hitBreakpointIds", None)  # PyCharm auto-continues on unmatched ids
            msg = dict(msg, body=body)
        self._to_stable_sources(msg)
        self.kernel._publish_debug_event(msg)

    def _request(self, command: str, arguments, timeout: float = 30.0) -> dict:
        exited = self.proc.poll() if self.proc is not None and hasattr(self.proc, "poll") else None
        self._log(f"TO-EDB {command} exited={exited}")
        with self._cond:
            self._seq += 1
            seq = self._seq
            msg = {"type": "request", "command": command, "arguments": arguments, "seq": seq}
            body = json.dumps(msg).encode("utf-8")
            self.proc.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
            self.proc.stdin.flush()
            deadline = time.monotonic() + timeout
            while seq not in self._pending:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(f"edb did not answer {command}")
                self._cond.wait(remaining)
            return self._pending.pop(seq)

    @staticmethod
    def _reply(msg, *, success: bool, body=None, message: str | None = None) -> dict:
        return {
            "type": "response",
            "request_seq": msg.get("seq"),
            "success": success,
            "command": msg.get("command"),
            "message": message,
            "body": body or {},
        }

    def _to_jupyter_reply(self, msg, edb_reply: dict) -> dict:
        return {
            "type": "response",
            "request_seq": msg.get("seq"),
            "success": edb_reply.get("success", False),
            "command": msg.get("command"),
            "message": edb_reply.get("message"),
            "body": edb_reply.get("body", {}),
        }

    # --- request handling ---

    def process_request(self, msg) -> dict:
        reply = self._process_request(msg)
        self._to_stable_sources(reply)
        return reply

    def _process_request(self, msg) -> dict:
        command = msg.get("command")
        self._log(f"REQ {command} {json.dumps(msg.get('arguments') or {}, default=str)[:300]}")
        if command == "dumpCell":
            return self._dump_cell(msg)
        if command == "setBreakpoints":
            return self._set_breakpoints(msg)
        if command == "setExceptionBreakpoints":
            # edb has no exception breakpoints (its capabilities list is empty and it
            # rejects non-empty filters). Answer success here: an error would be fatal to
            # the platform client's sendConfiguration (REVIEW-DEBUGGING.md §2).
            return self._reply(msg, success=True, body={"breakpoints": []})
        if command == "configurationDone":
            return self._configuration_done(msg)
        if command == "debugInfo":
            return self._debug_info(msg)
        if command == "disconnect":
            try:
                self._ensure_started()
                args = dict(msg.get("arguments") or {})
                # Never let the IDE terminate the debuggee: the node *is* the kernel's REPL,
                # so `terminateDebuggee: true` would kill the REPL and every later cell.
                args["terminateDebuggee"] = False
                reply = self._request(command, args)
            except Exception as exc:
                # edb is already gone (broken pipe/timeout): still tear the bridge down so the
                # next session starts a fresh edb instead of reusing the dead process
                reply = {"success": False, "message": str(exc)}
            finally:
                self._attached = False  # terminate() must not re-send the disconnect
                self.terminate()
            return self._to_jupyter_reply(msg, reply)
        self._ensure_started()
        if command == "initialize":
            reply = self._request(command, msg.get("arguments") or {})
            caps = (reply.get("body") or {}).get("capabilities") or {}
            caps["supportsConfigurationDoneRequest"] = True
            out = self._to_jupyter_reply(msg, reply)
            out["body"] = dict(reply.get("body") or {}, capabilities=caps)
            # No synthetic `initialized` here: flow A (the platform DAP client) configures
            # on edb's own `initialized` after attach; an early one would make it send
            # configurationDone twice and the second is rejected by edb (REVIEW §2).
            return out
        if command == "attach":
            args = {"config": {"node": self.node_name, "cookie": self.cookie,
                               "cwd": str(self.cells_dir)}}
            # The REPL node may not be up yet when the IDE attaches: edb answers
            # `success: false` ("Node not found") in that race. Retry until it sees the
            # node (or a short deadline), and only then consider the session attached.
            deadline = time.monotonic() + 5.0
            while True:
                reply = self._request(command, args)
                if reply.get("success") or time.monotonic() >= deadline:
                    break
                time.sleep(0.1)
            out = self._to_jupyter_reply(msg, reply)
            # surface edb's own error text instead of a silent `message: None`
            error = (out.get("body") or {}).get("error") or {}
            if not reply.get("success") and error.get("format"):
                out["message"] = error["format"]
            self._attached = bool(reply.get("success"))
            if self._attached and self._pending_config:
                # configurationDone arrived before attach: forward it now that the node
                # is attached (edb only accepts it in the `configuring` state).
                self._pending_config = False
                if self._request("configurationDone", {}).get("success"):
                    self._config_done = True
            return out
        if command == "threads":
            return self._threads(msg)
        if command in ("continue", "next", "stepIn", "stepOut", "pause"):
            reply = self._request(command, msg.get("arguments") or {})
            if command in ("continue", "next", "stepIn", "stepOut"):
                # the node runs again: clear the paused state
                self._debugger_paused = False
                self._stopped_thread = None
            return self._to_jupyter_reply(msg, reply)
        reply = self._request(command, msg.get("arguments") or {})
        return self._to_jupyter_reply(msg, reply)

    def _configuration_done(self, msg) -> dict:
        """edb accepts configurationDone only once, in its `configuring` state (before the
        node runs). Forward it once; answer success locally for any repeat."""
        if self._config_done:
            return self._reply(msg, success=True)
        if not self._attached:
            self._pending_config = True
            return self._reply(msg, success=True)
        reply = self._request("configurationDone", msg.get("arguments") or {})
        if reply.get("success"):
            self._config_done = True
        return self._to_jupyter_reply(msg, reply)

    def _dump_cell(self, msg) -> dict:
        code = msg["arguments"]["code"]
        cell = self._code_to_cell.get(code)
        if cell is None:
            n = self.runner.repl.reserve_cell()
            rel = f"eel_cell_{n}.eel"
            full = str(self.cells_dir / rel)
            self._code_to_cell[code] = (n, rel, full)
            cell = (n, rel, full)
        self._log(f"DUMPCELL path={cell[2]} code={json.dumps(code)[:160]}")
        return self._reply(msg, success=True, body={"sourcePath": cell[2]})

    def _set_breakpoints(self, msg) -> dict:
        source = (msg.get("arguments") or {}).get("source") or {}
        path = source.get("path")
        breakpoints = (msg.get("arguments") or {}).get("breakpoints") or []
        if path:
            self._pending_breakpoints[path] = breakpoints
        self._log(f"SET-BP path={path} lines={[b.get('line') for b in breakpoints]}")
        # Record now; the module is loaded (and the breakpoint applied) when the cell runs.
        # edb silently ignores condition/hitCondition/logMessage and stops unconditionally,
        # so reject them honestly instead of confirming something that will not happen.
        # Verified breakpoints get a stable id so `apply_breakpoints` can later correct the
        # marker with edb's real verdict via a `breakpoint` event (REVIEW-DEBUGGING.md §4.1).
        verified, ids = [], {}
        for b in breakpoints:
            bp = self._verified(b)
            if bp["verified"]:
                self._next_bp_id += 1
                bp["id"] = self._next_bp_id
                ids[b.get("line")] = bp["id"]
            verified.append(bp)
        if path and ids:
            self._bp_ids[path] = ids
        return self._reply(msg, success=True, body={"breakpoints": verified})

    @staticmethod
    def _verified(b) -> dict:
        if b.get("condition") or b.get("hitCondition") or b.get("logMessage"):
            return {"line": b.get("line"), "verified": False,
                    "message": "conditions, hit counts and logpoints are not supported"}
        return {"line": b.get("line"), "verified": True}

    def is_stopped(self) -> bool:
        """True while edb holds the debuggee node frozen (a stop or pause is active)."""
        return self._debugger_paused

    def interrupt_paused(self) -> None:
        """The kernel interrupt arrived while the node is frozen by edb: resume it first
        (edb's `continue` resumes every thread), then interrupt the cell. Runs off the
        signal-handler thread to avoid blocking the kernel's event loop."""
        try:
            self._request("continue", {})
        except Exception:
            pass
        self._debugger_paused = False
        self._stopped_thread = None
        self.runner.repl.interrupt()

    def _threads(self, msg) -> dict:
        reply = self._request("threads", msg.get("arguments") or {})
        out = self._to_jupyter_reply(msg, reply)
        threads = (reply.get("body") or {}).get("threads") or []
        if reply.get("success"):
            stopped = self._stopped_thread
            if stopped is None and self._debugger_paused and threads:
                # A pause froze every process without a threadId: find the cell's process
                # and put it first, so the IDE shows the cell's stack, not the REPL's
                # internals (REVIEW-DEBUGGING.md §3.4).
                stopped = self._find_cell_thread(threads)
                if stopped is not None:
                    self._stopped_thread = stopped
            if stopped is not None:
                first = [t for t in threads if t.get("id") == stopped]
                rest = [t for t in threads if t.get("id") != stopped]
                out["body"] = dict(reply.get("body") or {}, threads=first + rest)
        return out

    def _find_cell_thread(self, threads) -> int | None:
        """The thread whose top frame is `eel_cell_<N>:…` — the cell's own process. edb's
        `threads` only carries pids and the cell has no registered name, so scan the stacks
        (cheap: the REPL node has a handful of processes, and the cell is found early)."""
        for t in threads:
            try:
                reply = self._request("stackTrace", {"threadId": t.get("id")}, timeout=5.0)
            except Exception:
                continue
            frames = (reply.get("body") or {}).get("stackFrames") or []
            if any(str(f.get("name", "")).startswith("eel_cell_") for f in frames):
                return t.get("id")
        return None

    def _debug_info(self, msg) -> dict:
        return self._reply(msg, success=True, body={
            "isStarted": True,
            "hashMethod": "Murmur2",
            "hashSeed": 1,
            "tmpFilePrefix": str(self.cells_dir) + os.sep,
            "tmpFileSuffix": ".eel",
            "breakpoints": [],
            "stoppedThreads": [self._stopped_thread] if self._stopped_thread else [],
            "richRendering": False,
            "exceptionPaths": [],
            "copyToGlobals": False,
        })

    # --- the shell-side hook: apply the deferred breakpoint before the cell runs ---

    def cell_for(self, code: str) -> tuple[int, str, str] | None:
        """The (module number, source path, full source path) a dumped cell will compile to."""
        return self._code_to_cell.get(code)

    def retarget_source(self, old_path: str, new_path: str) -> None:
        """Carry the recorded breakpoints to a new module version's source path.

        edb maps a breakpoint's path to the module named after the path basename, so each
        execution compiles a fresh `eel_cell_<N>` module with the matching
        `eel_cell_<N>.eel` source path.  The IDE keeps its breakpoints on the stable path
        that `dumpCell` returned; copy them to the new path before applying.  The new
        path is also remembered, so that the sources reported for this version go back
        to the stable one.
        """
        self._stable_sources[new_path] = old_path
        if old_path == new_path:
            return
        breakpoints = self._pending_breakpoints.get(old_path)
        if breakpoints is not None:
            self._pending_breakpoints[new_path] = breakpoints
        ids = self._bp_ids.get(old_path)
        if ids is not None:
            self._bp_ids[new_path] = dict(ids)

    def _to_stable_sources(self, message) -> None:
        """Report every source of a debug message on its cell's stable path (in place).

        The IDE resolves a stack frame by the exact path against the paths `dumpCell`
        returned and looks for a file on disk otherwise; a version's own path is in
        neither, so a stop would be shown nowhere.  A DAP `Source` is the only object
        here that has both a name and a path.
        """
        stable = self._stable_sources
        if not stable:
            return

        def restore(node) -> None:
            if isinstance(node, dict):
                path = node.get("path")
                if isinstance(path, str) and "name" in node and path in stable:
                    node["path"] = stable[path]
                    node["name"] = pathlib.Path(stable[path]).name
                for value in node.values():
                    restore(value)
            elif isinstance(node, list):
                for item in node:
                    restore(item)

        restore(message)

    def apply_breakpoints(self, full_source_path: str) -> None:
        """Set the recorded breakpoints on the now-loaded module (called from do_execute,
        after the cell compiled and the node is running again)."""
        breakpoints = self._pending_breakpoints.pop(full_source_path, None)
        if not breakpoints:
            self._log(f"APPLY-BP {full_source_path}: none pending (keys={list(self._pending_breakpoints)})")
            return
        # Conditional breakpoints / logpoints were rejected in `_set_breakpoints` (edb
        # would silently drop the condition and stop unconditionally) — do not apply them.
        plain = [b for b in breakpoints
                 if not (b.get("condition") or b.get("hitCondition") or b.get("logMessage"))]
        if not plain:
            return
        self._ensure_started()
        name = pathlib.Path(full_source_path).name
        reply = self._request("setBreakpoints", {
            "source": {"name": name, "path": full_source_path},
            "breakpoints": plain,
        })
        self._log(f"APPLY-BP {full_source_path}: reply={json.dumps(reply.get('body') or {})[:300]}")
        self._report_unverified(reply, full_source_path)

    def _report_unverified(self, reply, full_source_path) -> None:
        """edb's real verdict is only available now (the module just loaded). For lines edb
        could not verify, tell the IDE via a `breakpoint` event so the optimistic 'verified'
        marker turns into 'failed' with edb's message (REVIEW-DEBUGGING.md §4.1)."""
        ids = self._bp_ids.pop(full_source_path, {})
        if not ids:
            return
        for b in (reply.get("body") or {}).get("breakpoints") or []:
            if b.get("verified"):
                continue
            bp_id = ids.get(b.get("line"))
            if bp_id is None:
                continue
            self.kernel._publish_debug_event({
                "type": "event", "event": "breakpoint", "seq": self._seq,
                "body": {"reason": "changed",
                         "breakpoint": {"id": bp_id, "line": b.get("line"),
                                        "verified": False, "message": b.get("message")}},
            })
