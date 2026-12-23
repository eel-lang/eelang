"""The eel DAP bridge: PyCharm's Jupyter `debug_request` ↔ `edb dap` over stdio.

The platform DAP client in PyCharm is language-agnostic; it wraps plain DAP JSON in the
Jupyter control channel (`debug_request` / `debug_reply` / `debug_event`). This bridge
runs `edb dap` as a subprocess and proxies between the two, with a handful of eel- and
PyCharm-specific adjustments:

* `initialize` / `attach` arguments are rewritten into edb's shape
  (`{"config": {"node", "cookie", "cwd"}}`).
* `dumpCell` is answered here: it maps a cell's code to a stable `sourcePath` (whose
  basename is the module the cell will compile to).
* every execution of that cell is a fresh module version (spec.md §21: old
  processes and function values keep the code they were created with), so it has a
  source path of its own; breakpoints are carried over to it and the sources the IDE
  sees — stack frames above all — are reported on the stable `dumpCell` path, the only
  one the IDE resolves.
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
    """The `edb` escript: `EEL_EDB` (must exist), or `edb` on PATH, else an instruction."""
    env = os.environ.get("EEL_EDB")
    if env:
        if not pathlib.Path(env).exists():
            raise EelError(f"EEL_EDB points to a non-existent edb path: {env}")
        return env
    found = shutil.which("edb")
    if found:
        return found
    raise EelError(
        "edb is not found — clone https://github.com/WhatsApp/edb (branch main), "
        "build it with 'rebar3 escriptize' on Erlang/OTP 29+ and set EEL_EDB to "
        "_build/default/bin/edb (or add its directory to PATH)"
    )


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
        self._cond = threading.Condition(threading.RLock())
        self._seq = 0
        self._pending: dict[int, dict] = {}
        self.active_seq: set[int] = set()
        self._cell_id_to_entry: dict[str, tuple[int, str, str]] = {}
        self._transport_error: str | None = None
        self._reader_gen = 0
        self._code_to_cell: dict[str, tuple[int, str, str]] = {}  # code -> (n, rel, full)
        self._pending_breakpoints: dict[str, list] = {}  # source path -> breakpoints
        self._bp_ids: dict[str, dict[int, int]] = {}  # source path -> {line: breakpoint id}
        # A module version's source path -> the stable `dumpCell` path of its cell.
        self._stable_sources: dict[str, str] = {}
        self._next_bp_id = 0
        self._stopped_thread = None
        self._closed = False
        # Attach gates configurationDone, and a second configurationDone must not be
        # forwarded to edb (it would reject it).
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
        with self._cond:
            old_proc = self.proc
            if old_proc is not None:
                exited = old_proc.poll() if hasattr(old_proc, "poll") else None
                if exited is None and self._transport_error is None:
                    return
                # Previous edb died (or its reader stopped): detach it under _cond and wake waiters.
                self._log(
                    f"ENSURE stale edb (exit={exited}, err={self._transport_error}) -> restart"
                )
                self.proc = None
                self._transport_error = (
                    f"edb process exited ({exited})" if exited is not None
                    else f"edb transport stopped: {self._transport_error}"
                )
                self._reader_gen += 1
                self._cond.notify_all()
                # Old waiters check `gen != self._reader_gen` and raise in _request.
                for fd_name in ("stdin", "stdout"):
                    stream = getattr(old_proc, fd_name, None)
                    if stream is not None:
                        try:
                            stream.close()
                        except Exception:
                            pass

        edb = find_edb()
        try:
            with open(edb, "rb") as stream:
                first_line = stream.readline(200)
        except OSError:
            first_line = b""
        is_escript = b"escript" in first_line
        is_cmd = edb.lower().endswith((".cmd", ".bat"))

        escript_bin = None
        commands: list[list[str]] = []
        if is_escript:
            escript_bin = find_escript()
            if escript_bin is None:
                raise EelError(
                    "escript is not found — install Erlang/OTP or add its bin to PATH"
                )
            commands.append([escript_bin, edb, "dap"])
        else:
            commands.append([edb, "dap"])
            if not is_cmd:
                escript_bin = find_escript()
                if escript_bin is not None:
                    commands.append([escript_bin, edb, "dap"])

        proc = None
        last_oserror: OSError | None = None
        for cmd in commands:
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                break
            except OSError as exc:
                last_oserror = exc
                proc = None
        if proc is None:
            raise EelError(f"cannot start edb dap ({edb}): {last_oserror}")

        with self._cond:
            self.proc = proc
            self._transport_error = None
            self._closed = False
            self._reader_gen += 1
            gen = self._reader_gen
            self.reader_thread = threading.Thread(
                target=self._read_loop, args=(proc, gen), daemon=True
            )
            self.reader_thread.start()

    def terminate(self) -> None:
        """Synchronous best-effort cleanup (the kernel shutdown path)."""
        with self._cond:
            self._closed = True
            was_attached = self._attached
        if self.proc is not None and was_attached:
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
            self._code_to_cell.clear()
            self._cell_id_to_entry.clear()
            self._pending_breakpoints.clear()
            self._bp_ids.clear()
            self._stable_sources.clear()
            self._pending.clear()
            self.active_seq.clear()
            self._stopped_thread = None
            self._attached = False
            self._config_done = False
            self._pending_config = False
            self._debugger_paused = False
            self._transport_error = "bridge terminated"
            self._cond.notify_all()
        shutil.rmtree(self.cells_dir, ignore_errors=True)


    # --- transport (edb ⇄ DAP JSON over stdio, Content-Length framing) ---

    def _read_loop(self, proc=None, gen=None) -> None:
        if proc is None:
            proc = self.proc
        try:
            if proc is None:
                return
            stream = proc.stdout
            while True:
                headers = b""
                while True:
                    line = stream.readline()
                    if not line:
                        return
                    if line in (b"\r\n", b"\n"):
                        break
                    headers += line
                length = 0
                for header in headers.split(b"\r\n"):
                    if header.lower().startswith(b"content-length:"):
                        length = int(header.split(b":")[1].strip())
                if length <= 0:
                    return
                body = stream.read(length)
                if len(body) != length:
                    return
                self._dispatch(json.loads(body.decode("utf-8")))
        except Exception:
            return
        finally:
            with self._cond:
                if gen is None or gen == self._reader_gen:
                    if self._transport_error is None:
                        self._transport_error = "edb dap closed stdout (EOF)"
                self._cond.notify_all()

    def _dispatch(self, msg) -> None:
        if msg.get("type") == "response":
            with self._cond:
                req_seq = msg.get("request_seq")
                if req_seq in self.active_seq:
                    self._pending[req_seq] = msg
                self._cond.notify_all()
        elif msg.get("type") == "event":
            self._handle_event(msg)

    def _handle_event(self, msg) -> None:
        if msg.get("event") == "stopped":
            body = dict(msg.get("body") or {})
            with self._cond:
                self._stopped_thread = body.get("threadId")
                self._debugger_paused = True
            body.pop("hitBreakpointIds", None)
            msg = dict(msg, body=body)
        self._to_stable_sources(msg)
        self.kernel._publish_debug_event(msg)

    def _request(self, command: str, arguments, timeout: float = 30.0) -> dict:
        with self._cond:
            proc = self.proc
            exited = (
                proc.poll() if proc is not None and hasattr(proc, "poll") else None
            )
            self._log(f"TO-EDB {command} exited={exited}")
            if proc is None or exited is not None:
                raise RuntimeError(f"edb process is not running (command {command})")
            self._seq += 1
            seq = self._seq
            gen = self._reader_gen
            msg = {
                "type": "request", "command": command, "arguments": arguments, "seq": seq,
            }
            body = json.dumps(msg).encode("utf-8")
            self.active_seq.add(seq)
            try:
                try:
                    proc.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
                    proc.stdin.flush()
                except (OSError, ValueError) as exc:
                    self._transport_error = f"edb stdin write failed: {exc!r}"
                    self._cond.notify_all()
                    raise RuntimeError(f"edb transport write failed: {exc}") from exc

                deadline = time.monotonic() + timeout
                while True:
                    if seq in self._pending:
                        return self._pending[seq]
                    if gen != self._reader_gen:
                        raise RuntimeError("edb process restarted while request was pending")
                    if self._transport_error is not None:
                        raise RuntimeError(f"edb transport closed: {self._transport_error}")
                    exited_now = proc.poll() if hasattr(proc, "poll") else None
                    if exited_now is not None:
                        raise RuntimeError(f"edb process exited ({exited_now})")
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError(f"edb did not answer {command}")
                    # Condition.wait releases the RLock while sleeping (once per acquire depth).
                    self._cond.wait(min(remaining, 0.5))
            finally:
                self.active_seq.discard(seq)
                self._pending.pop(seq, None)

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
            # the platform client's sendConfiguration.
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
            with self._cond:
                self._attached = bool(reply.get("success"))
                do_cfg = self._attached and self._pending_config
                if do_cfg:
                    self._pending_config = False
            if do_cfg:
                if self._request("configurationDone", {}).get("success"):
                    with self._cond:
                        self._config_done = True
            return out
        if command == "threads":
            return self._threads(msg)
        if command in ("continue", "next", "stepIn", "stepOut", "pause"):
            reply = self._request(command, msg.get("arguments") or {})
            if command in ("continue", "next", "stepIn", "stepOut"):
                with self._cond:
                    self._debugger_paused = False
                    self._stopped_thread = None
            return self._to_jupyter_reply(msg, reply)
        reply = self._request(command, msg.get("arguments") or {})
        return self._to_jupyter_reply(msg, reply)

    def _configuration_done(self, msg) -> dict:
        """edb accepts configurationDone only once, in its `configuring` state (before the
        node runs). Forward it once; answer success locally for any repeat."""
        with self._cond:
            if self._config_done:
                done = True
            elif not self._attached:
                self._pending_config = True
                return self._reply(msg, success=True)
            else:
                done = False
        if done:
            return self._reply(msg, success=True)
        reply = self._request("configurationDone", msg.get("arguments") or {})
        if reply.get("success"):
            with self._cond:
                self._config_done = True
        return self._to_jupyter_reply(msg, reply)

    def _dump_cell(self, msg) -> dict:
        args = msg.get("arguments") or {}
        code = args["code"]
        with self._cond:
            cell = self._code_to_cell.get(code)
            if cell is None:
                n = self.runner.repl.reserve_cell()
                rel = f"eel_cell_{n}.eel"
                full = str(self.cells_dir / rel)
                cell = (n, rel, full)
                self._code_to_cell[code] = cell
            cid = args.get("cellId")
            if isinstance(cid, str) and cid:
                self._cell_id_to_entry[cid] = cell
        self._log(f"DUMPCELL path={cell[2]} code={json.dumps(code)[:160]}")
        return self._reply(msg, success=True, body={"sourcePath": cell[2]})

    def _set_breakpoints(self, msg) -> dict:
        source = (msg.get("arguments") or {}).get("source") or {}
        path = source.get("path")
        breakpoints = (msg.get("arguments") or {}).get("breakpoints") or []
        self._log(f"SET-BP path={path} lines={[b.get('line') for b in breakpoints]}")
        verified, ids = [], {}
        for b in breakpoints:
            bp = self._verified(b)
            if bp["verified"]:
                self._next_bp_id += 1
                bp["id"] = self._next_bp_id
                ids[b.get("line")] = bp["id"]
            verified.append(bp)
        with self._cond:
            if path:
                self._pending_breakpoints[path] = breakpoints
            if path:
                if ids:
                    self._bp_ids[path] = ids
                else:
                    self._bp_ids.pop(path, None)
        return self._reply(msg, success=True, body={"breakpoints": verified})

    @staticmethod
    def _verified(b) -> dict:
        if b.get("condition") or b.get("hitCondition") or b.get("logMessage"):
            return {"line": b.get("line"), "verified": False,
                    "message": "conditions, hit counts and logpoints are not supported"}
        return {"line": b.get("line"), "verified": True}

    def is_stopped(self) -> bool:
        """True while edb holds the debuggee node frozen (a stop or pause is active)."""
        with self._cond:
            return self._debugger_paused

    def interrupt_paused(self) -> None:
        """The kernel interrupt arrived while the node is frozen by edb: resume it first
        (edb's `continue` resumes every thread), then interrupt the cell. Runs off the
        signal-handler thread to avoid blocking the kernel's event loop."""
        try:
            self._request("continue", {})
        except Exception:
            pass
        with self._cond:
            self._debugger_paused = False
            self._stopped_thread = None
        self.runner.repl.interrupt()

    def _threads(self, msg) -> dict:
        reply = self._request("threads", msg.get("arguments") or {})
        out = self._to_jupyter_reply(msg, reply)
        threads = (reply.get("body") or {}).get("threads") or []
        with self._cond:
            stopped = self._stopped_thread
            paused = self._debugger_paused
        if reply.get("success"):
            if stopped is None and paused and threads:
                # A pause froze every process without a threadId: find the cell's process
                # and put it first, so the IDE shows the cell's stack, not the REPL's
                # internals.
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

    def cell_for(self, code: str, cell_id: str | None = None) -> tuple[int, str, str] | None:
        """The (dump number, relative path, stable full source path) for a cell execution.

        Lookup order (spec.md §10.2):
        1) by `cell_id` in `_cell_id_to_entry` (survives code edits after `dumpCell`);
        2) by `code` in `_code_to_cell` (and bind `cell_id` to that entry if given);
        3) if not found: only when the bridge is `_attached` (debug session active) create
           a new stable-path entry and log the cache miss; otherwise return `None`.
        """
        with self._cond:
            if cell_id is not None and cell_id in self._cell_id_to_entry:
                return self._cell_id_to_entry[cell_id]
            entry = self._code_to_cell.get(code)
            if entry is not None:
                if cell_id is not None:
                    self._cell_id_to_entry[cell_id] = entry
                return entry
            if self._attached:
                n = self.runner.repl.reserve_cell()
                rel = f"eel_cell_{n}.eel"
                full = str(self.cells_dir / rel)
                entry = (n, rel, full)
                self._code_to_cell[code] = entry
                if cell_id is not None:
                    self._cell_id_to_entry[cell_id] = entry
                self._log(
                    f"CELL-FOR debug cache miss -> new stable entry {full} "
                    f"(cell_id={cell_id!r})"
                )
                return entry
            return None

    def retarget_source(self, old_path: str, new_path: str) -> None:
        """Carry recorded breakpoints from the stable path to a module version path."""
        with self._cond:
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
        with self._cond:
            stable = dict(self._stable_sources)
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
        with self._cond:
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
        marker turns into 'failed' with edb's message."""
        with self._cond:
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
