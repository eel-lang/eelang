"""The generator: IR → the Erlang Abstract Format.

Three things are kept apart on purpose:

- *what a construct reads and assigns* is decided by :mod:`eel.analysis` — pure functions
  over the one IR walker; nothing here walks the tree to find a name;
- *whether a block's value and names are needed afterwards* is the continuation
  (``Kont``) given to ``emit_block``. A branch that is the last statement of a block
  continues with that block's continuation — so a trailing `elif` in the middle of a
  function, a nested `if` and a notebook cell all keep their bindings;
- *the emission itself* only mints names and builds forms. Versions never repeat within
  a function (the counters only grow, in every branch), so a name is never minted twice.

Scopes are flat, as in Python: a name is local to a function when it is a parameter or
is assigned somewhere in its body; a local read before it is definitely assigned is a
compile error; a name that is not a local is looked up outside (an enclosing function —
captured by value — a module function, an import, a builtin).

Expressions emit to exactly one form; only statements may prepend a binding.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import analysis, ir
from .errors import CompilerBug, EelError
from .forms import (
    atom, attribute, bin_, call_, case_, clause, cons, empty_bin, float_, fun_, function_,
    generate, int_, key_form, lc, list_, local_fun, map_, map_field_assoc, map_field_exact,
    match_, mc, m_generate, named_fun, nil, op, receive_, remote_call, remote_fun, remote_zero,
    tuple_, unary_op, var,
)
from .term import Atom
from .visit import walk

# Built-in functions: available until the user defines the name themselves.
BUILTINS = frozenset({"print", "zip", "enumerate", "range", "len", "send", "self", "spawn"})

RESERVED_NAMES = frozenset({"receive", "Timeout", "eel_rt", "__eel_match__", "__eel_key__"})

COMPILE_OPTS = [
    Atom("no_auto_import"),
    Atom("nowarn_ignored"),
    Atom("nowarn_unused_vars"),
    Atom("nowarn_unused_function"),
    Atom("nowarn_nomatch"),
    Atom("inline"),
]

_OP_SYMBOL = {
    "Add": "+", "Sub": "-", "Mult": "*", "Div": "/",
    "Eq": "==", "NotEq": "/=", "Lt": "<", "LtE": "=<", "Gt": ">", "GtE": ">=",
}
_COMPARE = {"Lt": "lt", "LtE": "le", "Gt": "gt", "GtE": "ge"}
_COMPARISONS = set(_COMPARE) | {"Eq", "NotEq"}
_RUNTIME = {"FloorDiv": "floordiv", "Mod": "mod", "Pow": "pow"}
_GUARD_BINOPS = {"Add", "Sub", "Mult", "Div", "Eq", "NotEq", "Lt", "LtE", "Gt", "GtE"}
#: How an operator is written in eel — for the errors that talk about it.
_OP_SOURCE = {**_OP_SYMBOL, "Mod": "%", "FloorDiv": "//", "Pow": "**"}
_LITERALS = (ir.Int, ir.Float, ir.String, ir.AtomLit, ir.Bool, ir.Nil)

_TYPE_GUARDS = {
    "int": "is_integer", "float": "is_float", "bool": "is_boolean", "str": "is_binary",
    "list": "is_list", "tuple": "is_tuple", "dict": "is_map",
}


def variable_name(name: str) -> Atom:
    """``x`` → ``X``, ``my_list`` → ``My_list``."""
    return Atom(name[0].upper() + name[1:])


@dataclass(frozen=True)
class Kont:
    """What a block's continuation needs: its value, and the names whose current
    versions must be visible afterwards (in this order).

    A function body is ``Kont(True, ())`` — its value is the function's result and
    nothing outlives it. A branch in the middle of a body is ``Kont(False, join)`` — only
    the live names it assigns. A notebook cell is ``Kont(True, every_name)`` — the next
    cells continue it.
    """
    value: bool
    escape: tuple


@dataclass
class Ctx:
    """What is constant across one build (or one cell in shell mode)."""
    imports: dict = field(default_factory=dict)
    module_defs: frozenset = frozenset()
    module_name: str = "m"
    shell: bool = False
    later_defs: set = field(default_factory=set)  # shell: defined later in this cell


class Names:
    """The names minted in one function (or one shell session): version counters that
    only grow, a temp counter, and the captures — a captured variable cannot be rebound."""

    def __init__(self):
        self.taken: dict = {}
        self.temp: int = 0
        self.captured: set = set()  # (id of the scope owning the variable, name)

    def version(self, name: str) -> Atom:
        """A fresh Erlang name for a binding (`N`, `N@1`, …)."""
        base = variable_name(name)
        count = self.taken.get(base, 0)
        new = base if count == 0 else Atom(f"{base}@{count}")
        self.taken[base] = count + 1
        return new

    def fresh(self, kind: str) -> Atom:
        """A compiler temp: ``_eel@<kind><n>``."""
        self.temp += 1
        return Atom(f"_eel@{kind}{self.temp}")


class Scope:
    """The names visible at a point of a body: the locals (flat, the whole function)
    and, among them, the ones definitely assigned so far, with their current versions."""

    def __init__(self, names: Names, parent: "Scope | None", locals_, is_function: bool):
        self.names = names
        self.parent = parent
        self.locals = frozenset(locals_)
        self.is_function = is_function
        self.vars: dict = {}
        self.root = self if is_function or parent is None else parent.root
        self.fun_arities: dict = {}  # names bound only by nested defs → their arities

    def fork(self) -> "Scope":
        """The same scope at a branch: the same names, its own assignments."""
        other = Scope(self.names, self.parent, self.locals, self.is_function)
        other.vars = dict(self.vars)
        other.root = self.root
        other.fun_arities = self.fun_arities
        return other

    def bind(self, name: str, line: int, reuse: bool = False) -> Atom:
        """A new version of a local (or, for ``reuse``, the one an earlier alternative
        of an or-pattern already bound)."""
        if reuse and name in self.vars:
            return self.vars[name]
        if (id(self.root), name) in self.names.captured:
            raise EelError(
                f"{line}: name {name!r} is captured by a closure and cannot be rebound"
            )
        new = self.names.version(name)
        self.vars[name] = new
        return new


# --- the generator ---


class Gen:
    def __init__(self, ctx: Ctx, names: Names | None = None):
        self.ctx = ctx
        self.names = names if names is not None else Names()

    # --- scopes and names ---

    def scope(self, parent: "Scope | None", params, body) -> Scope:
        """The scope of a function body: a module function, a nested def, a lambda
        (an expression body assigns nothing)."""
        scope = Scope(self.names, parent, analysis.scope_locals(params, body), is_function=True)
        if isinstance(body, tuple):
            scope.fun_arities = analysis.fun_arities(params, body)
        return scope

    def bind_params(self, scope: Scope, params, line: int) -> list:
        return [var(line, scope.bind(p, line)) for p in params]

    def lookup(self, scope: Scope, name: str, line: int):
        """The current version of a local — in this scope or in an enclosing function
        (the name is then captured by value at this point) — or None: not a local."""
        s, crossed = scope, False
        while s is not None:
            if name in s.vars:
                if crossed:
                    self.names.captured.add((id(s.root), name))
                return s.vars[name]
            if name in s.locals:
                hint = ""
                if self.ctx.shell and any(n == name for n, _ in self.ctx.later_defs):
                    hint = " (defined below in this cell — move it up)"
                raise EelError(f"{line}: name {name!r} is used before it is assigned{hint}")
            crossed = crossed or s.is_function
            s = s.parent
        return None

    def module_arities(self, name: str) -> list:
        return sorted(a for (n, a) in self.ctx.module_defs if n == name)

    def resolve_free(self, scope: Scope, name: str, line: int) -> None:
        """A name read inside a closure must be resolvable where the closure is defined
        (capture is by value at the definition point)."""
        if (self.lookup(scope, name, line) is not None or name in self.ctx.imports
                or name in BUILTINS or self.module_arities(name)):
            return
        raise EelError(f"{line}: name {name!r} is not defined")

    # --- blocks ---

    def emit_body(self, scope: Scope, stmts, kont: Kont, line: int) -> list:
        """A clause body is never empty: a body with nothing to say (`pass`) is `None`."""
        return self.emit_block(scope, stmts, kont, line) or [atom(line, "nil")]

    def emit_block(self, scope: Scope, stmts, kont: Kont, line: int = 0) -> list:
        """The forms of a statement block, ending with what its continuation needs. The
        value of an empty block is `None` — the atom `nil`, which is not the empty list."""
        if not stmts:
            return self.export(scope, [atom(line, "nil")] if kont.value else [], kont, line)
        lives = analysis.live_outs(stmts, set(kont.escape))
        out = []
        for i, s in enumerate(stmts):
            if i == len(stmts) - 1:
                out += self.emit_tail(scope, s, kont)
            else:
                out += self.emit_stmt(scope, s, lives[i])
        return out

    def export(self, scope: Scope, forms: list, kont: Kont, line: int) -> list:
        """End a block with its outputs. ``forms`` ends with the value when the
        continuation needs one; one escaped name is handed on bare, several as a tuple;
        the value and the names go together as ``{Value, {Names}}``."""
        if not kont.escape:
            return forms
        for n in kont.escape:
            if n not in scope.vars:
                raise EelError(f"{line}: {n!r} may be unbound at the end of the block")
        exports = [var(line, scope.vars[n]) for n in kont.escape]
        if not kont.value:
            return forms + [exports[0] if len(exports) == 1 else tuple_(line, exports)]
        # the value goes into a tuple: a trailing assignment keeps its binding (a match is a
        # statement, not an expression, for erl_eval) and hands on its variable; a complex
        # pattern hands on the temp it matched
        value = forms[-1]
        if value[0] == Atom("match"):
            value = value[2] if is_var(value[2]) else value[3]
            return forms + [tuple_(line, [value, tuple_(line, exports)])]
        return forms[:-1] + [tuple_(line, [value, tuple_(line, exports)])]

    def emit_tail(self, scope: Scope, s, kont: Kont) -> list:
        """The last statement of a block: its value is the block's value."""
        line = s.line
        if isinstance(s, (ir.If, ir.Match)):
            pre, form, _ = self.emit_branch(scope, s, kont)
            return pre + [form]  # the branch's value already is the block's outputs
        if isinstance(s, ir.Return):
            if not kont.value:
                raise EelError(f"{line}: return is allowed only in tail position")
            forms = [self.emit_expr(scope, s.value)]
        elif isinstance(s, ir.ExprStmt):
            forms = [self.emit_expr(scope, s.value)]
        elif isinstance(s, ir.Assign):
            forms = self.assign(scope, s, want_value=kont.value)
        elif isinstance(s, ir.NestedDef):
            forms = [self.nested_def(scope, s)[1]]
        else:
            raise CompilerBug(f"cannot end a block with {type(s).__name__}")
        return self.export(scope, forms, kont, line)

    def emit_stmt(self, scope: Scope, s, live_after: set) -> list:
        """A statement in the middle of a body: no value; a branch hands on the live
        names it assigns (the join)."""
        line = s.line
        if isinstance(s, (ir.If, ir.Match)):
            join = tuple(sorted(set(live_after) & analysis.assigned(s)))
            pre, form, _ = self.emit_branch(scope, s, Kont(False, join))
            if not join:
                return pre + [form]
            fresh = [scope.bind(name, line) for name in join]
            pattern = var(line, fresh[0]) if len(fresh) == 1 else tuple_(
                line, [var(line, v) for v in fresh])
            return pre + [match_(line, pattern, form)]
        if isinstance(s, ir.Return):
            raise EelError(f"{line}: return is allowed only in tail position")
        if isinstance(s, ir.ExprStmt):
            return [self.emit_expr(scope, s.value)]
        if isinstance(s, ir.Assign):
            return self.assign(scope, s, want_value=False)
        if isinstance(s, ir.NestedDef):
            return [self.nested_def(scope, s)[1]]
        raise CompilerBug(f"cannot generate a statement for {type(s).__name__}")

    def assign(self, scope: Scope, s: ir.Assign, want_value: bool) -> list:
        """``Pattern = Value``. The value of an assignment is its right-hand side, so a
        complex pattern is matched through a temp when the value is needed."""
        line = s.line
        value = self.emit_expr(scope, s.value)
        pattern = self.pattern_form(s.target, scope)
        if want_value and not isinstance(s.target, (ir.PName, ir.Wildcard)):
            temp = self.names.fresh("v")
            return [match_(line, var(line, temp), value), match_(line, pattern, var(line, temp))]
        return [match_(line, pattern, value)]

    def emit_branch(self, scope: Scope, s, kont: Kont):
        """An `if` or a `match` under a continuation → (the forms before it, its form,
        the scopes of its leaves). The form's value is exactly the continuation's
        outputs: a mid-body branch hands its join to the continuation the same way a
        trailing one hands the block's value on."""
        self.check_join(scope, s, kont)
        leaves = []
        if isinstance(s, ir.If):
            pre, form = self.emit_if(scope, s, 0, kont, leaves)
        else:
            pre, form = self.emit_match(scope, s, kont, leaves)
        return pre, form, leaves

    def check_join(self, scope: Scope, s, kont: Kont) -> None:
        """Every name the continuation needs must come out of every path: it was bound
        before the branch, or each branch assigns it on every path of its own."""
        if isinstance(s, ir.If):
            paths = [analysis.definitely_block(b.body) for b in s.branches]
            paths.append(analysis.definitely_block(s.orelse))
        else:
            paths = [set(analysis.pattern_names(c.pattern)) | analysis.definitely_block(c.body)
                     for c in s.cases]
            if s.after is not None:
                paths.append(analysis.definitely_block(s.after.body))
        for name in kont.escape:
            if name not in scope.vars and any(name not in path for path in paths):
                raise EelError(
                    f"{s.line}: {name!r} is assigned only in some branches "
                    "and may be unbound after"
                )

    def emit_if(self, scope: Scope, s: ir.If, index: int, kont: Kont, leaves: list):
        """The branch chain ``case truthy(c) of true -> …; false -> <next branch> end``.
        A later condition is emitted where it runs — inside the false branch."""
        line = s.line
        b = s.branches[index]
        subject = self.truthy(scope, b.condition)
        then_scope = scope.fork()
        then_body = self.emit_body(then_scope, b.body, kont, b.line)
        leaves.append(then_scope)
        if index + 1 < len(s.branches):
            pre, inner = self.emit_if(scope, s, index + 1, kont, leaves)
            else_body = pre + [inner]
        else:
            else_scope = scope.fork()
            else_body = self.emit_body(else_scope, s.orelse, kont, line)
            leaves.append(else_scope)
        # The nested (elif) case is marked with its own branch's line: the outer `if` line
        # is already marked, so a nested case marked with it would never take a breakpoint.
        case_line = line if index == 0 else b.line
        return [], case_(case_line, subject, [
            clause(b.line, [atom(b.line, "true")], [], then_body),
            clause(line, [atom(line, "false")], [], else_body),
        ])

    def emit_match(self, scope: Scope, s: ir.Match, kont: Kont, leaves: list):
        line = s.line
        is_receive = isinstance(s.subject, ir.Receive)
        subject = None if is_receive else self.emit_expr(scope, s.subject)
        clauses = []
        for c in s.cases:
            alt = scope.fork()
            alternatives = self.case_patterns(c.pattern, alt)
            # the body is emitted once: every alternative binds the same names to the same
            # versions, so one body serves all of them (emitting it again on the same scope
            # would read the versions the first emission minted — unbound in that clause)
            body = self.emit_body(alt, c.body, kont, c.line)
            for pattern, type_guards in alternatives:
                clauses.append(clause(c.line, [pattern], self.guard_sequence(c, alt, type_guards), body))
            leaves.append(alt)
        if s.after is not None:
            # the timeout is evaluated before the wait, in the scope before the branch
            timeout = self.emit_expr(scope, s.after.timeout)
            after_scope = scope.fork()
            after_body = self.emit_body(after_scope, s.after.body, kont, s.after.line)
            leaves.append(after_scope)
            return [], receive_(line, clauses, timeout, after_body)
        if is_receive:
            if not clauses:
                raise EelError(f"{line}: receive without case clauses")
            return [], receive_(line, clauses)
        return [], case_(line, subject, clauses)

    # --- closures ---

    def nested_def(self, scope: Scope, s: ir.NestedDef):
        """``F = fun F(X) -> … end`` — a named fun, so recursion works; the decorators
        apply to the value at once. → (the name's version, the binding form)."""
        line = s.line
        if s.name in RESERVED_NAMES:
            raise EelError(f"{line}: name {s.name!r} is reserved by the compiler")
        free = analysis.reads(s.body, frozenset(s.params) | {s.name} | analysis.assigned(s.body))
        for dec in s.decorators:
            free |= analysis.reads(dec)
        for name in sorted(free):
            self.resolve_free(scope, name, line)
        name = scope.bind(s.name, line)
        child = self.scope(scope, s.params, s.body)
        params = self.bind_params(child, s.params, line)
        child.vars[s.name] = name  # recursion: the body sees the fun's own name
        body = self.emit_body(child, s.body, Kont(True, ()), line)
        value = named_fun(line, name, [clause(line, params, [], body)])
        for dec in reversed(s.decorators):
            value = call_(line, decorator_value(dec, self, scope), [value])
        return name, match_(line, var(line, name), value)

    def lambda_(self, scope: Scope, e: ir.Lambda):
        for name in sorted(analysis.reads(e.body, frozenset(e.params))):
            self.resolve_free(scope, name, e.line)
        child = self.scope(scope, e.params, e.body)
        params = self.bind_params(child, e.params, e.line)
        return fun_(e.line, [clause(e.line, params, [], [self.emit_expr(child, e.body)])])

    # --- patterns ---

    def case_patterns(self, pattern, scope: Scope) -> list:
        """A case pattern → [(pattern form, type-pattern guards)]: one per alternative of
        an or-pattern, every alternative binding the same names."""
        if isinstance(pattern, ir.OrPattern):
            sets = [frozenset(analysis.pattern_names(p)) for p in pattern.patterns]
            if any(one != sets[0] for one in sets[1:]):
                raise EelError(
                    f"{pattern.line}: or-pattern alternatives must bind the same names"
                )
            return [self.pattern_with_guards(p, scope if i == 0 else scope.fork(), reuse=i > 0)
                    for i, p in enumerate(pattern.patterns)]
        return [self.pattern_with_guards(pattern, scope)]

    def pattern_with_guards(self, pat, scope: Scope, reuse: bool = False):
        """A case pattern → (form, type-pattern guards); the only place type patterns live."""
        line = pat.line
        if isinstance(pat, ir.TypePattern):
            binder = self.names.fresh("tp")
            check = remote_call(line, "erlang", _TYPE_GUARDS[pat.checker], [var(line, binder)])
            return var(line, binder), [check]
        if isinstance(pat, (ir.PList, ir.PTuple)):
            forms, guards = [], []
            for item in pat.items:
                form, more = self.pattern_with_guards(item, scope, reuse)
                forms.append(form)
                guards.extend(more)
            if isinstance(pat, ir.PTuple):
                return tuple_(line, forms), guards
            return list_forms(pat, forms), guards
        if isinstance(pat, ir.PMap):
            fields, guards = [], []
            for item in pat.items:
                form, more = self.pattern_with_guards(item.value, scope, reuse)
                fields.append(map_field_exact(line, self.emit_expr(scope, item.key), form))
                guards.extend(more)
            return map_(line, fields), guards
        return self.pattern_form(pat, scope, reuse), []

    def pattern_form(self, pat, scope: Scope, reuse: bool = False):
        line = pat.line
        if isinstance(pat, ir.TypePattern):
            raise EelError(f"{line}: a type pattern is only allowed in match/case")
        if isinstance(pat, ir.OrPattern):
            raise EelError(f"{line}: an or-pattern is only allowed as a whole case pattern")
        if isinstance(pat, (ir.PName, ir.PStar)):
            return var(line, scope.bind(pat.name, line, reuse))
        if isinstance(pat, ir.PTuple):
            return tuple_(line, [self.pattern_form(i, scope, reuse) for i in pat.items])
        if isinstance(pat, ir.PList):
            return self.list_pattern(pat, scope, reuse)
        if isinstance(pat, ir.Wildcard):
            return var(line, "_")
        if isinstance(pat, ir.PMap):
            return map_(line, [
                map_field_exact(line, self.emit_expr(scope, item.key),
                                self.pattern_form(item.value, scope, reuse))
                for item in pat.items
            ])
        if isinstance(pat, _LITERALS):
            return self.emit_expr(scope, pat)
        raise CompilerBug(f"cannot generate a pattern for {type(pat).__name__}")

    def list_pattern(self, pat: ir.PList, scope: Scope, reuse: bool = False):
        """``[h, *t]`` — a cons chain; the star is one and last (the frontend saw to it)."""
        line = pat.line
        items = list(pat.items)
        if items and isinstance(items[-1], ir.PStar):
            tail = items.pop()
            form = var(tail.line, scope.bind(tail.name, tail.line, reuse))
        else:
            form = nil(line)
        for item in reversed(items):
            form = cons(line, self.pattern_form(item, scope, reuse), form)
        return form

    # --- expressions: one form each ---

    def emit_expr(self, scope: Scope, e):
        """Control flow (`and`, `or`, `a if c else b`, stdlib method dispatch) is a
        `case` — never a runtime call with eagerly evaluated arguments."""
        line = e.line
        if isinstance(e, ir.Int):
            return int_(line, e.value)
        if isinstance(e, ir.Float):
            return float_(line, e.value)
        if isinstance(e, ir.String):
            return bin_(line, e.value)
        if isinstance(e, ir.AtomLit):
            return atom(line, e.name)
        if isinstance(e, ir.Bool):
            return atom(line, "true" if e.value else "false")
        if isinstance(e, ir.Nil):
            return atom(line, "nil")
        if isinstance(e, ir.Var):
            return self.var_form(scope, e)
        if isinstance(e, ir.Tuple):
            return tuple_(line, [self.emit_expr(scope, x) for x in e.items])
        if isinstance(e, ir.List):
            return list_(line, [self.emit_expr(scope, x) for x in e.items])
        if isinstance(e, ir.Dict):
            return map_(line, [map_field_assoc(line, self.emit_expr(scope, item.key),
                                               self.emit_expr(scope, item.value))
                               for item in e.items])
        if isinstance(e, ir.UnaryOp):
            return self.unary(scope, e)
        if isinstance(e, ir.BinOp):
            return self.binop(scope, e)
        if isinstance(e, ir.BoolOp):
            return self.boolop(scope, e)
        if isinstance(e, ir.Compare):  # `in` / `not in`
            right = self.emit_expr(scope, e.right)
            found = remote_call(line, "eel_rt", "contains",
                                [right, self.emit_expr(scope, e.left)])
            return found if e.op == "In" else remote_call(line, "eel_rt", "not_", [found])
        if isinstance(e, ir.Merge):
            return remote_call(line, "maps", "merge", [self.emit_expr(scope, e.left),
                                                       self.emit_expr(scope, e.right)])
        if isinstance(e, ir.Call):
            return self.call(scope, e)
        if isinstance(e, ir.Lambda):
            return self.lambda_(scope, e)
        if isinstance(e, ir.Method):
            return self.method(scope, e)
        if isinstance(e, ir.Receive):
            binder = self.names.fresh("r")
            return receive_(line, [clause(line, [var(line, binder)], [], [var(line, binder)])])
        if isinstance(e, ir.Subscript):
            value = self.emit_expr(scope, e.value)
            return remote_call(line, "eel_rt", "at", [value, self.emit_expr(scope, e.index)])
        if isinstance(e, ir.IfExp):
            return case_(line, self.truthy(scope, e.condition), [
                clause(line, [atom(line, "true")], [], [self.emit_expr(scope, e.then_value)]),
                clause(line, [atom(line, "false")], [], [self.emit_expr(scope, e.else_value)]),
            ])
        if isinstance(e, (ir.ListComp, ir.DictComp)):
            return self.comprehension(scope, e)
        raise CompilerBug(f"cannot generate an expression for {type(e).__name__}")

    def var_form(self, scope: Scope, e: ir.Var):
        """A name as a value: a local, a module function of one arity — or an error."""
        target = self.lookup(scope, e.name, e.line)
        if target is not None:
            return var(e.line, target)
        arities = self.module_arities(e.name)
        if len(arities) == 1:
            return local_fun(e.line, e.name, arities[0])
        if arities:
            raise EelError(
                f"{e.line}: {e.name} has several arities ({listing(e.name, arities)}) — "
                "a bare name cannot choose one"
            )
        if e.name in self.ctx.imports:
            raise EelError(f"{e.line}: an imported function is not a value — wrap it in a lambda")
        if e.name in BUILTINS:
            raise EelError(f"{e.line}: builtin {e.name!r} is not a value")
        hint = ""
        if self.ctx.shell and any(n == e.name for n, _ in self.ctx.later_defs):
            hint = " (defined below in this cell — move it up)"
        raise EelError(f"{e.line}: name {e.name!r} is not defined{hint}")

    def call(self, scope: Scope, e: ir.Call):
        """A call resolves like a name: a local (a closure), an import, a module function,
        a builtin. A nested def called with a foreign arity is a compile error."""
        line = e.line
        args = [self.emit_expr(scope, a) for a in e.args]
        target = self.lookup(scope, e.name, line)
        if target is not None:
            arities = scope.fun_arities.get(e.name)
            if arities is not None and len(args) not in arities:
                raise EelError(
                    f"{line}: function {e.name}/{len(args)} is not defined "
                    f"(have: {listing(e.name, arities)})"
                )
            return call_(line, var(line, target), args)
        entry = self.ctx.imports.get(e.name)
        if entry is not None:
            if entry[0] != "fun":
                raise EelError(
                    f"{line}: {e.name!r} is a module — call it as {e.name}.function(...)"
                )
            return call_(line, remote_zero(line, entry[1], entry[2]), args)
        arities = self.module_arities(e.name)
        if arities:
            if len(args) not in arities:
                raise EelError(
                    f"{line}: function {e.name}/{len(args)} is not defined "
                    f"(have: {listing(e.name, arities)})"
                )
            return call_(line, atom(line, e.name), args)
        if e.name in BUILTINS:
            return builtin_form(e, args)
        hint = ""
        if self.ctx.shell and (e.name, len(args)) in self.ctx.later_defs:
            hint = " (defined below in this cell — move it up)"
        raise EelError(f"{line}: function {e.name}/{len(args)} is not defined{hint}")

    def truthy(self, scope: Scope, cond):
        """A condition: Python truthiness through the runtime (a comparison is a bool)."""
        form = self.emit_expr(scope, cond)
        if isinstance(cond, ir.BinOp) and cond.op in _COMPARISONS:
            return form
        return self.truthy_form(cond.line, form)

    @staticmethod
    def truthy_form(line: int, form: tuple) -> tuple:
        return remote_call(line, "eel_rt", "truthy", [form])

    def boolop(self, scope: Scope, e: ir.BoolOp):
        """``a and b`` / ``a or b`` return an operand, evaluated lazily: a case over the
        truth of the left one. When the left form cannot be repeated (a call), it is
        passed into an anonymous fun, so it runs exactly once."""
        line = e.line
        form = self.emit_expr(scope, e.operands[0])
        for operand in e.operands[1:]:
            other = self.emit_expr(scope, operand)
            then_form, else_form = (other, form) if e.op == "And" else (form, other)
            if is_pure(form):
                subject = self.truthy_form(line, form)
            else:
                arg = self.names.fresh("b")
                then_form = var(line, arg) if then_form is form else then_form
                else_form = var(line, arg) if else_form is form else else_form
                subject = self.truthy_form(line, var(line, arg))
                form = call_(line, fun_(line, [clause(line, [var(line, arg)], [], [
                    self.choose(line, subject, then_form, else_form)
                ])]), [form])
                continue
            form = self.choose(line, subject, then_form, else_form)
        return form

    @staticmethod
    def choose(line: int, subject: tuple, then_form: tuple, else_form: tuple) -> tuple:
        return case_(line, subject, [
            clause(line, [atom(line, "true")], [], [then_form]),
            clause(line, [atom(line, "false")], [], [else_form]),
        ])

    def unary(self, scope: Scope, e: ir.UnaryOp):
        operand = self.emit_expr(scope, e.operand)
        if e.op == "USub":
            return unary_op(e.line, "-", operand)
        if e.op == "Not":
            return remote_call(e.line, "eel_rt", "not_", [operand])
        if e.op == "UAdd":
            return operand
        raise EelError(f"{e.line}: unary operator {e.op} is not supported")

    def binop(self, scope: Scope, e: ir.BinOp):
        line = e.line
        left = self.emit_expr(scope, e.left)
        right = self.emit_expr(scope, e.right)
        if e.op in _COMPARE:
            return remote_call(line, "eel_rt", _COMPARE[e.op], [left, right])
        if e.op == "Add":
            return remote_call(line, "eel_rt", "add", [left, right])
        if e.op in _OP_SYMBOL:
            return op(line, _OP_SYMBOL[e.op], left, right)
        if e.op in _RUNTIME:
            return remote_call(line, "eel_rt", _RUNTIME[e.op], [left, right])
        raise EelError(f"{line}: binary operator {e.op} is not supported")

    def method(self, scope: Scope, e: ir.Method):
        """An stdlib method: dispatch by name and receiver type at runtime.

        ``u.f(...)`` where ``u`` is an ``import x as u`` alias is a remote call
        ``x@y:f(...)`` — a variable of the same name shadows the import."""
        line, name, arity = e.line, e.name, len(e.args)
        alias = self.ctx.imports.get(e.receiver.name) if isinstance(e.receiver, ir.Var) else None
        if (alias is not None and alias[0] == "mod"
                and e.receiver.name not in scope.vars and e.receiver.name not in scope.locals):
            return remote_call(line, alias[1], name, [self.emit_expr(scope, a) for a in e.args])
        recv = self.emit_expr(scope, e.receiver)
        args = [self.emit_expr(scope, a) for a in e.args]

        # dict (map)
        if name == "items" and arity == 0:
            return remote_call(line, "maps", "to_list", [recv])
        if name == "keys" and arity == 0:
            return remote_call(line, "maps", "keys", [recv])
        if name == "values" and arity == 0:
            return remote_call(line, "maps", "values", [recv])
        if name == "get" and arity in (1, 2):
            default = args[1] if arity == 2 else atom(line, "nil")
            return remote_call(line, "maps", "get", [args[0], recv, default])

        # list / tuple
        if name == "count" and arity == 1:
            return self.count_form(line, recv, args[0])

        # str (a binary): string:* also takes chardata — so check is_binary; a builder
        # receives the clause's binder (a fresh name), not the receiver expression
        if name == "join" and arity == 1:
            def join(v):
                return remote_call(line, "erlang", "iolist_to_binary",
                                   [remote_call(line, "eel_rt", "join", [v, args[0]])])
            return self.as_binary(recv, name, join)
        if name == "splitlines" and arity == 0:
            return self.as_binary(recv, name, lambda v: self.splitlines_form(v))
        build = _STR_METHODS.get((name, arity))
        if build is not None:
            return self.as_binary(recv, name, lambda v: build(line, v, args))
        raise EelError(f"{line}: method {name}/{arity} is not supported (standard library only)")

    def as_binary(self, recv, name: str, build) -> tuple:
        line = recv[1]
        binder, other = self.names.fresh("m"), self.names.fresh("r")
        check = [[remote_call(line, "erlang", "is_binary", [var(line, binder)])]]
        return case_(line, recv, [
            clause(line, [var(line, binder)], check, [build(var(line, binder))]),
            clause(line, [var(line, other)], [], [bad_receiver(line, name, var(line, other))]),
        ])

    def splitlines_form(self, v) -> tuple:
        """Python `splitlines`: an empty string → [], a trailing newline adds no empty item."""
        line = v[1]
        empty = empty_bin(line)
        parts, tail = self.names.fresh("p"), self.names.fresh("l")
        split = remote_call(line, "binary", "split", [
            v, list_(line, [bin_(line, "\r\n"), bin_(line, "\n"), bin_(line, "\r")]),
            list_(line, [atom(line, "global")])])
        drop_last = case_(line, remote_call(line, "lists", "last", [var(line, parts)]), [
            clause(line, [empty], [], [remote_call(line, "lists", "droplast", [var(line, parts)])]),
            clause(line, [var(line, tail)], [], [var(line, parts)]),
        ])
        non_empty = case_(line, split, [clause(line, [var(line, parts)], [], [drop_last])])
        return case_(line, v, [
            clause(line, [empty], [], [list_(line, [])]),
            clause(line, [var(line, "_")], [], [non_empty]),
        ])

    def count_form(self, line: int, recv, arg) -> tuple:
        e, l, t, other = (self.names.fresh(k) for k in ("e", "l", "t", "r"))

        def count_of(source):
            # annotation 0: the comprehension is internal, not written by the user
            comp = lc(0, var(0, e), [generate(0, var(0, e), source), op(0, "=:=", var(0, e), arg)])
            return remote_call(line, "erlang", "length", [comp])

        return case_(line, recv, [
            clause(line, [var(line, l)], [[remote_call(line, "erlang", "is_list", [var(line, l)])]],
                   [count_of(var(line, l))]),
            clause(line, [var(line, t)], [[remote_call(line, "erlang", "is_tuple", [var(line, t)])]],
                   [count_of(remote_call(line, "erlang", "tuple_to_list", [var(line, t)]))]),
            clause(line, [var(line, other)], [], [bad_receiver(line, "count", var(line, other))]),
        ])

    def comprehension(self, scope: Scope, e):
        # comprehension targets are a local scope: fresh names, the outer ones stay visible
        targets = set()
        for q in e.qualifiers:
            if isinstance(q, ir.Gen):
                targets |= set(analysis.pattern_names(q.target))
            elif isinstance(q, ir.MapGen):
                targets |= {q.key.name, q.value.name}
        comp = Scope(self.names, scope, scope.locals | frozenset(targets), is_function=False)
        comp.vars = dict(scope.vars)
        quals = self.qualifiers(e.qualifiers, comp)
        if isinstance(e, ir.ListComp):
            return lc(e.line, self.emit_expr(comp, e.element), quals)
        return mc(e.line, self.emit_expr(comp, e.key), self.emit_expr(comp, e.value), quals)

    def qualifiers(self, quals, scope: Scope) -> list:
        out = []
        for q in quals:
            if isinstance(q, ir.Gen):
                iter_form = remote_call(q.line, "eel_rt", "iter", [self.emit_expr(scope, q.iter)])
                out.append(generate(q.line, self.pattern_form(q.target, scope), iter_form))
            elif isinstance(q, ir.MapGen):
                out.append(m_generate(q.line, self.pattern_form(q.key, scope),
                                      self.pattern_form(q.value, scope),
                                      self.emit_expr(scope, q.map)))
            elif isinstance(q, ir.Filter):
                out.append(self.truthy(scope, q.expr))
            else:
                raise CompilerBug(f"cannot generate a qualifier for {type(q).__name__}")
        return out

    # --- guards: what Erlang accepts, with Python's truthiness ---

    def guard_sequence(self, c: ir.Case, scope: Scope, type_guards: list) -> list:
        """The user guard and the type-pattern guards, ANDed in one guard sequence."""
        check_guard(c.guard)
        seq = ([self.guard_form(c.guard, scope)] if c.guard is not None else []) + list(type_guards)
        return [seq] if seq else []

    def guard_form(self, expr, scope: Scope) -> tuple:
        """A guard as a boolean with Python's truthiness — no calls, so the clause stays
        a real guard. A name is a comparison chain, a literal is decided here, a number
        is compared with zero. The comparisons are Erlang's own (its term order)."""
        line = expr.line
        if isinstance(expr, ir.Var):
            target = self.lookup(scope, expr.name, line)
            if target is None:
                raise EelError(f"{line}: name {expr.name!r} is not defined")
            return truthy_chain(var(line, target))
        if isinstance(expr, ir.Bool):
            return atom(line, "true" if expr.value else "false")
        if isinstance(expr, (ir.Nil, ir.AtomLit, ir.Int, ir.Float, ir.String)):
            return atom(line, "true" if literal_truth(expr) else "false")
        if isinstance(expr, ir.UnaryOp):
            if expr.op == "Not":
                return unary_op(line, "not", self.guard_form(expr.operand, scope))
            if expr.op == "UAdd":
                return self.guard_form(expr.operand, scope)
            return self.nonzero(line, self.guard_value(expr, scope))
        if isinstance(expr, ir.BoolOp):
            symbol = "andalso" if expr.op == "And" else "orelse"
            form = self.guard_form(expr.operands[0], scope)
            for operand in expr.operands[1:]:
                form = op(line, symbol, form, self.guard_form(operand, scope))
            return form
        if isinstance(expr, ir.BinOp):
            if expr.op in _COMPARISONS:
                return op(line, _OP_SYMBOL[expr.op], self.guard_value(expr.left, scope),
                          self.guard_value(expr.right, scope))
            return self.nonzero(line, self.guard_value(expr, scope))
        if isinstance(expr, ir.Tuple):  # a literal: non-empty is true
            return op(line, "=/=", self.guard_value(expr, scope), tuple_(line, []))
        if isinstance(expr, ir.List):
            return op(line, "=/=", self.guard_value(expr, scope), nil(line))
        if isinstance(expr, ir.Dict):
            return op(line, ">", remote_call(line, "erlang", "map_size",
                                             [self.guard_value(expr, scope)]), int_(line, 0))
        raise EelError(f"{line}: a guard cannot compute — move it into the branch body")

    @staticmethod
    def nonzero(line: int, form: tuple) -> tuple:
        """The truth of a number: anything but zero."""
        return op(line, "=/=", form, int_(line, 0))

    def guard_value(self, expr, scope: Scope) -> tuple:
        """An operand inside a guard computation: variables stay variables (no truthiness)."""
        line = expr.line
        if isinstance(expr, ir.Var):
            target = self.lookup(scope, expr.name, line)
            if target is None:
                raise EelError(f"{line}: name {expr.name!r} is not defined")
            return var(line, target)
        if isinstance(expr, ir.UnaryOp):
            if expr.op == "Not":
                return unary_op(line, "not", self.guard_form(expr.operand, scope))
            if expr.op == "USub":
                return unary_op(line, "-", self.guard_value(expr.operand, scope))
            return self.guard_value(expr.operand, scope)
        if isinstance(expr, ir.BinOp):
            return op(line, _OP_SYMBOL[expr.op], self.guard_value(expr.left, scope),
                      self.guard_value(expr.right, scope))
        if isinstance(expr, ir.Tuple):
            return tuple_(line, [self.guard_value(i, scope) for i in expr.items])
        if isinstance(expr, ir.List):
            return list_(line, [self.guard_value(i, scope) for i in expr.items])
        if isinstance(expr, ir.Dict):
            return map_(line, [map_field_assoc(line, self.guard_value(item.key, scope),
                                               self.guard_value(item.value, scope))
                               for item in expr.items])
        if isinstance(expr, _LITERALS):
            return self.emit_expr(scope, expr)
        raise EelError(f"{line}: a guard cannot compute — move it into the branch body")


