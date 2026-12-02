"""The name analysis, as pure functions over the IR (REVIEW-MASTER §9.2).

What a construct reads and assigns decides the join after a branch. These tests check it
on sets, without Erlang: the semantics are in `test_joins.py`, the walker itself in
`test_ir.py`.
"""

from __future__ import annotations

from eel import analysis, frontend


def _function(source: str):
    """The parameters and the body of the module's last function."""
    module = frontend.parse_module(source, "src/m.eel", "m")
    function = module.functions[-1]
    return function.params, function.body


def _reads(source: str) -> set:
    """The names the function body reads and does not bind itself (its parameters are bound)."""
    params, body = _function(source)
    return analysis.reads(body, frozenset(params))


# --- reads ---


def test_a_call_reads_its_callee():
    """The callee is a plain name field, not a child node — a read the walker cannot see
    by itself. Missing it made a call after a branch run the closure's old version."""
    assert _reads("def f():\n    g(0)\n") == {"g"}
    assert _reads("def f(x):\n    h(x, y)\n") == {"h", "y"}


def test_a_decorator_name_is_read():
    assert _reads("def f():\n    @d\n    def g(x):\n        x\n") == {"d"}


def test_every_way_of_reading_a_name_counts():
    assert _reads("def f():\n    x[1]\n") == {"x"}
    assert _reads("def f():\n    x if c else 0\n") == {"x", "c"}
    assert _reads("def f():\n    x in [2]\n") == {"x"}
    assert _reads("def f():\n    x not in y\n") == {"x", "y"}
    assert _reads("def f():\n    -x\n") == {"x"}
    assert _reads("def f():\n    x and y\n") == {"x", "y"}
    assert _reads("def f():\n    {\"k\": x}\n") == {"x"}
    assert _reads("def f():\n    (x, [y])\n") == {"x", "y"}
    assert _reads("def f():\n    x.upper()\n") == {"x"}


def test_what_a_block_assigns_is_no_longer_a_read():
    assert _reads("def f():\n    x = 1\n    x + 1\n") == set()
    assert _reads("def f():\n    x, y = 1, 2\n    x + y\n") == set()
    assert _reads("def f():\n    {\"k\": x} = {\"k\": 1}\n    x\n") == set()
    assert _reads("def f():\n    h, *t = [1]\n    h + t[0]\n") == set()


def test_a_name_assigned_only_in_a_branch_is_a_read_after_it():
    """Assigned on some paths only: the read after the branch is free, and the join catches it.
    Assigned on *every* path (a `match` whose cases all bind it) it is no longer a read."""
    assert _reads("def f(c):\n    if c:\n        x = 1\n    x\n") == {"x"}
    assert _reads("def f(v):\n    match v:\n        case 1:\n            a = 1\n        case _:\n            a = 2\n    a\n") == set()


def test_a_captured_name_is_a_read_of_the_enclosing_scope():
    assert _reads("def f():\n    lambda: x\n") == {"x"}
    assert _reads("def f():\n    def g(a):\n        a + x + y\n") == {"x", "y"}
    assert _reads("def f():\n    def g():\n        g()\n") == set()      # recursion: its own name is bound


def test_comprehension_targets_are_local_to_the_comprehension():
    assert _reads("def f(xs):\n    [x for x in xs]\n") == set()
    assert _reads("def f(m):\n    {k: v for k, v in m.items()}\n") == set()
    assert _reads("def f(xs):\n    [x for x in xs if x > y]\n") == {"y"}
    assert _reads("def f(pairs):\n    [a for a, b in pairs]\n") == set()  # a pattern target binds


def test_a_case_guard_sees_its_pattern_names():
    # `n` is bound by the pattern when the guard runs; `lim` is a free name
    assert _reads("def f(v):\n    match v:\n        case n if n > lim:\n            n\n"
                  "        case _:\n            0\n") == {"lim"}
    assert _reads("def f(v, lim):\n    match v:\n        case (Ok, n) if n > lim:\n            n\n"
                  "        case _:\n            0\n") == set()


def test_a_receive_timeout_is_read_before_the_wait():
    assert _reads("def f(ms):\n    match receive():\n        case _:\n            0\n"
                  "        case Timeout(ms):\n            1\n") == set()


# --- assigned ---


def test_assigned_names():
    assert analysis.assigned(_function("def f(c):\n    x = 1\n    y = 2\n")[1]) == {"x", "y"}
    assert analysis.assigned(_function("def f(c):\n    a, *b = [1]\n")[1]) == {"a", "b"}
    assert analysis.assigned(_function("def f(d):\n    {\"k\": x} = d\n")[1]) == {"x"}


def test_a_nested_def_assigns_its_name_and_keeps_its_own_locals():
    assert analysis.assigned(_function("def f():\n    def g(a):\n        t = a\n")[1]) == {"g"}


def test_a_branch_assigns_the_union_and_a_match_adds_its_pattern_names():
    assert analysis.assigned(_function("def f(c):\n    if c:\n        a = 1\n    else:\n        b = 2\n")[1]) == {"a", "b"}
    assert analysis.assigned(_function("def f(v):\n    match v:\n        case (x, y):\n            z = 1\n"
                                       "        case _:\n            w = 2\n")[1]) == {"x", "y", "z", "w"}
    assert analysis.assigned(_function("def f(v):\n    match receive():\n        case (Ok, v):\n            1\n"
                                       "        case Timeout(ms):\n            t = 2\n")[1]) == {"v", "t"}


