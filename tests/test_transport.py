from __future__ import annotations

import logging
import os
import time
import uuid

import pytest

from eel import notebook
from eel.kernel import Runner
from eel.repl import ErlangRepl
from eel.term import Atom
from notebook_support import Notebook, repl_has_binding, run_cell, run_ok
from platform_support import ERL, needs_escript

pytestmark = needs_escript

pp_form = (Atom("attribute"), 1, Atom("module"), Atom("pp_probe"))


@pytest.fixture(autouse=True)
def _clean_notebook_env(monkeypatch):
    for name in ("EEL_NOTEBOOK", "JPY_SESSION_NAME", "EEL_CELL_SLOT_POOL"):
        monkeypatch.delenv(name, raising=False)


def _forms(code: str, live_values: dict | None = None) -> list:
    from eel.notebook import compile_cell_language, scan_declarations

    sc = scan_declarations(code)
    return compile_cell_language(code, sc.names, live_values or {}, {}).forms


@pytest.fixture
def make_repl():
    opened = []

    def factory(pool_size=None):
        repl = ErlangRepl() if pool_size is None else ErlangRepl(pool_size=pool_size)
        opened.append(repl)
        return repl

    yield factory
    for repl in opened:
        repl.close()


@pytest.fixture
def repl(make_repl):
    return make_repl()


@pytest.fixture
def make_runner():
    opened = []

    def factory(notebook=None, **kwargs):
        if notebook is None:
            r = Runner(**kwargs)
        elif hasattr(notebook, "path"):
            r = Runner(notebook=str(notebook.path), **kwargs)
        else:
            r = Runner(notebook=str(notebook), **kwargs)
        opened.append(r)
        return r

    yield factory
    for r in opened:
        r.close()


@pytest.fixture
def runner(make_runner):
    return make_runner()


def test_io_format_without_newline_and_frames_stay_aligned(runner, repl):
    r = runner.run('Io.format("без перевода строки")\n42', cell_id="c1")
    assert r[0] == "ok" and "без перевода строки" in r[1] and r[2] == "42"
    assert runner.run("21 * 2", cell_id="c2") == ("ok", "", "42")
    assert runner.run("6 * 7", cell_id="c3") == ("ok", "", "42")
    r4 = runner.run('print("юникод без переноса")', cell_id="c4")
    assert r4[0] == "ok" and "юникод без переноса" in r4[1] and r4[2] == ""
    r5 = runner.run(r'print("первая\nвторая")', cell_id="c5")
    assert r5[0] == "ok" and "первая\nвторая" in r5[1]
    assert runner.run("40 + 2", cell_id="c6") == ("ok", "", "42")
    for i in range(60):
        status, _printed, value = repl.eval_cell(_forms(f"s = {'x' * (i + 5)!r}\nlen(s) + {i}"), (), True)
        assert status == "ok" and value == str(2 * i + 5)


def test_spawn_print_during_cell_and_late_print_isolation(runner):
    child_print_code = (
        "def ch():\n"
        '    print("child_alive_print")\n'
        "pid = spawn(ch)\n"
        "sleep(150)\n"
        '"done"'
    )
    status, printed, _value = runner.run(child_print_code, cell_id="p1")
    assert status == "ok" and "child_alive_print" in printed

    late_print_code = (
        "def late():\n"
        "    sleep(400)\n"
        '    print("LATE_PRINT_MARKER")\n'
        "    7\n"
        "p2 = spawn(late)\n"
        "p2"
    )
    status, _printed, _value = runner.run(late_print_code, cell_id="p2")
    assert status == "ok"
    time.sleep(0.7)
    assert runner.run("0 + 100", cell_id="n0") == ("ok", "", "100")
    assert runner.run("1 + 100", cell_id="n1") == ("ok", "", "101")
    assert runner.run("2 + 100", cell_id="n2") == ("ok", "", "102")


def test_60_crashing_child_processes_go_to_logger_not_printed(runner, caplog):
    caplog.set_level(logging.DEBUG, logger="eel.rpc")
    bad_code = "def bad_child():\n    1 / 0\n" + "spawn(bad_child)\n" * 60 + "sleep(400)\n42\n"
    status, printed, value = runner.run(bad_code, cell_id="crash60")
    assert status == "ok" and value == "42"
    assert "Error in process" not in printed and "badarith" not in printed and "CRASH REPORT" not in printed
    assert ("badarith" in caplog.text) or ("Error in process" in caplog.text)


