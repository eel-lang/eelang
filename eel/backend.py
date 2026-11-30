"""Backend: IR → the Erlang Abstract Format (as Python values).

The forms repeat Gleam 1.19 for matching constructs (see specs/architecture.md);
the Python-semantics operators (``// % **``) and destructuring are our own forms.
Every form is annotated with the ``.eel`` source line.
"""

from __future__ import annotations

from . import ir
from .errors import EelError
from .term import Atom

# Built-in functions: available until the user defines the name themselves.
BUILTINS = frozenset({"print", "zip", "enumerate", "range", "len", "send", "self", "spawn"})

RESERVED_NAMES = frozenset({"receive", "Timeout", "eel_rt", "__eel_match__"})

COMPILE_OPTS = [
    Atom("no_auto_import"),
    Atom("nowarn_ignored"),
    Atom("nowarn_unused_vars"),
    Atom("nowarn_unused_function"),
    Atom("nowarn_nomatch"),
    Atom("inline"),
]

_OP_SYMBOL = {
    "Add": "+",
    "Sub": "-",
    "Mult": "*",
    "Div": "/",
    "Eq": "==",
    "NotEq": "/=",
    "Lt": "<",
    "LtE": "=<",
    "Gt": ">",
    "GtE": ">=",
}


def variable_name(name: str) -> Atom:
    """``x`` → ``X``, ``my_list`` → ``My_list`` (as in Gleam)."""
    return Atom(name[0].upper() + name[1:])


def _atom(line, name) -> tuple:
    return (Atom("atom"), line, Atom(name))


def _var(line, name) -> tuple:
    return (Atom("var"), line, Atom(name))


def _int(line, value) -> tuple:
    return (Atom("integer"), line, value)


def _local_call(line, name, args) -> tuple:
    return (Atom("call"), line, (Atom("atom"), line, Atom(name)), args)


def _remote_call(line, module, function, args) -> tuple:
    return (
        Atom("call"),
        line,
        (Atom("remote"), line, (Atom("atom"), line, Atom(module)), (Atom("atom"), line, Atom(function))),
        args,
    )


def _op(line, op, left, right) -> tuple:
    return (Atom("op"), line, Atom(op), left, right)


def _pattern_names(pat) -> list:
    """The names a pattern binds (so an assignment can shadow definitions)."""
    if isinstance(pat, (ir.PName, ir.PStar)):
        return [pat.name]
    if isinstance(pat, (ir.PList, ir.PTuple)):
        names = []
        for item in pat.items:
            names.extend(_pattern_names(item))
        return names
    return []


# --- name analysis for the join and the captured-name check ---


def _reads_expr(e) -> set:
    """Names read in an expression (comprehension and lambda targets excluded)."""
    if isinstance(e, ir.Var):
        return {e.name}
    if isinstance(e, (ir.Tuple, ir.List)):
        return set().union(*[_reads_expr(i) for i in e.items]) if e.items else set()
    if isinstance(e, ir.Dict):
        out = set()
        for k, v in e.items:
            out |= _reads_expr(k) | _reads_expr(v)
        return out
    if isinstance(e, ir.UnaryOp):
        return _reads_expr(e.operand)
    if isinstance(e, (ir.BinOp, ir.Merge)):
        return _reads_expr(e.left) | _reads_expr(e.right)
    if isinstance(e, ir.BoolOp):
        return set().union(*[_reads_expr(v) for v in e.operands]) if e.operands else set()
    if isinstance(e, ir.Call):
        # the callee may be a nested def/lambda in a variable — treat it as a read too
        return {e.name} | (set().union(*[_reads_expr(a) for a in e.args]) if e.args else set())
    if isinstance(e, ir.Method):
        return _reads_expr(e.receiver) | (
            set().union(*[_reads_expr(a) for a in e.args]) if e.args else set()
        )
    if isinstance(e, ir.RemoteCall):
        return set().union(*[_reads_expr(a) for a in e.args]) if e.args else set()
    if isinstance(e, ir.Lambda):
        return _reads_expr(e.body) - set(e.params)
    if isinstance(e, (ir.ListComp, ir.DictComp)):
        out = _reads_expr(e.element)
        if isinstance(e, ir.DictComp):
            out |= _reads_expr(e.key) | _reads_expr(e.value)
        for q in e.qualifiers:
            if isinstance(q, ir.Gen):
                out |= _reads_expr(q.iter) - set(_pattern_names(q.target))
            elif isinstance(q, ir.MapGen):
                out |= _reads_expr(q.map) - {q.key.name, q.value.name}
            elif isinstance(q, ir.Filter):
                out |= _reads_expr(q.expr)
        return out
    return set()


def _reads_stmt(s) -> set:
    if isinstance(s, (ir.Return, ir.Expr)):
        return _reads_expr(s.value)
    if isinstance(s, ir.Assign):
        return _reads_expr(s.value)
    if isinstance(s, ir.If):
        return _reads_expr(s.condition) | _reads_stmts(s.then_body) | _reads_stmts(s.else_body)
    if isinstance(s, ir.Match):
        out = _reads_expr(s.subject)
        for c in s.cases:
            if c.guard is not None:
                out |= _reads_expr(c.guard)
            out |= _reads_stmts(c.body)
        if s.after_timeout is not None:
            out |= _reads_expr(s.after_timeout) | _reads_stmts(s.after_body)
        return out
    if isinstance(s, (ir.Def, ir.NestedDef)):
        return _reads_stmts(s.statements) - set(s.params) - {s.name}
    return set()


def _reads_stmts(stmts) -> set:
    return set().union(*[_reads_stmt(s) for s in stmts]) if stmts else set()


def _bound_names_stmt(s) -> set:
    if isinstance(s, ir.Assign):
        return set(_pattern_names(s.target))
    if isinstance(s, (ir.Def, ir.NestedDef)):
        return {s.name}
    if isinstance(s, ir.If):
        return _bound_names_stmts(s.then_body) | _bound_names_stmts(s.else_body)
    if isinstance(s, ir.Match):
        out = _bound_names_stmts(s.after_body)
        for c in s.cases:
            out |= set(_pattern_names(c.pattern)) | _bound_names_stmts(c.body)
        return out
    return set()


def _bound_names_stmts(stmts) -> set:
    return set().union(*[_bound_names_stmt(s) for s in stmts]) if stmts else set()


def _live_after(stmts, live) -> set:
    """Names whose pre-branch versions the rest of the block still needs: reads before
    the first rebinding of the name in the rest."""
    live = set(live)
    shadowed = set()
    for s in stmts:
        for name in _reads_stmt(s):
            if name not in shadowed:
                live.add(name)
        shadowed |= _bound_names_stmt(s)
    return live


def _free_stmt(s, bound) -> set:
    """Names read in a statement that are not bound in the enclosing block."""
    if isinstance(s, (ir.Return, ir.Expr)):
        return _reads_expr(s.value) - bound
    if isinstance(s, ir.Assign):
        return _reads_expr(s.value) - bound
    if isinstance(s, ir.If):
        return (
            (_reads_expr(s.condition) - bound)
            | _free_stmts(s.then_body, bound)
            | _free_stmts(s.else_body, bound)
        )
    if isinstance(s, ir.Match):
        out = _reads_expr(s.subject) - bound
        for c in s.cases:
            if c.guard is not None:
                out |= _reads_expr(c.guard) - bound
            out |= _free_stmts(c.body, bound | set(_pattern_names(c.pattern)))
        if s.after_timeout is not None:
            out |= _reads_expr(s.after_timeout) - bound
            out |= _free_stmts(s.after_body, bound)
        return out
    if isinstance(s, (ir.Def, ir.NestedDef)):
        return _free_stmts(s.statements) - set(s.params) - {s.name}
    return set()


def _free_stmts(stmts, bound=frozenset()) -> set:
    """Free (unbound) names of a statement block — what its closures would capture."""
    bound = frozenset(bound) | _bound_names_stmts(stmts)
    out = set()
    for s in stmts:
        out |= _free_stmt(s, bound)
    return out