# --- helpers ---


def listing(name: str, arities) -> str:
    return ", ".join(f"{name}/{a}" for a in sorted(arities))


def literal_truth(expr) -> bool:
    """Python's truth of a literal node."""
    if isinstance(expr, ir.Nil):
        return False
    if isinstance(expr, ir.AtomLit):
        return True
    return bool(expr.value)


def list_forms(pat: ir.PList, item_forms: list) -> tuple:
    """A list pattern's cons chain, built from item forms (a PStar tail last)."""
    items = list(zip(pat.items, item_forms))
    tail = None
    if items and isinstance(items[-1][0], ir.PStar):
        _, tail = items.pop()
    form = tail if tail is not None else nil(pat.line)
    for _, f in reversed(items):
        form = cons(pat.line, f, form)
    return form


def is_var(form: tuple) -> bool:
    return isinstance(form, tuple) and form[0] == Atom("var")


def is_pure(form: tuple) -> bool:
    """A form that may be evaluated twice with the same result and no effect."""
    kind = form[0]
    if kind in (Atom("var"), Atom("atom"), Atom("integer"), Atom("float"), Atom("nil"),
                Atom("bin"), Atom("string")):
        return True
    if kind == Atom("tuple"):
        return all(is_pure(f) for f in form[2])
    if kind == Atom("cons"):
        return is_pure(form[2]) and is_pure(form[3])
    if kind == Atom("map"):
        return all(is_pure(f[3]) and is_pure(f[4]) for f in form[2])
    if kind == Atom("op"):
        return all(is_pure(f) for f in form[2:] if isinstance(f, tuple))
    return False


