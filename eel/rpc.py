"""Binary ETF frames over a child process's stdin/stdout (4-byte BE length + ETF)."""

from __future__ import annotations

import itertools
import logging
import os
import struct
import subprocess
import threading
import time
from queue import Queue

from . import etf
from .term import Atom

LOG = logging.getLogger(__name__)

_MAX_FRAME = 512 * 1024 * 1024
_SENTINEL = None


class RpcError(Exception):
    """The frame channel closed, the process died, a frame was invalid or timed out."""


class FrameClient:
    def __init__(self, proc: subprocess.Popen, *, default_timeout: float | None = 120.0):
        self.proc = proc
        self.default_timeout = default_timeout
        self._cond = threading.Condition()
        self._expected: set[int] = set()
        self._ready: dict[int, tuple] = {}
        self._closed = False
        self._close_reason = ""
        self._close_once = threading.Lock()
        self._ids = itertools.count(1)
        self._wq: Queue = Queue()
        self._stderr_tail = bytearray()
        self._stderr_lock = threading.Lock()
        self._wake_r, self._wake_w = os.pipe()
        os.set_blocking(self._wake_w, False)
        for target in (self._reader_loop, self._writer_loop, self._wake_loop, self._stderr_loop):
            threading.Thread(target=target, name=f"eel-rpc-{target.__name__}", daemon=True).start()

    @staticmethod
    def _pack(term) -> bytes:
        payload = etf.encode(term)
        return struct.pack(">I", len(payload)) + payload

    def _read_exact(self, n: int) -> bytes:
        buf = bytearray()
        out = self.proc.stdout
        while len(buf) < n:
            chunk = out.read(n - len(buf))
            if not chunk:
                raise EOFError(f"stdout EOF after {len(buf)}/{n} bytes")
            buf += chunk
        return bytes(buf)

    def _mark_closed(self, reason: str, *, kill: bool = False) -> None:
        with self._cond:
            if not self._closed:
                self._closed = True
                self._close_reason = reason
            self._cond.notify_all()
        if kill:
            self._kill_proc()

    def _kill_proc(self) -> None:
        try:
            if self.proc.poll() is None and os.name == "nt":
                try:
                    subprocess.run(
                        ["taskkill", "/PID", str(self.proc.pid), "/F", "/T"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5,
                    )
                except Exception:
                    pass
        except Exception:
            pass
        try:
            if self.proc.poll() is None:
                self.proc.kill()
        except Exception:
            pass

    def _reader_loop(self) -> None:
        try:
            while True:
                hdr = self._read_exact(4)
                (length,) = struct.unpack(">I", hdr)
                if length <= 0 or length > _MAX_FRAME:
                    raise ValueError(f"invalid frame length {length}")
                body = self._read_exact(length)
                term = etf.decode(body)
                if not (
                    isinstance(term, tuple)
                    and len(term) == 5
                    and isinstance(term[0], Atom)
                    and str(term[0]) == "reply"
                    and isinstance(term[1], int)
                    and not isinstance(term[1], bool)
                ):
                    raise ValueError(f"unexpected frame term shape: {type(term).__name__}")
                req_id = term[1]
                with self._cond:
                    if req_id in self._expected and req_id not in self._ready:
                        self._ready[req_id] = term
                        self._cond.notify_all()
                    else:
                        LOG.debug("dropping rpc reply with unexpected req_id %s", req_id)
        except Exception as exc:
            self._mark_closed(f"reader stopped: {exc!r}", kill=True)

    def _writer_loop(self) -> None:
        try:
            while True:
                item = self._wq.get()
                if item is _SENTINEL:
                    return
                data = memoryview(item)
                while data:
                    written = self.proc.stdin.write(data)
                    if written is None:
                        break
                    data = data[written:]
                self.proc.stdin.flush()
        except Exception as exc:
            self._mark_closed(f"writer stopped: {exc!r}", kill=True)

    def _wake_loop(self) -> None:
        try:
            while True:
                data = os.read(self._wake_r, 4096)
                if not data:
                    return
                frames = []
                for _ in data:
                    with self._cond:
                        int_id = next(self._ids)
                    frames.append(self._pack((int_id, Atom("interrupt"))))
                for frame in frames:
                    self._wq.put(frame)
        except OSError:
            return

    def _stderr_loop(self) -> None:
        try:
            err = self.proc.stderr
            if err is None:
                return
            while True:
                chunk = err.read(8192)
                if not chunk:
                    return
                with self._stderr_lock:
                    self._stderr_tail.extend(chunk)
                    if len(self._stderr_tail) > 65536:
                        del self._stderr_tail[: len(self._stderr_tail) - 65536]
                LOG.debug("escript stderr: %s", chunk.decode("utf-8", errors="replace").rstrip())
        except Exception:
            return

    def stderr_tail(self) -> bytes:
        with self._stderr_lock:
            return bytes(self._stderr_tail)

    def request(self, tail: tuple, timeout: float | None = 120.0) -> tuple:
        """Send ``(ReqId,) + tail`` and wait for its reply -> ``(Status, Payload, Extra)``.

        ``timeout=None`` waits without a deadline (running a notebook cell).
        On timeout or channel failure the child is killed and ``RpcError`` raised.
        """
        with self._cond:
            if self._closed:
                raise RpcError(f"rpc channel already closed: {self._close_reason}")
            req_id = next(self._ids)
            self._expected.add(req_id)
        try:
            payload = etf.encode((req_id,) + tail)
            self._wq.put(struct.pack(">I", len(payload)) + payload)
            deadline = None if timeout is None else time.monotonic() + timeout
            with self._cond:
                while True:
                    if req_id in self._ready:
                        reply = self._ready.pop(req_id)
                        return (reply[2], reply[3], reply[4])
                    if self._closed:
                        raise RpcError(
                            f"rpc channel closed: {self._close_reason}; "
                            f"stderr: {self.stderr_tail().decode('utf-8', errors='replace')[-500:]!r}"
                        )
                    if deadline is None:
                        self._cond.wait(1.0)
                    else:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            break
                        self._cond.wait(remaining)
            self._mark_closed(f"rpc timed out after {timeout} s", kill=True)
            raise RpcError(f"rpc timed out after {timeout} s")
        finally:
            with self._cond:
                self._expected.discard(req_id)
                self._ready.pop(req_id, None)

    def notify_interrupt(self) -> None:
        """Async-signal-safe, nonblocking fire-and-forget interrupt (no reply wait)."""
        try:
            os.write(self._wake_w, b"\x01")
        except OSError:
            pass

    def close(self) -> None:
        with self._close_once:
            self._mark_closed("closed by owner", kill=False)
            try:
                self._wq.put(_SENTINEL)
            except Exception:
                pass
            try:
                self.proc.stdin.close()
            except Exception:
                pass
            try:
                self.proc.wait(timeout=5)
            except Exception:
                self._kill_proc()
                try:
                    self.proc.wait(timeout=5)
                except Exception:
                    pass
            for stream in (self.proc.stdout, self.proc.stderr):
                try:
                    if stream is not None:
                        stream.close()
                except Exception:
                    pass
            for fd in (self._wake_r, self._wake_w):
                try:
                    os.close(fd)
                except OSError:
                    pass
