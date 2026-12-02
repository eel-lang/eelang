"""What names a construct reads and assigns — pure functions over the IR.

Everything here is computed through the one walker of :mod:`eel.visit` with the roles of
:mod:`eel.ir`: a `Var` in expression role is a read, a name in pattern role is a binding,
parameters and comprehension targets bind what follows them. The scoping constructs are
listed in `SCOPE_RULES`; a statement class missing from `ASSIGN_RULES` or `DEFINITE_RULES`
raises, so a new statement cannot be silently mis-analysed.

Scopes are flat (Python's function scope): a name is local to a function when it is a
parameter or is assigned *anywhere* in the body. Everything else is looked up outside.

- ``reads(node, bound)`` — the names read and not bound inside the construct. A nested
  function contributes its free names (captured by value at the definition point).
- ``assigned(stmts)`` — the names a block may assign (its locals, parameters aside).
- ``definitely(stmt)`` — the names a statement assigns on every path.
- ``live_outs(stmts, live_after)`` — per statement, the names read after it and not
  reassigned first: what a branch in the middle of a body must hand on (the join).
"""

from __future__ import annotations

from . import ir
from .errors import CompilerBug
from .ir import BLOCK, EXPR, PARAMS, PATTERN
from .visit import children, fields


# --- bindings ---


def pattern_names(pat) -> tuple:
    """The names a pattern binds, in order of appearance (repeats included)."""
    if pat is None:
        return ()
    cls = type(pat)
    if cls in (ir.PName, ir.PStar):
        return (pat.name,)
    if cls is ir.PMap:
        return tuple(n for item, _ in children(pat) for n in pattern_names(item.value))
    if cls in (ir.PTuple, ir.PList, ir.OrPattern):
        return tuple(n for item, _ in children(pat) for n in pattern_names(item))
    if cls in (ir.Wildcard, ir.TypePattern, ir.Int, ir.Float, ir.String, ir.AtomLit,
               ir.Bool, ir.Nil):
        return ()
    raise CompilerBug(f"no pattern names rule for {cls.__name__}")


def pattern_keys(pat):
    """The key expressions of a pattern (the keys of a dictionary pattern are literals)."""
    if pat is None:
        return
    cls = type(pat)
    if cls is ir.PMap:
        for item, _ in children(pat):
            yield item.key
            yield from pattern_keys(item.value)
    elif cls in (ir.PTuple, ir.PList, ir.OrPattern):
        for item, _ in children(pat):
            yield from pattern_keys(item)


def scope_locals(params, body) -> frozenset:
    """The local names of a function scope: its parameters and everything its body assigns."""
    return frozenset(params) | assigned(body)


# --- reads ---


def reads(node, bound=frozenset()) -> set:
    """The names read inside the construct and not bound inside it."""
    out = set()
    if isinstance(node, tuple):
        _read_block(node, frozenset(bound), out)
    else:
        _read(node, frozenset(bound), out)
    return out


def _read_block(stmts, bound, out) -> None:
    """A statement list: a name definitely assigned by an earlier statement is bound."""
    for s in stmts:
        _read(s, bound, out)
        bound = bound | definitely(s)


def _read(node, bound, out) -> None:
    if node is None:
        return
    cls = type(node)
    if cls is ir.Var:
        if node.name not in bound:
            out.add(node.name)
        return
    rule = SCOPE_RULES.get(cls)
    if rule is not None:
        rule(node, bound, out)
        return
    for name, value, role in fields(node):
        if value is None or role is None or role in (PATTERN, PARAMS):
            continue
        if role is BLOCK:
            _read_block(value, bound, out)
        elif isinstance(value, ir.Node):
            _read(value, bound, out)
        else:
            for item in value:
                _read(item, bound, out)


def _read_lambda(node, bound, out):
    _read(node.body, bound | frozenset(node.params), out)


def _read_nested_def(node, bound, out):
    for dec in node.decorators:
        _read(dec, bound, out)
    inner = bound | frozenset(node.params) | {node.name} | assigned(node.body)
    _read_block(node.body, inner, out)


def _read_assign(node, bound, out):
    _read(node.value, bound, out)
    for key in pattern_keys(node.target):
        _read(key, bound, out)


def _read_case(node, bound, out):
    inner = bound | frozenset(pattern_names(node.pattern))
    for key in pattern_keys(node.pattern):
        _read(key, bound, out)
    _read(node.guard, inner, out)
    _read_block(node.body, inner, out)


def _read_comprehension(node, bound, out):
    bound = frozenset(bound)
    for q in node.qualifiers:
        if isinstance(q, ir.Gen):
            _read(q.iter, bound, out)
            bound = bound | frozenset(pattern_names(q.target))
        elif isinstance(q, ir.MapGen):
            _read(q.map, bound, out)
            bound = bound | frozenset(pattern_names(q.key)) | frozenset(pattern_names(q.value))
        else:
            _read(q.expr, bound, out)
    if isinstance(node, ir.DictComp):
        _read(node.key, bound, out)
    _read(node.element if isinstance(node, ir.ListComp) else node.value, bound, out)


