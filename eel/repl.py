"""A persistent Erlang REPL over binary ETF frames (spec.md §7.1, §21)."""

from __future__ import annotations

import hashlib
import itertools
import os
import pathlib
import secrets
import shutil
import subprocess
import sys
import tempfile

from .compiler import COMPILER, _runtime_path
from .emit import variable_name
from .errors import EelError
from .rpc import FrameClient, RpcError, accept_loopback, listen_loopback
from .term import Atom
from .toolchain import erlang_bin, find_escript  # noqa: F401 — erlang_bin re-exported for kernel.install_kernelspec

ESCRIPT = pathlib.Path(__file__).parent / "repl.escript"
DEFAULT_POOL_SIZE = 1024

_NODE_SEQ = itertools.count(1)


def _pool_size_from(pool_size: int | None) -> int:
    if pool_size is None:
        raw = os.environ.get("EEL_CELL_SLOT_POOL")
        if raw is None or raw == "":
            return DEFAULT_POOL_SIZE
        try:
            pool_size = int(raw)
        except ValueError:
            raise EelError(
                f"EEL_CELL_SLOT_POOL={raw!r} is not an integer pool size >= 1"
            ) from None
    if isinstance(pool_size, bool) or not isinstance(pool_size, int) or pool_size < 1:
        raise EelError(f"cell slot pool size must be an integer >= 1, got {pool_size!r}")
    return pool_size


def _compile_runtime_into(src: pathlib.Path, dest_dir: pathlib.Path) -> None:
    dest_dir.mkdir(parents=True, exist_ok=True)
    COMPILER.runtime(str(src), str(dest_dir))


def _shared_runtime_dir(src: pathlib.Path, escript: str) -> pathlib.Path:
    """Compile `eel_rt.beam` once per (source sha256, escript path) into the OS temp cache."""
    digest = hashlib.sha256(
        src.read_bytes() + b"\x00" + str(pathlib.Path(escript).resolve()).encode("utf-8")
    ).hexdigest()
    cache_root = pathlib.Path(tempfile.gettempdir()) / "eel-rt-cache" / digest
    beam_path = cache_root / "eel_rt.beam"
    if beam_path.is_file() and beam_path.stat().st_size > 0:
        return cache_root
    cache_root.parent.mkdir(parents=True, exist_ok=True)
    build_dir = pathlib.Path(
        tempfile.mkdtemp(prefix="eel-rt-build-", dir=str(cache_root.parent))
    )
    try:
        _compile_runtime_into(src, build_dir)
        built = build_dir / "eel_rt.beam"
        if not built.is_file():
            raise EelError("runtime compilation did not produce eel_rt.beam")
        cache_root.mkdir(parents=True, exist_ok=True)
        try:
            os.replace(str(built), str(beam_path))
        except OSError:
            # Another process populated the cache concurrently: use its complete file.
            if not beam_path.is_file():
                raise
    finally:
        shutil.rmtree(build_dir, ignore_errors=True)
    return cache_root