def bad_argument(line: int, name: str, value) -> tuple:
    """`erlang:error({bad_argument, method, value})` — a wrong method argument."""
    return remote_call(line, "erlang", "error", [
        tuple_(line, [atom(line, "bad_argument"), atom(line, name), value])])


def bad_receiver(line: int, name: str, value) -> tuple:
    """`erlang:error({bad_receiver, method, value})` — the crash reason is named."""
    return remote_call(line, "erlang", "error", [
        tuple_(line, [atom(line, "bad_receiver"), atom(line, name), value])])


def builtin_form(expr: ir.Call, args: list) -> tuple:
    line, name, arity = expr.line, expr.name, len(args)
    if name == "print":
        if arity != 1:
            raise EelError(f"{line}: print takes exactly one argument, got {arity}")
        return remote_call(line, "eel_rt", "print", args)
    if name == "zip":
        if arity != 2:
            raise EelError(f"{line}: zip takes exactly two lists, got {arity}")
        return remote_call(line, "eel_rt", "zip", args)
    if name == "enumerate":
        if arity not in (1, 2):
            raise EelError(f"{line}: enumerate takes one or two arguments, got {arity}")
        start = args[1] if arity == 2 else int_(line, 0)
        return remote_call(line, "eel_rt", "enumerate", [start, args[0]])
    if name == "len":
        if arity != 1:
            raise EelError(f"{line}: len takes one argument, got {arity}")
        return remote_call(line, "eel_rt", "length", args)
    if name == "send":
        if arity != 2:
            raise EelError(f"{line}: send takes a pid and a message, got {arity} arguments")
        return remote_call(line, "erlang", "!", args)
    if name == "self":
        if arity != 0:
            raise EelError(f"{line}: self takes no arguments, got {arity}")
        return remote_call(line, "erlang", "self", [])
    if name == "spawn":
        if arity != 1:
            raise EelError(f"{line}: spawn takes one function, got {arity} arguments")
        return remote_call(line, "erlang", "spawn", args)
    if name == "range":
        if not 1 <= arity <= 3:
            raise EelError(f"{line}: range takes one to three arguments, got {arity}")
        start = args[0] if arity >= 2 else int_(line, 0)
        stop = args[1] if arity >= 2 else args[0]
        step = args[2] if arity == 3 else int_(line, 1)
        return remote_call(line, "eel_rt", "range", [start, stop, step])
    raise EelError(f"{line}: unknown builtin {name}")