def _read_call(node, bound, out):
    """A call reads its callee like a name: a local closure, a module function, an import.
    The callee is a plain name field, not a child node — without this rule a call after a
    branch would not keep the branch's new version of the closure alive (the join)."""
    if node.name not in bound:
        out.add(node.name)
    for arg in node.args:
        _read(arg, bound, out)


def _read_name(node, bound, out):
    """A bare name in a decorator position (``@d``) is a read of that name."""
    if node.name not in bound:
        out.add(node.name)


SCOPE_RULES = {
    ir.Lambda: _read_lambda,
    ir.NestedDef: _read_nested_def,
    ir.Assign: _read_assign,
    ir.Case: _read_case,
    ir.ListComp: _read_comprehension,
    ir.DictComp: _read_comprehension,
    ir.Call: _read_call,
    ir.FunRef: _read_name,
}


# --- assignments ---


def assigned(node) -> set:
    """The names a statement or a block may assign — the locals it introduces. A nested
    function's own assignments are its own; comprehension targets are comprehension-local."""
    if node is None:
        return set()
    if isinstance(node, tuple):
        out = set()
        for s in node:
            out |= assigned(s)
        return out
    if not isinstance(node, ir.Stmt):
        return set()  # expressions assign nothing in the enclosing scope
    rule = ASSIGN_RULES.get(type(node))
    if rule is None:
        raise CompilerBug(f"no assignment rule for statement {type(node).__name__}")
    return rule(node)


def _assigns(node):
    return pattern_names(node.target)


def _assign_branch(node):
    out = set()
    for b in node.branches:
        out |= assigned(b.body)
    return out | assigned(node.orelse)


def _assign_match(node):
    out = assigned(node.after.body) if node.after is not None else set()
    for c in node.cases:
        out |= set(pattern_names(c.pattern)) | assigned(c.body)
    return out


def _assigns_nothing(node):
    return set()


ASSIGN_RULES = {
    ir.Assign: lambda node: set(_assigns(node)),
    ir.NestedDef: lambda node: {node.name},
    ir.If: _assign_branch,
    ir.Match: _assign_match,
    ir.ExprStmt: _assigns_nothing,
    ir.Return: _assigns_nothing,
}


# --- definite assignment and liveness ---


def definitely(node) -> set:
    """The names a statement assigns on every path through it."""
    rule = DEFINITE_RULES.get(type(node))
    if rule is None:
        raise CompilerBug(f"no definite-assignment rule for statement {type(node).__name__}")
    return rule(node)


def definitely_block(stmts) -> set:
    out = set()
    for s in stmts:
        out |= definitely(s)
    return out


def _definitely_branch(node):
    if not node.orelse:
        return set()  # the path without else assigns nothing
    paths = [definitely_block(b.body) for b in node.branches] + [definitely_block(node.orelse)]
    return set.intersection(*paths) if paths else set()


def _definitely_match(node):
    paths = [set(pattern_names(c.pattern)) | definitely_block(c.body) for c in node.cases]
    if node.after is not None:
        paths.append(definitely_block(node.after.body))
    return set.intersection(*paths) if paths else set()


DEFINITE_RULES = {
    ir.Assign: lambda node: set(pattern_names(node.target)),
    ir.NestedDef: lambda node: {node.name},
    ir.If: _definitely_branch,
    ir.Match: _definitely_match,
    ir.ExprStmt: _assigns_nothing,
    ir.Return: _assigns_nothing,
}


def live_outs(stmts, live_after) -> list:
    """For each statement of a block: the names read after it and not definitely
    reassigned first — with ``live_after`` live at the end of the block."""
    live = set(live_after)
    outs = [None] * len(stmts)
    for i in range(len(stmts) - 1, -1, -1):
        outs[i] = set(live)
        live = (live - definitely(stmts[i])) | reads(stmts[i])
    return outs


# --- nested definitions (a call of one is checked statically) ---


def own_statements(stmts):
    """Every statement of a block and of its branches — but nothing inside a nested
    function, which is a scope of its own."""
    for s in stmts:
        yield s
        if isinstance(s, ir.If):
            for b in s.branches:
                yield from own_statements(b.body)
            yield from own_statements(s.orelse)
        elif isinstance(s, ir.Match):
            for c in s.cases:
                yield from own_statements(c.body)
            if s.after is not None:
                yield from own_statements(s.after.body)


def fun_arities(params, body) -> dict:
    """The names bound only by nested `def`s in a scope → their arities. Such a name is
    always a closure, so a call of it with another arity is a compile error, not a crash."""
    defs, other = {}, set()
    for s in own_statements(body):
        if isinstance(s, ir.NestedDef):
            defs.setdefault(s.name, set()).add(len(s.params))
        elif isinstance(s, ir.Assign):
            other |= set(pattern_names(s.target))
        elif isinstance(s, ir.Match):
            for c in s.cases:
                other |= set(pattern_names(c.pattern))
    return {name: arities for name, arities in defs.items()
            if name not in other and name not in set(params)}
