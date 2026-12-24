"""Hover / Quick Documentation value hints and input snapshots (spec.md §27, §26 пп. 56–65)."""

from __future__ import annotations

import asyncio
import inspect
import logging
import pathlib
import re
import subprocess
import threading
import time
import warnings
from types import SimpleNamespace

import pytest
from platform_support import ERL, needs_escript

pytestmark = needs_escript


@pytest.fixture(autouse=True)
def _no_ambient_notebook(monkeypatch):
    monkeypatch.delenv("EEL_NOTEBOOK", raising=False)
    monkeypatch.delenv("JPY_SESSION_NAME", raising=False)


@pytest.fixture
def start_runner():
    from eel.kernel import Runner

    opened = []

    def start():
        runner = Runner(save_wait=0.0)
        opened.append(runner)
        return runner

    yield start
    for runner in opened:
        runner.close()


def _run_ok(runner, code, cell_id, count=None, expected=None):
    res = runner.run(code, cell_id=cell_id, execution_count=count, save_wait=0.0)
    assert res[0] == "ok", res
    if expected is not None:
        assert res[2] == expected, res
    return res


def _hint(runner, code, pos, cell_id="b"):
    return runner._compute_inspect_hint(code, pos, cell_id=cell_id)


def _assert_not_found(reply):
    assert reply == {"status": "ok", "found": False, "data": {}, "metadata": {}}, reply
    assert reply["found"] is False
    assert reply["data"] == {}


def _assert_found_text(reply, text):
    assert reply == {
        "status": "ok",
        "found": True,
        "data": {"text/plain": text},
        "metadata": {},
    }, reply
    assert reply["found"] is True
    assert list(reply["data"]) == ["text/plain"]
    assert "\n" not in reply["data"]["text/plain"]
    assert "\r" not in reply["data"]["text/plain"]
    assert reply["metadata"] == {}


def _pos(code: str, token: str, occurrence: int = 1, offset: int = 0) -> int:
    matches = list(re.finditer(r"(?<![A-Za-z0-9_])" + re.escape(token) + r"(?![A-Za-z0-9_])", code))
    return matches[occurrence - 1].start() + offset


def _set_session(kernel, session):
    kernel.__dict__.setdefault("_trait_values", {})["session"] = session


def _make_kernel(runner):
    from eel.kernel import _kernel_class

    kernel_class = _kernel_class()
    kernel = kernel_class.__new__(kernel_class)
    kernel.runner = runner
    kernel.execution_count = runner.execution_count
    kernel.log = logging.getLogger("eel.test.hover")
    kernel.log.disabled = True
    kernel.iopub_socket = None
    kernel.send_response = lambda *a, **kw: None
    kernel.debug_bridge = SimpleNamespace(
        cell_for=lambda code, cell_id=None: None, _log=lambda text: None
    )
    return kernel


def _erl_rpc_eval(repl, tmp_path, expr):
    safe = "".join(ch if ch.isalnum() else "_" for ch in repl.node_name.split("@")[0])
    node_name = f"hoverprobe_{safe}@127.0.0.1"
    code = (
        f"Node = '{repl.node_name}',"
        f"R = rpc:call(Node, {expr}),"
        'io:format("~p", [R]), halt(0).'
    )
    proc = subprocess.run(
        [
            ERL, "-noshell",
            "-name", node_name,
            "-setcookie", repl.cookie,
            "-kernel", "inet_dist_use_interface", "{127,0,0,1}",
            "-eval", code,
        ],
        cwd=str(tmp_path), capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


# ---- §26 п. 56 ------------------------------------------------------------------------


def test_s56_snapshot_created_and_replaced_only_by_successful_commit(start_runner):
    runner = start_runner()
    _run_ok(runner, "x = 1", "a", 1)
    _run_ok(runner, "y = x + 1", "b", 2, expected="2")

    snaps = runner.session.input_snapshots
    assert "a" in snaps and "b" in snaps
    snap_b = snaps["b"]
    assert snap_b.input_names == frozenset({"x"})
    assert snap_b.declarations == frozenset({"y"})
    assert snap_b.source == "y = x + 1"
    assert snap_b.execution_count == 2
    assert runner.repl.inspect_values("b", ["X"], []) == ({"X": "1"}, {})

    snap_a = snaps["a"]
    _run_ok(runner, "y = x + 2", "b", 3, expected="3")
    snap_b2 = snaps["b"]
    assert snap_b2 is not snap_b
    assert snap_b2.execution_count == 3
    assert snap_b2.source == "y = x + 2"
    assert snap_b2.input_names == frozenset({"x"})
    assert snaps["a"] is snap_a
    assert snaps["a"].execution_count == 1

    _run_ok(runner, "z = 42", "b", 4)
    snap_b3 = snaps["b"]
    assert snap_b3.input_names == frozenset()
    assert snap_b3.declarations == frozenset({"z"})
    assert snap_b3.execution_count == 4
    assert runner.repl.inspect_values("b", ["X", "Z"], []) == ({}, {})
    # export z is in live Bindings, never in the input snapshot map
    assert runner.repl.inspect_values("b", [], ["Z"]) == ({}, {"Z": "42"})


def test_s56_empty_input_cell_still_writes_an_empty_snapshot_entry(start_runner):
    runner = start_runner()
    _run_ok(runner, "q = 7", "q1", 1)
    assert "q1" in runner.session.input_snapshots
    snap = runner.session.input_snapshots["q1"]
    assert snap.input_names == frozenset()
    assert snap.declarations == frozenset({"q"})
    assert runner.repl.inspect_values("q1", ["Q"], []) == ({}, {})
    # a later empty-input run replaces any previous non-empty input map of the cell
    _run_ok(runner, "x = 1", "a", 2)
    _run_ok(runner, "y = x", "q1", 3)
    assert runner.repl.inspect_values("q1", ["X"], []) == ({"X": "1"}, {})
    _run_ok(runner, "pass", "q1", 4)
    assert runner.repl.inspect_values("q1", ["X"], []) == ({}, {})
    assert runner.session.input_snapshots["q1"].execution_count == 4


# ---- §26 п. 57 ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_code",
    [
        "y = (",
        "y = nosuch",
        "y = y + 1",
        "x = 5",
        "y = x + 1\n1 / 0",
    ],
)
def test_s57_snapshot_survives_errors_and_non_committing_runs(
    start_runner, tmp_path, bad_code
):
    runner = start_runner()
    _run_ok(runner, "x = 1", "a", 1)
    _run_ok(runner, "y = x + 1", "b", 2)
    _assert_not_found_bad(runner, bad_code)
    _check_b_snapshot_untouched(runner)

    # non-committing eval_cell with no cell_id / empty cell_id writes no snapshot
    from eel.notebook import compile_cell_language, scan_declarations

    forms = compile_cell_language(
        "w = 99", scan_declarations("w = 99").names, {}, {}
    ).forms
    before_keys = dict(runner.session.input_snapshots)
    assert runner.repl.eval_cell(forms, (), True)[0] == "ok"
    assert runner.repl.eval_cell(forms, (), True, cell_id="")[0] == "ok"
    assert runner.repl.inspect_values("", ["W"], []) == ({}, {})
    assert runner.repl.inspect_values(None, ["W"], []) == ({}, {})
    assert dict(runner.session.input_snapshots) == before_keys

    # silent=True without cellId (service path + user_expressions) leaves snapshots alone
    kernel = _make_kernel(runner)
    res = kernel.do_execute(
        "y = 999", silent=True, user_expressions={"u": "x"}
    )
    assert res["status"] == "ok"
    assert res["user_expressions"]["u"]["data"]["text/plain"] == "1"
    _check_b_snapshot_untouched(runner)
    assert runner.repl.inspect_values("b", [], ["Y"]) == ({}, {"Y": "2"})