def truthy_chain(v: tuple) -> tuple:
    """`not (V =:= false orelse … orelse V == 0)` — Python truthiness as a guard."""
    line = v[1]
    empty_map = op(line, "andalso", remote_call(line, "erlang", "is_map", [v]),
                   op(line, "=:=", remote_call(line, "erlang", "map_size", [v]), int_(line, 0)))
    parts = [
        op(line, "=:=", v, atom(line, "false")),
        op(line, "=:=", v, atom(line, "nil")),
        op(line, "=:=", v, empty_bin(line)),
        op(line, "=:=", v, nil(line)),
        op(line, "=:=", v, tuple_(line, [])),
        empty_map,
        op(line, "==", v, int_(line, 0)),
    ]
    any_false = parts[0]
    for part in parts[1:]:
        any_false = op(line, "orelse", any_false, part)
    return unary_op(line, "not", any_false)


def check_guard(expr) -> None:
    """Only what Erlang accepts as a guard: comparisons and arithmetic over names and
    numbers, and/or/not. A call, `%`, `//`, `**` is a compile error — move the
    computation into the branch body."""
    if expr is None:
        return
    if isinstance(expr, (ir.Call, ir.Method, ir.RemoteCall, ir.Lambda, ir.ListComp,
                         ir.DictComp, ir.Merge, ir.Compare, ir.Subscript, ir.IfExp, ir.Receive)):
        raise EelError(f"{expr.line}: a guard cannot compute — move it into the branch body")
    if isinstance(expr, ir.BinOp):
        if expr.op not in _GUARD_BINOPS:
            raise EelError(
                f"{expr.line}: `{_OP_SOURCE.get(expr.op, expr.op.lower())}` is not allowed "
                "in a guard — move the computation into the branch body"
            )
        check_guard(expr.left)
        check_guard(expr.right)
    elif isinstance(expr, ir.UnaryOp):
        check_guard(expr.operand)
    elif isinstance(expr, ir.BoolOp):
        for v in expr.operands:
            check_guard(v)
    elif isinstance(expr, (ir.Tuple, ir.List)):
        for i in expr.items:
            check_guard(i)
    elif isinstance(expr, ir.Dict):
        for item in expr.items:
            check_guard(item.key)
            check_guard(item.value)


