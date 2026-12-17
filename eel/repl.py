"""A persistent Erlang REPL: an escript subprocess exchanging abstract forms."""

from __future__ import annotations

import base64
import itertools
import os
import pathlib
import secrets
import shutil
import subprocess
import sys
import tempfile

from .emit import variable_name
from .errors import EelError
from .term import Atom, term_to_erlang
from .toolchain import erlang_bin, find_escript  # noqa: F401 — the one place that looks for Erlang

ESCRIPT = pathlib.Path(__file__).parent / "repl.escript"
_RUNTIME_CANDIDATES = (
    pathlib.Path(__file__).resolve().parent.parent / "eel_rt" / "src" / "eel_rt.erl",
    pathlib.Path(__file__).parent / "runtime" / "eel_rt.erl",
)
RUNTIME = next((p for p in _RUNTIME_CANDIDATES if p.exists()), _RUNTIME_CANDIDATES[0])

_NODE_SEQ = itertools.count(1)


class ErlangRepl:
    """The REPL node: it starts with `+D` and a distributed name (for the `edb` debugger)
    and runs every cell as a module in memory (see `repl.escript`)."""

    def __init__(self, node_name: str | None = None, cookie: str | None = None):
        escript = find_escript()
        if escript is None:
            raise EelError("escript is not found — install Erlang/OTP or add its bin to PATH")
        # Several REPLs may live in one Python process (tests, restarts): a pid-only
        # name would collide, so the process id gets a per-process sequence number.
        self.node_name = node_name or (
            f"eel-{os.getpid()}-{next(_NODE_SEQ)}@127.0.0.1"
        )
        # A per-kernel random cookie: the debugger attaches over Erlang distribution, and
        # a fixed, well-known cookie would let any process on the machine run code on the
        # node via rpc (see REVIEW-DEBUGGING.md, §1). Loopback-only distribution below is
        # the primary defence; the random cookie is the second line.
        self.cookie = cookie or secrets.token_hex(16)
        # the runtime is compiled by the escript itself (one source, module and REPL alike)
        runtime_dir = pathlib.Path(tempfile.mkdtemp(prefix="eel-rt-"))
        runtime_src = runtime_dir / RUNTIME.name
        # bytes, not text: a text copy would rewrite newlines, and a character literal
        # for a newline in the source would silently change on Windows
        shutil.copyfile(RUNTIME, runtime_src)
        self._runtime_dir = runtime_dir
        env = dict(os.environ)
        flags = f"-name {self.node_name} -setcookie {self.cookie} -kernel inet_dist_use_interface {{127,0,0,1}}"
        if os.environ.get("ERL_FLAGS"):
            flags = f"{flags} {os.environ['ERL_FLAGS']}"
        env["ERL_FLAGS"] = flags
        self.proc = subprocess.Popen(
            [escript, str(ESCRIPT), str(runtime_src)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env=env,
            # its own session: a group SIGINT (ipykernel's interrupt) must not hit the node
            # directly — interruption goes through `$interrupt` on stdin, which is deliberate.
            start_new_session=True,
        )
        self._cell = 0

    def _send(self, term) -> str:
        self.proc.stdin.write(term_to_erlang(term) + ".\n")
        self.proc.stdin.flush()
        while True:
            line = self.proc.stdout.readline()
            if not line:
                stderr = self.proc.stderr.read().strip() if self.proc.stderr else ""
                raise RuntimeError("repl process exited" + (f": {stderr}" if stderr else ""))
            if line.startswith("OUT "):
                # whatever the cell printed goes to stdout before the value
                sys.stdout.write(base64.b64decode(line[4:]).decode("utf-8"))
                sys.stdout.flush()
                continue
            if line.startswith("INT no cell running"):
                continue  # a stale interrupt reply — nothing was running
            if line.startswith(("OK", "ERR", "INT", "PP ")):
                return line.rstrip("\n")
            # Anything else was written directly to the node's stdout by runtime
            # code (a logger INFO REPORT from application:start/stop, for example),
            # not by the reply protocol: skip it and keep reading the reply.

    @staticmethod
    def _parse_reply(line: str) -> tuple[str, str]:
        if line.startswith("INT"):
            return "error", "interrupted"
        if line.startswith("OKV "):
            return "ok", base64.b64decode(line[4:]).decode("utf-8")
        if line.startswith("OK "):
            return "ok", line[3:]
        if line.startswith("ERR "):
            return "error", line[4:]
        raise RuntimeError(f"unexpected repl reply: {line!r}")

    def reserve_cell(self) -> int:
        """The module number of the next cell (no REPL round trip)."""
        self._cell += 1
        return self._cell

    def eval_forms(self, forms: list) -> tuple[str, str]:
        """Compile a cell into module `eel_cell_<N>` and run it (the non-debug path).
        Returns ("ok" | "error", the value or error text); `print` output goes to stdout."""
        n = self.reserve_cell()
        line = self._send((Atom("cell"), n, f"eel_cell_{n}.eel", forms))
        return self._parse_reply(line)

    def compile_cell(self, forms: list, n: int, source_path: str) -> None:
        """Compile a cell into module `eel_cell_<n>` and load it, without running it (so
        the debugger can set breakpoints before the cell runs)."""
        line = self._send((Atom("compile_cell"), n, source_path, forms))
        if not line.startswith("OK "):
            raise EelError(f"cell compile failed: {line!r}")

    def run_cell(self, n: int) -> tuple[str, str]:
        """Run the previously compiled module `eel_cell_<n>`."""
        line = self._send((Atom("run_cell"), n))
        return self._parse_reply(line)

    def drop_bindings(self, names) -> None:
        """Delete variable bindings by name from the session.

        Used after a successful re-execution of a cell for its old names that the new
        code no longer declares as values.

        A binding is stored under its Erlang variable name (`x` is `X`, as in the cell
        forms that export it), so that is the name to remove.
        """
        variables = [variable_name(name) for name in names]
        if not variables:
            return
        line = self._send((Atom("$drop"), variables))
        if not line.startswith("OK"):
            raise EelError(f"cannot drop bindings: {line!r}")

    def interrupt(self, drain: bool = False) -> None:
        """Kill the running cell (its process dies, the bindings stay at the pre-cell
        state). With `drain`, the escript's `INT` reply is consumed here — for callers
        with no concurrent reader (the shell); the kernel's signal handler leaves the
        reply for the blocked `eval_forms`, which reports the interruption."""
        try:
            self.proc.stdin.write(term_to_erlang(Atom("$interrupt")) + ".\n")
            self.proc.stdin.flush()
        except OSError:
            return
        if drain:
            self.proc.stdout.readline()

    def pp(self, form) -> str:
        """The Erlang source of a form (through erl_pp), for printing the equivalent."""
        line = self._send((Atom("$pp"), form))
        if not line.startswith("PP "):
            raise RuntimeError(f"unexpected repl reply: {line!r}")
        return base64.b64decode(line[3:]).decode("utf-8")

    def close(self) -> None:
        try:
            shutil.rmtree(self._runtime_dir, ignore_errors=True)
        except OSError:
            pass
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        self.proc.wait(timeout=5)