def test_queued_request_waits_for_busy_cell_and_burst_interrupts_keep_req_ids(runner):
    import threading

    repl = runner.repl
    assert runner.run("x = 10", cell_id="a") == ("ok", "", "10")
    box_cell = []
    t_cell = threading.Thread(
        target=lambda: box_cell.append(runner.run("match receive():\n    case 1:\n        1", cell_id="b")),
        daemon=True,
    )
    t_cell.start()
    time.sleep(0.3)
    box_pp = []
    t_pp = threading.Thread(target=lambda: box_pp.append(repl.pp(pp_form)), daemon=True)
    t_pp.start()
    time.sleep(0.4)
    assert t_pp.is_alive()
    for _ in range(4):
        repl.interrupt()
    t_cell.join(10)
    t_pp.join(10)
    assert not t_cell.is_alive() and not t_pp.is_alive()
    assert len(box_cell) == 1 and box_cell[0][0] == "error" and "interrupted" in box_cell[0][2]
    assert len(box_pp) == 1 and isinstance(box_pp[0], str) and box_pp[0]
    assert runner.session.last == "a" and "x" in runner.session.values and repl_has_binding(repl, "x") is True

    for _ in range(3):
        repl.interrupt()
    time.sleep(0.4)
    assert runner.run("21 * 2", cell_id="after") == ("ok", "", "42")
    assert runner.run("40 + 2", cell_id="after2") == ("ok", "", "42")

    for i in range(5):
        box_i = []
        t = threading.Thread(target=lambda bi=box_i, k=i: bi.append(runner.run("sleep(40)\n1", cell_id=f"s{k}")), daemon=True)
        t.start()
        time.sleep(0.005)
        repl.interrupt()
        t.join(10)
        assert not t.is_alive() and len(box_i) == 1
        assert runner.run("10 + 7", cell_id=f"c{i}") == ("ok", "", "17")


def test_close_stdin_during_infinite_receive_halts_cleanly(repl):
    import threading

    forms = _forms("match receive():\n    case 99:\n        1\n")

    def run_forever():
        try:
            repl.eval_cell(forms, (), True)
        except Exception:
            pass

    t = threading.Thread(target=run_forever, daemon=True)
    t.start()
    time.sleep(0.4)
    t0 = time.monotonic()
    repl.close()
    dt = time.monotonic() - t0
    repl.proc.wait(timeout=6)
    assert repl.proc.poll() == 0
    assert dt < 3.0
    t.join(5)
    assert not t.is_alive()


def test_tcp_transport_preserves_cr_bytes_and_closes_clean(make_repl):
    repl = make_repl()
    s = "\r\n\r" * 30000
    assert repl.eval_cell(_forms(repr(s)), (), True) == ("ok", "", repr(s))
    repl.close()
    assert repl.proc.returncode == 0


def test_atomic_commit_removals_without_second_rpc(tmp_path, make_runner):
    assert not hasattr(ErlangRepl, "drop_bindings")
    assert not hasattr(Runner, "_drop_removals")
    nb = Notebook(tmp_path / "a.ipynb", [("A", "x = 1\ny = 2"), ("B", "x + y")])
    r = make_runner(nb)
    repl = r.repl
    run_ok(r, nb, "A")
    assert r.session.last == "A" and repl_has_binding(repl, "y") is True

    nb.put("A", "x = 3")
    assert r.run("x = 3", cell_id="A")[0] == "ok"
    assert repl_has_binding(repl, "x") is True
    assert repl_has_binding(repl, "y") is False
    assert "y" not in r.session.values
    assert r.session.last == "A"

    nb.put("A", "")
    st, _pr, val = r.run("", cell_id="A")
    assert st == "ok" and val == ""
    assert repl_has_binding(repl, "x") is False and "x" not in r.session.values
    assert r.session.last == "A"

    nb.put("A", "x = 5\nz = 9")
    assert r.run("x = 5\nz = 9", cell_id="A")[0] == "ok"
    assert repl_has_binding(repl, "x") is True and repl_has_binding(repl, "z") is True
    nb.put("A", "1 / 0")
    st, _pr, val = r.run("1 / 0", cell_id="A")
    assert st == "error" and val.startswith("eel runtime error: ") and "badarith" in val
    assert repl_has_binding(repl, "x") is True and repl_has_binding(repl, "z") is True
    assert r.session.last == "A" and "x" in r.session.values and "z" in r.session.values
    assert r.run("x + z", cell_id="chk_xz") == ("ok", "", "14")

    r2 = make_runner()
    assert r2.run("from Lists import map\nys = map(lambda x: x + 1, [1, 2])\nys", cell_id="m")[0] == "ok"
    assert "map" in r2.session.imports
    assert r2.run("z_only = 1", cell_id="m")[0] == "ok"
    assert "map" not in r2.session.imports and "ys" not in r2.session.values and repl_has_binding(r2.repl, "ys") is False