def test_comprehension_targets_are_not_assignments_of_the_scope():
    assert analysis.assigned(_function("def f(xs):\n    [x for x in xs]\n")[1]) == set()
    assert analysis.scope_locals((), _function("def f(xs):\n    [x for x in xs]\n")[1]) == frozenset()


# --- definitely assigned ---


def test_definitely_assigned_through_a_branch():
    no_else = _function("def f(c):\n    if c:\n        x = 1\n")[1][0]
    with_else = _function("def f(c):\n    if c:\n        x = 1\n    else:\n        x = 2\n")[1][0]
    partial = _function("def f(c):\n    if c:\n        x = 1\n    else:\n        y = 2\n")[1][0]
    assert analysis.definitely(no_else) == set()
    assert analysis.definitely(with_else) == {"x"}
    assert analysis.definitely(partial) == set()


def test_definitely_assigned_through_a_match():
    """Only what every case binds — a pattern's names count for their own case."""
    both = _function("def f(v):\n    match v:\n        case (a, b):\n            c = 1\n"
                     "        case _:\n            c = 2\n")[1][0]
    only_one = _function("def f(v):\n    match v:\n        case x:\n            1\n"
                         "        case _:\n            2\n")[1][0]
    timed = _function("def f():\n    match receive():\n        case (Ok, v):\n            1\n"
                      "        case Timeout(ms):\n            1\n")[1][0]
    assert analysis.definitely(both) == {"c"}       # a and b exist on the first path only
    assert analysis.definitely(only_one) == set()
    assert analysis.definitely(timed) == set()


def test_a_trailing_branch_of_a_branch_counts():
    """`if c: (if d: x = 1 else: x = 2) else: x = 3` assigns x on every path."""
    body = _function("def f(c, d):\n    if c:\n        if d:\n            x = 1\n"
                     "        else:\n            x = 2\n    else:\n        x = 3\n")[1]
    assert analysis.definitely(body[0]) == {"x"}
    inner_open = _function("def f(c, d):\n    if c:\n        if d:\n            x = 1\n"
                           "    else:\n        x = 3\n")[1]
    assert analysis.definitely(inner_open[0]) == set()


def test_block_definite_assignment_is_the_union():
    body = _function("def f(c):\n    a = 1\n    if c:\n        b = 1\n")[1]
    assert analysis.definitely_block(body) == {"a"}


# --- liveness: the join of a mid-body branch is read-after ∩ assigned ---


def _join(source: str, index: int) -> set:
    _, body = _function(source)
    live_after = analysis.live_outs(body, set())[index]
    return live_after & analysis.assigned(body[index])


def test_the_join_sees_every_way_of_reading():
    for tail in ("x[1]", "x if True else 0", "x in [2]", "x[0] + x[1]", "f(x)", "-x"):
        assert _join(f"def f(c):\n    x = [1]\n    if c:\n        x = [2]\n    {tail}\n", 1) == {"x"}, tail


def test_the_join_sees_a_call_of_the_name():
    """REVIEW §1.0's family: a closure reassigned in a branch and called after it."""
    assert _join("def f(c):\n    g = lambda: 1\n    if c:\n        g = lambda: 2\n    g()\n", 1) == {"g"}


def test_the_join_sees_a_name_bound_by_a_dict_pattern_after_the_branch():
    source = ("def f(c):\n    if c:\n        y = 1\n    else:\n        y = 2\n"
              "    {\"k\": z} = {\"k\": 3}\n    y + z\n")
    assert _join(source, 0) == {"y"}


def test_a_name_read_only_inside_its_own_branch_is_not_joined():
    assert _join("def f(c):\n    if c:\n        t = 10\n        r = t + 1\n    else:\n        r = 0\n"
                 "    r\n", 0) == {"r"}


def test_a_name_never_read_after_the_branch_is_not_joined():
    assert _join("def f(c):\n    if c:\n        x = 1\n    5\n", 0) == set()


def test_liveness_runs_backwards_through_a_block():
    body = _function("def f(c):\n    a = 1\n    b = a + c\n    a + b\n")[1]
    assert analysis.live_outs(body, set()) == [{"a", "c"}, {"a", "b"}, set()]


# --- scopes ---


def test_scope_locals_are_parameters_plus_every_assignment():
    params, body = _function("def f(a, b):\n    if a:\n        c = 1\n    d = lambda: b\n")
    assert analysis.scope_locals(params, body) == frozenset({"a", "b", "c", "d"})


def test_fun_arities_of_nested_defs():
    params, body = _function("def f(x):\n    def g(a):\n        a\n    def h(a, b):\n        a\n"
                             "    def g(a, b, c):\n        a\n")
    assert analysis.fun_arities(params, body) == {"g": {1, 3}, "h": {2}}
    # a name also assigned otherwise, or a parameter, is an ordinary variable
    _, body = _function("def f(g):\n    def g(a):\n        a\n")
    assert analysis.fun_arities(("g",), body) == {}
    _, body = _function("def f():\n    def g(a):\n        a\n    g = 1\n")
    assert analysis.fun_arities((), body) == {}
    _, body = _function("def f(v):\n    match v:\n        case g:\n            1\n"
                        "        case _:\n            0\n    def g(a):\n        a\n")
    assert analysis.fun_arities((), body) == {}