# --- standard-library methods (the shapes they return are opaque to the caller) ---


def _m_startswith(line, v, args):
    return op(line, "=/=", remote_call(line, "string", "prefix", [v, args[0]]), atom(line, "nomatch"))


def _m_endswith(line, v, args):
    # OTP has no string:suffix/2: compare the tail exactly with binary:part/3
    def size(form):
        return remote_call(line, "erlang", "byte_size", [form])

    tail = remote_call(line, "binary", "part",
                       [v, op(line, "-", size(v), size(args[0])), size(args[0])])
    return op(line, "andalso", op(line, ">=", size(v), size(args[0])),
              op(line, "=:=", tail, args[0]))


def _m_replace(line, v, args):
    return remote_call(line, "binary", "replace",
                       [v, args[0], args[1], list_(line, [atom(line, "global")])])


_STR_METHODS = {
    ("startswith", 1): _m_startswith,
    ("endswith", 1): _m_endswith,
    ("lower", 0): lambda line, v, args: remote_call(line, "string", "lowercase", [v]),
    ("upper", 0): lambda line, v, args: remote_call(line, "string", "uppercase", [v]),
    ("strip", 0): lambda line, v, args: remote_call(line, "string", "trim", [v]),
    ("lstrip", 0): lambda line, v, args: remote_call(line, "string", "trim", [v, atom(line, "leading")]),
    ("rstrip", 0): lambda line, v, args: remote_call(line, "string", "trim", [v, atom(line, "trailing")]),
    ("split", 0): lambda line, v, args: remote_call(
        line, "string", "lexemes", [v, (Atom("string"), line, " \t\n\r\f\v")]),
    ("split", 1): lambda line, v, args: remote_call(
        line, "string", "split", [v, args[0], atom(line, "all")]),
    ("replace", 2): _m_replace,
}


