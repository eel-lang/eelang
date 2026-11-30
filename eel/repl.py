"""A persistent Erlang REPL: an escript subprocess exchanging abstract forms."""

from __future__ import annotations

import base64
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

#: Where Erlang keeps its executables; the PATH is tried first.
_ERLANG_DIRS = (
    "C:/Program Files/Erlang OTP",
    "C:/Program Files (x86)/Erlang OTP",
    "C:/Program Files/erl*",
    "C:/Program Files (x86)/erl*",
    "C:/tools/erlang*",
    "~/scoop/apps/erlang*/current",
    "~/AppData/Local/Programs/erlang*",
    "/usr/lib/erlang",
    "/usr/local/lib/erlang",
    "/opt/homebrew/opt/erlang",
    "/usr/local/opt/erlang",
    "~/.asdf/installs/erlang/*",
    "~/kerl/*",
)


def erlang_bin() -> pathlib.Path | None:
    """The directory holding `escript`/`erl`: PATH first, then the usual install locations.

    Erlang is often installed without being put on PATH (on Windows especially), so the
    compiler and the kernel look for it instead of failing with "escript not found".
    """
    found = shutil.which("escript")
    if found:
        return pathlib.Path(found).parent
    name = "escript.exe" if os.name == "nt" else "escript"
    for pattern in _ERLANG_DIRS:
        for root in sorted(pathlib.Path(".").glob(pattern)) if "*" in pattern else [pathlib.Path(pattern)]:
            candidate = root / "bin" / name
            if candidate.exists():
                return candidate.parent
            if (root / name).exists():
                return root
    return None


def find_escript() -> str:
    """The escript executable, or "escript" (PATH is then the only hope)."""
    directory = erlang_bin()
    if directory is None:
        return "escript"
    name = "escript.exe" if os.name == "nt" else "escript"
    candidate = directory / name
    return str(candidate) if candidate.exists() else str(directory / "escript")

from .term import Atom, term_to_erlang

ESCRIPT = pathlib.Path(__file__).parent / "repl.escript"
RUNTIME = pathlib.Path(__file__).parent / "runtime" / "eel_rt.erl"


class ErlangRepl:
    def __init__(self):
        # the runtime is compiled by the escript itself (one source, module and REPL alike)
        runtime_dir = pathlib.Path(tempfile.mkdtemp(prefix="eel-rt-"))
        runtime_src = runtime_dir / RUNTIME.name
        # bytes, not text: a text copy would rewrite newlines, and a character literal
        # for a newline in the source would silently change on Windows
        shutil.copyfile(RUNTIME, runtime_src)
        self._runtime_dir = runtime_dir
        self.proc = subprocess.Popen(
            [find_escript(), str(ESCRIPT), str(runtime_src)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )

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
            return line.rstrip("\n")

    def eval_forms(self, forms: list) -> tuple[str, str]:
        """Send a list of forms and return ("ok" | "error", the value or error text).

        What `print` printed is written to stdout before the value is returned.
        """
        line = self._send(forms)
        if line.startswith("INT"):
            # an interrupt killed this very cell — the session is alive
            return "error", "interrupted"
        if line.startswith("OK "):
            return "ok", line[3:]
        if line.startswith("ERR "):
            return "error", line[4:]
        raise RuntimeError(f"unexpected repl reply: {line!r}")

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
