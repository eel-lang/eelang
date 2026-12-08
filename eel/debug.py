"""The eel DAP bridge: PyCharm's Jupyter `debug_request` ↔ `edb dap` over stdio.

The platform DAP client in PyCharm is language-agnostic; it wraps plain DAP JSON in the
Jupyter control channel (`debug_request` / `debug_reply` / `debug_event`). This bridge
runs `edb dap` as a subprocess and proxies between the two, with a handful of eel- and
PyCharm-specific adjustments (see specs/architecture.md and HANDOFF-DEBUGGING.md):

* `initialize` / `attach` arguments are rewritten into edb's shape
  (`{"config": {"node", "cookie", "cwd"}}`).
* `dumpCell` is answered here: it maps a cell's code to a stable `sourcePath` (whose
  basename is the module the cell will compile to).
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
        self._stopped_thread = None
        self._closed = False

    # --- lifecycle ---

    def _ensure_started(self) -> None:
        if self.proc is not None:
            return
        edb = find_edb()
        escript = find_escript()
        if escript is None:
            raise EelError("escript is not found — install Erlang/OTP or add its bin to PATH")
        self.proc = subprocess.Popen(
            [escript, edb, "dap"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        self.reader_thread = threading.Thread(target=self._read_loop, daemon=True)
        self.reader_thread.start()

    def terminate(self) -> None:
        """Synchronous best-effort cleanup (the kernel shutdown path)."""
        self._closed = True
        if self.proc is not None:
            try:
                self.proc.terminate()
            except Exception:
                pass
            self.proc = None
        with self._cond:
            self._cond.notify_all()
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
            self._stopped_thread = (msg.get("body") or {}).get("threadId")
            body = dict(msg.get("body") or {})
            body.pop("hitBreakpointIds", None)  # PyCharm auto-continues on unmatched ids
            msg = dict(msg, body=body)
        self.kernel._publish_debug_event(msg)

    def _request(self, command: str, arguments, timeout: float = 30.0) -> dict:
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
        command = msg.get("command")
        if command == "dumpCell":
            return self._dump_cell(msg)
        if command == "setBreakpoints":
            return self._set_breakpoints(msg)
        if command == "debugInfo":
            return self._debug_info(msg)
        if command == "disconnect":
            self._ensure_started()
            reply = self._request(command, msg.get("arguments") or {})
            self.terminate()
            return self._to_jupyter_reply(msg, reply)
        self._ensure_started()
        if command == "initialize":
            reply = self._request(command, msg.get("arguments") or {})
            caps = (reply.get("body") or {}).get("capabilities") or {}
            caps["supportsConfigurationDoneRequest"] = True
            out = self._to_jupyter_reply(msg, reply)
            out["body"] = dict(reply.get("body") or {}, capabilities=caps)
            # The remote debugger adapter (JupyterRemoteDebuggerAdapter) sends
            # `initialize` via sendRequestAndWaitForEvent: it waits for a debug *event*,
            # and edb only emits one after `attach`. Emit `initialized` here so it unblocks.
            self.kernel._publish_debug_event(
                {"type": "event", "event": "initialized", "seq": self._seq, "body": {}}
            )
            return out
        if command == "attach":
            args = {"config": {"node": self.node_name, "cookie": self.cookie,
                               "cwd": str(self.cells_dir)}}
            return self._to_jupyter_reply(msg, self._request(command, args))
        if command == "threads":
            return self._threads(msg)
        reply = self._request(command, msg.get("arguments") or {})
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
        return self._reply(msg, success=True, body={"sourcePath": cell[2]})

    def _set_breakpoints(self, msg) -> dict:
        source = (msg.get("arguments") or {}).get("source") or {}
        path = source.get("path")
        breakpoints = (msg.get("arguments") or {}).get("breakpoints") or []
        if path:
            self._pending_breakpoints[path] = breakpoints
        # Record now; the module is loaded (and the breakpoint applied) when the cell runs.
        return self._reply(msg, success=True, body={
            "breakpoints": [{"line": b.get("line"), "verified": True} for b in breakpoints]
        })

    def _threads(self, msg) -> dict:
        reply = self._request("threads", msg.get("arguments") or {})
        out = self._to_jupyter_reply(msg, reply)
        if reply.get("success") and self._stopped_thread is not None:
            threads = (reply.get("body") or {}).get("threads") or []
            stopped = [t for t in threads if t.get("id") == self._stopped_thread]
            rest = [t for t in threads if t.get("id") != self._stopped_thread]
            out["body"] = dict(reply.get("body") or {}, threads=stopped + rest)
        return out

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

    def apply_breakpoints(self, full_source_path: str) -> None:
        """Set the recorded breakpoints on the now-loaded module (called from do_execute,
        after the cell compiled and the node is running again)."""
        breakpoints = self._pending_breakpoints.pop(full_source_path, None)
        if not breakpoints:
            return
        self._ensure_started()
        name = pathlib.PurePosixPath(full_source_path).name
        self._request("setBreakpoints", {
            "source": {"name": name, "path": full_source_path},
            "breakpoints": breakpoints,
        })