def _assert_not_found_bad(runner, code):
    res = runner.run(code, cell_id="b", execution_count=5, save_wait=0.0)
    assert res[0] == "error", res


def _check_b_snapshot_untouched(runner):
    snap_b = runner.session.input_snapshots["b"]
    assert snap_b.execution_count == 2
    assert snap_b.input_names == frozenset({"x"})
    assert snap_b.source == "y = x + 1"
    assert runner.repl.inspect_values("b", ["X"], []) == ({"X": "1"}, {})
    assert runner.repl.inspect_values("b", [], ["X"]) == ({}, {"X": "1"})
    assert runner.session.values["x"].origin == "a"
    assert runner.session.values["y"].origin == "b"


def test_s57_snapshot_survives_interrupt(start_runner):
    runner = start_runner()
    _run_ok(runner, "x = 1", "a", 1)
    _run_ok(runner, "y = x + 1", "b", 2)

    blocking = (
        "match receive():\n"
        "    case 1:\n"
        "        'one'\n"
        "    case _:\n"
        "        0\n"
    )
    result = {}

    def evaluate():
        result["reply"] = runner.run(
            blocking, cell_id="b", execution_count=6, save_wait=0.0
        )

    thread = threading.Thread(target=evaluate)
    thread.start()
    time.sleep(0.5)
    runner.repl.interrupt()
    thread.join(30)
    assert not thread.is_alive()
    assert result["reply"][0] == "error"
    assert "interrupted" in result["reply"][2]
    _check_b_snapshot_untouched(runner)
    assert runner.repl.inspect_values("b", ["Y"], []) == ({}, {})


def test_debug_cell_and_silent_with_cell_id_commit_snapshots(start_runner, tmp_path):
    runner = start_runner()
    _run_ok(runner, "x = 1", "a", 1)

    class Bridge:
        cells_dir = tmp_path / "dbg_cells"

        def __init__(self):
            self.cells_dir.mkdir(exist_ok=True)

        def retarget_source(self, old, new):
            pass

        def apply_breakpoints(self, path):
            pass

    bridge = Bridge()
    cell = ("cell-doc-id", "src", bridge.cells_dir / "orig.eel")
    res = runner.run_debug(
        "y = x + 5", cell, bridge, cell_id="dbg", execution_count=2
    )
    assert res[0] == "ok", res
    assert runner.session.input_snapshots["dbg"].input_names == frozenset({"x"})
    assert runner.repl.inspect_values("dbg", ["X"], []) == ({"X": "1"}, {})

    # raw compile_cell + run_cell path carries CellIdBin and SnapNames via the 6-element slot record
    from eel.notebook import compile_cell_language, scan_declarations, RuntimeBinding
    from eel.emit import variable_name

    compiled = compile_cell_language(
        "z = x * 3",
        scan_declarations("z = x * 3").names,
        {"x": RuntimeBinding("a")},
        {},
        save_result_count=None,
        capture_inputs=True,
    )
    slot, _sp, _mod = runner.repl.compile_cell(
        compiled.forms, cells_dir=str(tmp_path / "raw_slots"), commit=True, cell_id="raw",
        snap_names=[str(variable_name(n)) for n in sorted(compiled.input_names)],
    )
    assert runner.repl.run_cell(slot)[0] == "ok"
    assert runner.repl.inspect_values("raw", ["X"], []) == ({"X": "1"}, {})

    # silent=True with cellId commits through Runner and updates both snapshot parts
    kernel = _make_kernel(runner)
    kernel.execution_count = 10
    res_silent = kernel.do_execute("y = x + 7", silent=True, cell_id="dbg")
    assert res_silent["status"] == "ok"
    assert kernel.execution_count == 10
    snap = runner.session.input_snapshots["dbg"]
    assert snap.execution_count == 10 and snap.source == "y = x + 7"
    assert runner.repl.inspect_values("dbg", ["X"], []) == ({"X": "1"}, {})


# ---- §26 п. 58 ------------------------------------------------------------------------