class ErlangRepl:
    """The REPL node: starts with `+D` and a distributed name (for `edb`) and runs every
    cell in a pool slot module (see `repl.escript` and spec.md §21)."""

    def __init__(self, node_name: str | None = None, cookie: str | None = None,
                 pool_size: int | None = None):
        self._pool_size = _pool_size_from(pool_size)
        escript = find_escript()
        if escript is None:
            raise EelError("escript is not found — install Erlang/OTP or add its bin to PATH")
        self.node_name = node_name or (
            f"eel-{os.getpid()}-{next(_NODE_SEQ)}@127.0.0.1"
        )
        self.cookie = cookie or secrets.token_hex(16)
        self._cells_dir = pathlib.Path(tempfile.mkdtemp(prefix="eel-cells-"))
        self._runtime_dir: pathlib.Path | None = None  # instance-owned fallback only
        src = _runtime_path()
        try:
            runtime_dir = _shared_runtime_dir(src, escript)
        except (OSError, EelError):
            self._runtime_dir = pathlib.Path(tempfile.mkdtemp(prefix="eel-rt-"))
            try:
                _compile_runtime_into(src, self._runtime_dir)
            except Exception:
                shutil.rmtree(self._runtime_dir, ignore_errors=True)
                self._runtime_dir = None
                shutil.rmtree(self._cells_dir, ignore_errors=True)
                raise
            runtime_dir = self._runtime_dir

        env = dict(os.environ)
        flags = (
            f"-name {self.node_name} -setcookie {self.cookie} "
            "-kernel inet_dist_use_interface {127,0,0,1}"
        )
        if os.environ.get("ERL_FLAGS"):
            flags = f"{flags} {os.environ['ERL_FLAGS']}"
        env["ERL_FLAGS"] = flags
        lsock, tcp_port = listen_loopback()
        self.proc = subprocess.Popen(
            [escript, str(ESCRIPT), str(runtime_dir), str(self._pool_size), str(tcp_port)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            start_new_session=True,
        )
        try:
            sock = accept_loopback(lsock, timeout=15.0)
        except Exception as exc:
            self.proc.kill()
            try:
                self.proc.wait(timeout=5)
            except Exception:
                pass
            shutil.rmtree(self._cells_dir, ignore_errors=True)
            raise EelError("REPL process did not connect over loopback") from exc
        self._client = FrameClient(self.proc, default_timeout=120.0, sock=sock)
        self._cell = 0
        self._closed = False

    def _rpc(self, tail: tuple, timeout: float | None = 120.0) -> tuple:
        if self._closed:
            raise RuntimeError("repl process is closed")
        try:
            return self._client.request(tail, timeout=timeout)
        except RpcError as exc:
            # The escript died or the frame channel broke: Bindings in its memory are gone.
            raise RuntimeError(f"repl process is no longer running: {exc}") from exc

    @staticmethod
    def _decode_text(value) -> str:
        if isinstance(value, (bytes, bytearray)):
            return bytes(value).decode("utf-8", errors="replace")
        return str(value)

    def _cell_reply(self, reply: tuple) -> tuple[str, str, str]:
        status, payload, extra = reply
        printed = self._decode_text(extra).replace("\r\n", "\n") if extra else ""
        text = self._decode_text(payload) if payload else ""
        if status == Atom("ok"):
            return "ok", printed, text
        return "error", printed, text

    @staticmethod
    def _removal_atoms(removals) -> list[Atom]:
        # Bindings keys in erl_eval are Erlang variable atoms ('X' for eel `x`).
        return [Atom(variable_name(name)) for name in removals]

    def eval_cell(self, forms: list, removals=(), commit: bool = True, *,
                  cell_id: str | None = None,
                  snap_names=()) -> tuple[str, str, str]:
        """Compile and run a cell in a pool slot; return ``(status, printed, value_text)``.

        ``status`` is ``"ok"`` or ``"error"``; for ``"error"`` `value_text` is the reason
        text without the ``eel runtime error:`` prefix (``Runner`` adds that prefix).
        On a fatal transport/process failure raises ``RuntimeError`` (no cell reply exists).
        A non-empty `cell_id` (or non-empty `snap_names`) adds ``CellIdBin`` and ``SnapNames``
        (input atom names read by session from its pre-commit `Bindings`, spec.md §27.2).
        """
        commit_atom = Atom("true") if commit else Atom("false")
        tail = (
            Atom("cell"),
            str(self._cells_dir),
            forms,
            self._removal_atoms(removals),
            commit_atom,
        )
        cid_bin = (
            cell_id.encode("utf-8") if isinstance(cell_id, str) and cell_id != "" else b""
        )
        if cid_bin or snap_names:
            tail = tail + (cid_bin, [Atom(a) for a in snap_names])
        reply = self._rpc(tail, timeout=None)
        return self._cell_reply(reply)

    def compile_cell(
        self, forms: list, cells_dir=None, removals=(), commit: bool = True, *,
        cell_id: str | None = None, snap_names=()
    ) -> tuple[int, str, str]:
        """Compile and load a cell into a pool slot without running it (Debug Cell).

        Returns ``(slot_index, source_path_str, module_atom_str)``.  Raises ``EelError``
        on compile/load/pool-exhaustion failure (the REPL itself stays alive).
        """
        commit_atom = Atom("true") if commit else Atom("false")
        dir_str = str(cells_dir) if cells_dir is not None else str(self._cells_dir)
        tail = (
            Atom("compile_cell"),
            dir_str,
            forms,
            self._removal_atoms(removals),
            commit_atom,
        )
        cid_bin = (
            cell_id.encode("utf-8") if isinstance(cell_id, str) and cell_id != "" else b""
        )
        if cid_bin or snap_names:
            tail = tail + (cid_bin, [Atom(a) for a in snap_names])
        status, payload, _extra = self._rpc(tail, timeout=120.0)
        if status != Atom("ok"):
            raise EelError(self._decode_text(payload))
        slot_index, source_bin, mod_atom = payload
        return int(slot_index), self._decode_text(source_bin), str(mod_atom)

    def inspect_values(
        self, cell_id: str | None, snap_names=(), live_names=()
    ) -> tuple[dict[str, str], dict[str, str]]:
        """Read-only values for hover hints (spec.md §7.1, §27.3.2); never starts a worker.

        `snap_names` atoms are read only from ``snapshots[CellIdBin]``, `live_names` atoms
        only from live `Bindings`.  Uses ``timeout=None`` strictly: a finite timeout in
        `FrameClient.request` kills the REPL process on expiry.
        """
        cell_id_bin = (
            cell_id.encode("utf-8") if isinstance(cell_id, str) and cell_id != "" else b""
        )
        status, payload, _extra = self._rpc(
            (
                Atom("inspect_cell"),
                cell_id_bin,
                [Atom(a) for a in snap_names],
                [Atom(a) for a in live_names],
            ),
            timeout=None,
        )
        if status != Atom("ok"):
            raise RuntimeError(self._decode_text(payload))
        snap_pairs, live_pairs = payload
        return (
            {str(k): bytes(v).decode("utf-8") for k, v in snap_pairs},
            {str(k): bytes(v).decode("utf-8") for k, v in live_pairs},
        )

    def run_cell(self, slot_index: int) -> tuple[str, str, str]:
        """Run a module previously loaded by ``compile_cell`` into ``slot_index``."""
        reply = self._rpc((Atom("run_cell"), int(slot_index)), timeout=None)
        return self._cell_reply(reply)

    def eval_forms(self, forms: list) -> tuple[str, str]:
        """Compatibility wrapper for ``shell`` and tests such as `repl_has_binding`.

        Returns ``(status, value_text)``; captured cell `printed` is written to
        `sys.stdout` here only.  `Runner` never calls `eval_forms`.
        """
        status, printed, value = self.eval_cell(forms, (), True)
        if printed:
            sys.stdout.write(printed)
            sys.stdout.flush()
        return status, value

    def reserve_cell(self) -> int:
        """Monotonic local number for a stable `dumpCell` filename (no RPC, no module atom).

        Only `debug.py` `_dump_cell` uses this to pick `<cells_dir>/eel_cell_<N>.eel`;
        the actual module/slot at execution time is chosen by the REPL pool.
        """
        self._cell += 1
        return self._cell

    def pp(self, form) -> str:
        """The Erlang source of a form (via `erl_pp` in the REPL), for diagnostics."""
        status, payload, _extra = self._rpc((Atom("pp"), form), timeout=30.0)
        if status != Atom("ok"):
            raise EelError(self._decode_text(payload))
        return self._decode_text(payload)

    def interrupt(self) -> None:
        """Nonblocking fire-and-forget interrupt (self-pipe inside `FrameClient`).

        No `drain` parameter, no `readline`, no direct write to the socket, safe to
        call from `_sigint` / `KeyboardInterrupt` handling.  Replies to `interrupt`
        frames carry `IntReqId` values that are never added to `_expected`, so the
        reader thread drops them without growing `_ready` or shifting other replies.
        """
        if not self._closed:
            self._client.notify_interrupt()

    def close(self) -> None:
        """Idempotent, never raises; never removes the shared runtime cache."""
        if self._closed:
            return
        self._closed = True
        try:
            self._client.close()
        except Exception:
            pass
        for directory in (self._cells_dir, self._runtime_dir):
            if directory is not None:
                try:
                    shutil.rmtree(directory, ignore_errors=True)
                except Exception:
                    pass