# --- decorators ---


def decorator_value(dec, gen: Gen, scope: "Scope | None") -> tuple:
    """The form of a decorator value (a fun of arity 1): a name in scope (a nested
    function or a variable), an imported name, a module function — or a call of one.
    ``scope`` is None for a module decorator, which is applied when the module loads."""
    line, ctx = dec.line, gen.ctx
    if isinstance(dec, ir.FunRef):
        target = gen.lookup(scope, dec.name, line) if scope is not None else None
        if target is not None:
            return var(line, target)
        if dec.name in ctx.imports:
            entry = ctx.imports[dec.name]
            if entry[0] != "fun":
                raise EelError(f"{line}: a decorator must be a function import, not a module")
            return remote_fun(line, entry[1], entry[2], 1)
        if (dec.name, 1) in ctx.module_defs:
            return local_fun(line, dec.name, 1)
        arities = gen.module_arities(dec.name)
        if arities:
            raise EelError(
                f"{line}: decorator {dec.name} must take 1 argument "
                f"(defined as {dec.name}/{arities[0]})"
            )
        raise EelError(f"{line}: decorator {dec.name}/1 is not defined")
    if isinstance(dec, ir.RemoteFunRef):
        return remote_fun(line, dec.module, dec.name, 1)
    if isinstance(dec, ir.Call):
        return gen.call(scope if scope is not None else gen.scope(None, (), ()), dec)
    if isinstance(dec, ir.RemoteCall):
        here = scope if scope is not None else gen.scope(None, (), ())
        return remote_call(line, dec.module, dec.name,
                           [gen.emit_expr(here, a) for a in dec.args])
    raise EelError(f"{line}: unsupported decorator: {dec!r}")