def test_s58_input_value_at_execution_time_single_line(start_runner):
    runner = start_runner()
    _run_ok(runner, "x = 1", "a", 1)
    _run_ok(runner, "y = x + 1", "b", 2, expected="2")
    _run_ok(runner, "x = 10", "a", 3, expected="10")  # A was not last; owner re-run allowed

    _assert_found_text(_hint(runner, "y = x + 1", 4, cell_id="b"), "x = 1  (In [2])")

    # also through kernel.do_inspect and inspect_request with metadata.cellId
    kernel = _make_kernel(runner)
    _assert_found_text(
        asyncio.run(kernel.do_inspect("y = x + 1", 4)),
        "x = 1  (In [2])",
    )

    sent = []
    _set_session(kernel, SimpleNamespace(
        send=lambda stream, kind, content, parent, ident: (
            sent.append((stream, kind, content, parent, ident)) or {"ok": True}
        )
    ))
    stream, ident = object(), object()
    parent = {
        "header": {"msg_id": "m1"},
        "content": {
            "code": "y = x + 1",
            "cursor_pos": 4,
            "metadata": {"cellId": "b"},
        },
    }
    asyncio.run(kernel.inspect_request(stream, ident, parent))
    assert len(sent) == 1
    assert sent[0][0] is stream and sent[0][4] is ident
    assert sent[0][1] == "inspect_reply"
    _assert_found_text(sent[0][2], "x = 1  (In [2])")
    assert sent[0][3] is parent

    # further owner reassignment still leaves B's snapshot at x = 1
    _run_ok(runner, "x = 20", "a", 4)
    _assert_found_text(_hint(runner, "y = x + 1", 4, cell_id="b"), "x = 1  (In [2])")

    # owner sets x back to 10, then B explicitly re-runs at In[5]: snapshot updates
    _run_ok(runner, "x = 10", "a", 5)
    _run_ok(runner, "y = x + 1", "b", 6, expected="11")
    _assert_found_text(_hint(runner, "y = x + 1", 4, cell_id="b"), "x = 10  (In [6])")

    # owner drops x entirely; input hint still comes from snapshot, not live Bindings
    _run_ok(runner, "w = 0", "a", 7)
    assert runner.repl.inspect_values("a", [], ["X"]) == ({}, {})
    _assert_found_text(_hint(runner, "y = x + 1", 4, cell_id="b"), "x = 10  (In [6])")


# ---- §26 п. 59 ------------------------------------------------------------------------


def test_s59_own_declarations_read_from_live_runtime(start_runner):
    runner = start_runner()
    source = "x = 5\ndef g(n):\n    return x + n"
    _run_ok(runner, source, "a", 1)
    snap = runner.session.input_snapshots["a"]
    assert snap.input_names == frozenset()
    assert snap.declarations == frozenset({"x", "g"})
    assert runner.repl.inspect_values("a", ["X", "G"], []) == ({}, {})

    _assert_found_text(_hint(runner, source, 0, cell_id="a"), "x = 5  (In [1])")
    _assert_found_text(_hint(runner, source, _pos(source, "g"), cell_id="a"), "g = fun/1  (In [1])")
    _assert_not_found(_hint(runner, source, _pos(source, "n"), cell_id="a"))


# ---- §26 п. 60 ------------------------------------------------------------------------


def test_s60_strict_same_code_rule(start_runner):
    runner = start_runner()
    _run_ok(runner, "x = 1", "a", 1)
    _run_ok(runner, "y = x + 1", "b", 2)

    _assert_found_text(_hint(runner, "y = x + 1", 4, cell_id="b"), "x = 1  (In [2])")
    _assert_found_text(_hint(runner, "y = x + 1\n", 4, cell_id="b"), "x = 1  (In [2])")
    _assert_found_text(_hint(runner, "y = x + 1\r\n", 4, cell_id="b"), "x = 1  (In [2])")

    for code in (
        "y = x  + 1",
        "y = x + 1\ny2 = 3",
        "y = (x",
        "y=x + 1",
    ):
        _assert_not_found(_hint(runner, code, code.index("x"), cell_id="b"))

    appended = "y = x + 1\nprint(x)"
    _assert_not_found(
        _hint(runner, appended, appended.rindex("x"), cell_id="b")
    )


# ---- §26 п. 61 ------------------------------------------------------------------------


def test_s61_cursor_positions_atoms_and_dot_names(start_runner):
    runner = start_runner()
    _run_ok(runner, "x = 1", "a", 1)
    code = "y = x + 1"
    _run_ok(runner, code, "b", 2)

    bad_positions = [
        1,  # space
        2,  # '='
        3,  # space after '='
        5,  # space after 'x'
        len(code),  # past end of last token
        -1,
        len(code) + 1,
        True,
        False,
        4.0,
        "4",
        None,
    ]
    for pos in bad_positions:
        _assert_not_found(_hint(runner, code, pos, cell_id="b"))

    indented = "if True:\n    y = x"
    _run_ok(runner, indented, "b", 3)
    _assert_not_found(_hint(runner, indented, 2, cell_id="b"))  # on indentation

    atoms_code = "y = Ok"
    _run_ok(runner, atoms_code, "b", 4)
    _assert_not_found(_hint(runner, atoms_code, _pos(atoms_code, "Ok"), cell_id="b"))

    dot_code = "xs = [1]\nys = xs.reverse()"
    _run_ok(runner, dot_code, "b", 5)
    _assert_not_found(_hint(runner, dot_code, _pos(dot_code, "reverse"), cell_id="b"))


