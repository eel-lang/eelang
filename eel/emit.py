"""The generator: Python AST → the Erlang Abstract Format.

There is no IR and no versioning: one Python name is one Erlang variable, as in Erlang.
The analysis pass has already resolved and checked every name; this file only builds
forms (plus the compiler temps for ``and``/``or``, multi-shape patterns and guard
truthiness).
"""

from __future__ import annotations

import ast

from .errors import CompilerBug, EelError
from .forms import (
    atom, attribute, bin_, call_, case_, clause, cons, empty_bin, float_, fun_,
    function_, generate, int_, key_form, lc, list_, local_fun, map_,
    map_field_assoc, map_field_exact, match_, mc, named_fun, nil, op, receive_,
    remote_call, remote_fun, remote_zero, try_, tuple_, unary_op, var,
)
from .frontend import (
    ATOM_KEY_MARKER,
    BUILTINS,
    RESERVED_NAMES,
    TIMEOUT_ONLY,
    TYPE_CHECKERS,
    is_receive_subject,
    pattern_bracket,
    snake_case,
)
from .analysis import KNOWN_METHODS, TYPE_GUARDS
from .term import Atom

COMPILE_OPTS = [
    Atom("debug_info"),
    Atom("no_auto_import"),
    Atom("nowarn_unused_vars"),
    Atom("nowarn_unused_function"),
    Atom("nowarn_nomatch"),
    Atom("nowarn_shadow_vars"),
    Atom("nowarn_ignored"),
]

def variable_name(name: str) -> Atom:
    """``x`` → ``X``, ``new_map`` → ``New_map``."""
    return Atom(name[0].upper() + name[1:])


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
        return all(is_pure(f[2]) and is_pure(f[3]) for f in form[2])
    if kind == Atom("op"):
        return all(is_pure(f) for f in form[2:] if isinstance(f, tuple))
    return False


def truthy_chain(v: tuple) -> tuple:
    """``not (V =:= false orelse … orelse V == 0)`` — Python truthiness as a guard."""
    line = v[1]
    empty_map = op(
        line, "andalso",
        remote_call(line, "erlang", "is_map", [v]),
        op(line, "=:=", remote_call(line, "erlang", "map_size", [v]), int_(line, 0)),
    )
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


def _contains_match_or(pat: ast.AST) -> bool:
    if isinstance(pat, ast.MatchOr):
        return True
    return any(_contains_match_or(child) for child in ast.iter_child_nodes(pat))


def _pattern_capture_names(pat: ast.AST) -> list[str]:
    names: set[str] = set()

    def walk(node: ast.AST) -> None:
        if isinstance(node, (ast.MatchAs, ast.MatchStar)):
            name = getattr(node, "name", None)
            if name and name != "_" and not name[:1].isupper():
                names.add(name)
        for child in ast.iter_child_nodes(node):
            walk(child)

    walk(pat)
    return sorted(names)


def _skeleton_capture_names(pat: ast.AST) -> list[str]:
    """Capture names outside MatchOr subtrees (names inside MatchOr belong to holes)."""
    names: set[str] = set()

    def walk(node: ast.AST) -> None:
        if isinstance(node, ast.MatchOr):
            return
        if isinstance(node, (ast.MatchAs, ast.MatchStar)):
            name = getattr(node, "name", None)
            if name and name != "_" and not name[:1].isupper():
                names.add(name)
        for child in ast.iter_child_nodes(node):
            walk(child)

    walk(pat)
    return sorted(names)


def _rename_pattern_vars(form, mapping: dict):
    if isinstance(form, tuple):
        if len(form) == 3 and form[0] == Atom("var") and form[2] in mapping:
            return (form[0], form[1], mapping[form[2]])
        return tuple(_rename_pattern_vars(item, mapping) for item in form)
    if isinstance(form, list):
        return [_rename_pattern_vars(item, mapping) for item in form]
    return form


def _pattern_var_names(form) -> set[str]:
    found: set[str] = set()
    stack = [form]
    while stack:
        item = stack.pop()
        if isinstance(item, tuple):
            if len(item) == 3 and item[0] == Atom("var"):
                found.add(str(item[2]))
            stack.extend(item)
        elif isinstance(item, list):
            stack.extend(item)
    return found


def _count_form_nodes(root, limit: int = 2_000_000) -> int:
    stack = [root]
    total = 0
    while stack:
        item = stack.pop()
        if isinstance(item, tuple):
            total += 1
            if total > limit:
                return total
            stack.extend(item)
        elif isinstance(item, list):
            stack.extend(item)
    return total