# --- a module ---


def module_forms(module: ir.Module) -> list:
    ctx = Ctx(
        imports=dict(module.imports),
        module_defs=frozenset((f.name, len(f.params)) for f in module.functions),
        module_name=module.name,
    )
    decorated, func_forms = [], []
    for function in module.functions:
        func_forms.extend(function_forms(function, ctx, decorated))
    forms = [attribute(0, "module", Atom(module.name))]
    if decorated:
        forms.append(attribute(0, "on_load", (Atom("eel_on_load"), 0)))
    forms.extend([
        attribute(0, "compile", list(COMPILE_OPTS)),
        attribute(0, "export", [(Atom(f.name), len(f.params)) for f in module.functions]),
        attribute(0, "export_type", []),
        attribute(0, "file", (module.path, 0)),
    ])
    forms.extend(func_forms)
    if decorated:
        forms.append(on_load_form(decorated, ctx))
    return forms


def function_forms(function: ir.Function, ctx: Ctx, decorated: list) -> list:
    if not function.decorators:
        return [function_form(function, Atom(function.name), ctx)]
    impl = Atom(f"{function.name}@impl")
    decorated.append((function, impl))
    return [function_form(function, impl, ctx), decorated_module_form(function, ctx)]


def function_form(function: ir.Function, name: Atom, ctx: Ctx) -> tuple:
    gen = Gen(ctx)
    scope = gen.scope(None, function.params, function.body)
    params = gen.bind_params(scope, function.params, function.line)
    body = gen.emit_body(scope, function.body, Kont(True, ()), function.line)
    return function_(function.line, name, len(params), [clause(function.line, params, [], body)])


