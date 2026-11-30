"""The build server: a live Python process that builds a project on request.

It starts in the background (`python -m eel.server <sock> <pid>`) and accepts, over a unix
socket, one JSON line per request:

    {"op": "build", "root": "...", "erl": false, "dump_forms": false, "force": false}
    {"op": "ping"}
    {"op": "stop"}

The reply is one JSON line as well: ``{"ok": true, ...}`` or ``{"ok": false, "error": "..."}``.
The server does not watch the filesystem: a build happens only on request, but it does not pay
for interpreter startup or the compiler import (see `eel/client.py`).

Two rules from the review keep it alive:

- **one thread per connection** — a client that connects and says nothing cannot block the
  others, and a ping is answered while a build runs;
- **the caller may leave** — every write is guarded, and a broken pipe ends that connection
  only, not the server (REVIEW §5.2).

The compiler (an escript) is the server's child: it is started with the server and stopped
with it, so it can never outlive its parent.
"""

from __future__ import annotations

import json
import os
import signal
import socket
import sys
import threading
import traceback

from . import client
from .compiler import DAEMON, build
from .errors import EelError

STATE = {"builds": 0, "errors": 0}
#: Builds are serialised; the reply to a ping does not wait for one.
BUILD_LOCK = threading.Lock()


def _handle(payload: dict) -> tuple[dict, bool]:
    """Handle one request: (the reply, whether to keep running)."""
    op = payload.get("op")
    try:
        if op == "build":
            with BUILD_LOCK:
                    build(
                    str(payload["root"]),
                    erl=bool(payload.get("erl")),
                    dump_forms=bool(payload.get("dump_forms")),
                    force=bool(payload.get("force")),
                )
            STATE["builds"] += 1
            return {"ok": True}, True
        if op == "ping":
            return {
                "ok": True,
                "version": client.SERVER_PROTOCOL,
                "builds": STATE["builds"],
                "errors": STATE["errors"],
            }, True
        if op == "stop":
            return {"ok": True}, False
        return {"ok": False, "error": f"bad request: {op!r}"}, True
    except EelError as exc:
        STATE["errors"] += 1
        return {"ok": False, "error": str(exc)}, True
    except Exception:  # noqa: BLE001 — one bad request must not bring the server down
        STATE["errors"] += 1
        traceback.print_exc()
        return {"ok": False, "error": "internal build server error (see log)"}, True


def _serve(conn: socket.socket) -> bool:
    """Serve one connection: True — keep running, False — stop."""
    with conn:
        buffer = b""
        while True:
            try:
                chunk = conn.recv(65536)
            except OSError:
                return True
            if not chunk:
                return True
            buffer += chunk
            while b"\n" in buffer:
                line, _, buffer = buffer.partition(b"\n")
                try:
                    payload = json.loads(line.decode("utf-8"))
                    if not isinstance(payload, dict):
                        raise ValueError("payload must be an object")
                except ValueError:
                    payload = {}
                reply, keep_going = _handle(payload)
                if not _send(conn, reply):
                    return True          # the client left: its connection ends, the server lives
                if not keep_going:
                    return False


def _send(conn: socket.socket, reply: dict) -> bool:
    """Write one reply; a client that has gone away is not an error (REVIEW §5.2)."""
    try:
        conn.sendall((json.dumps(reply) + "\n").encode("utf-8"))
        return True
    except OSError:
        return False


def _connection(conn: socket.socket, listener: socket.socket, stop: threading.Event) -> None:
    try:
        if not _serve(conn):
            stop.set()
            listener.close()   # wakes `accept` in the main thread, which then shuts down
    except Exception:  # noqa: BLE001 — one connection must never take the server down
        traceback.print_exc()


def _shutdown(_signum, _frame):
    raise KeyboardInterrupt


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python -m eel.server SOCKET PIDFILE", file=sys.stderr)
        return 2
    sock_path, pid_path = argv
    try:
        os.unlink(sock_path)
    except FileNotFoundError:
        pass
    # signals mean "stop the server" too: the compiler daemon must not outlive its parent
    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    DAEMON.start()          # born together with the server
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(sock_path)
    listener.listen(8)
    try:
        with open(pid_path, "w", encoding="utf-8") as handle:
            handle.write(str(os.getpid()))
    except OSError:
        pass
    stop = threading.Event()
    listener.settimeout(0.2)   # closing a socket does not wake a blocked accept on Linux
    try:
        while not stop.is_set():
            try:
                conn, _ = listener.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            thread = threading.Thread(
                target=_connection, args=(conn, listener, stop), daemon=True
            )
            thread.start()
    finally:
        DAEMON.stop()
        listener.close()
        for path in (sock_path, pid_path):
            try:
                os.unlink(path)
            except FileNotFoundError:
                pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
