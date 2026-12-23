from __future__ import annotations

import os
import pathlib
import struct
import subprocess
import sys
import threading
import time

import pytest

from eel import etf
from eel.rpc import FrameClient, RpcError
from eel.term import Atom
from eel.toolchain import find_escript

ROOT = pathlib.Path(__file__).resolve().parent.parent

FAKE_CHILD = r'''
import struct
import sys
import threading
import time

from eel import etf
from eel.term import Atom

out_lock = threading.Lock()

def send(req_id, payload):
    body = etf.encode((Atom("reply"), req_id, Atom("ok"), payload, b""))
    with out_lock:
        sys.stdout.buffer.write(struct.pack(">I", len(body)) + body)
        sys.stdout.buffer.flush()

def handle(req_id, tail):
    if not tail:
        return
    cmd = tail[0]
    if isinstance(cmd, Atom) and str(cmd) == "interrupt":
        send(req_id, Atom("interrupted"))
        return
    if isinstance(cmd, Atom) and str(cmd) == "sleep":
        time.sleep(float(tail[1]))
        send(req_id, tail[2] if len(tail) > 2 else Atom("slept"))
        return
    if isinstance(cmd, Atom) and str(cmd) == "echo":
        send(req_id, tail[1])
        return
    send(req_id, tail[0] if len(tail) == 1 else tail)

def main():
    send(999999, Atom("interrupted"))
    buf = sys.stdin.buffer
    while True:
        hdr = buf.read(4)
        if not hdr or len(hdr) < 4:
            return
        (n,) = struct.unpack(">I", hdr)
        body = b""
        while len(body) < n:
            chunk = buf.read(n - len(body))
            if not chunk:
                return
            body += chunk
        term = etf.decode(body)
        req_id = term[0]
        threading.Thread(target=handle, args=(req_id, term[1:]), daemon=True).start()

main()
'''


@pytest.fixture
def client():
    env = dict(os.environ, PYTHONPATH=str(ROOT) + os.pathsep + os.environ.get("PYTHONPATH", ""))
    proc = subprocess.Popen(
        [sys.executable, "-u", "-c", FAKE_CHILD],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env=env,
    )
    c = FrameClient(proc, default_timeout=10.0)
    yield c
    c.close()


def test_concurrent_requests_get_their_own_replies(client):
    results = {}
    errors = []

    def worker(n):
        try:
            status, payload, extra = client.request((Atom("echo"), n), timeout=5.0)
            assert status == Atom("ok")
            results[n] = payload
        except Exception as exc:  # pragma: no cover - diagnostic
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    assert not errors
    assert results == {i: i for i in range(8)}
    # Also out-of-order replies: several sleeps with different delays
    out = {}

    def slow_worker(n, delay):
        status, payload, _ = client.request((Atom("sleep"), delay, n), timeout=5.0)
        assert status == Atom("ok")
        out[n] = payload

    ts = [
        threading.Thread(target=slow_worker, args=(i, 0.2 - i * 0.02))
        for i in range(8)
    ]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=10)
    assert out == {i: i for i in range(8)}


def test_interrupts_replies_are_dropped_and_channel_stays_aligned(client):
    time.sleep(0.1)
    for _ in range(20):
        client.notify_interrupt()
    time.sleep(0.3)
    assert client._ready == {}
    assert client._expected == set()
    status, payload, _ = client.request((Atom("echo"), 42), timeout=5.0)
    assert (status, payload) == (Atom("ok"), 42)
    assert client._ready == {}


def test_timeout_kills_process_and_subsequent_request_raises_immediately(client):
    t0 = time.monotonic()
    with pytest.raises(RpcError):
        client.request((Atom("sleep"), 2.0, "late"), timeout=0.05)
    assert time.monotonic() - t0 < 1.0
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and (client._expected or client._ready):
        time.sleep(0.01)
    assert client._expected == set()
    assert client._ready == {}
    client.proc.wait(timeout=2)
    assert client.proc.poll() is not None
    t1 = time.monotonic()
    with pytest.raises(RpcError):
        client.request((Atom("echo"), 1), timeout=5.0)
    assert time.monotonic() - t1 < 1.0


def test_keyboard_interrupt_during_wait_cleans_expected_and_late_reply(client, monkeypatch):
    cond = client._cond
    real_wait = cond.wait
    called = {"hit": False}

    def failing_wait(timeout=None):
        if not called["hit"]:
            called["hit"] = True
            raise KeyboardInterrupt
        return real_wait(timeout)

    monkeypatch.setattr(cond, "wait", failing_wait)
    with pytest.raises(KeyboardInterrupt):
        client.request((Atom("sleep"), 0.3, "orphan"))
    assert client._expected == set()
    assert client._ready == {}
    monkeypatch.setattr(cond, "wait", real_wait)
    time.sleep(0.5)
    assert client._ready == {}
    assert client._expected == set()
    status, payload, _ = client.request((Atom("echo"), 7), timeout=5.0)
    assert (status, payload) == (Atom("ok"), 7)


def test_close_twice_terminates_child_quickly():
    proc = subprocess.Popen(
        [sys.executable, "-u", "-c", FAKE_CHILD],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env=dict(os.environ, PYTHONPATH=str(ROOT)),
    )
    c = FrameClient(proc)
    t0 = time.monotonic()
    c.close()
    c.close()
    assert time.monotonic() - t0 < 6.0
    assert proc.poll() is not None


ESCRIPTSERVER = r'''%%! -noshell -noinput
-module(echo_server).
-export([main/1]).

main(_) ->
    logger:remove_handler(default),
    logger:add_handler(default, logger_std_h, #{config => #{type => {device, standard_error}}}),
    Port = open_port({fd, 0, 1}, [binary, {packet, 4}, eof]),
    loop(Port).

loop(Port) ->
    receive
        {Port, {data, Bin}} ->
            case binary_to_term(Bin) of
                {ReqId, _} ->
                    Reply = {reply, ReqId, ok, <<"pong">>, <<>>},
                    port_command(Port, term_to_binary(Reply));
                _ -> ok
            end,
            loop(Port);
        {Port, eof} ->
            halt(0)
    end.
'''


def test_real_escript_open_port_frame_format(tmp_path):
    escript = find_escript()
    if escript is None:
        pytest.skip("escript is not found")
    script = tmp_path / "echo_server.escript"
    script.write_text(ESCRIPTSERVER, encoding="utf-8")
    proc = subprocess.Popen(
        [escript, str(script)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        cwd=tmp_path,
    )
    client = FrameClient(proc, default_timeout=10.0)
    status, payload, extra = client.request((Atom("ping"),), timeout=10.0)
    assert status == Atom("ok")
    assert payload == b"pong"
    assert extra == b""
    client.close()
    assert proc.wait(timeout=5) == 0