def test_s61_scope_and_shadowing_rules(start_runner):
    runner = start_runner()
    _run_ok(runner, "x = 5\nxs = [1, 2]", "a", 1)

    # (a) parameter shadowing an outer input
    code_a = "y_a = x\ndef f_a(x):\n    return x"
    _run_ok(runner, code_a, "ca", 2)
    assert runner.session.input_snapshots["ca"].input_names == frozenset({"x"})
    _assert_found_text(_hint(runner, code_a, _pos(code_a, "x"), cell_id="ca"), "x = 5  (In [2])")
    _assert_not_found(_hint(runner, code_a, _pos(code_a, "x", 2), cell_id="ca"))
    _assert_not_found(_hint(runner, code_a, _pos(code_a, "x", 3), cell_id="ca"))

    # (b) local names on FunctionDef body lines
    code_b = "y_b = x\ndef f_b():\n    x = 5\n    return x"
    _run_ok(runner, code_b, "cb", 3)
    _assert_found_text(_hint(runner, code_b, _pos(code_b, "x"), cell_id="cb"), "x = 5  (In [3])")
    _assert_not_found(_hint(runner, code_b, _pos(code_b, "x", 2), cell_id="cb"))
    _assert_not_found(_hint(runner, code_b, _pos(code_b, "x", 3), cell_id="cb"))
    # function name on the def header line is available (in declarations)
    _assert_found_text(_hint(runner, code_b, _pos(code_b, "f_b"), cell_id="cb"), "f_b = fun/0  (In [3])")

    # (c) lambda line
    code_c = "y_c = x\nf_c = lambda x: x + 1"
    _run_ok(runner, code_c, "cc", 4)
    _assert_not_found(_hint(runner, code_c, _pos(code_c, "x", 2), cell_id="cc"))
    _assert_not_found(_hint(runner, code_c, _pos(code_c, "x", 3), cell_id="cc"))
    _assert_found_text(_hint(runner, code_c, _pos(code_c, "x", 1), cell_id="cc"), "x = 5  (In [4])")

    # (d) comprehension range covers target and iterable names
    code_d = "y_d = [z for z in xs]"
    _run_ok(runner, code_d, "cd", 5)
    _assert_not_found(_hint(runner, code_d, _pos(code_d, "z", 1), cell_id="cd"))
    _assert_not_found(_hint(runner, code_d, _pos(code_d, "z", 2), cell_id="cd"))
    _assert_not_found(_hint(runner, code_d, _pos(code_d, "xs"), cell_id="cd"))

    # (e) except ... as e
    code_e = "y_e = x\ntry:\n    x\nexcept Error as e:\n    z = e"
    _run_ok(runner, code_e, "ce", 6)
    assert "e" not in runner.session.input_snapshots["ce"].declarations
    _assert_not_found(_hint(runner, code_e, _pos(code_e, "e", 1), cell_id="ce"))
    _assert_not_found(_hint(runner, code_e, _pos(code_e, "e", 2), cell_id="ce"))


def test_s61_unrecorded_names_missing_snapshot_and_unique_match(start_runner):
    runner = start_runner()
    _run_ok(runner, "x = 1", "a", 1)
    # branch-only local z (not exported to D(B), not an input)
    code_b = "y = x\nif True:\n    z = 1\n    q = z"
    _run_ok(runner, code_b, "b", 2)
    assert "z" not in runner.session.input_snapshots["b"].declarations
    assert "z" not in runner.session.input_snapshots["b"].input_names
    # later another cell brings a live z into runtime
    _run_ok(runner, "z = 99", "k", 3)
    _assert_not_found(_hint(runner, code_b, _pos(code_b, "z", 2), cell_id="b"))

    # no snapshot for unknown cell_id
    _assert_not_found(_hint(runner, code_b, 4, cell_id="no-such-cell"))
    # explicit cell_id pointing to another cell never borrows B's snapshot by code
    _assert_not_found(_hint(runner, code_b, 4, cell_id="a"))

    # cell_id=None: unique same_code match works; 0 or >=2 matches give found=False
    _assert_found_text(
        runner._compute_inspect_hint(code_b, 4, cell_id=None),
        "x = 1  (In [2])",
    )
    _assert_not_found(
        runner._compute_inspect_hint("completely_other = 1", 0, cell_id=None)
    )

    # two different cells with identical source but different input snapshots
    _run_ok(runner, "x", "d1", 4)
    _run_ok(runner, "x = 10", "a", 5)
    _run_ok(runner, "x", "d2", 6)
    assert runner.session.input_snapshots["d1"].source == "x"
    assert runner.session.input_snapshots["d2"].source == "x"
    _assert_not_found(runner._compute_inspect_hint("x", 0, cell_id=None))
    _assert_found_text(runner._compute_inspect_hint("x", 0, cell_id="d1"), "x = 1  (In [4])")
    _assert_found_text(runner._compute_inspect_hint("x", 0, cell_id="d2"), "x = 10  (In [6])")


# ---- §26 п. 62 ------------------------------------------------------------------------


def test_s62_import_aliases_foreign_and_own(start_runner, monkeypatch):
    runner = start_runner()
    _run_ok(runner, "from Lists import map as rev", "a", 1)
    code_b = "out = rev(lambda v: v + 1, [1, 2])"
    res = runner.run(code_b, cell_id="b", execution_count=2)
    assert res == ("ok", "", "[2, 3]"), res

    snap_b = runner.session.input_snapshots["b"]
    assert "rev" not in snap_b.input_names and "rev" not in snap_b.declarations
    assert "rev" in snap_b.imports
    assert snap_b.imports["rev"].module == "lists"
    assert snap_b.imports["rev"].function == "map"
    assert snap_b.imports["rev"].alias == "rev"

    # import hint needs no inspect_values RPC at all
    calls = []
    orig_inspect = runner.repl.inspect_values
    monkeypatch.setattr(
        runner.repl, "inspect_values",
        lambda *a, **kw: calls.append((a, kw)) or orig_inspect(*a, **kw),
    )
    _assert_found_text(
        _hint(runner, code_b, _pos(code_b, "rev"), cell_id="b"),
        "from lists import map as rev  (In [2])",
    )
    assert calls == []

    # owner changes its alias target to reverse; B's hint still shows map at B's run
    code_a2 = "from Lists import reverse as rev"
    _run_ok(runner, code_a2, "a", 3)
    _assert_found_text(
        _hint(runner, code_b, _pos(code_b, "rev"), cell_id="b"),
        "from lists import map as rev  (In [2])",
    )
    assert calls == []

    # owner's own current snapshot shows its current import alias target
    _assert_found_text(
        _hint(runner, code_a2, code_a2.rindex("rev"), cell_id="a"),
        "from lists import reverse as rev  (In [3])",
    )
    assert calls == []

    # import with function == alias (no `as`) omits `as ...`
    code_c = "from Lists import map"
    _run_ok(runner, code_c, "c", 4)
    _assert_found_text(
        _hint(runner, code_c, _pos(code_c, "map"), cell_id="c"),
        "from lists import map  (In [4])",
    )
    assert calls == []