# --- standard-library methods ---


def _list_expr(line: int, forms: list) -> tuple:
    """A list literal as an expression: a cons chain."""
    out = (Atom("nil"), line)
    for form in reversed(forms):
        out = (Atom("cons"), line, form, out)
    return out


def _bin_literal(line: int, text: str) -> tuple:
    return (
        Atom("bin"),
        line,
        [(Atom("bin_element"), line, (Atom("string"), line, text), Atom("default"),
          [Atom("utf8")])],
    )


def _m_startswith(line, v, args):
    return _op(line, "=/=", _remote_call(line, "string", "prefix", [v, args[0]]),
               (Atom("atom"), line, Atom("nomatch")))


def _m_endswith(line, v, args):
    # OTP has no string:suffix/2: compare the tail exactly with binary:part/3
    def size(form):
        return _remote_call(line, "erlang", "byte_size", [form])

    tail = _remote_call(
        line, "binary", "part",
        [v, _op(line, "-", size(v), size(args[0])), size(args[0])],
    )
    return _op(line, "andalso", _op(line, ">=", size(v), size(args[0])),
               _op(line, "=:=", tail, args[0]))


def _m_lower(line, v, args):
    return _remote_call(line, "string", "lowercase", [v])


def _m_upper(line, v, args):
    return _remote_call(line, "string", "uppercase", [v])


def _m_strip(line, v, args):
    return _remote_call(line, "string", "trim", [v])


def _m_lstrip(line, v, args):
    return _remote_call(line, "string", "trim", [v, (Atom("atom"), line, Atom("leading"))])


def _m_rstrip(line, v, args):
    return _remote_call(line, "string", "trim", [v, (Atom("atom"), line, Atom("trailing"))])


def _m_split0(line, v, args):
    return _remote_call(line, "string", "lexemes", [v, (Atom("string"), line, " \t\n\r\f\v")])


def _m_split1(line, v, args):
    return _remote_call(line, "string", "split", [v, args[0], (Atom("atom"), line, Atom("all"))])


def _m_replace(line, v, args):
    return _remote_call(line, "binary", "replace",
                        [v, args[0], args[1], _list_expr(line, [(Atom("atom"), line, Atom("global"))])])


_STR_METHODS = {
    ("startswith", 1): _m_startswith,
    ("endswith", 1): _m_endswith,
    ("lower", 0): _m_lower,
    ("upper", 0): _m_upper,
    ("strip", 0): _m_strip,
    ("lstrip", 0): _m_lstrip,
    ("rstrip", 0): _m_rstrip,
    ("split", 0): _m_split0,
    ("split", 1): _m_split1,
    ("replace", 2): _m_replace,
}