def decorated_module_form(function: ir.Function, ctx: Ctx) -> tuple:
    """The wrapper: `f(A, B) -> (persistent_term:get({Mod, f, N}))(A, B).`"""
    line, arity = function.line, len(function.params)
    params = [var(line, f"P{i}") for i in range(arity)]
    callee = remote_call(line, "persistent_term", "get",
                         [key_form(line, ctx.module_name, function.name, arity)])
    return function_(line, Atom(function.name), arity, [clause(line, params, [], [call_(line, callee, params)])])


def on_load_form(decorated: list, ctx: Ctx) -> tuple:
    """`eel_on_load/0`: applies the decorators once, when the module loads."""
    line, gen = 0, Gen(ctx)
    puts = []
    for function, impl in decorated:
        arity = len(function.params)
        value = local_fun(line, str(impl), arity)
        for dec in reversed(function.decorators):
            value = call_(line, decorator_value(dec, gen, None), [value])
        puts.append(remote_call(
            line, "persistent_term", "put",
            [key_form(line, ctx.module_name, function.name, arity), value]))
    return function_(line, Atom("eel_on_load"), 0, [clause(line, [], [], puts + [atom(line, "ok")])])


# --- the call index (for the build's cross-module check) ---


def calls_of(function) -> list:
    """Tagged calls inside a function: ("call", name, arity, line) for a plain call,
    ("method", receiver, name, arity, line) for `u.f(...)` — for the export check."""
    out = []
    for node in walk(function):
        if isinstance(node, ir.Call):
            out.append(("call", node.name, len(node.args), node.line))
        elif isinstance(node, ir.Method) and isinstance(node.receiver, ir.Var):
            out.append(("method", node.receiver.name, node.name, len(node.args), node.line))
    return out