# ---- §26 п. 63 ------------------------------------------------------------------------


def test_s63_value_formatting_fun_and_512_codepoint_limit(start_runner):
    runner = start_runner()
    _run_ok(
        runner,
        "s = 'hi'\nb1 = True\nb2 = False\nn = None\na = Ok\nmulti = 'line1\\nline2'",
        "a",
        1,
    )
    f_src = "f = lambda a, b: a + b\ng = lambda: 1"
    _run_ok(runner, f_src, "fns", 2)

    expected_texts = {
        "s": "s = 'hi'  (In [{c}])",
        "b1": "b1 = True  (In [{c}])",
        "b2": "b2 = False  (In [{c}])",
        "n": "n = None  (In [{c}])",
        "a": "a = Ok  (In [{c}])",
        "multi": r"multi = 'line1\nline2'  (In [{c}])",
        "f": "f = fun/2  (In [{c}])",
        "g": "g = fun/0  (In [{c}])",
    }
    for i, name in enumerate(("s", "b1", "b2", "n", "a", "multi", "f", "g"), start=1):
        code = name
        cid = f"use_{name}"
        count = 10 + i
        _run_ok(runner, code, cid, count)
        snap = runner.session.input_snapshots[cid]
        assert name in snap.input_names
        _assert_found_text(
            _hint(runner, code, 0, cell_id=cid),
            expected_texts[name].format(c=count),
        )

    # 512 codepoint limit on Cyrillic/emoji strings and lists
    _run_ok(runner, f"ls = '{'я😀' * 300}'", "long", 30)
    _run_ok(runner, "tls = ls", "long_use", 31)
    reply = _hint(runner, "tls = ls", _pos("tls = ls", "ls"), cell_id="long_use")
    assert reply["found"] is True
    text = reply["data"]["text/plain"]
    assert "\n" not in text and "\r" not in text
    value_part = text.split(" = ", 1)[1].rsplit("  (In [", 1)[0]
    assert len(value_part) == 512
    assert value_part.endswith("…")
    assert value_part[:-1].isascii() is False  # Cyrillic/emoji survived without ASCII-escaping
    text.encode("utf-8").decode("utf-8")

    # repr length exactly 512 is not truncated; 513 is truncated to 511 + …
    _run_ok(runner, f"es = '{'a' * 510}'", "exact", 32)
    _run_ok(runner, "tes = es", "exact_use", 33)
    text_exact = _hint(runner, "tes = es", _pos("tes = es", "es"), cell_id="exact_use")["data"]["text/plain"]
    val_exact = text_exact.split(" = ", 1)[1].rsplit("  (In [", 1)[0]
    assert len(val_exact) == 512 and val_exact.endswith("'") and not val_exact.endswith("…")

    _run_ok(runner, f"es = '{'a' * 511}'", "exact", 34)
    _run_ok(runner, "tes = es", "exact_use", 35)
    text_513 = _hint(runner, "tes = es", _pos("tes = es", "es"), cell_id="exact_use")["data"]["text/plain"]
    val_513 = text_513.split(" = ", 1)[1].rsplit("  (In [", 1)[0]
    assert len(val_513) == 512 and val_513.endswith("…")


# ---- §26 п. 64 ------------------------------------------------------------------------


def test_s64_result_refs_in_new_cell_and_positions(start_runner):
    runner = start_runner()
    _run_ok(runner, "10", "r1", 1, expected="10")
    _run_ok(runner, "20", "r2", 2, expected="20")
    _run_ok(runner, "30", "r3", 3, expected="30")
    assert runner.session.result_history == [1, 2, 3]

    code = "(_, __, _3)"
    for cell_id in ("brand_new_cell", None):
        _assert_found_text(
            runner._compute_inspect_hint(code, _pos(code, "_"), cell_id=cell_id),
            "_ = 30  (результат In [3])",
        )
        _assert_found_text(
            runner._compute_inspect_hint(code, _pos(code, "__"), cell_id=cell_id),
            "__ = 20  (результат In [2])",
        )
        _assert_found_text(
            runner._compute_inspect_hint(code, _pos(code, "_3"), cell_id=cell_id),
            "_3 = 30  (результат In [3])",
        )

    bad_positions = [
        ("_ = 5", "_"),
        ("(a, _) = (1, 2)", "_"),
        ("def f(_):\n    return 1\nf(1)", "_"),
        ("match x:\n    case _:\n        1", "_"),
        ("a._", "_"),
    ]
    for src, tok in bad_positions:
        _assert_not_found(
            runner._compute_inspect_hint(src, _pos(src, tok), cell_id="brand_new_cell")
        )


def test_s64_result_refs_history_sizes_and_leading_zeros(start_runner):
    runner = start_runner()
    for tok in ("_", "__", "_3"):
        _assert_not_found(runner._compute_inspect_hint(tok, 0, cell_id=None))

    _run_ok(runner, "10", "r1", 1, expected="10")
    _assert_found_text(_hint(runner, "_", 0, cell_id="any"), "_ = 10  (результат In [1])")
    _assert_found_text(_hint(runner, "_1", 0, cell_id="any"), "_1 = 10  (результат In [1])")
    _assert_not_found(runner._compute_inspect_hint("__", 0, cell_id="any"))
    _assert_not_found(runner._compute_inspect_hint("_2", 0, cell_id="any"))

    _run_ok(runner, "20", "r2", 2, expected="20")
    _assert_found_text(_hint(runner, "__", 0, cell_id="any"), "__ = 10  (результат In [1])")
    _assert_found_text(_hint(runner, "_2", 0, cell_id="any"), "_2 = 20  (результат In [2])")


# ---- §26 п. 65 ------------------------------------------------------------------------