class _Gen:
    def __init__(self):
        self._temp = 0
        self._used_pow = False
        self._used_iter = False
        self._used_mod = False
        self._used_floordiv = False
        self._used_print = False
        self._used_join = False
        self._used_zip = False
        self._used_enumerate = False
        self._used_range = False
        self._shell_mode = False
        self._imports: dict[str, tuple] = {}
        self._scope: dict[str, Atom] = {}
        self._taken: dict[str, int] = {}
        self._defs: dict[tuple, Atom] = {}
        self._later_defs: set[tuple] = set()
        self._module_defs: set[tuple] = set()
        self._module_name = "m"
        self._decorated: list = []
        self._captured_now: set = set()  # names captured by closures seen so far

    def _helper_call(self, line, name, args) -> tuple:
        """A runtime call: `eel_rt:name(…)` — the same code in a module and in the REPL."""
        return _remote_call(line, "eel_rt", name, args)

    # --- variable names ---

    def _allocate(self, name: str) -> Atom:
        """A fresh Erlang name for a binding.

        The counter is kept per base Erlang name: `N` and `n` both map to `N`, so the second
        one becomes `N@1` (otherwise two different Python names would collide).
        """
        base = variable_name(name)
        count = self._taken.get(base, 0)
        new = base if count == 0 else Atom(f"{base}@{count}")
        self._taken[base] = count + 1
        return new

    def _drop_defs(self, name: str) -> None:
        for key in [k for k in self._defs if k[0] == name]:
            del self._defs[key]

    def _bind(self, name: str) -> Atom:
        new = self._allocate(name)
        self._scope[name] = new
        return new

    def _bind_def(self, name: str, arity: int) -> Atom:
        """A function definition: the name is distinguished by arity (as in Erlang/Gleam)."""
        new = self._allocate(name)
        self._defs[(name, arity)] = new
        self._scope[name] = new  # a function is a value too (the latest arity)
        return new

    def _resolve(self, name: str, line: int) -> Atom:
        erlang = self._scope.get(name)
        if erlang is None:
            raise EelError(f"{line}: name {name!r} is not defined")
        return erlang

    # --- module and functions ---

    def module_forms(self, module: ir.Module) -> list:
        self._imports = dict(module.imports)
        self._module_defs = {(f.name, len(f.params)) for f in module.functions}
        self._module_name = module.name
        self._decorated = []
        func_forms = []
        for function in module.functions:
            func_forms.extend(self.function_forms(function))
        forms = [(Atom("attribute"), 0, Atom("module"), Atom(module.name))]
        if self._decorated:
            forms.append(
                (Atom("attribute"), 0, Atom("on_load"), (Atom("eel_on_load"), 0))
            )
        forms.extend([
            (Atom("attribute"), 0, Atom("compile"), list(COMPILE_OPTS)),
            (
                Atom("attribute"),
                0,
                Atom("export"),
                [(Atom(f.name), len(f.params)) for f in module.functions],
            ),
            (Atom("attribute"), 0, Atom("export_type"), []),
            (Atom("attribute"), 0, Atom("file"), (module.path, 0)),
        ])
        forms.extend(func_forms)
        if self._decorated:
            forms.append(self.on_load_form())
        return forms

    def function_forms(self, function: ir.Function) -> list:
        if not function.decorators:
            return [self._function_form(function, Atom(function.name))]
        impl = Atom(f"{function.name}@impl")
        impl_form = self._function_form(function, impl)
        self._decorated.append((function, impl))
        return [impl_form, self._decorated_module_form(function)]

    def _function_form(self, function: ir.Function, name: Atom) -> tuple:
        self._begin_function(function.statements)
        line = function.line

        param_forms = []
        for p in function.params:
            param_forms.append(_var(line, self._bind(p)))

        body = self._gen_block(function.statements, set())
        return (
            Atom("function"),
            line,
            name,
            len(param_forms),
            [(Atom("clause"), line, param_forms, [], body)],
        )

    @staticmethod
    def _key_form(line: int, head: str, name: str, arity: int) -> tuple:
        """The tuple literal `{head, name, arity}` as an expression form."""
        return (Atom("tuple"), line, [
            (Atom("atom"), line, Atom(head)),
            (Atom("atom"), line, Atom(name)),
            (Atom("integer"), line, arity),
        ])

    def _decorator_key(self, line: int, name: str, arity: int) -> tuple:
        return self._key_form(line, self._module_name, name, arity)

    def _persistent_get(self, line: int, key: tuple) -> tuple:
        return _remote_call(line, "persistent_term", "get", [key])

    def _decorated_module_form(self, function: ir.Function) -> tuple:
        """The wrapper: `f(A, B) -> (persistent_term:get({Mod, f, N}))(A, B).`"""
        line = function.line
        arity = len(function.params)
        params = [_var(line, f"P{i}") for i in range(arity)]
        callee = self._persistent_get(
            line, self._decorator_key(line, function.name, arity)
        )
        body = (Atom("call"), line, callee, list(params))
        return (
            Atom("function"),
            line,
            Atom(function.name),
            arity,
            [(Atom("clause"), line, list(params), [], [body])],
        )

    def on_load_form(self) -> tuple:
        """`eel_on_load/0`: applies the decorators once, when the module loads."""
        line = 0
        puts = []
        for function, impl in self._decorated:
            arity = len(function.params)
            decorated = (Atom("fun"), line, (Atom("function"), impl, arity))
            for dec in reversed(function.decorators):
                decorated = (Atom("call"), line, self._decorator_value(dec, shell=False), [decorated])
            puts.append(
                _remote_call(
                    line,
                    "persistent_term",
                    "put",
                    [self._decorator_key(line, function.name, arity), decorated],
                )
            )
        body = puts + [(Atom("atom"), line, Atom("ok"))]
        return (
            Atom("function"),
            line,
            Atom("eel_on_load"),
            0,
            [(Atom("clause"), line, [], [], body)],
        )

    def _decorator_value(self, dec, shell: bool) -> tuple:
        """The form of a decorator value (a fun of arity 1)."""
        line = dec.line
        if isinstance(dec, ir.FunRef):
            # a name in scope (a nested function/variable) — call it through the variable;
            # an imported name — a remote fun; otherwise it is a function of the module
            if shell or dec.name in self._scope:
                return _var(line, self._resolve(dec.name, line))
            if dec.name in self._imports:
                entry = self._imports[dec.name]
                if entry[0] != "fun":
                    raise EelError(
                        f"{line}: a decorator must be a function import, not a module"
                    )
                _, module, fname = entry
                return self._remote_fun(line, module, fname)
            if (dec.name, 1) in self._module_defs or (dec.name, 1) in self._later_defs:
                return (Atom("fun"), line, (Atom("function"), Atom(dec.name), 1))
            other = [a for (n, a) in sorted(self._module_defs) if n == dec.name]
            if other:
                raise EelError(
                    f"{line}: decorator {dec.name} must take 1 argument "
                    f"(defined as {dec.name}/{other[0]})"
                )
            raise EelError(f"{line}: decorator {dec.name}/1 is not defined")
        if isinstance(dec, ir.RemoteFunRef):
            return self._remote_fun(line, dec.module, dec.name)
        if isinstance(dec, ir.Call):
            return self.expr_form(dec)
        if isinstance(dec, ir.RemoteCall):
            return _remote_call(
                line, dec.module, dec.name, [self.expr_form(a) for a in dec.args]
            )
        raise EelError(f"{line}: unsupported decorator: {dec!r}")

    @staticmethod
    def _remote_fun(line: int, module: str, name: str) -> tuple:
        """`fun mod:name/1` — the arity must be an {integer, Line, N} form."""
        return (
            Atom("fun"),
            line,
            (
                Atom("function"),
                (Atom("atom"), line, Atom(module)),
                (Atom("atom"), line, Atom(name)),
                (Atom("integer"), line, 1),
            ),
        )

    def decorated_def_forms(self, stmt: ir.Def) -> list:
        """Shell mode: a placeholder through the process dictionary plus the decorators."""
        line = stmt.line
        arity = len(stmt.params)
        name = self._bind_def(stmt.name, arity)
        key = self._key_form(line, "eel", stmt.name, arity)
        get_call = _remote_call(line, "erlang", "get", [key])
        params = [_var(line, f"P{i}") for i in range(arity)]
        placeholder_body = (Atom("call"), line, get_call, list(params))
        placeholder = (
            Atom("fun"),
            line,
            (Atom("clauses"), [(Atom("clause"), line, list(params), [], [placeholder_body])]),
        )
        saved = self._snapshot()
        captured = self._begin_closure(stmt.statements)
        param_forms = [_var(line, self._bind(p)) for p in stmt.params]
        self._scope[stmt.name] = name  # recursion sees the same Erlang name
        body = self._gen_block(stmt.statements, set())
        self._end_closure(captured)
        self._restore(saved)
        raw = (
            Atom("fun"),
            line,
            (Atom("clauses"), [(Atom("clause"), line, param_forms, [], body)]),
        )
        decorated = raw
        for dec in reversed(stmt.decorators):
            decorated = (Atom("call"), line, self._decorator_value(dec, shell=True), [decorated])
        put = _remote_call(line, "erlang", "put", [key, decorated])
        return [(Atom("match"), line, _var(line, name), placeholder), put]

    # --- statements ---

    def _snapshot(self) -> tuple:
        return (dict(self._scope), dict(self._taken), dict(self._defs))

    def _restore(self, snap: tuple) -> None:
        self._scope, self._taken, self._defs = map(dict, snap)

    def _restore_branch(self, snap: tuple) -> None:
        """Back to the pre-branch names — but the version counters never go back: a name
        used in one branch stays taken, so every generated name is unique in the function."""
        self._scope, self._defs = dict(snap[0]), dict(snap[2])

    # --- body generation: the environment as a value ---

    def _begin_function(self, stmts) -> None:
        """A module function body: a fresh environment of its own."""
        self._scope, self._taken, self._defs = {}, {}, {}
        self._temp = 0
        self._captured_now = set()

    def _begin_closure(self, stmts) -> set:
        """A nested body (lambda/nested def): it reads the enclosing environment by value.

        The names it captures join the enclosing function's captured set (a captured
        name cannot be rebound after the closure is built); returns the saved set to
        hand back to :meth:`_end_closure`.
        """
        self._captured_now = self._captured_now | (_free_stmts(stmts) & set(self._scope))
        return set(self._captured_now)

    def _is_callable_global(self, name: str) -> bool:
        """A name that resolves without a variable: a module function, an import, a builtin."""
        if name in self._imports:
            return True
        if any(k[0] == name for k in self._module_defs):
            return True
        return name in BUILTINS

    def _end_closure(self, saved: set) -> None:
        self._captured_now = saved | self._captured_now

    def _gen_block(self, stmts, live_after) -> list:
        """The forms of a statement block. A branch in the middle joins the live names of
        what follows (``live_after``); a branch in tail position (the last statement, after
        normalization) is the block's value."""
        forms = []
        for i, s in enumerate(stmts):
            if isinstance(s, ir.Return):
                forms.append(self.expr_form(s.value))
                break  # normalized: nothing follows
            rest = stmts[i + 1:]
            if isinstance(s, (ir.If, ir.Match)) and not rest:
                forms.append(self._tail_branch(s))
            elif isinstance(s, (ir.If, ir.Match)):
                forms.append(self._join_branch(s, _live_after(rest, live_after)))
            else:
                forms.append(self.stmt_form(s))
        return forms

    def _tail_branch(self, node) -> tuple:
        """A branch in tail position: the case (or receive) is the value."""
        line = node.line
        pre = self._snapshot()
        if isinstance(node, ir.If):
            subject = self._truthy(node.condition)
            then_body = self._gen_block(node.then_body, set())
            self._restore_branch(pre)
            else_body = self._gen_block(node.else_body, set())
            self._restore_branch(pre)
            return (Atom("case"), line, subject, [
                (Atom("clause"), line, [_atom(line, "true")], [], then_body),
                (Atom("clause"), line, [_atom(line, "false")], [], else_body),
            ])
        if isinstance(node.subject, ir.Receive):
            return self._receive_form(node, live=set())
        subject = self.expr_form(node.subject)
        clauses = []
        for c in node.cases:
            self._restore_branch(pre)
            patterns, tp_guards = self._case_patterns(c.pattern)
            guard = self._merge_guards(c.guard, tp_guards)
            body = self._gen_block(c.body, set())
            for p in patterns:
                clauses.append((Atom("clause"), c.line, [p], guard, body))
        self._restore(pre)
        return (Atom("case"), line, subject, clauses)

    def _join_branch(self, node, live) -> tuple:
        """A branch in the middle of a body. Every branch falls through and ends with the
        live names' current versions; the case value is matched into fresh names.

        A name that is live, bound before the branch, and assigned in only some branches
        stays valid (those branches fall back to the outer version). A name that is live,
        unbound before, and assigned in only some branches is a compile error — in
        Python it is an UnboundLocalError at runtime."""
        line = node.line
        pre = self._snapshot()
        if isinstance(node, ir.If):
            subject = self._truthy(node.condition)
            specs = [([_atom(line, "true")], None, node.then_body),
                     ([_atom(line, "false")], None, node.else_body)]
        elif isinstance(node.subject, ir.Receive):
            return self._receive_form(node, live=live)
        else:
            subject = self.expr_form(node.subject)
            specs = [(c.pattern, c.guard, c.body) for c in node.cases]
        results = []
        for spec in specs:
            self._restore_branch(pre)
            if isinstance(node, ir.If):
                patterns, guard, body = spec[0], [], spec[2]
            else:
                patterns, tp_guards = self._case_patterns(spec[0])
                guard = self._merge_guards(spec[1], tp_guards)
                body = spec[2]
            forms = self._gen_block(body, live)
            results.append((patterns, guard, self._snapshot(), forms))
        self._restore_branch(pre)
        slots = []
        for name in sorted(live):
            versions = [r[2][0].get(name) for r in results]
            if all(v is None for v in versions):
                if name not in pre[0] and not self._is_callable_global(name):
                    raise EelError(
                        f"{line}: {name!r} is read after this branch but never assigned"
                    )
                continue  # untouched: the pre-branch version lives on
            if any(v is None for v in versions) and name not in pre[0]:
                raise EelError(
                    f"{line}: {name!r} is assigned only in some branches "
                    "and may be unbound after"
                )
            fresh = self._allocate(name)
            self._scope[name] = fresh
            slots.append((name, fresh))
        clause_forms = []
        for patterns, guard, env, forms in results:
            if slots:
                tail = [
                    (Atom("tuple"), line, [_var(line, env[0].get(n) or pre[0][n]) for n, _ in slots])
                    if len(slots) > 1
                    else _var(line, env[0].get(slots[0][0]) or pre[0][slots[0][0]])
                ]
            else:
                tail = []
            body = forms + tail or [(Atom("atom"), line, Atom("nil"))]
            for p in patterns:
                clause_forms.append((Atom("clause"), line, [p], guard, body))
        case = (Atom("case"), line, subject, clause_forms)
        if not slots:
            return case
        if len(slots) == 1:
            return (Atom("match"), line, _var(line, slots[0][1]), case)
        pattern = (Atom("tuple"), line, [_var(line, fresh) for _, fresh in slots])
        return (Atom("match"), line, pattern, case)

    def _receive_form(self, node, live: set) -> tuple:
        """`match receive():` → an Erlang receive; `case Timeout(ms):` → the after branch.

        In tail position the receive is the value; mid-body the clauses end with the live
        names and the receive is matched into fresh ones (the join)."""
        line = node.line
        pre = self._snapshot()
        results = []
        for c in node.cases:
            self._restore_branch(pre)
            patterns, tp_guards = self._case_patterns(c.pattern)
            guard = self._merge_guards(c.guard, tp_guards)
            forms = self._gen_block(c.body, live)
            results.append((patterns, guard, self._snapshot(), forms))
        if node.after_timeout is not None:
            self._restore_branch(pre)
            forms = self._gen_block(node.after_body, live)
            results.append((None, None, self._snapshot(), forms))
        self._restore_branch(pre)
        slots = []
        for name in sorted(live):
            versions = [r[2][0].get(name) for r in results]
            if all(v is None for v in versions):
                if name not in pre[0] and not self._is_callable_global(name):
                    raise EelError(
                        f"{line}: {name!r} is read after this branch but never assigned"
                    )
                continue
            if any(v is None for v in versions) and name not in pre[0]:
                raise EelError(
                    f"{line}: {name!r} is assigned only in some branches "
                    "and may be unbound after"
                )
            fresh = self._allocate(name)
            self._scope[name] = fresh
            slots.append((name, fresh))
        clauses = []
        after_body = None
        for patterns, guard, env, forms in results:
            if slots:
                tail = [
                    (Atom("tuple"), line, [_var(line, env[0].get(n) or pre[0][n]) for n, _ in slots])
                    if len(slots) > 1
                    else _var(line, env[0].get(slots[0][0]) or pre[0][slots[0][0]])
                ]
            else:
                tail = []
            body = forms + tail or [(Atom("atom"), line, Atom("nil"))]
            if patterns is None:
                after_body = body  # the Timeout branch
                continue
            for p in patterns:
                clauses.append((Atom("clause"), line, [p], guard, body))
        if after_body is not None:
            form = (Atom("receive"), line, clauses,
                    self.expr_form(node.after_timeout), after_body)
        else:
            if not clauses:
                raise EelError(f"{line}: receive without case clauses")
            form = (Atom("receive"), line, clauses)
        if not slots:
            return form
        if len(slots) == 1:
            return (Atom("match"), line, _var(line, slots[0][1]), form)
        pattern = (Atom("tuple"), line, [_var(line, fresh) for _, fresh in slots])
        return (Atom("match"), line, pattern, form)

    # --- statements ---

    def stmt_form(self, stmt) -> tuple:
        if isinstance(stmt, ir.Return):
            return self.expr_form(stmt.value)
        if isinstance(stmt, ir.Assign):
            value = self.expr_form(stmt.value)
            for name in _pattern_names(stmt.target):
                self._drop_defs(name)  # an assignment shadows a function
            pattern = self._pattern(stmt.target)
            return (Atom("match"), stmt.line, pattern, value)
        if isinstance(stmt, ir.Expr):
            return self.expr_form(stmt.value)
        if isinstance(stmt, ir.Def):
            return self.def_form(stmt, self._bind_def(stmt.name, len(stmt.params)))
        if isinstance(stmt, ir.NestedDef):
            return self._nested_def_form(stmt)
        raise EelError(f"cannot generate a statement for: {stmt!r}")

    def def_form(self, stmt: ir.Def, name: Atom) -> tuple:
        """`F = fun F(X) -> … end` — a named fun, so recursion works."""
        line = stmt.line
        self._later_defs.discard((stmt.name, len(stmt.params)))
        outer = self._snapshot()
        captured = self._begin_closure(stmt.statements)
        param_forms = [_var(line, self._bind(p)) for p in stmt.params]
        self._scope[stmt.name] = name  # recursion sees the same Erlang name
        body = self._gen_block(stmt.statements, set())
        self._end_closure(captured)
        self._restore(outer)
        fun = (
            Atom("named_fun"),
            line,
            name,
            [(Atom("clause"), line, param_forms, [], body)],
        )
        return (Atom("match"), line, _var(line, name), fun)

    def _nested_def_form(self, stmt: ir.NestedDef) -> tuple:
        """A nested `def` — bind a name to a named_fun (recursion) plus decorators at once."""
        line = stmt.line
        if stmt.name in RESERVED_NAMES:
            raise EelError(f"{line}: name {stmt.name!r} is reserved by the compiler")
        self._drop_defs(stmt.name)  # a module/cell function name is shadowed by a variable
        name = self._bind(stmt.name)
        outer = self._snapshot()
        captured = self._begin_closure(stmt.statements)
        param_forms = [_var(line, self._bind(p)) for p in stmt.params]
        self._scope[stmt.name] = name  # recursion sees the same Erlang name
        body = self._gen_block(stmt.statements, set())
        self._end_closure(captured)
        self._restore(outer)
        value = (
            Atom("named_fun"),
            line,
            name,
            [(Atom("clause"), line, param_forms, [], body)],
        )
        for dec in reversed(stmt.decorators):
            value = (Atom("call"), line,
                     self._decorator_value(dec, shell=self._shell_mode), [value])
        return (Atom("match"), line, _var(line, name), value)

    def _has_bindings(self, pat):
        if isinstance(pat, (ir.PName, ir.PStar)):
            return True
        if isinstance(pat, (ir.PList, ir.PTuple)):
            return any(self._has_bindings(i) for i in pat.items)
        if isinstance(pat, ir.PMap):
            return any(self._has_bindings(v) for _, v in pat.items)
        if isinstance(pat, ir.OrPattern):
            return any(self._has_bindings(p) for p in pat.patterns)
        return False

    _GUARD_BINOPS = {"Add", "Sub", "Mult", "Div", "Eq", "NotEq", "Lt", "LtE", "Gt", "GtE"}

    def _check_guard(self, expr) -> None:
        """Only what Erlang accepts as a guard: comparisons and arithmetic over names and
        numbers, and/or/not. A call, `%`, `//`, `**` is a compile error — move the
        computation into the branch body."""
        if expr is None:
            return
        if isinstance(expr, (ir.Call, ir.Method, ir.RemoteCall, ir.Lambda,
                             ir.ListComp, ir.DictComp, ir.Merge)):
            raise EelError(
                f"{expr.line}: a guard cannot compute — move the call into the branch body"
            )
        if isinstance(expr, ir.BinOp):
            if expr.op not in self._GUARD_BINOPS:
                raise EelError(
                    f"{expr.line}: `{expr.op.lower()}` is not allowed in a guard — "
                    "move the computation into the branch body"
                )
            self._check_guard(expr.left)
            self._check_guard(expr.right)
            return
        if isinstance(expr, ir.UnaryOp):
            self._check_guard(expr.operand)
            return
        if isinstance(expr, ir.BoolOp):
            for v in expr.operands:
                self._check_guard(v)
            return
        if isinstance(expr, (ir.Tuple, ir.List)):
            for i in expr.items:
                self._check_guard(i)
            return
        if isinstance(expr, ir.Dict):
            for k, v in expr.items:
                self._check_guard(k)
                self._check_guard(v)

    def _merge_guards(self, user_guard, tp_guards) -> list:
        """The user guard and the type-pattern guards, ANDed in one guard sequence."""
        self._check_guard(user_guard)
        seq = (
            [self._guard_form(user_guard)] if user_guard is not None else []
        ) + list(tp_guards)
        return [seq] if seq else []

    # --- guards: what Erlang accepts, plus a name's truthiness ---

    def _guard_form(self, expr) -> tuple:
        """A guard expression. A name is checked for truthiness (Python's rule) with an
        inline chain of comparisons — no calls, so the clause stays a real guard."""
        if isinstance(expr, ir.Var):
            return self._truthy_chain(_var(expr.line, self._resolve(expr.name, expr.line)))
        if isinstance(expr, ir.UnaryOp) and expr.op == "Not":
            return (Atom("op"), expr.line, Atom("not"), self._guard_form(expr.operand))
        if isinstance(expr, ir.BoolOp):
            op = "andalso" if expr.op == "And" else "orelse"
            form = self._guard_form(expr.operands[0])
            for operand in expr.operands[1:]:
                form = (Atom("op"), expr.line, Atom(op), form, self._guard_form(operand))
            return form
        if isinstance(expr, ir.BinOp):
            # native operators: a guard never calls into the runtime, so a comparison of
            # values of different types is simply false here instead of crashing
            symbol = _OP_SYMBOL.get(expr.op)
            if symbol is None:
                symbol = {"Lt": "<", "LtE": "=<", "Gt": ">", "GtE": ">=", "Add": "+",
                          "Sub": "-", "Mult": "*", "Div": "/"}.get(expr.op)
            return (Atom("op"), expr.line, Atom(symbol),
                    self._guard_value(expr.left), self._guard_value(expr.right))
        return self.expr_form(expr)

    def _guard_value(self, expr) -> tuple:
        """An operand inside a guard computation: variables stay variables (no truthiness)."""
        if isinstance(expr, ir.Var):
            return _var(expr.line, self._resolve(expr.name, expr.line))
        if isinstance(expr, ir.UnaryOp):
            symbol = "-" if expr.op == "USub" else ("not" if expr.op == "Not" else None)
            if symbol is None:
                return self._guard_value(expr.operand)
            return (Atom("op"), expr.line, Atom(symbol), self._guard_value(expr.operand))
        if isinstance(expr, ir.BinOp):
            symbol = _OP_SYMBOL.get(expr.op) or {
                "Lt": "<", "LtE": "=<", "Gt": ">", "GtE": ">=",
                "Add": "+", "Sub": "-", "Mult": "*", "Div": "/",
            }.get(expr.op)
            return (Atom("op"), expr.line, Atom(symbol),
                    self._guard_value(expr.left), self._guard_value(expr.right))
        return self.expr_form(expr)

    def _truthy_chain(self, v: tuple) -> tuple:
        """`not (V =:= false orelse … orelse V == 0)` — Python truthiness as a guard."""
        line = v[1]

        def atom(name):
            return _atom(line, name)

        def eq(a, b, strict=False):
            return (Atom("op"), line, Atom("=:=" if strict else "=="), a, b)

        empty_map = (Atom("op"), line, Atom("andalso"),
                     _remote_call(line, "erlang", "is_map", [v]),
                     eq(_remote_call(line, "erlang", "map_size", [v]), _int(line, 0), True))
        parts = [
            eq(v, atom("false"), True),
            eq(v, atom("nil"), True),
            eq(v, (Atom("bin"), line, []), True),
            eq(v, (Atom("nil"), line), True),
            eq(v, (Atom("tuple"), line, []), True),
            empty_map,
            eq(v, _int(line, 0)),
        ]
        any_false = parts[0]
        for part in parts[1:]:
            any_false = (Atom("op"), line, Atom("orelse"), any_false, part)
        return (Atom("op"), line, Atom("not"), any_false)

    def _case_patterns(self, pattern):
        """→ (pattern forms, guard expressions) — a type pattern adds a guard.

        A type pattern (`int()`, `list()`, …) binds nothing: it becomes a fresh variable
        and a guard BIF over it. Nested in a tuple/list/map pattern the guard is added
        the same way.
        """
        if isinstance(pattern, ir.OrPattern):
            if any(self._has_bindings(p) for p in pattern.patterns):
                raise EelError(
                    f"{pattern.line}: or-pattern cannot bind variables"
                )
            if any(self._contains_type(p) for p in pattern.patterns):
                raise EelError(
                    f"{pattern.line}: a type pattern cannot be combined with |"
                )
            out = []
            for p in pattern.patterns:
                out.extend(self._case_patterns(p)[0])
            return out, []
        form, guards = self._pattern_with_guards(pattern)
        return [form], guards

    def _contains_type(self, pat) -> bool:
        if isinstance(pat, ir.TypePattern):
            return True
        if isinstance(pat, (ir.PList, ir.PTuple)):
            return any(self._contains_type(i) for i in pat.items)
        if isinstance(pat, ir.PMap):
            return any(self._contains_type(v) for _, v in pat.items)
        return False

    def _pattern_with_guards(self, pat):
        """A case pattern → (form, guard expressions); the only place type patterns live."""
        if isinstance(pat, ir.TypePattern):
            binder = self._fresh(pat.line, "_eel@tp")
            guards = {
                "int": "is_integer",
                "float": "is_float",
                "bool": "is_boolean",
                "str": "is_binary",
                "list": "is_list",
                "tuple": "is_tuple",
                "dict": "is_map",
            }
            check = _remote_call(pat.line, "erlang", guards[pat.checker], [binder])
            return binder, [check]
        if isinstance(pat, (ir.PList, ir.PTuple)):
            forms, guards = [], []
            for item in pat.items:
                if isinstance(item, ir.PStar):
                    forms.append(_var(item.line, self._bind(item.name)))
                    continue
                f, g = self._pattern_with_guards(item)
                forms.append(f)
                guards.extend(g)
            if isinstance(pat, ir.PTuple):
                return (Atom("tuple"), pat.line, forms), guards
            return self._list_forms(pat, forms), guards
        if isinstance(pat, ir.PMap):
            fields, guards = [], []
            for k, v in pat.items:
                f, g = self._pattern_with_guards(v)
                fields.append((Atom("map_field_exact"), pat.line, self.expr_form(k), f))
                guards.extend(g)
            return (Atom("map"), pat.line, fields), guards
        if isinstance(pat, (ir.PName, ir.PStar, ir.Wildcard)):
            return self._pattern(pat), []
        return self._pattern(pat), []

    def _list_forms(self, pat, item_forms) -> tuple:
        """A list pattern's cons chain, built from item forms (a PStar tail last)."""
        items = list(zip(pat.items, item_forms))
        tail = None
        if items and isinstance(items[-1][0], ir.PStar):
            _, tail = items.pop()
        form = tail if tail is not None else (Atom("nil"), pat.line)
        for _, f in reversed(items):
            form = (Atom("cons"), pat.line, f, form)
        return form

    def _pattern(self, pat) -> tuple:
        if isinstance(pat, ir.TypePattern):
            raise EelError(
                f"{pat.line}: a type pattern is only allowed in match/case"
            )
        if isinstance(pat, ir.PName):
            self._check_captured(pat.name, pat.line)
            return _var(pat.line, self._bind(pat.name))
        if isinstance(pat, ir.PTuple):
            return (Atom("tuple"), pat.line, [self._pattern(i) for i in pat.items])
        if isinstance(pat, ir.PList):
            return self._list_pattern(pat)
        if isinstance(pat, ir.Wildcard):
            return _var(pat.line, "_")
        if isinstance(pat, ir.PMap):
            fields = [
                (Atom("map_field_exact"), pat.line, self.expr_form(k), self._pattern(v))
                for k, v in pat.items
            ]
            return (Atom("map"), pat.line, fields)
        if isinstance(pat, (ir.Int, ir.Float, ir.String, ir.AtomLit, ir.Bool, ir.Nil)):
            return self.expr_form(pat)
        raise EelError(f"cannot generate a pattern for: {pat!r}")

    def _check_captured(self, name: str, line: int) -> None:
        """A name captured by a lambda or a nested def cannot be rebound."""
        if name in self._captured_now:
            raise EelError(
                f"{line}: name {name!r} is captured by a closure and cannot be rebound"
            )

    def _list_pattern(self, pat: ir.PList) -> tuple:
        line = pat.line
        items = list(pat.items)
        tail = None
        if items and isinstance(items[-1], ir.PStar):
            tail = items.pop()
        form = (
            _var(tail.line, self._bind(tail.name)) if tail else (Atom("nil"), line)
        )
        for item in reversed(items):
            form = (Atom("cons"), line, self._pattern(item), form)
        return form

    # --- expressions ---

    def expr_form(self, expr) -> tuple:
        if isinstance(expr, ir.Int):
            return _int(expr.line, expr.value)
        if isinstance(expr, ir.Float):
            return (Atom("float"), expr.line, expr.value)
        if isinstance(expr, ir.String):
            return (
                Atom("bin"),
                expr.line,
                [
                    (
                        Atom("bin_element"),
                        expr.line,
                        (Atom("string"), expr.line, expr.value),
                        Atom("default"),
                        [Atom("utf8")],
                    )
                ],
            )
        if isinstance(expr, ir.AtomLit):
            return _atom(expr.line, expr.name)
        if isinstance(expr, ir.Bool):
            return _atom(expr.line, "true" if expr.value else "false")
        if isinstance(expr, ir.Nil):
            return _atom(expr.line, "nil")
        if isinstance(expr, ir.Var):
            return _var(expr.line, self._resolve(expr.name, expr.line))
        if isinstance(expr, ir.Tuple):
            return (
                Atom("tuple"),
                expr.line,
                [self.expr_form(x) for x in expr.items],
            )
        if isinstance(expr, ir.List):
            return self._list_form(expr)
        if isinstance(expr, ir.Dict):
            return self._dict_form(expr)
        if isinstance(expr, ir.UnaryOp):
            return self._unary(expr)
        if isinstance(expr, ir.BinOp):
            return self._binop(expr)
        if isinstance(expr, ir.BoolOp):
            return self._boolop(expr)
        if isinstance(expr, ir.Call):
            args = [self.expr_form(a) for a in expr.args]
            key = (expr.name, len(expr.args))
            if key in self._defs:
                callee = _var(expr.line, self._defs[key])
            elif any(k[0] == expr.name for k in self._defs):
                have = ", ".join(
                    f"{expr.name}/{a}" for (nm, a) in sorted(self._defs) if nm == expr.name
                )
                raise EelError(
                    f"{expr.line}: function {expr.name}/{len(expr.args)} is not defined (have: {have})"
                )
            elif expr.name in self._scope:
                callee = _var(expr.line, self._resolve(expr.name, expr.line))
            elif expr.name in self._imports:
                entry = self._imports[expr.name]
                if entry[0] != "fun":
                    raise EelError(
                        f"{expr.line}: {expr.name!r} is a module — call it as {expr.name}.function(...)"
                    )
                _, module, fname = entry
                return (
                    Atom("call"), expr.line,
                    (Atom("remote"), expr.line,
                     (Atom("atom"), 0, Atom(module)), (Atom("atom"), 0, Atom(fname))),
                    args,
                )
            elif self._is_builtin_name(expr.name):
                return self._builtin_form(expr, args)
            elif self._shell_mode:
                hint = ""
                if key in self._later_defs:
                    hint = " (defined below in this cell — move it up)"
                raise EelError(
                    f"{expr.line}: function {expr.name}/{len(expr.args)} is not defined{hint}"
                )
            elif key not in self._module_defs:
                have = sorted(a for (nm, a) in self._module_defs if nm == expr.name)
                hint = (
                    " (have: " + ", ".join(f"{expr.name}/{a}" for a in have) + ")"
                    if have else ""
                )
                raise EelError(
                    f"{expr.line}: function {expr.name}/{len(expr.args)} is not defined{hint}"
                )
            else:
                callee = (Atom("atom"), expr.line, Atom(expr.name))
            return (Atom("call"), expr.line, callee, args)
        if isinstance(expr, ir.Lambda):
            return self._lambda_form(expr)
        if isinstance(expr, ir.Method):
            return self.method_form(expr)

        if isinstance(expr, ir.Receive):
            binder = self._fresh(expr.line, "_eel@r")
            return (Atom("receive"), expr.line, [
                (Atom("clause"), expr.line, [binder], [], [binder]),
            ])

        if isinstance(expr, ir.ListComp):
            return self._listcomp_form(expr)
        if isinstance(expr, ir.DictComp):
            return self._dictcomp_form(expr)
        if isinstance(expr, ir.Subscript):
            return self._helper_call(
                expr.line, "at", [self.expr_form(expr.value), self.expr_form(expr.index)]
            )
        if isinstance(expr, ir.IfExp):
            cond = self._truthy(expr.condition)
            return (Atom("case"), expr.line, cond, [
                (Atom("clause"), expr.line, [_atom(expr.line, "true")], [],
                 [self.expr_form(expr.then_value)]),
                (Atom("clause"), expr.line, [_atom(expr.line, "false")], [],
                 [self.expr_form(expr.else_value)]),
            ])
        if isinstance(expr, ir.Compare):
            found = self._helper_call(
                expr.line, "contains", [self.expr_form(expr.right), self.expr_form(expr.left)]
            )
            if expr.op == "In":
                return found
            return _remote_call(expr.line, "eel_rt", "not_", [found])
        if isinstance(expr, ir.Merge):
            return _remote_call(
                expr.line, "maps", "merge",
                [self.expr_form(expr.left), self.expr_form(expr.right)],
            )
        raise EelError(f"cannot generate an expression for: {expr!r}")

    # --- built-in functions (redefinable by name) ---

    def _is_builtin_name(self, name: str) -> bool:
        """A builtin name is free: no definition, scope entry or import shadows it."""
        if name in self._scope or name in self._imports:
            return False
        defined = {k[0] for k in self._defs} | {k[0] for k in self._module_defs}
        return name in BUILTINS and name not in defined

    def _builtin_form(self, expr: ir.Call, args: list) -> tuple:
        line, name, arity = expr.line, expr.name, len(args)
        if name == "print":
            if arity != 1:
                raise EelError(
                    f"{line}: print takes exactly one argument, got {arity}"
                )
            self._used_print = True
            return self._helper_call(line, "print", args)
        if name == "zip":
            if arity != 2:
                raise EelError(f"{line}: zip takes exactly two lists, got {arity}")
            self._used_zip = True
            return self._helper_call(line, "zip", args)
        if name == "enumerate":
            if arity not in (1, 2):
                raise EelError(
                    f"{line}: enumerate takes one or two arguments, got {arity}"
                )
            self._used_enumerate = True
            start = args[1] if arity == 2 else _int(line, 0)
            return self._helper_call(line, "enumerate", [start, args[0]])
        if name == "len":
            if arity != 1:
                raise EelError(f"{line}: len takes one argument, got {arity}")
            return self._helper_call(line, "length", args)
        if name == "send":
            if arity != 2:
                raise EelError(f"{line}: send takes a pid and a message, got {arity} arguments")
            return _remote_call(line, "erlang", "!", args)
        if name == "self":
            if arity != 0:
                raise EelError(f"{line}: self takes no arguments, got {arity}")
            return _remote_call(line, "erlang", "self", [])
        if name == "spawn":
            if arity != 1:
                raise EelError(f"{line}: spawn takes one function, got {arity} arguments")
            return _remote_call(line, "erlang", "spawn", args)
        if name == "range":
            if not 1 <= arity <= 3:
                raise EelError(
                    f"{line}: range takes one to three arguments, got {arity}"
                )
            self._used_range = True
            start = args[0] if arity >= 2 else _int(line, 0)
            stop = args[1] if arity >= 2 else args[0]
            step = args[2] if arity == 3 else _int(line, 1)
            return self._helper_call(line, "range", [start, stop, step])
        raise EelError(f"{line}: unknown builtin {name}")

    def method_form(self, expr: ir.Method) -> tuple:
        """An stdlib method: dispatch by name and receiver type at runtime.

        ``u.f(...)`` where ``u`` is an ``import x as u`` alias is a remote call
        ``x@y:f(...)`` — a variable of the same name shadows the import.
        """
        line = expr.line
        name = expr.name
        arity = len(expr.args)
        if (
            isinstance(expr.receiver, ir.Var)
            and expr.receiver.name not in self._scope
            and expr.receiver.name in self._imports
            and self._imports[expr.receiver.name][0] == "mod"
        ):
            module = self._imports[expr.receiver.name][1]
            args = [self.expr_form(a) for a in expr.args]
            return _remote_call(line, module, name, args)
        recv = self.expr_form(expr.receiver)
        args = [self.expr_form(a) for a in expr.args]

        # dict (map)
        if name == "items" and arity == 0:
            return _remote_call(line, "maps", "to_list", [recv])
        if name == "keys" and arity == 0:
            return _remote_call(line, "maps", "keys", [recv])
        if name == "values" and arity == 0:
            return _remote_call(line, "maps", "values", [recv])
        if name == "get" and arity == 1:
            return _remote_call(line, "maps", "get", [args[0], recv, _atom(line, "nil")])
        if name == "get" and arity == 2:
            return _remote_call(line, "maps", "get", [args[0], recv, args[1]])

        # list / tuple
        if name == "count" and arity == 1:
            return self._count_form(line, recv, args[0])

        # str (a binary): string:* also takes chardata — so check is_binary
        if name == "join" and arity == 1:
            self._used_join = True
            return self._as_binary(
                line, recv, name,
                lambda v: _remote_call(
                    line, "erlang", "iolist_to_binary",
                    [self._helper_call(line, "join", [v, args[0]])],
                ),
            )
        if name == "splitlines" and arity == 0:
            return self._as_binary(
                line, recv, name, lambda v: self._splitlines_form(line, v)
            )
        build = _STR_METHODS.get((name, arity))
        if build is not None:
            return self._as_binary(line, recv, name, lambda v: build(line, v, args))

        raise EelError(
            f"{line}: method {name}/{arity} is not supported (standard library only)"
        )

    def _fresh(self, line: int, base: str) -> tuple:
        """A fresh binder name (`@` keeps it clear of user names)."""
        self._temp += 1
        return (Atom("var"), line, Atom(f"{base}{self._temp}"))

    def _as_binary(self, line, recv, name, build) -> tuple:
        binder = self._fresh(line, "_eel@m")
        other = self._fresh(line, "_eel@r")
        check = [[_remote_call(line, "erlang", "is_binary", [binder])]]
        fail = self._bad_receiver(line, name, other)
        return (Atom("case"), line, recv, [
            (Atom("clause"), line, [binder], check, [build(binder)]),
            (Atom("clause"), line, [other], [], [fail]),
        ])

    @staticmethod
    def _bad_argument(line, name, value) -> tuple:
        """`erlang:error({bad_argument, method, value})` — a wrong method argument."""
        return _remote_call(line, "erlang", "error", [
            (Atom("tuple"), line,
             [_atom(line, "bad_argument"), _atom(line, name), value]),
        ])

    @staticmethod
    def _bad_receiver(line, name, value) -> tuple:
        """`erlang:error({bad_receiver, method, value})` — the crash reason is named."""
        return _remote_call(line, "erlang", "error", [
            (Atom("tuple"), line,
             [_atom(line, "bad_receiver"), _atom(line, name), value]),
        ])

    def _splitlines_form(self, line, v) -> tuple:
        """Python `splitlines`: an empty string → [], a trailing newline adds no empty item."""
        empty_bin = (Atom("bin"), line, [])
        global_opt = _list_expr(line, [(Atom("atom"), line, Atom("global"))])
        separators = _list_expr(
            line, [_bin_literal(line, "\r\n"), _bin_literal(line, "\n"), _bin_literal(line, "\r")]
        )
        split = _remote_call(line, "binary", "split", [v, separators, global_opt])
        parts = self._fresh(line, "_eel@p")
        tail = self._fresh(line, "_eel@l")
        drop_last = (Atom("case"), line, _remote_call(line, "lists", "last", [parts]), [
            (Atom("clause"), line, [empty_bin], [],
             [_remote_call(line, "lists", "droplast", [parts])]),
            (Atom("clause"), line, [tail], [], [parts]),
        ])
        non_empty = (Atom("case"), line, split, [
            (Atom("clause"), line, [parts], [], [drop_last]),
        ])
        return (Atom("case"), line, v, [
            (Atom("clause"), line, [empty_bin], [], [_list_expr(line, [])]),
            (Atom("clause"), line, [_var(line, "_")], [], [non_empty]),
        ])

    def _count_form(self, line, recv, arg) -> tuple:
        e = self._fresh(line, "_eel@e")
        l = self._fresh(line, "_eel@l")
        t = self._fresh(line, "_eel@t")
        other = self._fresh(line, "_eel@r")

        def count_of(source):
            # annotation 0: the comprehension is internal, not written by the user
            comp = (
                Atom("lc"), 0, e,
                [(Atom("generate"), 0, e, source), _op(0, "=:=", e, arg)],
            )
            return _remote_call(line, "erlang", "length", [comp])

        return (Atom("case"), line, recv, [
            (Atom("clause"), line, [l], [[_remote_call(line, "erlang", "is_list", [l])]],
             [count_of(l)]),
            (Atom("clause"), line, [t], [[_remote_call(line, "erlang", "is_tuple", [t])]],
             [count_of(_remote_call(line, "erlang", "tuple_to_list", [t]))]),
            (Atom("clause"), line, [other], [], [self._bad_receiver(line, "count", other)]),
        ])

    def _list_form(self, expr: ir.List) -> tuple:
        form = (Atom("nil"), expr.line)
        for item in reversed(expr.items):
            form = (Atom("cons"), expr.line, self.expr_form(item), form)
        return form

    def _dict_form(self, expr: ir.Dict) -> tuple:
        fields = [
            (Atom("map_field_assoc"), expr.line, self.expr_form(k), self.expr_form(v))
            for k, v in expr.items
        ]
        return (Atom("map"), expr.line, fields)

    def _unary(self, expr: ir.UnaryOp) -> tuple:
        operand = self.expr_form(expr.operand)
        if expr.op == "USub":
            return (Atom("op"), expr.line, Atom("-"), operand)
        if expr.op == "Not":
            return _remote_call(expr.line, "eel_rt", "not_", [operand])
        if expr.op == "UAdd":
            return operand
        raise EelError(f"unary operator {expr.op} is not supported")

    _COMPARE = {
        "Lt": "lt", "LtE": "le", "Gt": "gt", "GtE": "ge",
    }
    _PY_SYMBOL = {"Add": "add"}

    def _binop(self, expr: ir.BinOp) -> tuple:
        line = expr.line
        if expr.op in self._COMPARE:
            return self._helper_call(
                line,
                self._COMPARE[expr.op],
                [self.expr_form(expr.left), self.expr_form(expr.right)],
            )
        if expr.op in self._PY_SYMBOL:
            return self._helper_call(
                line, self._PY_SYMBOL[expr.op],
                [self.expr_form(expr.left), self.expr_form(expr.right)],
            )
        if expr.op in _OP_SYMBOL:
            return _op(
                line,
                _OP_SYMBOL[expr.op],
                self.expr_form(expr.left),
                self.expr_form(expr.right),
            )
        if expr.op == "FloorDiv":
            self._used_floordiv = True
            return self._helper_call(
                line, "floordiv", [self.expr_form(expr.left), self.expr_form(expr.right)]
            )
        if expr.op == "Mod":
            self._used_mod = True
            return self._helper_call(
                line, "mod", [self.expr_form(expr.left), self.expr_form(expr.right)]
            )
        if expr.op == "Pow":
            self._used_pow = True
            return self._helper_call(
                line, "pow", [self.expr_form(expr.left), self.expr_form(expr.right)]
            )
        raise EelError(f"binary operator {expr.op} is not supported")

    def _truthy(self, expr) -> tuple:
        """A condition: Python truthiness through the runtime (a comparison is already bool)."""
        if isinstance(expr, ir.BinOp) and expr.op in ("Eq", "NotEq", "Lt", "LtE", "Gt", "GtE"):
            return self.expr_form(expr)
        return _remote_call(expr.line, "eel_rt", "truthy", [self.expr_form(expr)])

    def _boolop(self, expr: ir.BoolOp) -> tuple:
        """`and`/`or` return an operand (Python), evaluated lazily."""
        name = "and" if expr.op == "And" else "or"
        form = self.expr_form(expr.operands[0])
        for operand in expr.operands[1:]:
            form = _remote_call(expr.line, "eel_rt", name + "_", [form, self.expr_form(operand)])
        return form

    def _lambda_form(self, expr: ir.Lambda) -> tuple:
        saved_scope = dict(self._scope)
        saved_taken = dict(self._taken)
        captured = self._begin_closure((ir.Return(value=expr.body, line=expr.line),))
        params = [_var(expr.line, self._bind(p)) for p in expr.params]
        body = self.expr_form(expr.body)
        self._end_closure(captured)
        self._scope = saved_scope
        self._taken = saved_taken
        return (
            Atom("fun"),
            expr.line,
            (Atom("clauses"), [(Atom("clause"), expr.line, params, [], [body])]),
        )

    def _listcomp_form(self, expr: ir.ListComp) -> tuple:
        saved_scope = dict(self._scope)
        saved_taken = dict(self._taken)
        self._taken = {}  # comprehension targets are a local scope, names do not inherit X@N
        quals = self._qualifiers(expr.qualifiers)
        elt = self.expr_form(expr.element)
        self._scope = saved_scope
        self._taken = saved_taken
        return (Atom("lc"), expr.line, elt, quals)

    def _dictcomp_form(self, expr: ir.DictComp) -> tuple:
        saved_scope = dict(self._scope)
        saved_taken = dict(self._taken)
        self._taken = {}
        quals = self._qualifiers(expr.qualifiers)
        key = self.expr_form(expr.key)
        value = self.expr_form(expr.value)
        self._scope = saved_scope
        self._taken = saved_taken
        return (
            Atom("mc"),
            expr.line,
            (Atom("map_field_assoc"), expr.line, key, value),
            quals,
        )

    def _qualifiers(self, quals) -> list:
        out = []
        for q in quals:
            if isinstance(q, ir.Gen):
                self._used_iter = True
                iter_form = self._helper_call(
                    q.line, "iter", [self.expr_form(q.iter)]
                )
                pattern = self._pattern(q.target)
                out.append((Atom("generate"), q.line, pattern, iter_form))
            elif isinstance(q, ir.MapGen):
                map_form = self.expr_form(q.map)
                key_pat = self._pattern(q.key)
                val_pat = self._pattern(q.value)
                out.append(
                    (
                        Atom("m_generate"),
                        q.line,
                        (Atom("map_field_exact"), q.line, key_pat, val_pat),
                        map_form,
                    )
                )
            elif isinstance(q, ir.Filter):
                out.append(self._truthy(q.expr))
            else:
                raise EelError(f"cannot generate a qualifier for: {q!r}")
        return out