class Emitter:
    def __init__(self, module):
        self.module = module
        self.chars = module.chars
        self.imports = module.imports
        self.temp = 0
        self._ast_depth = 0

    def _enter_ast_depth(self, node) -> int:
        self._ast_depth += 1
        if self._ast_depth > 500:
            self._ast_depth -= 1
            raise EelError("the code is nested too deeply", getattr(node, "lineno", None) or 1)
        return self._ast_depth

    def _leave_ast_depth(self) -> None:
        self._ast_depth -= 1

    def fresh(self, kind: str) -> Atom:
        self.temp += 1
        return Atom(f"_eel@{kind}{self.temp}")

    # --- module ---

    def emit_module(self) -> list:
        decorated = []
        function_forms = []
        for fn in self.module.functions:
            if fn.decorator_list:
                impl = Atom(f"{fn.name}@impl")
                decorated.append((fn, impl))
                function_forms.append(self.emit_function(fn, impl))
                function_forms.append(self.emit_wrapper(fn))
            else:
                function_forms.append(self.emit_function(fn, Atom(fn.name)))
        exports = [(Atom(fn.name), len(fn.args.args)) for fn in self.module.functions]
        forms = [attribute(0, "module", Atom(self.module.atom))]
        if decorated:
            forms.append(attribute(0, "on_load", (Atom("eel_on_load"), 0)))
        forms.append(attribute(0, "compile", list(COMPILE_OPTS)))
        forms.append(attribute(0, "export", exports))
        forms.append(attribute(0, "export_type", []))
        forms.append(attribute(0, "file", (self.module.abs_path, 0)))
        forms.extend(function_forms)
        if decorated:
            forms.append(self.on_load_form(decorated))
        return forms

    def emit_function(self, fn: ast.FunctionDef, name: Atom) -> tuple:
        self.temp = 0
        line = fn.lineno
        params = [var(line, variable_name(arg.arg)) for arg in fn.args.args]
        body = self.emit_block(fn.body)
        form = function_(line, name, len(params), [clause(line, params, [], body)])
        if _count_form_nodes(form) > 2_000_000:
            raise EelError("generated code is too large", line)
        return form

    def emit_wrapper(self, fn: ast.FunctionDef) -> tuple:
        line = fn.lineno
        arity = len(fn.args.args)
        params = [var(line, f"P{i}") for i in range(arity)]
        callee = remote_call(
            line, "persistent_term", "get",
            [key_form(line, self.module.atom, fn.name, arity)],
        )
        return function_(
            line, Atom(fn.name), arity, [clause(line, params, [], [call_(line, callee, params)])]
        )

    def decorator_form(self, dec: ast.AST) -> tuple:
        if isinstance(dec, ast.Call):
            return self.emit_expr(dec)
        ref = getattr(dec, "_eel_decorator", None)
        if ref is None:
            raise CompilerBug(f"unresolved decorator at line {dec.lineno}")
        kind = ref[0]
        if kind == "local":
            return local_fun(dec.lineno, ref[1], ref[2])
        if kind == "remote":
            return remote_fun(dec.lineno, ref[1], ref[2], ref[3])
        if kind == "var":
            return var(dec.lineno, variable_name(ref[1]))
        raise CompilerBug(f"unknown decorator kind {kind!r}")

    def apply_decorators(self, value: tuple, decorators: list, line: int | None = None) -> tuple:
        """Apply decorators bottom-up; ``line`` overrides each decorator's own line."""
        for dec in reversed(decorators):
            at = dec.lineno if line is None else line
            value = call_(at, self.decorator_form(dec), [value])
        return value

    def on_load_form(self, decorated: list) -> tuple:
        self.temp = 0
        line = 0
        puts = []
        for fn, impl in decorated:
            arity = len(fn.args.args)
            value = local_fun(line, str(impl), arity)
            value = self.apply_decorators(value, fn.decorator_list, line)
            puts.append(remote_call(
                line, "persistent_term", "put",
                [key_form(line, self.module.atom, fn.name, arity), value],
            ))
        return function_(
            line, Atom("eel_on_load"), 0,
            [clause(line, [], [], puts + [atom(line, "ok")])],
        )

    # --- blocks and statements ---

    def emit_block(self, stmts: list) -> list:
        out = []
        for stmt in stmts:
            out.extend(self.emit_stmt(stmt))
        if not out:
            out.append(atom(1, "nil"))
        return out

    def emit_stmt(self, node: ast.stmt) -> list:
        self._enter_ast_depth(node)
        try:
            line = node.lineno
            if isinstance(node, ast.FunctionDef):
                return [self.emit_nested_def(node)]
            if isinstance(node, ast.Assign):
                if len(node.targets) != 1:
                    raise EelError("chained assignment a = b = … is not supported", line)
                target = self.target_pattern(node.targets[0])
                value = self.emit_expr(node.value)
                return [match_(line, target, value)]
            if isinstance(node, ast.AnnAssign):
                if node.value is None:
                    raise EelError("annotation without a value is not supported", line)
                target = self.target_pattern(node.target)
                value = self.emit_expr(node.value)
                return [match_(line, target, value)]
            if isinstance(node, ast.Expr):
                return [self.emit_expr(node.value)]
            if isinstance(node, ast.Return):
                if node.value is None:
                    return [atom(line, "nil")]
                return [self.emit_expr(node.value)]
            if isinstance(node, ast.Pass):
                return [atom(line, "nil")]
            if isinstance(node, ast.If):
                return [self.emit_if(node)]
            if isinstance(node, ast.Match):
                return [self.emit_match(node)]
            if isinstance(node, ast.Try):
                return [self.emit_try(node)]
            if isinstance(node, ast.TryStar):
                raise EelError("except* is not supported", line)
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                raise EelError("imports are only allowed at the top level", line)
            if isinstance(node, (ast.For, ast.While)):
                raise EelError(
                    f"loop {type(node).__name__} is forbidden — eel has no mutation", line
                )
            if isinstance(node, ast.ClassDef):
                raise EelError("classes are not supported — eel has no types", line)
            if isinstance(node, ast.Assert):
                raise EelError("assert is not supported", line)
            if isinstance(node, ast.Delete):
                raise EelError("del is forbidden", line)
            raise EelError(f"statement {type(node).__name__} is not supported", line)
        finally:
            self._leave_ast_depth()

    def emit_nested_def(self, node: ast.FunctionDef) -> tuple:
        line = node.lineno
        name = variable_name(node.name)
        params = [var(line, variable_name(arg.arg)) for arg in node.args.args]
        body = self.emit_block(node.body)
        fun = named_fun(line, name, [clause(line, params, [], body)])
        # Decorators run when the def executes, bottom-up, over the named fun value.
        # Recursion inside the body goes through the named fun itself, not its wrapper.
        fun = self.apply_decorators(fun, node.decorator_list)
        return match_(line, var(line, name), fun)

    def emit_if(self, node: ast.If) -> tuple:
        line = node.lineno
        then_forms = self.emit_block(node.body)
        if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
            else_forms = [self.emit_if(node.orelse[0])]
        elif node.orelse:
            else_forms = self.emit_block(node.orelse)
        else:
            else_forms = [atom(line, "nil")]
        subject = self.truthy_expr(node.test)
        return case_(line, subject, [
            clause(line, [atom(line, "true")], [], then_forms),
            clause(line, [atom(line, "false")], [], else_forms),
        ])

    def emit_match(self, node: ast.Match) -> tuple:
        line = node.lineno
        receive = is_receive_subject(node.subject)
        if receive:
            clauses = []
            timeout_form = None
            after_body = None
            for case in node.cases:
                pat = case.pattern
                if (
                    isinstance(pat, ast.MatchClass)
                    and isinstance(pat.cls, ast.Name)
                    and pat.cls.id == "Timeout"
                ):
                    timeout_form = self.emit_expr(pat._eel_timeout_expr)
                    after_body = self.emit_block(case.body)
                    continue
                body_forms = self.emit_block(case.body)
                guard_form = self.emit_guard(case.guard) if case.guard is not None else None
                variants = self.pattern_variants(pat)
                case_line = getattr(pat, "lineno", line)
                for pat_form, type_guards in variants:
                    guard_exprs = []
                    if guard_form is not None:
                        guard_exprs.append(guard_form)
                    guard_exprs.extend(type_guards)
                    guard = [guard_exprs] if guard_exprs else []
                    clauses.append(clause(case_line, [pat_form], guard, body_forms))
            if timeout_form is not None:
                return receive_(line, clauses, timeout_form, after_body)
            return receive_(line, clauses)
        return self.emit_value_match(node, line)

    # --- try / except / else / finally ---

    def _try_outcome(self, line: int, forms: list, tag: str, names: list) -> list:
        """Evaluate ``forms`` and return ``{tag, Value, *names}``."""
        value = self.fresh("tryv")
        body = list(forms)
        body[-1] = match_(line, var(line, value), body[-1])
        body.append(tuple_(
            line,
            [atom(line, tag), var(line, value)]
            + [var(line, variable_name(name)) for name in names],
        ))
        return body

    def _try_finish(self, line: int, expr: tuple, names: list) -> tuple:
        """Unpack the success tuple of a try wrapper in the enclosing scope."""
        value = self.fresh("tryval")
        pattern = tuple_(
            line,
            [atom(line, "_eel_ok"), var(line, value)]
            + [var(line, variable_name(name)) for name in names],
        )
        return case_(line, expr, [clause(line, [pattern], [], [var(line, value)])])

    def _except_guard(self, line: int, kinds, reason: tuple) -> tuple | None:
        """A guard that tests the error-kind atoms in ``kinds``."""
        if not kinds or "error" in kinds:
            return None
        guard = None
        for kind in kinds:
            kind_atom = atom(line, kind)
            direct = op(line, "=:=", reason, kind_atom)
            head = remote_call(line, "erlang", "element", [int_(line, 1), reason])
            tuple_kind = op(
                line, "andalso",
                remote_call(line, "erlang", "is_tuple", [reason]),
                op(line, "=:=", head, kind_atom),
            )
            term = op(line, "orelse", direct, tuple_kind)
            guard = term if guard is None else op(line, "orelse", guard, term)
        return guard

    def emit_try(self, node: ast.Try) -> tuple:
        """Lower try/except to nested zero-arity funs and Erlang ``try``.

        Erlang does not let variables bound in a try body or its catch clauses be
        used outside that try, and the same names may be bound on different Eel
        branches.  Each branch therefore runs in a local fun and returns a tuple of
        its exports; the surrounding case unpacks that tuple into the ordinary Eel
        variables.  Finally is run by a wrapper around the core try so its
        bindings can be exported and an uncaught exception can be re-raised with
        its original class and stacktrace after the cleanup.
        """
        line = node.lineno
        core_exports = list(node._eel_try_exports_core)
        final_new = list(node._eel_try_final_new)
        exports = list(node._eel_try_exports)
        has_else = bool(node.orelse)

        body_names = list(node._eel_try_body_new) if has_else else core_exports
        body_fun = fun_(line, [clause(
            line, [], [],
            self._try_outcome(
                line, self.emit_block(node.body),
                "_eel_normal" if has_else else "_eel_ok", body_names,
            ),
        )])
        raw_expr = call_(line, body_fun, [])

        if node.handlers:
            catch_clauses = []
            for index, handler in enumerate(node.handlers):
                hline = handler.lineno
                reason = self.fresh("tryr")
                stacktrace = self.fresh("tryst")
                catch_pattern = tuple_(hline, [
                    atom(hline, "error"), var(hline, reason), var(hline, stacktrace),
                ])
                guard_expr = self._except_guard(
                    hline, handler._eel_except_kinds, var(hline, reason)
                )
                guard = [[guard_expr]] if guard_expr is not None else []
                handler_forms = []
                if handler.name and handler.name != "_":
                    handler_forms.append(match_(
                        hline, var(hline, variable_name(handler.name)),
                        var(hline, reason),
                    ))
                handler_forms += self.emit_block(handler.body)
                tag = f"_eel_handled{index}" if has_else else "_eel_ok"
                catch_clauses.append(clause(
                    hline, [catch_pattern], guard,
                    self._try_outcome(hline, handler_forms, tag, core_exports),
                ))
            raw_expr = try_(line, [raw_expr], [], catch_clauses, [])

        if not has_else:
            core_expr = raw_expr
        else:
            clauses = []
            body_value = self.fresh("tryv")
            normal_pattern = tuple_(
                line,
                [atom(line, "_eel_normal"), var(line, body_value)]
                + [var(line, variable_name(name)) for name in body_names],
            )
            clauses.append(clause(
                line, [normal_pattern], [],
                self._try_outcome(
                    line, self.emit_block(node.orelse), "_eel_ok", core_exports
                ),
            ))
            for index in range(len(node.handlers)):
                handled_value = self.fresh("tryv")
                pattern = tuple_(
                    line,
                    [atom(line, f"_eel_handled{index}"), var(line, handled_value)]
                    + [var(line, variable_name(name)) for name in core_exports],
                )
                result = tuple_(
                    line,
                    [atom(line, "_eel_ok"), var(line, handled_value)]
                    + [var(line, variable_name(name)) for name in core_exports],
                )
                clauses.append(clause(line, [pattern], [], [result]))
            runner = fun_(line, [clause(line, [], [], [raw_expr])])
            core_expr = case_(line, call_(line, runner, []), clauses)

        core_fun = fun_(line, [clause(line, [], [], [core_expr])])
        if not node.finalbody:
            return self._try_finish(
                line, call_(line, core_fun, []), core_exports
            )

        outcome = self.fresh("tryout")
        class0, reason0, stack0 = (
            self.fresh("tryc"), self.fresh("tryr0"), self.fresh("trys0")
        )
        raised0 = tuple_(line, [
            atom(line, "_eel_raised"),
            var(line, class0), var(line, reason0), var(line, stack0),
        ])
        protected = try_(
            line,
            [call_(line, core_fun, [])],
            [],
            [clause(
                line,
                [tuple_(line, [
                    var(line, class0), var(line, reason0), var(line, stack0),
                ])],
                [],
                [raised0],
            )],
            [],
        )

        final_forms = self.emit_block(node.finalbody)
        value = self.fresh("tryv")
        core_temps = [self.fresh("trye") for _ in core_exports]
        normal_pattern = tuple_(
            line,
            [atom(line, "_eel_ok"), var(line, value)]
            + [var(line, temp) for temp in core_temps],
        )
        by_name = dict(zip(core_exports, core_temps))
        packed = [atom(line, "_eel_ok"), var(line, value)]
        for name in exports:
            if name in final_new:
                packed.append(var(line, variable_name(name)))
            else:
                packed.append(var(line, by_name[name]))
        normal_body = [tuple_(line, packed)]

        class1, reason1, stack1 = (
            self.fresh("tryc"), self.fresh("tryr"), self.fresh("trys")
        )
        raised_pattern = tuple_(
            line,
            [atom(line, "_eel_raised")]
            + [var(line, temp) for temp in (class1, reason1, stack1)],
        )
        raised_body = [remote_call(line, "erlang", "raise", [
            var(line, class1), var(line, reason1), var(line, stack1),
        ])]
        pack_case = case_(line, var(line, outcome), [
            clause(line, [normal_pattern], [], normal_body),
            clause(line, [raised_pattern], [], raised_body),
        ])
        wrapper_fun = fun_(line, [clause(
            line, [], [],
            [match_(line, var(line, outcome), protected),
             *final_forms,
             pack_case],
        )])
        return self._try_finish(line, call_(line, wrapper_fun, []), exports)

    # --- targets and patterns ---

    def target_pattern(self, node: ast.AST) -> tuple:
        self._enter_ast_depth(node)
        try:
            line = getattr(node, "lineno", 1)
            if isinstance(node, ast.Name):
                name = node.id
                if name == "Timeout":
                    raise EelError(TIMEOUT_ONLY, line)
                if name == "_":
                    return var(line, "_")
                if name[:1].isupper():
                    return atom(line, snake_case(name))
                return var(line, variable_name(name))
            if isinstance(node, ast.Tuple):
                items = []
                for item in node.elts:
                    if isinstance(item, ast.Starred):
                        raise EelError("* is not allowed in a tuple pattern", line)
                    items.append(self.target_pattern(item))
                return tuple_(line, items)
            if isinstance(node, ast.List):
                elts = list(node.elts)
                tail = nil(line)
                if elts and isinstance(elts[-1], ast.Starred):
                    star = elts.pop()
                    value = star.value
                    if not isinstance(value, ast.Name):
                        raise EelError("star is only allowed for a lowercase name", line)
                    if value.id == "_":
                        tail = var(line, "_")
                    elif value.id[:1].isupper():
                        raise EelError("star is only allowed for a lowercase name", line)
                    else:
                        tail = var(line, variable_name(value.id))
                forms = [self.target_pattern(item) for item in elts]
                out = tail
                for form in reversed(forms):
                    out = cons(line, form, out)
                return out
            if isinstance(node, ast.Dict):
                fields = []
                for key, value in zip(node.keys, node.values):
                    if key is None:
                        raise EelError("** in a pattern is not supported", line)
                    fields.append(map_field_exact(
                        line, self.pattern_key_form(key), self.target_pattern(value)
                    ))
                return map_(line, fields)
            if isinstance(node, ast.Constant):
                return self.constant_form(node)
            if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
                if isinstance(node.operand, ast.Constant) and type(node.operand.value) in (
                    int, float
                ):
                    value = -node.operand.value if isinstance(node.op, ast.USub) \
                        else node.operand.value
                    if isinstance(value, int):
                        return int_(line, value)
                    return float_(line, value)
                raise EelError("unsupported assignment pattern", line)
            if isinstance(node, ast.Starred):
                raise EelError("star is only allowed in a list pattern", line)
            raise EelError("unsupported assignment pattern", line)
        finally:
            self._leave_ast_depth()

    def pattern_key_form(self, node: ast.AST) -> tuple:
        line = getattr(node, "lineno", 1)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and \
                node.value.id == ATOM_KEY_MARKER:
            if node.attr == "Timeout":
                raise EelError(TIMEOUT_ONLY, line)
            if node.attr and node.attr[0].isupper():
                return atom(line, snake_case(node.attr))
            raise EelError(
                "a dictionary pattern key must be a literal or a capitalized atom", line
            )
        if isinstance(node, ast.Name):
            if node.id == "Timeout":
                raise EelError(TIMEOUT_ONLY, line)
            if node.id[:1].isupper():
                return atom(line, snake_case(node.id))
            raise EelError(
                "a dictionary pattern key must be a literal or a capitalized atom", line
            )
        return self.literal_pattern_form(node)

    def literal_pattern_form(self, node: ast.AST) -> tuple:
        line = getattr(node, "lineno", 1)
        if isinstance(node, ast.Constant):
            return self.constant_form(node)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            if isinstance(node.operand, ast.Constant) and type(node.operand.value) in (
                int, float
            ):
                value = -node.operand.value if isinstance(node.op, ast.USub) \
                    else node.operand.value
                if isinstance(value, int):
                    return int_(line, value)
                return float_(line, value)
        if isinstance(node, ast.Name):
            if node.id == "Timeout":
                raise EelError(TIMEOUT_ONLY, line)
            if node.id[:1].isupper():
                return atom(line, snake_case(node.id))
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and \
                node.value.id == ATOM_KEY_MARKER:
            if node.attr == "Timeout":
                raise EelError(TIMEOUT_ONLY, line)
            if node.attr and node.attr[0].isupper():
                return atom(line, snake_case(node.attr))
        raise EelError("unsupported literal pattern", line)

    def pattern_variants(self, pat: ast.AST) -> list:
        self._enter_ast_depth(pat)
        try:
            """A pattern → [(form, type-pattern guard forms)]: one per alternative of an
            or-pattern, with nested or-patterns distributed over the constructors."""
            line = getattr(pat, "lineno", 1)
            if isinstance(pat, ast.MatchValue):
                return [(self.literal_pattern_form(pat.value), [])]
            if isinstance(pat, ast.MatchSingleton):
                if pat.value is True:
                    return [(atom(line, "true"), [])]
                if pat.value is False:
                    return [(atom(line, "false"), [])]
                return [(atom(line, "nil"), [])]
            if isinstance(pat, ast.MatchAs):
                if pat.pattern is not None:
                    raise EelError("as-pattern is not supported", line)
                if pat.name is None or pat.name == "_":
                    return [(var(line, "_"), [])]
                if pat.name == "Timeout":
                    raise EelError(TIMEOUT_ONLY, line)
                if pat.name[:1].isupper():
                    return [(atom(line, snake_case(pat.name)), [])]
                return [(var(line, variable_name(pat.name)), [])]
            if isinstance(pat, ast.MatchStar):
                if pat.name is None or pat.name == "_":
                    return [(var(line, "_"), [])]
                if pat.name[:1].isupper():
                    raise EelError("star is only allowed for a lowercase name", line)
                return [(var(line, variable_name(pat.name)), [])]
            if isinstance(pat, ast.MatchSequence):
                is_list = pattern_bracket(pat, self.chars) == "["
                items = list(pat.patterns)
                star = None
                if items and isinstance(items[-1], ast.MatchStar):
                    if not is_list:
                        raise EelError("* is only allowed in a list pattern", line)
                    star = items.pop()
                variant_lists = [self.pattern_variants(item) for item in items]
                combos = [([], [])]
                for variants in variant_lists:
                    new = []
                    for forms, guards in combos:
                        for form, more in variants:
                            new.append((forms + [form], guards + more))
                    combos = new
                out = []
                for forms, guards in combos:
                    if is_list:
                        if star is not None:
                            tail = self.pattern_variants(star)[0][0]
                        else:
                            tail = nil(line)
                        form = tail
                        for f in reversed(forms):
                            form = cons(line, f, form)
                    else:
                        form = tuple_(line, forms)
                    out.append((form, guards))
                return out
            if isinstance(pat, ast.MatchMapping):
                if pat.rest:
                    raise EelError("**rest in a pattern is not supported", line)
                keys = [self.pattern_key_form(key) for key in pat.keys]
                variant_lists = [self.pattern_variants(value) for value in pat.patterns]
                combos = [([], [])]
                for variants in variant_lists:
                    new = []
                    for forms, guards in combos:
                        for form, more in variants:
                            new.append((forms + [form], guards + more))
                    combos = new
                out = []
                for forms, guards in combos:
                    fields = [
                        map_field_exact(line, key, form)
                        for key, form in zip(keys, forms)
                    ]
                    out.append((map_(line, fields), guards))
                return out
            if isinstance(pat, ast.MatchClass):
                if not isinstance(pat.cls, ast.Name):
                    raise EelError(
                        f"pattern {type(pat.cls).__name__} is not supported", line
                    )
                name = pat.cls.id
                if name == "Timeout":
                    raise EelError(TIMEOUT_ONLY, line)
                if name in TYPE_CHECKERS:
                    if pat.patterns or pat.kwd_patterns:
                        raise EelError(f"{name}() takes no arguments", line)
                    temp = self.fresh("tp")
                    guard = remote_call(
                        line, "erlang", TYPE_GUARDS[name], [var(line, temp)]
                    )
                    return [(var(line, temp), [guard])]
                if name[:1].isupper():
                    raise EelError(
                        "capitalized pattern takes no arguments — "
                        "eel has no types in this release",
                        line,
                    )
                raise EelError(
                    f"unknown pattern {name}(…) — "
                    f"type patterns are {', '.join(TYPE_CHECKERS)}",
                    line,
                )
            if isinstance(pat, ast.MatchOr):
                out = []
                for alt in pat.patterns:
                    out.extend(self.pattern_variants(alt))
                return out
            raise EelError(f"pattern {type(pat).__name__} is not supported", line)
        finally:
            self._leave_ast_depth()

    # --- expressions ---

    def constant_form(self, node: ast.Constant) -> tuple:
        line = node.lineno
        value = node.value
        if value is True:
            return atom(line, "true")
        if value is False:
            return atom(line, "false")
        if value is None:
            return atom(line, "nil")
        if isinstance(value, str):
            return bin_(line, value)
        if type(value) is int:
            return int_(line, value)
        if isinstance(value, float):
            return float_(line, value)
        if isinstance(value, bytes):
            raise EelError("bytes literals are not supported", line)
        if isinstance(value, complex):
            raise EelError("complex literals are not supported", line)
        raise EelError(f"unsupported literal {value!r}", line)

    def truthy_expr(self, expr: ast.AST) -> tuple:
        form = self.emit_expr(expr)
        if isinstance(expr, ast.Compare):
            return form
        return remote_call(getattr(expr, "lineno", 1), "eel_rt", "truthy", [form])

    def emit_expr(self, node: ast.AST) -> tuple:
        self._enter_ast_depth(node)
        try:
            line = getattr(node, "lineno", 1)
            if isinstance(node, ast.Constant):
                return self.constant_form(node)
            if isinstance(node, ast.Name):
                name = node.id
                if name == "Timeout":
                    raise EelError(TIMEOUT_ONLY, line)
                if name == "_":
                    raise EelError("wildcard '_' cannot be read as a variable", line)
                if name[:1].isupper():
                    return atom(line, snake_case(name))
                return var(line, variable_name(name))
            if isinstance(node, ast.Tuple):
                items = []
                for item in node.elts:
                    if isinstance(item, ast.Starred):
                        raise EelError("starred expressions are not supported", line)
                    items.append(self.emit_expr(item))
                return tuple_(line, items)
            if isinstance(node, ast.List):
                items = []
                for item in node.elts:
                    if isinstance(item, ast.Starred):
                        raise EelError("unpacking in a list literal is not supported", line)
                    items.append(self.emit_expr(item))
                return list_(line, items)
            if isinstance(node, ast.Dict):
                fields = []
                for key, value in zip(node.keys, node.values):
                    if key is None:
                        raise EelError("dict unpacking is not supported", line)
                    fields.append(map_field_assoc(
                        line, self.emit_expr(key), self.emit_expr(value)
                    ))
                return map_(line, fields)
            if isinstance(node, ast.UnaryOp):
                operand = self.emit_expr(node.operand)
                if isinstance(node.op, ast.USub):
                    return unary_op(line, "-", operand)
                if isinstance(node.op, ast.Not):
                    return remote_call(line, "eel_rt", "not_", [operand])
                raise EelError(
                    f"operator {type(node.op).__name__} is not supported", line
                )
            if isinstance(node, ast.BinOp):
                funref = getattr(node, "_eel_funref", None)
                if funref is not None:
                    if funref[0] == "var":
                        return var(line, variable_name(funref[1]))
                    if funref[0] == "local":
                        return local_fun(line, funref[1], funref[2])
                    return remote_fun(line, funref[1], funref[2], funref[3])
                left = self.emit_expr(node.left)
                right = self.emit_expr(node.right)
                if isinstance(node.op, ast.Add):
                    return remote_call(line, "eel_rt", "add", [left, right])
                if isinstance(node.op, ast.Sub):
                    return op(line, "-", left, right)
                if isinstance(node.op, ast.Mult):
                    return op(line, "*", left, right)
                if isinstance(node.op, ast.Div):
                    return op(line, "/", left, right)
                if isinstance(node.op, ast.FloorDiv):
                    return remote_call(line, "eel_rt", "floordiv", [left, right])
                if isinstance(node.op, ast.Mod):
                    return remote_call(line, "eel_rt", "mod", [left, right])
                if isinstance(node.op, ast.Pow):
                    return remote_call(line, "eel_rt", "pow", [left, right])
                if isinstance(node.op, ast.BitOr):
                    return remote_call(line, "eel_rt", "merge", [left, right])
                raise EelError(
                    f"operator {type(node.op).__name__} is not supported", line
                )
            if isinstance(node, ast.BoolOp):
                is_and = isinstance(node.op, ast.And)
                return self._boolop_chain(node.values, is_and, line)
            if isinstance(node, ast.Compare):
                return self.emit_compare(node)
            if isinstance(node, ast.Call):
                return self.emit_call(node)
            if isinstance(node, ast.Lambda):
                params = [var(line, variable_name(arg.arg)) for arg in node.args.args]
                body = self.emit_expr(node.body)
                return fun_(line, [clause(line, params, [], [body])])
            if isinstance(node, ast.Subscript):
                value = self.emit_expr(node.value)
                if isinstance(node.slice, ast.Slice):
                    parts = [
                        self.emit_expr(part) if part is not None else atom(line, "nil")
                        for part in (node.slice.lower, node.slice.upper, node.slice.step)
                    ]
                    return remote_call(line, "eel_rt", "slice", [value, *parts])
                index = self.emit_expr(node.slice)
                return remote_call(line, "eel_rt", "at", [value, index])
            if isinstance(node, ast.IfExp):
                subject = self.truthy_expr(node.test)
                return case_(line, subject, [
                    clause(line, [atom(line, "true")], [], [self.emit_expr(node.body)]),
                    clause(line, [atom(line, "false")], [], [self.emit_expr(node.orelse)]),
                ])
            if isinstance(node, ast.ListComp):
                quals = self.emit_qualifiers(node.generators)
                return lc(line, self.emit_expr(node.elt), quals)
            if isinstance(node, ast.DictComp):
                quals = self.emit_qualifiers(node.generators)
                return mc(line, self.emit_expr(node.key), self.emit_expr(node.value), quals)
            if isinstance(node, (ast.SetComp,)):
                raise EelError(
                    "eel has no sets — set comprehension is not supported", line
                )
            if isinstance(node, ast.GeneratorExp):
                raise EelError("generator expressions are not supported yet", line)
            if isinstance(node, ast.JoinedStr):
                return self.emit_joined_str(node)
            if isinstance(node, ast.FormattedValue):
                raise EelError("f-string formatting is not supported", line)
            if isinstance(node, ast.NamedExpr):
                raise EelError("walrus operator := is not supported", line)
            if isinstance(node, ast.Attribute):
                raise EelError(
                    "module functions are called as Module.function(...) and need an "
                    "explicit arity as values",
                    line,
                )
            raise EelError(f"unsupported expression {type(node).__name__}", line)
        finally:
            self._leave_ast_depth()

    def emit_joined_str(self, node: ast.JoinedStr) -> tuple:
        line = node.lineno
        parts = []
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(bin_(line, value.value))
            elif isinstance(value, ast.FormattedValue):
                field_line = getattr(value, "lineno", line)
                if value.conversion != -1:
                    raise EelError(
                        "f-string conversions are not supported", field_line
                    )
                if value.format_spec is not None:
                    raise EelError(
                        "f-string formatting is not supported", field_line
                    )
                parts.append(remote_call(
                    field_line, "eel_rt", "str", [self.emit_expr(value.value)]
                ))
            else:
                raise CompilerBug(
                    f"unsupported f-string part {type(value).__name__} at line {line}"
                )
        if not parts:
            return empty_bin(line)
        return remote_call(
            line, "erlang", "iolist_to_binary", [list_(line, parts)]
        )

    def _boolop_chain(self, operands: list, is_and: bool, line: int) -> tuple:
        first = self.emit_expr(operands[0])
        if len(operands) == 1:
            return first
        rest = self._boolop_chain(operands[1:], is_and, line)
        if is_pure(first):
            subject = remote_call(line, "eel_rt", "truthy", [first])
            if is_and:
                then_form, else_form = rest, first
            else:
                then_form, else_form = first, rest
            return case_(line, subject, [
                clause(line, [atom(line, "true")], [], [then_form]),
                clause(line, [atom(line, "false")], [], [else_form]),
            ])
        temp = self.fresh("b")
        if is_and:
            then_form, else_form = rest, var(line, temp)
        else:
            then_form, else_form = var(line, temp), rest
        subject = remote_call(line, "eel_rt", "truthy", [var(line, temp)])
        inner = self.choose(line, subject, then_form, else_form)
        return call_(line, fun_(line, [clause(
            line, [var(line, temp)], [], [inner]
        )]), [first])

    @staticmethod
    def choose(line: int, subject: tuple, then_form: tuple, else_form: tuple) -> tuple:
        return case_(line, subject, [
            clause(line, [atom(line, "true")], [], [then_form]),
            clause(line, [atom(line, "false")], [], [else_form]),
        ])

    def emit_compare(self, node: ast.Compare) -> tuple:
        line = node.lineno
        if len(node.ops) != 1:
            raise EelError("comparison chains are not supported yet", line)
        op_node = node.ops[0]
        if isinstance(op_node, (ast.Is, ast.IsNot)):
            raise EelError("identity comparisons (is/is not) are not supported", line)
        left = self.emit_expr(node.left)
        right = self.emit_expr(node.comparators[0])
        if isinstance(op_node, ast.Eq):
            return op(line, "==", left, right)
        if isinstance(op_node, ast.NotEq):
            return op(line, "/=", left, right)
        if isinstance(op_node, ast.Lt):
            return remote_call(line, "eel_rt", "lt", [left, right])
        if isinstance(op_node, ast.LtE):
            return remote_call(line, "eel_rt", "le", [left, right])
        if isinstance(op_node, ast.Gt):
            return remote_call(line, "eel_rt", "gt", [left, right])
        if isinstance(op_node, ast.GtE):
            return remote_call(line, "eel_rt", "ge", [left, right])
        if isinstance(op_node, (ast.In, ast.NotIn)):
            if is_pure(left):
                found = remote_call(line, "eel_rt", "contains", [right, left])
            else:
                temp = self.fresh("v")
                found = case_(line, left, [clause(
                    line, [var(line, temp)], [],
                    [remote_call(line, "eel_rt", "contains", [right, var(line, temp)])],
                )])
            if isinstance(op_node, ast.NotIn):
                return remote_call(line, "eel_rt", "not_", [found])
            return found
        raise EelError("comparison operator is not supported", line)

    def emit_call(self, node: ast.Call) -> tuple:
        line = node.lineno
        kind = getattr(node, "_eel_call", None)
        if kind is None:
            raise CompilerBug(f"unresolved call at line {line}")
        tag = kind[0]
        args = [self.emit_expr(arg) for arg in node.args]
        if tag == "var":
            return call_(line, var(line, variable_name(node.func.id)), args)
        if tag == "module":
            return call_(line, atom(line, node.func.id), args)
        if tag == "import":
            imp = kind[1]
            return call_(line, remote_zero(line, imp.module, imp.function), args)
        if tag == "builtin":
            return self.builtin_form(kind[1], args, line)
        if tag == "remote":
            return remote_call(line, kind[1], kind[2], args)
        if tag == "method":
            return self.emit_method(node, kind[1], args)
        raise CompilerBug(f"unknown call kind {tag!r}")

    def builtin_form(self, name: str, args: list, line: int) -> tuple:
        if name == "print":
            return remote_call(line, "eel_rt", "print", args)
        if name == "repr":
            return remote_call(line, "eel_rt", "repr", args)
        if name == "bool":
            return remote_call(line, "eel_rt", "truthy", args)
        if name == "zip":
            return remote_call(line, "eel_rt", "zip", [list_(line, args)])
        if name == "enumerate":
            start = args[1] if len(args) == 2 else int_(line, 0)
            return remote_call(line, "eel_rt", "enumerate", [start, args[0]])
        if name == "len":
            return remote_call(line, "eel_rt", "length", args)
        if name == "map":
            return remote_call(line, "eel_rt", "map", args)
        if name == "filter":
            return remote_call(line, "eel_rt", "filter", args)
        if name == "reduce":
            return remote_call(line, "eel_rt", "reduce", args)
        if name == "send":
            return remote_call(line, "erlang", "!", args)
        if name == "self":
            return remote_call(line, "erlang", "self", [])
        if name == "spawn":
            return remote_call(line, "eel_rt", "spawn_eel", args)
        if name == "spawn_link":
            return remote_call(line, "eel_rt", "spawn_link_eel", args)
        if name == "spawn_monitor":
            return remote_call(line, "eel_rt", "spawn_monitor_eel", args)
        if name == "whereis":
            return remote_call(line, "eel_rt", "whereis_name", args)
        if name == "exit":
            return remote_call(line, "eel_rt", "exit_current", args)
        if name == "sleep":
            return remote_call(line, "eel_rt", "sleep", args)
        if name == "app":
            return remote_call(line, "eel_rt", "app", args)
        if name == "apps":
            return remote_call(line, "eel_rt", "apps", [])
        if name == "range":
            if len(args) == 1:
                start, stop, step = int_(line, 0), args[0], int_(line, 1)
            elif len(args) == 2:
                start, stop, step = args[0], args[1], int_(line, 1)
            else:
                start, stop, step = args[0], args[1], args[2]
            return remote_call(line, "eel_rt", "range", [start, stop, step])
        raise EelError(f"unknown builtin {name}", line)

    # --- stdlib methods ---

    def emit_method(self, node: ast.Call, name: str, args: list) -> tuple:
        line = node.lineno
        arity = len(args)
        recv = self.emit_expr(node.func.value)
        if (name, arity) in KNOWN_METHODS:
            return remote_call(
                line, "eel_rt", "method",
                [atom(line, name), recv, list_(line, args)],
            )
        raise EelError(
            f"method {name}/{arity} is not supported (standard library only)", line
        )

    # --- comprehensions ---

    def emit_qualifiers(self, generators: list) -> list:
        quals = []
        for gen in generators:
            line = gen.target.lineno
            iter_form = remote_call(
                gen.iter.lineno, "eel_rt", "iter", [self.emit_expr(gen.iter)]
            )
            quals.append(generate(line, self.target_pattern(gen.target), iter_form))
            for condition in gen.ifs:
                quals.append(self.truthy_expr(condition))
        return quals

    # --- guards ---

    def emit_guard(self, expr: ast.AST) -> tuple:
        return self.guard_truth_form(expr)

    def guard_value_form(self, expr: ast.AST) -> tuple:
        line = getattr(expr, "lineno", 1)
        if isinstance(expr, ast.Constant):
            return self.constant_form(expr)
        if isinstance(expr, ast.Name):
            if expr.id[:1].isupper():
                return atom(line, snake_case(expr.id))
            return var(line, variable_name(expr.id))
        if isinstance(expr, ast.UnaryOp) and isinstance(expr.op, ast.Not):
            operand = self.guard_truth_form(expr.operand)
            return unary_op(line, "not", operand)
        if isinstance(expr, ast.UnaryOp) and isinstance(expr.op, ast.USub):
            operand = self.guard_value_form(expr.operand)
            return unary_op(line, "-", operand)
        if isinstance(expr, ast.BinOp):
            symbol = self.guard_binop_symbol(expr.op)
            if symbol is not None:
                left = self.guard_value_form(expr.left)
                right = self.guard_value_form(expr.right)
                return op(line, symbol, left, right)
            raise EelError("a guard cannot compute", line)
        if isinstance(expr, ast.BoolOp):
            raise EelError("a guard cannot compute", line)
        if isinstance(expr, ast.Compare):
            if len(expr.ops) != 1:
                raise EelError("a guard cannot compute", line)
            symbol = self.guard_compare_symbol(expr.ops[0])
            if symbol is None:
                raise EelError("a guard cannot compute", line)
            left = self.guard_value_form(expr.left)
            right = self.guard_value_form(expr.comparators[0])
            return op(line, symbol, left, right)
        if isinstance(expr, ast.Tuple):
            return tuple_(line, [self.guard_value_form(e) for e in expr.elts])
        if isinstance(expr, ast.List):
            return list_(line, [self.guard_value_form(e) for e in expr.elts])
        if isinstance(expr, ast.Dict):
            fields = []
            for key, value in zip(expr.keys, expr.values):
                if key is None:
                    raise EelError("a guard cannot compute", line)
                key_form = self.guard_value_form(key)
                value_form = self.guard_value_form(value)
                fields.append(map_field_assoc(line, key_form, value_form))
            return map_(line, fields)
        raise EelError("a guard cannot compute", line)

    def guard_truth_form(self, expr: ast.AST) -> tuple:
        line = getattr(expr, "lineno", 1)
        if isinstance(expr, ast.Constant):
            return atom(line, "true" if literal_truth(expr.value) else "false")
        if isinstance(expr, ast.Name):
            if expr.id[:1].isupper():
                atom_name = snake_case(expr.id)
                return atom(line, "false" if atom_name in ("false", "nil") else "true")
            return truthy_chain(var(line, variable_name(expr.id)))
        if isinstance(expr, ast.BoolOp):
            forms = [self.guard_truth_form(value) for value in expr.values]
            symbol = "andalso" if isinstance(expr.op, ast.And) else "orelse"
            acc = forms[0]
            for other in forms[1:]:
                acc = op(line, symbol, acc, other)
            return acc
        if isinstance(expr, ast.UnaryOp) and isinstance(expr.op, ast.Not):
            operand = self.guard_truth_form(expr.operand)
            return unary_op(line, "not", operand)
        if isinstance(expr, (ast.UnaryOp, ast.BinOp)):
            value_form = self.guard_value_form(expr)
            return op(line, "/=", value_form, int_(line, 0))
        if isinstance(expr, ast.Compare):
            return self.guard_value_form(expr)
        if isinstance(expr, (ast.Tuple, ast.List, ast.Dict)):
            if isinstance(expr, (ast.Tuple, ast.List)) and not expr.elts:
                return atom(line, "false")
            if isinstance(expr, ast.Dict) and not expr.keys:
                return atom(line, "false")
            if isinstance(expr, ast.Dict):
                items = list(expr.keys) + [v for v in expr.values]
            else:
                items = list(expr.elts)
            checks = []
            for item in items:
                form = self.guard_value_form(item)
                checks.append(remote_call(line, "erlang", "is_tuple", [tuple_(line, [form])]))
            acc = checks[0]
            for check in checks[1:]:
                acc = op(line, "andalso", acc, check)
            return acc
        raise EelError("a guard cannot compute", line)


    def guard_binop_symbol(self, op_node) -> str | None:
        if isinstance(op_node, ast.Add):
            return "+"
        if isinstance(op_node, ast.Sub):
            return "-"
        if isinstance(op_node, ast.Mult):
            return "*"
        if isinstance(op_node, ast.Div):
            return "/"
        return None

    def guard_compare_symbol(self, op_node) -> str | None:
        if isinstance(op_node, ast.Eq):
            return "=="
        if isinstance(op_node, ast.NotEq):
            return "/="
        if isinstance(op_node, ast.Lt):
            return "<"
        if isinstance(op_node, ast.LtE):
            return "=<"
        if isinstance(op_node, ast.Gt):
            return ">"
        if isinstance(op_node, ast.GtE):
            return ">="
        return None



    def _map_kv_form(self, line: int, pairs: list) -> tuple:
        return map_(line, [map_field_assoc(line, atom(line, k), vform) for k, vform in pairs])


    def _skeleton_variants(self, pat: ast.AST, holes: list) -> list:
        """Like pattern_variants, but each MatchOr is one fresh hole variable and is
        appended to ``holes`` as ``(temp_atom, match_or_ast)`` in DFS order.
        Returns a 1-element list of ``(pattern_form, type_guards)``."""
        line = getattr(pat, "lineno", 1)
        if isinstance(pat, ast.MatchOr):
            temp = self.fresh("hole")
            holes.append((temp, pat))
            return [(var(line, temp), [])]
        if isinstance(pat, ast.MatchSequence):
            is_list = pattern_bracket(pat, self.chars) == "["
            items = list(pat.patterns)
            star = items.pop() if items and isinstance(items[-1], ast.MatchStar) else None
            if star is not None and not is_list:
                raise EelError("* is only allowed in a list pattern", line)
            sub_forms = []
            sub_guards = []
            for item in items:
                variants = self._skeleton_variants(item, holes)
                if len(variants) != 1:
                    raise CompilerBug("internal skeleton variant count")
                sub_forms.append(variants[0][0])
                sub_guards.extend(variants[0][1])
            if is_list:
                tail = self._skeleton_variants(star, holes)[0][0] if star is not None else nil(line)
                built = tail
                for form in reversed(sub_forms):
                    built = cons(line, form, built)
                return [(built, sub_guards)]
            return [(tuple_(line, sub_forms), sub_guards)]
        if isinstance(pat, ast.MatchMapping):
            if pat.rest:
                raise EelError("**rest in a pattern is not supported", line)
            keys = [self.pattern_key_form(key) for key in pat.keys]
            sub_forms = []
            sub_guards = []
            for value in pat.patterns:
                variants = self._skeleton_variants(value, holes)
                if len(variants) != 1:
                    raise CompilerBug("internal skeleton variant count")
                sub_forms.append(variants[0][0])
                sub_guards.extend(variants[0][1])
            fields = [map_field_exact(line, key, form) for key, form in zip(keys, sub_forms)]
            return [(map_(line, fields), sub_guards)]
        return self.pattern_variants(pat)


    def _match_map_expr(self, subj_form: tuple, pat: ast.AST, scope_vars: dict, line: int) -> tuple:
        """Expression returning a map (Atom keys for capture names of ``pat``) on match or
        atom ``_eel_no_match`` on mismatch. Patterns inside use ONLY fresh '@' vars and
        variables from ``scope_vars`` (all of which are bound in enclosing Erlang scope)."""
        if isinstance(pat, ast.MatchOr):
            keys_p = _pattern_capture_names(pat)
            expr = atom(line, "_eel_no_match")
            for alt in reversed(pat.patterns):
                # Build child FIRST so fresh names allocated after it never occur inside sub:
                sub = self._match_map_expr(subj_form, alt, dict(scope_vars), line)
                mv = self.fresh("mv")
                alt_keys = set(_pattern_capture_names(alt))
                missing = [n for n in keys_p if n not in alt_keys]
                mv_form = var(line, mv)
                if missing:
                    defaults = self._map_kv_form(
                        line, [(n, var(line, scope_vars[n])) for n in missing]
                    )
                    value_expr = remote_call(line, "maps", "merge", [defaults, mv_form])
                else:
                    value_expr = mv_form
                expr = case_(line, sub, [
                    clause(line, [atom(line, "_eel_no_match")], [], [expr]),
                    clause(line, [mv_form], [], [value_expr]),
                ])
            return expr

        if not _contains_match_or(pat):
            variants = self.pattern_variants(pat)
            if len(variants) != 1:
                raise CompilerBug(f"non-or pattern produced {len(variants)} variants")
            pf, tgs = variants[0]
            present = _pattern_var_names(pf)
            rename = {}
            var_for_name = {}
            for name in _pattern_capture_names(pat):
                vname = variable_name(name)
                if name in scope_vars:
                    var_for_name[name] = scope_vars[name]
                elif vname in present:
                    fresh_name = self.fresh("cap")
                    rename[vname] = fresh_name
                    var_for_name[name] = fresh_name
                else:
                    var_for_name[name] = vname
            pf_renamed = _rename_pattern_vars(pf, rename)
            tgs_renamed = [_rename_pattern_vars(g, rename) for g in tgs]
            map_expr = self._map_kv_form(
                line, [(n, var(line, var_for_name[n])) for n in sorted(var_for_name)]
            )
            return case_(line, subj_form, [
                clause(line, [pf_renamed], [tgs_renamed] if tgs_renamed else [], [map_expr]),
                clause(line, [var(line, "_")], [], [atom(line, "_eel_no_match")]),
            ])

        holes: list = []
        skeleton_variants = self._skeleton_variants(pat, holes)
        if len(skeleton_variants) != 1 or not holes:
            raise CompilerBug("skeleton pattern produced invalid variant/hole count")
        sk_pf, sk_tgs = skeleton_variants[0]
        sk_names = _skeleton_capture_names(pat)
        present = _pattern_var_names(sk_pf)
        rename = {}
        var_for_skel = {}
        inner_scope_vars = dict(scope_vars)
        for name in sk_names:
            vname = variable_name(name)
            if name in scope_vars:
                var_for_skel[name] = scope_vars[name]
            elif vname in present:
                fresh_name = self.fresh("sk")
                rename[vname] = fresh_name
                var_for_skel[name] = fresh_name
                inner_scope_vars[name] = fresh_name
            else:
                var_for_skel[name] = vname
        sk_pf_final = _rename_pattern_vars(sk_pf, rename)
        sk_tgs_final = [_rename_pattern_vars(g, rename) for g in sk_tgs]
        outer_map = self._map_kv_form(
            line, [(n, var(line, var_for_skel[n])) for n in sorted(var_for_skel)]
        )

        # Build merge chain over all hole-result vars once; wrap hole cases from last to first.
        mvs = [self.fresh("hm") for _ in holes]
        combined = outer_map
        for mv in mvs:
            combined = remote_call(line, "maps", "merge", [combined, var(line, mv)])
        for idx in range(len(holes) - 1, -1, -1):
            hole_var, hole_pat = holes[idx]
            hexpr = self._match_map_expr(var(line, hole_var), hole_pat, inner_scope_vars, line)
            mv_form = var(line, mvs[idx])
            combined = case_(line, hexpr, [
                clause(line, [atom(line, "_eel_no_match")], [], [atom(line, "_eel_no_match")]),
                clause(line, [mv_form], [], [combined]),
            ])
        return case_(line, subj_form, [
            clause(line, [sk_pf_final], [sk_tgs_final] if sk_tgs_final else [], [combined]),
            clause(line, [var(line, "_")], [], [atom(line, "_eel_no_match")]),
        ])


    def emit_value_match(self, node: ast.Match, line: int) -> tuple:
        preb = node._eel_match_prebound
        exports = list(node._eel_match_exports)
        scope_vars = {name: variable_name(name) for name in sorted(preb)}
        subject_form = self.emit_expr(node.subject)
        subj_var = self.fresh("msubj")
        subj_ref = var(line, subj_var)

        block = [remote_call(line, "erlang", "error", [atom(line, "case_clause")])]
        for case in reversed(list(node.cases)):
            body_forms = self.emit_block(case.body)
            branch_seq = list(body_forms)
            value_tmp = self.fresh("bval")
            branch_seq[-1] = match_(line, var(line, value_tmp), branch_seq[-1])
            branch_seq.append(tuple_(
                line,
                [atom(line, "_eel_match_ok"), var(line, value_tmp)]
                + [var(line, variable_name(n)) for n in exports],
            ))
            pattern = case.pattern
            case_line = getattr(pattern, "lineno", line)
            user_guards = [self.guard_truth_form(case.guard)] if case.guard is not None else []
            if not _contains_match_or(pattern):
                variants = self.pattern_variants(pattern)
                if len(variants) != 1:
                    raise CompilerBug(f"plain pattern produced {len(variants)} variants")
                head_pat, type_guards = variants[0]
                guards = user_guards + type_guards
                inner_subject = subj_ref
            else:
                # Build map expression BEFORE allocating anything for head_pat (head_pat
                # binds user variables; none of those fresh user names occur in map_expr).
                map_expr = self._match_map_expr(subj_ref, pattern, scope_vars, line)
                head_pat = map_(line, [
                    map_field_exact(line, atom(line, name), var(line, variable_name(name)))
                    for name in _pattern_capture_names(pattern)
                ])
                guards = user_guards
                inner_subject = map_expr
            inner_case = case_(line, inner_subject, [
                clause(case_line, [head_pat], [guards] if guards else [], branch_seq),
                clause(line, [var(line, "_")], [], [atom(line, "_eel_branch_miss")]),
            ])
            try_call = call_(line, fun_(line, [clause(line, [], [], [inner_case])]), [])
            try_result_var = self.fresh("tries")
            keep_var = self.fresh("mres")
            selector_case = case_(line, var(line, try_result_var), [
                clause(line, [atom(line, "_eel_branch_miss")], [], block),
                clause(line, [var(line, keep_var)], [], [var(line, keep_var)]),
            ])
            block = [match_(line, var(line, try_result_var), try_call), selector_case]

        runner_body = [match_(line, var(line, subj_var), subject_form)] + block
        outer_subject = call_(line, fun_(line, [clause(line, [], [], runner_body)]), [])
        outer_value_var = self.fresh("mval")
        outer_pattern = tuple_(
            line,
            [atom(line, "_eel_match_ok"), var(line, outer_value_var)]
            + [var(line, variable_name(name)) for name in exports],
        )
        return case_(line, outer_subject, [clause(line, [outer_pattern], [], [var(line, outer_value_var)])])

def literal_truth(value) -> bool:
    if value is None or value is False:
        return False
    if value is True:
        return True
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return bool(value)
    return True


def module_forms(module) -> list:
    if not getattr(module, "_eel_analyzed", False):
        from . import analysis

        analysis.analyze(module)
    return Emitter(module).emit_module()