def test_s65_signatures_and_inspect_request_contract(start_runner):
    from ipykernel.kernelbase import Kernel

    from eel.kernel import _kernel_class

    kernel_class = _kernel_class()
    assert inspect.iscoroutinefunction(kernel_class.do_inspect)
    assert inspect.iscoroutinefunction(kernel_class.inspect_request)

    base_params = inspect.signature(Kernel.do_inspect).parameters
    our_params = inspect.signature(kernel_class.do_inspect).parameters
    assert list(base_params) == list(our_params) == [
        "self", "code", "cursor_pos", "detail_level", "omit_sections",
    ]
    for pname, bp in base_params.items():
        assert our_params[pname].default == bp.default
    assert list(inspect.signature(kernel_class.inspect_request).parameters) == [
        "self", "stream", "ident", "parent",
    ]

    runner = start_runner()
    _run_ok(runner, "x = 1", "a", 1)
    _run_ok(runner, "x", "c1", 2)
    _run_ok(runner, "x = 10", "a", 3)
    _run_ok(runner, "x", "c2", 4)

    kernel = _make_kernel(runner)
    sent = []
    iopub = []
    kernel.send_response = lambda *a, **kw: iopub.append((a, kw))

    def fake_send(stream, msg_type, content, parent, ident):
        sent.append((stream, msg_type, content, parent, ident))
        return {"msg": "sent"}

    _set_session(kernel, SimpleNamespace(send=fake_send))
    kernel.log = logging.getLogger("eel.test.hover.inspect")

    stream, ident = object(), object()
    parent1 = {
        "header": {"msg_id": "req-1"},
        "content": {"code": "x", "cursor_pos": 0, "metadata": {"cellId": "c1"}},
    }
    parent2 = {
        "header": {"msg_id": "req-2"},
        "content": {"code": "x", "cursor_pos": 0, "metadata": {"cellId": "c2"}},
    }
    parent_no_meta = {
        "header": {"msg_id": "req-3"},
        "content": {"code": "x", "cursor_pos": 0},
    }
    parent_bad_meta = {
        "header": {"msg_id": "req-4"},
        "content": {"code": "x", "cursor_pos": 0, "metadata": {"cellId": ""}},
    }

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        ret = asyncio.run(kernel.inspect_request(stream, ident, parent1))
        assert ret is None
        asyncio.run(kernel.inspect_request(stream, ident, parent2))
        asyncio.run(kernel.inspect_request(stream, ident, parent_no_meta))
        asyncio.run(kernel.inspect_request(stream, ident, parent_bad_meta))
        asyncio.run(kernel.do_inspect("x", 0))
        pending = [w for w in caught if issubclass(w.category, PendingDeprecationWarning)]
        assert pending == [], pending

    assert len(sent) == 4
    for s, kind, content, par, idnt in sent:
        assert s is stream and idnt is ident and kind == "inspect_reply"
    assert sent[0][3] is parent1 and sent[1][3] is parent2
    _assert_found_text(sent[0][2], "x = 1  (In [2])")
    _assert_found_text(sent[1][2], "x = 10  (In [4])")
    _assert_not_found(sent[2][2])
    _assert_not_found(sent[3][2])
    assert iopub == []

    # no session -> returns without sending
    _set_session(kernel, None)
    asyncio.run(kernel.inspect_request(stream, ident, parent1))
    assert len(sent) == 4


def test_s65_no_side_effects_on_state_and_counts(start_runner, tmp_path):
    runner = start_runner()
    _run_ok(runner, "from Lists import map as rev", "imp", 1)
    _run_ok(runner, "x = 1", "a", 2)
    _run_ok(runner, "y = x + 1", "b", 3, expected="2")
    _run_ok(runner, "10", "r1", 4)
    _run_ok(runner, "20", "r2", 5)

    kernel = _make_kernel(runner)
    sent = []
    _set_session(kernel, SimpleNamespace(
        send=lambda *args: sent.append(args) or None
    ))
    kernel.execution_count = 77
    runner.execution_count = 55

    def snapshot_state():
        s = runner.session
        vals_snap = runner.repl.inspect_values(
            "b", ["X"], ["X", "Y", "_eel_result_5"]
        )
        return (
            kernel.execution_count,
            runner.execution_count,
            dict(s.numbers),
            dict(s.values),
            {k: (v.origin, v.arity, v.entry) for k, v in s.values.items()},
            {k: (v.origin, v.arity, v.entry) for k, v in s.imports.items()},
            s.last,
            list(s.result_history),
            dict(s.input_snapshots),
            vals_snap,
        )

    def counts():
        return (
            int(_erl_rpc_eval(runner.repl, tmp_path, "erlang, system_info, [atom_count]")),
            int(_erl_rpc_eval(runner.repl, tmp_path, "erlang, system_info, [process_count]")),
        )

    # warm up distribution node atom / rpc connection once before measuring
    counts()
    atom_before, proc_before = counts()
    state_before = snapshot_state()

    codes = [
        ("y = x + 1", 4, "b"),
        ("y = x + 1", 0, "b"),
        ("from Lists import map as rev", 8, "imp"),
        ("from Lists import map as rev", 10, "b"),
        ("y = x + 1", 4, None),
        ("y = x + 1", 4, "unknown"),
        ("_", 0, "b"),
        ("__", 0, "b"),
        ("_2", 0, "b"),
        ("y = x  + 1", 4, "b"),
    ]
    for _ in range(3):
        for code, pos, cid in codes:
            asyncio.run(kernel.do_inspect(code, pos))
            runner._compute_inspect_hint(code, pos, cell_id=cid)
            parent = {
                "header": {"msg_id": "x"},
                "content": {
                    "code": code, "cursor_pos": pos,
                    "metadata": ({"cellId": cid} if cid else {}),
                },
            }
            asyncio.run(kernel.inspect_request(object(), object(), parent))

    atom_after, proc_after = counts()
    assert atom_before == atom_after
    assert proc_after == proc_before
    assert snapshot_state() == state_before
    assert sent  # inspect_request did send shell inspect_reply frames