def test_pool_slots_exhaustion_and_recovery(make_repl):
    repl = make_repl(pool_size=3)
    assert repl.eval_cell(_forms("x = 77"), (), True)[0] == "ok"
    holder_code = (
        "def hold():\n"
        "    sleep(1800)\n"
        "    42\n"
        "pid = spawn(hold)\n"
        "sleep(50)\n"
        "pid"
    )
    for _ in range(3):
        assert repl.eval_cell(_forms(holder_code), (), True)[0] == "ok"
    # First K cells put current versions into each slot and spawned live holder
    # processes; the second K cells round-robin through the same K slots again so
    # previous versions became old and are held by the still-running holders (the
    # `42` after sleep keeps a non-tail module frame), making soft_purge fail.
    for code in ("100", "101", "102"):
        assert repl.eval_cell(_forms(code), (), True) == ("ok", "", code)
    st, _p, val = repl.eval_cell(_forms("21 * 2"), (), True)
    assert st == "error" and "code version pool exhausted" in val
    for _ in range(3):
        st2, _p2, val2 = repl.eval_cell(_forms("21 * 2"), (), True)
        assert st2 == "error" and "code version pool exhausted" in val2
    s = repl.pp(pp_form)
    assert isinstance(s, str) and s
    time.sleep(2.0)
    ok_seen = False
    for _ in range(5):
        res = repl.eval_cell(_forms("40 + 2"), (), True)
        if res == ("ok", "", "42"):
            ok_seen = True
            break
        time.sleep(0.2)
    assert ok_seen
    assert repl_has_binding(repl, "x") is True
    assert repl.eval_cell(_forms("x", {"x": notebook.RuntimeBinding("probe")}), (), False) == ("ok", "", "77")


def _loaded_eel_cell_atoms(repl, work_dir) -> set[str]:
    import subprocess

    code = (
        f"Node = '{repl.node_name}',"
        "L = rpc:call(Node, code, all_loaded, []),"
        'case L of {badrpc, _} -> io:format("BADRPG"); '
        'Ls -> Names = lists:sort([atom_to_list(M) || {M, _} <- Ls, lists:prefix("eel_cell_", atom_to_list(M))]),'
        'lists:foreach(fun(N) -> io:format("~s ", [N]) end, Names) end, halt(0).'
    )
    node_name = f"probe-atoms-{os.getpid()}-{uuid.uuid4().hex[:8]}@127.0.0.1"
    proc = subprocess.run(
        [ERL, "-noshell",
         "-name", node_name,
         "-setcookie", repl.cookie,
         "-kernel", "inet_dist_use_interface", "{127,0,0,1}",
         "-eval", code],
        cwd=str(work_dir), capture_output=True, text=True,
        encoding="utf-8", timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    assert "BADRPG" not in proc.stdout, proc.stdout
    return set(proc.stdout.split())


def test_pool_module_atoms_do_not_grow_and_slot_indices_bounded(make_repl, tmp_path):
    repl2 = make_repl(pool_size=16)
    assert _loaded_eel_cell_atoms(repl2, tmp_path) == set()
    for i in range(30):
        assert repl2.eval_cell(_forms(f"11 * 7 + {i}"), (), True)[0] == "ok"
    after30 = _loaded_eel_cell_atoms(repl2, tmp_path)
    assert after30 and len(after30) <= 16 and after30 <= {f"eel_cell_slot_{i}" for i in range(16)}
    for i in range(30, 150):
        assert repl2.eval_cell(_forms(f"11 * 7 + {i}"), (), True)[0] == "ok"
    after150 = _loaded_eel_cell_atoms(repl2, tmp_path)
    assert after150 == after30
    slots_dir = tmp_path / "dbg_slots"
    slots_dir.mkdir()
    for i in range(100):
        slot_index, source_path, mod_name = repl2.compile_cell(
            _forms(f"31 + {i}"), cells_dir=str(slots_dir), removals=(), commit=False
        )
        assert 0 <= slot_index < 16 and source_path.endswith(".eel")