def calls_of(function) -> list:
    """(name, arity, line) of every plain call inside a function — for the export check."""
    out = []

    def walk(e):
        if e is None:
            return
        if isinstance(e, ir.Call):
            out.append((e.name, len(e.args), e.line))
            for a in e.args:
                walk(a)
        elif isinstance(e, (ir.Tuple, ir.List)):
            for i in e.items:
                walk(i)
        elif isinstance(e, ir.Dict):
            for k, v in e.items:
                walk(k)
                walk(v)
        elif isinstance(e, ir.UnaryOp):
            walk(e.operand)
        elif isinstance(e, (ir.BinOp, ir.Merge)):
            walk(e.left)
            walk(e.right)
        elif isinstance(e, ir.BoolOp):
            for v in e.operands:
                walk(v)
        elif isinstance(e, ir.Method):
            walk(e.receiver)
            for a in e.args:
                walk(a)
        elif isinstance(e, ir.RemoteCall):
            for a in e.args:
                walk(a)
        elif isinstance(e, ir.Subscript):
            walk(e.value)
            walk(e.index)
        elif isinstance(e, ir.IfExp):
            walk(e.condition)
            walk(e.then_value)
            walk(e.else_value)
        elif isinstance(e, ir.Compare):
            walk(e.left)
            walk(e.right)
        elif isinstance(e, ir.Lambda):
            walk(e.body)
        elif isinstance(e, (ir.ListComp, ir.DictComp)):
            for q in e.qualifiers:
                if isinstance(q, ir.Gen):
                    walk(q.iter)
                elif isinstance(q, ir.MapGen):
                    walk(q.map)
                elif isinstance(q, ir.Filter):
                    walk(q.expr)

    def block(stmts):
        for s in stmts:
            if isinstance(s, (ir.Return, ir.Expr)):
                walk(s.value)
            elif isinstance(s, ir.Assign):
                walk(s.value)
            elif isinstance(s, ir.If):
                walk(s.condition)
                block(s.then_body)
                block(s.else_body)
            elif isinstance(s, ir.Match):
                walk(s.subject)
                for c in s.cases:
                    walk(c.guard)
                    block(c.body)
                walk(s.after_timeout)
                block(s.after_body)
            elif isinstance(s, (ir.Def, ir.NestedDef)):
                block(s.statements)

    block(function.statements)
    return out


def module_forms(module: ir.Module) -> list:
    return _Gen().module_forms(module)