def test_s65_fatal_error_and_inspect_values_failures_are_contained(start_runner, monkeypatch):
    from eel.kernel import FATAL_RUNTIME_TEXT
    from eel.rpc import RpcError

    runner = start_runner()
    _run_ok(runner, "x = 1", "a", 1)
    _run_ok(runner, "y = x + 1", "b", 2)
    kernel = _make_kernel(runner)

    sent = []
    _set_session(kernel, SimpleNamespace(send=lambda *args: sent.append(args)))

    calls = []

    def forbidden_rpc(*a, **kw):
        calls.append((a, kw))
        raise AssertionError("inspect_values must not be called when fatal")

    monkeypatch.setattr(runner.repl, "inspect_values", forbidden_rpc)
    runner._fatal_error = FATAL_RUNTIME_TEXT
    _assert_not_found(runner._compute_inspect_hint("y = x + 1", 4, cell_id="b"))
    _assert_not_found(asyncio.run(kernel.do_inspect("y = x + 1", 4)))
    _assert_not_found(
        asyncio.run(kernel.do_inspect("x + 1", 0))  # even result refs / any hint
    )
    _assert_not_found(runner._compute_inspect_hint("_", 0, cell_id=None))
    assert calls == []
    assert sent == []

    # closed frame channel also prevents RPC without setting fatal on inspect_values errors
    runner._fatal_error = None
    monkeypatch.setattr(runner.repl._client, "_closed", True)
    _assert_not_found(runner._compute_inspect_hint("y = x + 1", 4, cell_id="b"))
    assert calls == []
    monkeypatch.setattr(runner.repl._client, "_closed", False)

    # inspect_values raising RuntimeError / RpcError -> found=False, _fatal_error untouched
    parent = {
        "header": {"msg_id": "m"},
        "content": {"code": "y = x + 1", "cursor_pos": 4, "metadata": {"cellId": "b"}},
    }
    for exc in (RuntimeError("broken"), RpcError("broken rpc")):
        def raising(*a, _exc=exc, **kw):
            raise _exc

        monkeypatch.setattr(runner.repl, "inspect_values", raising)
        _assert_not_found(runner._compute_inspect_hint("y = x + 1", 4, cell_id="b"))
        _assert_not_found(asyncio.run(kernel.do_inspect("y = x + 1", 4)))
        asyncio.run(kernel.inspect_request(object(), object(), parent))
        _assert_not_found(sent[-1][2])
        assert runner._fatal_error is None

    # also result-reference branch handles RPC failures without setting _fatal_error
    def raising2(*a, **kw):
        raise RpcError("broken result read")

    monkeypatch.setattr(runner.repl, "inspect_values", raising2)
    _assert_not_found(runner._compute_inspect_hint("_", 0, cell_id=None))
    assert runner._fatal_error is None


def test_s65_inspect_values_uses_timeout_none(start_runner, monkeypatch):
    runner = start_runner()
    _run_ok(runner, "x = 1", "a", 1)
    seen_timeouts = []
    orig_rpc = runner.repl._rpc

    def spy_rpc(tail, timeout=120.0):
        seen_timeouts.append(timeout)
        return orig_rpc(tail, timeout=timeout)

    monkeypatch.setattr(runner.repl, "_rpc", spy_rpc)
    out = runner.repl.inspect_values("a", ["X"], ["X"])
    assert out == ({}, {"X": "1"})
    assert seen_timeouts == [None]

    seen_timeouts.clear()
    _hint(runner, "y = 1", 0, cell_id="a")
    assert all(t is None for t in seen_timeouts)


def test_s65_direct_repl_protocol_frames_and_atom_safety(start_runner):
    runner = start_runner()
    _run_ok(runner, "x = 7", "a", 1)
    _run_ok(runner, "y = x + 1", "b", 2)
    from eel.term import Atom

    repl = runner.repl
    # valid inspect_cell frame through FrameClient -> (status, payload, extra)
    status, payload, extra = repl._client.request(
        (
            Atom("inspect_cell"),
            b"b",
            [Atom("X"), Atom("X")],
            [Atom("X"), Atom("Missing_atom_name")],
        ),
        timeout=10.0,
    )
    assert status == Atom("ok") and extra == b""
    snap_pairs, live_pairs = payload
    assert [(str(k), v) for k, v in snap_pairs] == [("X", b"7"), ("X", b"7")]
    assert [(str(k), v) for k, v in live_pairs] == [("X", b"7")]
    assert all(isinstance(v, bytes) for _k, v in snap_pairs + live_pairs)

    bad_tails = [
        (Atom("inspect_cell"), "not_a_binary", [Atom("X")], []),
        (Atom("inspect_cell"), b"a", "not_a_list", []),
        (Atom("inspect_cell"), b"a", [123], []),
        (Atom("inspect_cell"), b"a", [Atom("X")], [456]),
        (Atom("inspect_cell"), b"a", [], Atom("not_list")),
        (Atom("cell"), str(repl._cells_dir), [], [], Atom("true"), "bad_cell_id"),
        (Atom("compile_cell"), str(repl._cells_dir), [], [], Atom("true"), "bad_cell_id"),
        (Atom("cell"), str(repl._cells_dir), [], [], Atom("true"), b"c1", "not_list_snap"),
        (Atom("cell"), str(repl._cells_dir), [], [], Atom("true"), b"c1", [123]),
        (Atom("compile_cell"), str(repl._cells_dir), [], [], Atom("true"), b"c1", "not_list_snap"),
        (Atom("compile_cell"), str(repl._cells_dir), [], [], Atom("true"), b"c1", [123]),
    ]
    for tail in bad_tails:
        st, pl, ex = repl._client.request(tail, timeout=10.0)
        assert st == Atom("error"), (tail, st, pl)
        assert bytes(pl) == b"bad request"
        assert ex == b""

    # bindings and snapshots unchanged, and next ordinary cell reply is not shifted
    assert repl.inspect_values("b", ["X"], []) == ({"X": "7"}, {})
    assert repl.eval_cell(
        [(
            Atom("call"), 1,
            (Atom("fun"), 1, (Atom("clauses"), [
                (Atom("clause"), 1, [], [], [(Atom("integer"), 1, 99)])
            ])),
            [],
        )],
        (),
        False,
    ) == ("ok", "", "99")
    assert repl.inspect_values("b", ["X"], []) == ({"X": "7"}, {})

    # static check: no list_to_atom / binary_to_atom on inspect_cell or snapshot write paths
    src = pathlib.Path("eel/repl.escript").read_text(encoding="utf-8")
    assert "binary_to_atom" not in src
    inspect_start = src.index("handle_call_idle(St, {ReqId, inspect_cell,")
    inspect_end = src.index("handle_call_idle(St, Term)", inspect_start)
    assert "list_to_atom" not in src[inspect_start:inspect_end]
    finish_start = src.index("finish_cell_result(St, Result, Printed)")
    finish_end = src.index("apply_bindings(", finish_start)
    assert "list_to_atom" not in src[finish_start:finish_end]
    assert "list_to_atom" not in src[inspect_start:src.index("handle_compile_cell(", inspect_start)]
    snap_fn_start = src.index("snapshot_input_map(Names, Bindings) ->")
    snap_fn_end = src.index("%% --- Start worker and busy loop ---", snap_fn_start)
    assert "list_to_atom" not in src[snap_fn_start:snap_fn_end]


def test_snapshot_values_built_by_session_from_precommit_bindings_not_worker_message(start_runner):
    """cell_form stays the plain {eel_cell, Value, Pairs} 3-tuple; session builds map from SnapNames."""
    import inspect as py_inspect
    from eel.cell import cell_form
    from eel.notebook import compile_cell_language, scan_declarations, RuntimeBinding
    from eel.term import Atom

    assert "input_hint_names" not in py_inspect.signature(cell_form).parameters

    runner = start_runner()
    _run_ok(runner, "x = 1", "a", 1)
    _run_ok(runner, "y = x + 1", "b", 2)
    compiled = runner.session.compile(
        runner.session.prepare("y = x + 1", "b", 3)
    )
    assert compiled.input_names == frozenset({"x"})
    fun_form = compiled.forms[0][2]
    clause = fun_form[2][1][0]
    last_expr = clause[4][-1]
    assert last_expr[0] == Atom("tuple") and len(last_expr[2]) == 3
    assert last_expr[2][0] == (Atom("atom"), last_expr[2][0][1], Atom("eel_cell"))

    forms = compile_cell_language(
        "y = x + 5", scan_declarations("y = x + 5").names,
        {"x": RuntimeBinding("a")}, {},
    ).forms
    assert runner.repl.eval_cell(
        forms, (), True, cell_id="manual", snap_names=["X"]
    )[0] == "ok"
    assert runner.repl.inspect_values("manual", ["X"], []) == ({"X": "1"}, {})

    assert runner.repl.eval_cell(
        forms, (), False, cell_id="manual", snap_names=["X"]
    )[0] == "ok"
    assert runner.repl.inspect_values("manual", ["X"], []) == ({"X": "1"}, {})



@needs_escript
def test_inspect_request_over_real_jupyter_kernel_channels(tmp_path, monkeypatch):
    """End to end: real eel kernel process, execute_request snapshots and ZMQ inspect_reply."""
    pytest.importorskip("jupyter_client")
    import os

    from jupyter_client.manager import KernelManager

    from eel.kernel import install_kernelspec
    from notebook_support import Notebook
    from platform_support import ROOT

    nb = Notebook(tmp_path / "hover_e2e.ipynb", [("a", "x = 1"), ("b", "y = x + 1")])
    monkeypatch.setenv("JUPYTER_DATA_DIR", str(tmp_path / "jupyter"))
    install_kernelspec()

    environ = dict(
        os.environ,
        PYTHONPATH=str(ROOT),
        EEL_NOTEBOOK=str(nb.path),
        EEL_SAVE_WAIT="0",
    )
    environ.pop("JPY_SESSION_NAME", None)
    km = KernelManager(kernel_name="eel")
    km.start_kernel(env=environ)
    kc = km.client()
    kc.start_channels()

    def run_with_cell_id(code, cell_id):
        content = {
            "code": code,
            "silent": False,
            "store_history": True,
            "user_expressions": {},
            "allow_stdin": False,
            "stop_on_error": True,
        }
        msg = kc.session.msg("execute_request", content)
        msg["metadata"] = {"cellId": cell_id}
        kc.shell_channel.send(msg)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            reply = kc.get_shell_msg(timeout=15)
            if reply["parent_header"].get("msg_id") == msg["header"]["msg_id"]:
                assert reply["content"]["status"] == "ok", reply
                return
        raise AssertionError("timed out waiting for execute_reply")

    def inspect(code, cursor_pos, cell_id):
        content = {
            "code": code,
            "cursor_pos": cursor_pos,
            "detail_level": 0,
            "omit_sections": [],
            "metadata": {"cellId": cell_id} if cell_id is not None else {},
        }
        msg = kc.session.msg("inspect_request", content)
        kc.shell_channel.send(msg)
        msg_id = msg["header"]["msg_id"]
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            reply = kc.get_shell_msg(timeout=10)
            if (
                reply["parent_header"].get("msg_id") == msg_id
                and reply["msg_type"] == "inspect_reply"
            ):
                return reply["content"]
        raise AssertionError("timed out waiting for inspect_reply")

    try:
        kc.wait_for_ready(timeout=120)
        run_with_cell_id("x = 1", "a")
        run_with_cell_id("y = x + 1", "b")
        run_with_cell_id("x = 10", "a")

        content = inspect("y = x + 1", 4, "b")
        assert content == {
            "status": "ok",
            "found": True,
            "data": {"text/plain": "x = 1  (In [2])"},
            "metadata": {},
        }, content

        _assert_not_found(inspect("y = x  + 1", 4, "b"))
        _assert_found_text(
            inspect("_", 0, "brand-new"),
            "_ = 10  (результат In [3])",
        )
    finally:
        kc.stop_channels()
        try:
            km.shutdown_kernel(now=False)
        except Exception:
            km.shutdown_kernel(now=True)
