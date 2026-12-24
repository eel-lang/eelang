"""Scope analysis and semantic checks for the new era language.

The Python AST is the only tree: there is no IR.  This pass decides, for every name,
whether it is a variable, a module function, an import or a builtin; it checks the
single-binding rules, all-paths binding (``unsafe variable``), patterns, guards,
returns, comprehension targets and calls, and annotates the AST nodes the emitter needs
(call resolutions, function references, decorators).
"""

from __future__ import annotations

import ast
from contextlib import contextmanager

from .errors import EelError
from .frontend import (
    ATOM_KEY_MARKER,
    BUILTINS,
    MATCH_MARKER,
    RESERVED_BINDINGS,
    RESERVED_NAMES,
    TIMEOUT_ONLY,
    TYPE_CHECKERS,
    ParsedModule,
    Import,
    exception_kinds,
    is_receive_subject,
    pattern_bracket,
    validate_module_name,
)

#: Python's type-pattern checkers → Erlang guard BIFs.
TYPE_GUARDS = {
    "int": "is_integer", "float": "is_float", "bool": "is_boolean", "str": "is_binary",
    "list": "is_list", "tuple": "is_tuple", "dict": "is_map",
}

_STR_METHODS = {
    ("startswith", 1), ("endswith", 1), ("lower", 0), ("upper", 0),
    ("strip", 0), ("lstrip", 0), ("rstrip", 0), ("split", 0), ("split", 1),
    ("join", 1), ("replace", 2), ("splitlines", 0),
    ("strip", 1), ("lstrip", 1), ("rstrip", 1), ("split", 2),
    ("rsplit", 0), ("rsplit", 1), ("rsplit", 2),
    ("find", 1), ("rfind", 1), ("partition", 1), ("rpartition", 1),
    ("to_atom", 0),
}
_LIST_METHODS = {
    ("count", 1),
    ("sort", 0), ("sort", 1), ("sort_desc", 0), ("sort_desc", 1),
    ("reverse", 0), ("index", 1), ("flatten", 0), ("unique", 0),
}
_MAP_METHODS = {
    ("keys", 0), ("values", 0), ("items", 0), ("get", 1), ("get", 2),
}
_TUPLE_METHODS = {
    ("count", 1), ("index", 1), ("reverse", 0), ("sort", 0),
    ("sort_desc", 0),
}
_PID_METHODS = {
    ("is_alive", 0), ("get_info", 0), ("get_status", 0), ("get_name", 0),
    ("get_dict", 0), ("get_parent", 0), ("get_links", 0),
    ("link", 1), ("unlink", 1),
    ("monitor", 1), ("demonitor", 1), ("demonitor", 2),
    ("get_monitors", 0), ("get_monitored_by", 0),
    ("send", 1), ("send_after", 2), ("exit", 1), ("kill", 0),
    ("trap_exit", 1), ("is_trapping_exit", 0), ("register", 1),
}
_APP_METHODS = {
    ("get_env", 0), ("get_env", 1), ("get_env", 2),
    ("set_env", 2), ("unset_env", 1),
    ("is_loaded", 0), ("is_running", 0),
    ("start", 0), ("ensure_started", 0), ("stop", 0), ("load", 0), ("unload", 0),
    ("get_key", 1), ("get_keys", 0), ("get_version", 0), ("get_description", 0),
    ("get_modules", 0), ("get_deps", 0), ("get_dir", 0), ("get_master", 0),
    ("get_processes", 0),
}
_METHOD_TABLES = (
    _STR_METHODS, _LIST_METHODS, _MAP_METHODS, _TUPLE_METHODS, _PID_METHODS,
    _APP_METHODS,
)
KNOWN_METHODS = frozenset().union(*_METHOD_TABLES)


def listing(name: str, arities) -> str:
    return ", ".join(f"{name}/{a}" for a in sorted(arities))


class Scope:
    """The names visible at a point: definitely bound, maybe bound (assigned on some
    paths only), and the enclosing function scope for captures."""

    def __init__(self, bound=None, maybe=None, parent: "Scope | None" = None):
        self.bound = set(bound or ())
        self.maybe = set(maybe or ())
        self.parent = parent
        # Names freshly bound by a nested `def`: name -> arity.  Used by the
        # `f/N` function-reference syntax and by decorators (arity check where it is
        # known); ordinary variables (parameters, lambda assignments) stay ordinary
        # division operands.
        self.fun_arities: dict[str, int] = {}
        # A local `def` body scope remembers its own name and whether the def is
        # decorated.  Copies made for branches keep this, so a lookup through any
        # nested scope can tell that it found that same local function.  A def at the
        # top level of a cell is compiled the same way, but the user wrote a cell-level
        # function, so its error message says so (and where recursion is allowed).
        self.own_function: tuple[str, bool] | None = None
        self.own_def_is_cell_level: bool = False

    def copy(self) -> "Scope":
        other = Scope(self.bound, self.maybe, self.parent)
        other.fun_arities = dict(self.fun_arities)
        other.own_function = self.own_function
        other.own_def_is_cell_level = self.own_def_is_cell_level
        return other


class Analyzer:
    def __init__(self, module: ParsedModule):
        self.module = module
        self.imports: dict[str, Import] = module.imports
        self.chars = module.chars
        #: The final scope of the last function analyzed (the cell session reads the
        #: definitely-bound names of its synthetic cell function from here).
        self.last_scope: Scope | None = None
        self._branch_depth = 0
        self._ast_depth = 0
        self.module_arities: dict[str, set] = {}
        for fn in module.functions:
            arity = len(fn.args.posonlyargs) + len(fn.args.args)
            self.module_arities.setdefault(fn.name, set()).add(arity)

    # --- public entry ---

    def run(self) -> None:
        module_scope = Scope()
        for function in self.module.functions:
            self.analyze_top_decorators(function, module_scope)
            self.analyze_function(function, None, top=True)

    # --- names ---

    def unsafe(self, name: str, line: int) -> None:
        raise EelError(f"unsafe variable {name!r}", line)

    def lookup_var(self, scope: Scope, name: str, line: int) -> str | None:
        """``local`` / ``captured`` when the name is a variable, None otherwise."""
        if name in scope.bound:
            self.check_decorated_local_recursion(scope, name, line)
            return "local"
        if name in scope.maybe:
            self.unsafe(name, line)
        s = scope.parent
        while s is not None:
            if name in s.bound:
                self.check_decorated_local_recursion(s, name, line)
                return "captured"
            if name in s.maybe:
                self.unsafe(name, line)
            s = s.parent
        return None

    def check_decorated_local_recursion(
        self, scope: Scope, name: str, line: int
    ) -> None:
        """Reject a self-reference from the body of a decorated local `def`.

        A `def` at the top level of a cell is compiled as a local one, so the rule
        holds there too; only the message differs: the user wrote a cell function.
        """
        own = scope.own_function
        if own is None or own != (name, True):
            return
        if scope.own_def_is_cell_level:
            raise EelError(
                "a decorated function cannot be recursive in a cell — recursion "
                "would bypass its decorators; move it to a module",
                line,
            )
        raise EelError(
            "decorated local function cannot be recursive — "
            "recursion would bypass its decorators",
            line,
        )

    def variable_exists(self, scope: Scope, name: str) -> str | None:
        if name in scope.bound:
            return "bound"
        if name in scope.maybe:
            return "maybe"
        s = scope.parent
        while s is not None:
            if name in s.bound:
                return "bound"
            if name in s.maybe:
                return "maybe"
            s = s.parent
        return None

    def check_binding_name(self, name: str, line: int) -> None:
        if name in RESERVED_BINDINGS:
            raise EelError(f"name {name!r} is reserved by the compiler", line)
        if name in self.imports:
            raise EelError(
                f"name {name!r} is an imported function and cannot be used as a variable",
                line,
            )

    def bind_pattern_name(self, name: str, scope: Scope, line: int) -> bool:
        if name == "_":
            return False
        self.check_binding_name(name, line)
        if name in scope.bound:
            return False
        if name in scope.maybe:
            self.unsafe(name, line)
        s = scope.parent
        while s is not None:
            if name in s.bound:
                return False  # a match against the captured value
            if name in s.maybe:
                self.unsafe(name, line)
            s = s.parent
        scope.bound.add(name)
        return True

    def lookup_fun_arity(self, scope: Scope, name: str) -> int | None:
        if name in scope.fun_arities:
            return scope.fun_arities[name]
        if name in scope.bound or name in scope.maybe:
            return None
        s = scope.parent
        while s is not None:
            if name in s.fun_arities:
                return s.fun_arities[name]
            if name in s.bound or name in s.maybe:
                return None
            s = s.parent
        return None

    def check_declared_unbound(self, name: str, line: int) -> None:
        """A name the current cell declares is a fresh binding, not its old value.

        Names declared by the cell are available only after their binding; the
        builtin/runtime/import fallbacks must not resolve them before that.
        """
        declarations = getattr(self.module, "cell_declarations", None)
        if declarations and name in declarations and name not in self.imports:
            raise EelError(
                f"name {name!r} cannot be read in the cell that declares it", line
            )

    def merge_paths(self, scope: Scope, paths: list[Scope]) -> None:
        common = set(paths[0].bound)
        names = set()
        for path in paths:
            common &= path.bound
            names |= path.bound | path.maybe
        scope.bound = common
        scope.maybe = names - common
        new_arities = {}
        for name in common:
            values = {path.fun_arities.get(name) for path in paths}
            if len(values) != 1:
                continue
            if None in values:
                # the name came from an enclosing scope in some branch: no local fact
                continue
            new_arities[name] = next(iter(values))
        scope.fun_arities = new_arities

    # --- module functions and decorators ---

    def analyze_top_decorators(self, function: ast.FunctionDef, module_scope: Scope) -> None:
        for dec in function.decorator_list:
            self.analyze_decorator(dec, module_scope)

    def analyze_decorator(self, dec: ast.AST, scope: Scope) -> None:
        line = dec.lineno
        if isinstance(dec, ast.Name):
            name = dec.id
            if name[0].isupper():
                raise EelError(
                    "capitalized names are atoms — not decorators", line
                )
            if name == "_":
                raise EelError("decorator name '_' is reserved", line)
            if name in RESERVED_BINDINGS:
                raise EelError(f"name {name!r} is reserved by the compiler", line)
            status = self.lookup_var(scope, name, line)
            if status is not None:
                nested_arity = self.lookup_fun_arity(scope, name)
                if nested_arity is not None and nested_arity != 1:
                    raise EelError(
                        f"decorator {name} must take 1 argument "
                        f"(defined as {name}/{nested_arity})",
                        line,
                    )
                dec._eel_decorator = ("var", name)
                return
            self.check_declared_unbound(name, line)
            if name in self.module_arities:
                arities = self.module_arities[name]
                if 1 not in arities:
                    raise EelError(
                        f"decorator {name} must take 1 argument "
                        f"(defined as {listing(name, arities)})",
                        line,
                    )
                dec._eel_decorator = ("local", name, 1)
                return
            if name in self.imports:
                imp = self.imports[name]
                dec._eel_decorator = ("remote", imp.module, imp.function, 1)
                return
            if name in BUILTINS:
                raise EelError(f"builtin {name!r} is not a decorator", line)
            raise EelError(f"decorator {name}/1 is not defined", line)
        if isinstance(dec, ast.Attribute):
            if not isinstance(dec.value, ast.Name) or dec.value.id == ATOM_KEY_MARKER:
                raise EelError(
                    "decorator must be a name, Module.function or a call of them", line
                )
            module_atom = validate_module_name(dec.value.id, line)
            self.validate_function_attr(dec.attr, line)
            dec._eel_decorator = ("remote", module_atom, dec.attr, 1)
            return
        if isinstance(dec, ast.Call):
            self.analyze_call(dec, scope)
            return
        raise EelError(
            "decorator must be a name, Module.function or a call of them", line
        )

    def validate_function_attr(self, attr: str, line: int) -> None:
        if not attr:
            raise EelError("function name is empty", line)
        if attr == "_":
            raise EelError("function name '_' is reserved", line)
        if attr[0].isupper():
            raise EelError(
                "capitalized names are atoms — a function name is lowercase", line
            )
        if attr in RESERVED_NAMES:
            raise EelError(f"name {attr!r} is reserved by the compiler", line)

    # --- functions ---

    def validate_params(self, args: ast.arguments, line: int) -> list[str]:
        if (
            args.posonlyargs or args.kwonlyargs or args.vararg or args.kwarg
            or args.defaults or args.kw_defaults
        ):
            raise EelError(
                "parameters with defaults/vararg/kwonly are not supported", line
            )
        names = []
        seen_params: set[str] = set()
        for arg in args.args:
            name = arg.arg
            if name == "_":
                names.append(name)
                continue
            if name in seen_params:
                raise EelError(f"duplicate parameter {name!r}", line)
            seen_params.add(name)
            if name[0].isupper():
                raise EelError(
                    "capitalized names are atoms — a parameter name is lowercase", line
                )
            if name in RESERVED_BINDINGS:
                raise EelError(f"name {name!r} is reserved by the compiler", line)
            if name in self.imports:
                raise EelError(
                    f"parameter {name!r} has the name of an imported function", line
                )
            names.append(name)
        return names

    def analyze_function(
        self,
        node: ast.FunctionDef,
        parent: Scope | None,
        *,
        top: bool,
        own_name: str | None = None,
    ) -> None:
        line = node.lineno
        params = self.validate_params(node.args, line)
        if own_name is not None and own_name in params:
            raise EelError(
                f"parameter {own_name!r} has the same name as the nested function", line
            )
        scope = Scope(parent=parent)
        for name in params:
            if name == "_":
                continue
            scope.bound.add(name)
        if own_name is not None:
            scope.bound.add(own_name)
            scope.fun_arities[own_name] = len(params)
            scope.own_function = (own_name, bool(node.decorator_list))
            # the cell's own body scope has no parent, like a module function's; only
            # a cell marks itself with the functions of the cells executed before it
            scope.own_def_is_cell_level = (
                parent is not None and parent.parent is None
                and hasattr(self.module, "cell_functions")
            )
        cell_functions = getattr(self.module, "cell_functions", None)
        if top and cell_functions:
            for name, arity in cell_functions.items():
                if name in scope.bound:
                    scope.fun_arities[name] = arity
        saved_branch_depth = self._branch_depth
        self._branch_depth = 0
        try:
            self.analyze_block(node.body, scope, tail=True)
        finally:
            self._branch_depth = saved_branch_depth
        self.last_scope = scope

    def analyze_top_function(self, node: ast.FunctionDef) -> None:
        self.analyze_function(node, None, top=True)

    @contextmanager
    def _in_branch(self):
        self._branch_depth += 1
        try:
            yield
        finally:
            self._branch_depth -= 1

    def _enter_ast_depth(self, node) -> int:
        self._ast_depth += 1
        if self._ast_depth > 500:
            self._ast_depth -= 1
            raise EelError("the code is nested too deeply", getattr(node, "lineno", None) or 1)
        return self._ast_depth

    def _leave_ast_depth(self) -> None:
        self._ast_depth -= 1

    # --- statements ---

    def analyze_block(self, stmts: list, scope: Scope, tail: bool) -> None:
        for index, stmt in enumerate(stmts):
            is_tail = tail and index == len(stmts) - 1
            self.analyze_stmt(stmt, scope, is_tail)

    def analyze_stmt(self, node: ast.stmt, scope: Scope, is_tail: bool) -> None:
        self._enter_ast_depth(node)
        try:
            line = node.lineno
            if isinstance(node, ast.FunctionDef):
                name = node.name
                if name == "_":
                    raise EelError("function name '_' is reserved", line)
                if name[0].isupper():
                    raise EelError(
                        "capitalized names are atoms — a function name is lowercase", line
                    )
                if name in RESERVED_NAMES:
                    raise EelError(f"name {name!r} is reserved by the compiler", line)
                if name in self.imports:
                    raise EelError(f"defining imported function {name!r}", line)
                # Decorators are evaluated before the new name is bound, as in Python.
                for dec in node.decorator_list:
                    self.analyze_decorator(dec, scope)
                if self._branch_depth > 0:
                    s = scope
                    already = False
                    while s is not None:
                        if name in s.bound or name in s.maybe:
                            already = True
                            break
                        s = s.parent
                    if already:
                        raise EelError(
                            f"name {name!r} is already defined — a def in a branch cannot replace an existing binding",
                            line,
                        )
                fresh = self.bind_pattern_name(name, scope, line)
                if fresh:
                    scope.fun_arities[name] = len(node.args.posonlyargs) + len(node.args.args)
                self.analyze_function(node, scope, top=False, own_name=name)
                return
            if isinstance(node, ast.AsyncFunctionDef):
                raise EelError("async functions are not supported", line)
            if isinstance(node, ast.Assign):
                if len(node.targets) != 1:
                    raise EelError("chained assignment a = b = … is not supported", line)
                self.analyze_expr(node.value, scope)
                self.analyze_target_expr(node.targets[0], scope, mode="assign")
                return
            if isinstance(node, ast.AnnAssign):
                if node.value is None:
                    raise EelError(
                        "annotation without a value is not supported", line
                    )
                if not isinstance(node.target, ast.Name):
                    raise EelError("annotation is only allowed on a name", line)
                self.analyze_expr(node.value, scope)
                self.analyze_target_expr(node.target, scope, mode="assign")
                return
            if isinstance(node, ast.AugAssign):
                raise EelError("augmented assignment is not supported", line)
            if isinstance(node, ast.Expr):
                self.analyze_expr(node.value, scope)
                return
            if isinstance(node, ast.Return):
                if not is_tail:
                    raise EelError("return is allowed only in tail position", line)
                if node.value is not None:
                    self.analyze_expr(node.value, scope)
                return
            if isinstance(node, ast.Pass):
                return
            if isinstance(node, ast.If):
                self.analyze_if(node, scope, is_tail)
                return
            if isinstance(node, ast.Match):
                self.analyze_match(node, scope, is_tail)
                return
            if isinstance(node, ast.Try):
                self.analyze_try(node, scope, is_tail)
                return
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

    def analyze_if(self, node: ast.If, scope: Scope, is_tail: bool) -> None:
        # Flatten an if/elif/else chain.
        chain = []
        current = node
        while True:
            chain.append((current.test, current.body))
            if len(current.orelse) == 1 and isinstance(current.orelse[0], ast.If):
                current = current.orelse[0]
                continue
            else_body = current.orelse
            break
        paths = []
        for test, body in chain:
            self.analyze_expr(test, scope)
            branch_scope = scope.copy()
            with self._in_branch():
                self.analyze_block(body, branch_scope, is_tail)
            paths.append(branch_scope)
        else_scope = scope.copy()
        if else_body:
            with self._in_branch():
                self.analyze_block(else_body, else_scope, is_tail)
        paths.append(else_scope)
        self.merge_paths(scope, paths)

    def analyze_match(self, node: ast.Match, scope: Scope, is_tail: bool) -> None:
        line = node.lineno
        before_bound = set(scope.bound)
        pre_bound_all: set = set()
        s = scope
        while s is not None:
            pre_bound_all |= set(s.bound)
            s = s.parent
        is_receive = False
        if isinstance(node.subject, ast.Call) and isinstance(node.subject.func, ast.Name) \
                and node.subject.func.id == "receive":
            if node.subject.args or node.subject.keywords:
                raise EelError(
                    "receive takes no arguments (use `case Timeout(ms):` for a timeout)",
                    node.subject.lineno,
                )
            is_receive = True
        else:
            self.analyze_expr(node.subject, scope)

        ordinary = []
        timeout_case = None
        for index, case in enumerate(node.cases):
            pat = case.pattern
            if (
                isinstance(pat, ast.MatchClass)
                and isinstance(pat.cls, ast.Name)
                and pat.cls.id == "Timeout"
            ):
                if timeout_case is not None or index != len(node.cases) - 1:
                    raise EelError("Timeout clause must be the last one", pat.lineno)
                if not is_receive:
                    raise EelError(TIMEOUT_ONLY, pat.lineno)
                if case.guard is not None:
                    raise EelError("Timeout clause takes no guard", pat.lineno)
                if not hasattr(pat, "_eel_timeout_expr"):
                    raise EelError(
                        "Timeout takes exactly one positional argument (milliseconds)",
                        pat.lineno,
                    )
                timeout_case = case
                continue
            ordinary.append(case)

        if is_receive:
            if not ordinary and timeout_case is None:
                raise EelError("receive without case clauses", line)
        elif len(node.cases) == 1 and not ordinary:
            raise EelError("match without case clauses", line)

        paths = []
        for case in ordinary:
            clause_scope = scope.copy()
            seen: set = set()
            self.analyze_pattern(case.pattern, clause_scope, "case", seen)
            if case.guard is not None:
                self.analyze_guard(case.guard, clause_scope)
            with self._in_branch():
                self.analyze_block(case.body, clause_scope, is_tail)
            paths.append(clause_scope)
        if timeout_case is not None:
            timeout_expr = timeout_case.pattern._eel_timeout_expr
            self.analyze_expr(timeout_expr, scope)
            after_scope = scope.copy()
            with self._in_branch():
                self.analyze_block(timeout_case.body, after_scope, is_tail)
            paths.append(after_scope)
        if paths:
            self.merge_paths(scope, paths)
        node._eel_match_prebound = frozenset(pre_bound_all)
        node._eel_match_exports = tuple(sorted(scope.bound - before_bound))

    def analyze_try(self, node: ast.Try, scope: Scope, is_tail: bool) -> None:
        """Analyse ``try/except/else/finally`` and annotate its branch exports.

        A handler starts from the scope at the entry of ``try`` (it cannot see names
        bound in the body).  ``finally`` starts from that same entry scope too, but
        names bound in try/handlers are only ``maybe`` there (an exception may have
        interrupted before the binding); its new bindings join the normal paths.
        The annotations tell the emitter which names each branch has to return in
        its outcome tuple.
        """
        s0 = set(scope.bound)
        for handler in node.handlers[:-1]:
            if handler.type is None:
                raise EelError("bare except must be last", handler.lineno)

        body_scope = scope.copy()
        with self._in_branch():
            self.analyze_block(node.body, body_scope, is_tail and not node.orelse)
        body_new = tuple(sorted(body_scope.bound - s0))

        handler_scopes: list[Scope] = []
        for handler in node.handlers:
            kinds = exception_kinds(handler.type)
            handler._eel_except_kinds = kinds
            handler_scope = scope.copy()
            alias = handler.name
            if alias is not None and alias != "_":
                hline = handler.lineno
                if alias[:1].isupper():
                    raise EelError(
                        "capitalized names are atoms — an exception alias is lowercase",
                        hline,
                    )
                self.bind_pattern_name(alias, handler_scope, hline)
            with self._in_branch():
                self.analyze_block(handler.body, handler_scope, is_tail)
            handler_scopes.append(handler_scope)

        if node.orelse:
            with self._in_branch():
                self.analyze_block(node.orelse, body_scope, is_tail)
        # body_scope is the normal-completion scope now (the else branch ran above).
        pre_finally = scope.copy()
        self.merge_paths(pre_finally, [body_scope, *handler_scopes])

        final_new: tuple[str, ...] = ()
        if node.finalbody:
            # Finally also runs while an exception is unwinding, when a name bound
            # somewhere in try/handlers may not have been bound yet.  Such names
            # enter finally as "maybe" (reading or rebinding them is unsafe).
            finally_entry = scope.copy()
            finally_entry.maybe |= (
                pre_finally.bound | pre_finally.maybe
            ) - finally_entry.bound
            final_scope = finally_entry.copy()
            with self._in_branch():
                self.analyze_block(node.finalbody, final_scope, tail=False)
            core_exports = tuple(sorted(pre_finally.bound - s0))
            final_new = tuple(sorted(final_scope.bound - s0))
            bound = pre_finally.bound | final_scope.bound
            scope.bound = bound
            scope.maybe = (
                pre_finally.bound
                | pre_finally.maybe
                | final_scope.bound
                | final_scope.maybe
            ) - bound
            # Core names keep their function arity through finally.
            arities = {
                name: arity
                for name, arity in pre_finally.fun_arities.items()
                if name not in final_scope.bound
            }
            arities.update(final_scope.fun_arities)
            scope.fun_arities = arities
        else:
            core_exports = tuple(sorted(pre_finally.bound - s0))
            scope.bound = pre_finally.bound
            scope.maybe = pre_finally.maybe
            scope.fun_arities = dict(pre_finally.fun_arities)

        node._eel_try_body_new = body_new
        node._eel_try_exports_core = core_exports
        node._eel_try_final_new = final_new
        node._eel_try_exports = tuple(sorted(scope.bound - s0))

    # --- targets (assignment / comprehension) ---

    def analyze_target_expr(self, node: ast.AST, scope: Scope, *, mode: str) -> set:
        self._enter_ast_depth(node)
        try:
            line = getattr(node, "lineno", 1)
            if isinstance(node, ast.Name):
                name = node.id
                if name == "Timeout":
                    raise EelError(TIMEOUT_ONLY, line)
                if name == "_":
                    return set()
                if name[0].isupper():
                    if name in RESERVED_NAMES:
                        raise EelError(f"name {name!r} is reserved by the compiler", line)
                    return set()  # an atom literal in a pattern
                self.bind_pattern_name(name, scope, line)
                return {name}
            if isinstance(node, ast.Tuple):
                names: set = set()
                for item in node.elts:
                    if isinstance(item, ast.Starred):
                        raise EelError("* is not allowed in a tuple pattern", line)
                    names |= self.analyze_target_expr(item, scope, mode=mode)
                return names
            if isinstance(node, ast.List):
                stars = [i for i, it in enumerate(node.elts) if isinstance(it, ast.Starred)]
                if stars and (len(stars) != 1 or stars[0] != len(node.elts) - 1):
                    raise EelError(
                        "only one star, and at the end of the pattern", line
                    )
                names = set()
                for item in node.elts:
                    if isinstance(item, ast.Starred):
                        value = item.value
                        if not isinstance(value, ast.Name):
                            raise EelError(
                                "star is only allowed for a lowercase name", line
                            )
                        if value.id == "_":
                            continue
                        if value.id == "Timeout":
                            raise EelError(TIMEOUT_ONLY, line)
                        if value.id[0].isupper():
                            raise EelError(
                                "star is only allowed for a lowercase name", line
                            )
                        self.bind_pattern_name(value.id, scope, value.lineno)
                        names.add(value.id)
                    else:
                        names |= self.analyze_target_expr(item, scope, mode=mode)
                return names
            if isinstance(node, ast.Dict):
                names = set()
                for key, value in zip(node.keys, node.values):
                    if key is None:
                        raise EelError("** in a pattern is not supported", line)
                    self.check_pattern_key_expr(key)
                    names |= self.analyze_target_expr(value, scope, mode=mode)
                return names
            if isinstance(node, ast.Constant):
                self.check_literal_constant(node.value, line)
                return set()
            if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
                if isinstance(node.operand, ast.Constant) and type(node.operand.value) in (
                    int, float
                ):
                    return set()
                raise EelError("unsupported assignment pattern", line)
            if isinstance(node, ast.Starred):
                raise EelError("star is only allowed in a list pattern", line)
            if isinstance(node, ast.Call):
                raise EelError(
                    "type patterns are only allowed in match/case", line
                )
            raise EelError("unsupported assignment pattern", line)
        finally:
            self._leave_ast_depth()

    def bind_comprehension_target(self, target: ast.AST, scope: Scope) -> None:
        names: list[str] = []
        self._collect_comprehension_target(target, names)
        for name, line in names:
            if name == "_":
                continue
            self.check_binding_name(name, line)
            exists = self.variable_exists(scope, name)
            if exists == "bound":
                raise EelError(
                    f"comprehension target {name!r} is already bound", line
                )
            if exists == "maybe":
                self.unsafe(name, line)
        for name, _line in names:
            if name != "_":
                scope.bound.add(name)

    def _collect_comprehension_target(self, node: ast.AST, names: list) -> None:
        line = getattr(node, "lineno", 1)
        if isinstance(node, ast.Name):
            if node.id == "Timeout":
                raise EelError(TIMEOUT_ONLY, line)
            if node.id == "_" or node.id[0].isupper():
                return
            self.check_binding_name(node.id, line)
            names.append((node.id, line))
            return
        if isinstance(node, ast.Tuple):
            for item in node.elts:
                if isinstance(item, ast.Starred):
                    raise EelError("* is not allowed in a tuple pattern", line)
                self._collect_comprehension_target(item, names)
            return
        if isinstance(node, ast.List):
            stars = [i for i, it in enumerate(node.elts) if isinstance(it, ast.Starred)]
            if stars and (len(stars) != 1 or stars[0] != len(node.elts) - 1):
                raise EelError("only one star, and at the end of the pattern", line)
            for item in node.elts:
                if isinstance(item, ast.Starred):
                    value = item.value
                    if not isinstance(value, ast.Name):
                        raise EelError("star is only allowed for a lowercase name", line)
                    if value.id == "_":
                        continue
                    if value.id == "Timeout":
                        raise EelError(TIMEOUT_ONLY, line)
                    if value.id[0].isupper():
                        raise EelError(
                            "star is only allowed for a lowercase name", line
                        )
                    self.check_binding_name(value.id, value.lineno)
                    names.append((value.id, value.lineno))
                else:
                    self._collect_comprehension_target(item, names)
            return
        if isinstance(node, ast.Constant):
            self.check_literal_constant(node.value, line)
            return
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            if isinstance(node.operand, ast.Constant) and type(node.operand.value) in (
                int, float
            ):
                return
        raise EelError("unsupported comprehension target", line)

    # --- patterns ---

    def check_literal_constant(self, value, line: int) -> None:
        if isinstance(value, (bytes, complex)) or value is Ellipsis:
            if isinstance(value, bytes):
                raise EelError("bytes literals are not supported", line)
            if isinstance(value, complex):
                raise EelError("complex literals are not supported", line)
            raise EelError("unsupported literal", line)
        if isinstance(value, str):
            try:
                value.encode("utf-8")
            except UnicodeEncodeError:
                raise EelError("string literal cannot be encoded as UTF-8 (lone surrogate)", line) from None
        if value is not None and not isinstance(value, (bool, int, float, str)):
            raise EelError(f"unsupported literal {value!r}", line)

    def check_pattern_value(self, node: ast.AST, line: int) -> None:
        if isinstance(node, ast.Constant):
            self.check_literal_constant(node.value, line)
            return
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            if isinstance(node.operand, ast.Constant) and type(node.operand.value) in (
                int, float
            ):
                return
            raise EelError("unsupported value pattern", line)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and \
                node.value.id == ATOM_KEY_MARKER:
            if node.attr == "Timeout":
                raise EelError(TIMEOUT_ONLY, line)
            if not node.attr or not node.attr[0].isupper():
                raise EelError("unsupported value pattern", line)
            return
        if isinstance(node, ast.Name):
            if node.id == "Timeout":
                raise EelError(TIMEOUT_ONLY, line)
            if node.id and node.id[0].isupper():
                return
            raise EelError(
                "a dictionary pattern key must be a literal or a capitalized atom", line
            )
        raise EelError(
            "a dictionary pattern key must be a literal or a capitalized atom", line
        )

    def check_pattern_key_expr(self, node: ast.AST) -> None:
        line = getattr(node, "lineno", 1)
        if isinstance(node, ast.Constant):
            self.check_literal_constant(node.value, line)
            return
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            if isinstance(node.operand, ast.Constant) and type(node.operand.value) in (
                int, float
            ):
                return
            raise EelError(
                "a dictionary pattern key must be a literal or a capitalized atom", line
            )
        if isinstance(node, ast.Name):
            if node.id == "Timeout":
                raise EelError(TIMEOUT_ONLY, line)
            if node.id and node.id[0].isupper():
                return
            raise EelError(
                "a dictionary pattern key must be a literal or a capitalized atom", line
            )
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and \
                node.value.id == ATOM_KEY_MARKER:
            if node.attr == "Timeout":
                raise EelError(TIMEOUT_ONLY, line)
            if node.attr and node.attr[0].isupper():
                return
        raise EelError(
            "a dictionary pattern key must be a literal or a capitalized atom", line
        )

    def analyze_mapping_key(self, node: ast.AST) -> None:
        line = getattr(node, "lineno", 1)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and \
                node.value.id == ATOM_KEY_MARKER:
            if node.attr == "Timeout":
                raise EelError(TIMEOUT_ONLY, line)
            if node.attr and node.attr[0].isupper():
                return
            raise EelError(
                "a dictionary pattern key must be a literal or a capitalized atom", line
            )
        if isinstance(node, ast.Constant):
            self.check_literal_constant(node.value, line)
            return
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            if isinstance(node.operand, ast.Constant) and type(node.operand.value) in (
                int, float
            ):
                return
            raise EelError(
                "a dictionary pattern key must be a literal or a capitalized atom", line
            )
        if isinstance(node, ast.Name):
            if node.id == "Timeout":
                raise EelError(TIMEOUT_ONLY, line)
            if node.id and node.id[0].isupper():
                return
        raise EelError(
            "a dictionary pattern key must be a literal or a capitalized atom", line
        )

    def analyze_pattern(
        self, pat: ast.AST, scope: Scope, mode: str, seen: set
    ) -> set:
        self._enter_ast_depth(pat)
        try:
            line = getattr(pat, "lineno", 1)
            if isinstance(pat, ast.MatchValue):
                self.check_pattern_value(pat.value, line)
                return set()
            if isinstance(pat, ast.MatchSingleton):
                if pat.value not in (True, False, None):
                    raise EelError("unsupported literal pattern", line)
                return set()
            if isinstance(pat, ast.MatchAs):
                if pat.pattern is not None:
                    raise EelError("as-pattern is not supported", line)
                if pat.name is None or pat.name == "_":
                    return set()
                if pat.name == "Timeout":
                    raise EelError(TIMEOUT_ONLY, line)
                if pat.name[0].isupper():
                    if pat.name in RESERVED_NAMES:
                        raise EelError(
                            f"name {pat.name!r} is reserved by the compiler", line
                        )
                    return set()  # an atom literal, not a capture
                if mode == "case":
                    if pat.name in seen:
                        raise EelError(
                            f"duplicate name {pat.name!r} in a pattern", line
                        )
                    seen.add(pat.name)
                is_fresh = self.bind_pattern_name(pat.name, scope, line)
                return {pat.name} if is_fresh else set()
            if isinstance(pat, ast.MatchStar):
                if pat.name is None or pat.name == "_":
                    return set()
                if pat.name == "Timeout":
                    raise EelError(TIMEOUT_ONLY, line)
                if pat.name[0].isupper():
                    raise EelError("star is only allowed for a lowercase name", line)
                if mode == "case":
                    if pat.name in seen:
                        raise EelError(f"duplicate name {pat.name!r} in a pattern", line)
                    seen.add(pat.name)
                is_fresh = self.bind_pattern_name(pat.name, scope, line)
                return {pat.name} if is_fresh else set()
            if isinstance(pat, ast.MatchSequence):
                is_list = pattern_bracket(pat, self.chars) == "["
                star_indices = [
                    i for i, item in enumerate(pat.patterns)
                    if isinstance(item, ast.MatchStar)
                ]
                if star_indices:
                    if not is_list:
                        raise EelError("* is only allowed in a list pattern", line)
                    if len(star_indices) != 1 or star_indices[0] != len(pat.patterns) - 1:
                        raise EelError(
                            "only one star, and at the end of the pattern", line
                        )
                names: set = set()
                for item in pat.patterns:
                    names |= self.analyze_pattern(item, scope, mode, seen)
                return names
            if isinstance(pat, ast.MatchMapping):
                if pat.rest:
                    raise EelError("**rest in a pattern is not supported", line)
                names = set()
                for key, value in zip(pat.keys, pat.patterns):
                    self.analyze_mapping_key(key)
                    names |= self.analyze_pattern(value, scope, mode, seen)
                return names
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
                    if mode != "case":
                        raise EelError(
                            "a type pattern is only allowed in match/case", line
                        )
                    return set()
                if name[0].isupper():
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
                if mode != "case":
                    raise EelError(
                        "an or-pattern is only allowed in match/case", line
                    )
                base_bound = set(scope.bound)
                base_maybe = set(scope.maybe)
                results = []
                alt_sets = []
                for alt in pat.patterns:
                    alt_scope = Scope(base_bound, base_maybe, scope.parent)
                    alt_seen = set(seen)
                    names = self.analyze_pattern(alt, alt_scope, mode, alt_seen)
                    results.append((alt_scope, alt_seen))
                    alt_sets.append(frozenset(names))
                if any(s != alt_sets[0] for s in alt_sets[1:]):
                    raise EelError(
                        "or-pattern alternatives must bind the same names", line
                    )
                scope.bound = results[0][0].bound
                scope.maybe = results[0][0].maybe
                seen.clear()
                seen.update(results[0][1])
                return set(alt_sets[0])
            raise EelError(
                f"pattern {type(pat).__name__} is not supported", line
            )
        finally:
            self._leave_ast_depth()

    # --- expressions ---

    def analyze_expr(self, node: ast.AST, scope: Scope) -> None:
        self._enter_ast_depth(node)
        try:
            line = getattr(node, "lineno", 1)
            if isinstance(node, ast.Constant):
                self.check_literal_constant(node.value, line)
                return
            if isinstance(node, ast.Name):
                name = node.id
                if name == "Timeout":
                    raise EelError(TIMEOUT_ONLY, line)
                if name in (MATCH_MARKER, ATOM_KEY_MARKER):
                    raise EelError(f"name {name!r} is reserved by the compiler", line)
                if name == "_":
                    raise EelError("wildcard '_' cannot be read as a variable", line)
                if name[0].isupper():
                    return  # atom literal
                if name in RESERVED_BINDINGS:
                    raise EelError(f"name {name!r} is reserved by the compiler", line)
                status = self.lookup_var(scope, name, line)
                if status is not None:
                    return
                self.check_declared_unbound(name, line)
                if name in self.module_arities:
                    raise EelError(
                        f"function {name!r} is not a value — use {name}/N", line
                    )
                if name in self.imports:
                    raise EelError(
                        f"imported function {name!r} is not a value — use {name}/N", line
                    )
                if name in BUILTINS:
                    raise EelError(
                        f"builtin {name!r} is not a value — wrap it in a lambda", line
                    )
                raise EelError(f"name {name!r} is not defined", line)
            if isinstance(node, ast.Tuple):
                for item in node.elts:
                    if isinstance(item, ast.Starred):
                        raise EelError("starred expressions are not supported", line)
                    self.analyze_expr(item, scope)
                return
            if isinstance(node, ast.List):
                for item in node.elts:
                    if isinstance(item, ast.Starred):
                        raise EelError(
                            "unpacking in a list literal is not supported", line
                        )
                    self.analyze_expr(item, scope)
                return
            if isinstance(node, ast.Dict):
                for key, value in zip(node.keys, node.values):
                    if key is None:
                        raise EelError("dict unpacking is not supported", line)
                    self.analyze_expr(key, scope)
                    self.analyze_expr(value, scope)
                return
            if isinstance(node, ast.Set):
                raise EelError("sets are not supported", line)
            if isinstance(node, ast.UnaryOp):
                if not isinstance(node.op, (ast.USub, ast.Not)):
                    raise EelError(
                        f"operator {type(node.op).__name__} is not supported", line
                    )
                self.analyze_expr(node.operand, scope)
                return
            if isinstance(node, ast.BinOp):
                self.analyze_binop(node, scope)
                return
            if isinstance(node, ast.BoolOp):
                if not isinstance(node.op, (ast.And, ast.Or)):
                    raise EelError("boolean operator is not supported", line)
                for value in node.values:
                    self.analyze_expr(value, scope)
                return
            if isinstance(node, ast.Compare):
                if len(node.ops) != 1:
                    raise EelError(
                        "comparison chains are not supported yet", line
                    )
                op = node.ops[0]
                if isinstance(op, (ast.Is, ast.IsNot)):
                    raise EelError(
                        "identity comparisons (is/is not) are not supported", line
                    )
                if not isinstance(
                    op,
                    (ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn),
                ):
                    raise EelError(
                        f"comparison operator {type(op).__name__} is not supported", line
                    )
                self.analyze_expr(node.left, scope)
                self.analyze_expr(node.comparators[0], scope)
                return
            if isinstance(node, ast.Subscript):
                self.analyze_expr(node.value, scope)
                if isinstance(node.slice, ast.Slice):
                    self.analyze_slice(node.slice, scope)
                    return
                if isinstance(node.slice, ast.Starred):
                    raise EelError("starred expressions are not supported", line)
                self.analyze_expr(node.slice, scope)
                return
            if isinstance(node, ast.IfExp):
                self.analyze_expr(node.test, scope)
                self.analyze_expr(node.body, scope)
                self.analyze_expr(node.orelse, scope)
                return
            if isinstance(node, ast.Lambda):
                self.analyze_lambda(node, scope)
                return
            if isinstance(node, ast.Call):
                self.analyze_call(node, scope)
                return
            if isinstance(node, ast.ListComp):
                self.analyze_comprehension(
                    node, scope, lambda n, s: self.analyze_expr(n.elt, s)
                )
                return
            if isinstance(node, ast.DictComp):
                def analyze_parts(node, comp_scope):
                    self.analyze_expr(node.key, comp_scope)
                    self.analyze_expr(node.value, comp_scope)
                self.analyze_comprehension(node, scope, analyze_parts)
                return
            if isinstance(node, ast.SetComp):
                raise EelError(
                    "eel has no sets — set comprehension is not supported", line
                )
            if isinstance(node, ast.GeneratorExp):
                raise EelError("generator expressions are not supported yet", line)
            if isinstance(node, ast.JoinedStr):
                for value in node.values:
                    self.analyze_expr(value, scope)
                return
            if isinstance(node, ast.FormattedValue):
                if node.conversion != -1:
                    raise EelError("f-string conversions are not supported", line)
                if node.format_spec is not None:
                    raise EelError("f-string formatting is not supported", line)
                self.analyze_expr(node.value, scope)
                return
            if isinstance(node, ast.NamedExpr):
                raise EelError("walrus operator := is not supported", line)
            if isinstance(node, ast.Starred):
                raise EelError("starred expressions are not supported", line)
            if isinstance(node, ast.Attribute):
                self.analyze_attribute_expr(node, scope)
                return
            if isinstance(node, ast.Slice):
                raise EelError("slice is only allowed as a subscript index", line)
            if isinstance(node, (ast.Await, ast.Yield, ast.YieldFrom)):
                raise EelError(f"{type(node).__name__.lower()} is not supported", line)
            raise EelError(f"unsupported expression {type(node).__name__}", line)
        finally:
            self._leave_ast_depth()

    def analyze_slice(self, node: ast.Slice, scope: Scope) -> None:
        for part in (node.lower, node.upper, node.step):
            if part is not None:
                self.analyze_expr(part, scope)

    def analyze_attribute_expr(self, node: ast.Attribute, scope: Scope) -> None:
        line = node.lineno
        if isinstance(node.value, ast.Name) and node.value.id == ATOM_KEY_MARKER:
            raise EelError(
                f"name {ATOM_KEY_MARKER!r} is reserved by the compiler", line
            )
        if isinstance(node.value, ast.Name) and node.value.id[:1].isupper():
            module_atom = validate_module_name(node.value.id, line)
            self.validate_function_attr(node.attr, line)
            raise EelError(
                f"module function {node.value.id}.{node.attr} is not a value — "
                "use an explicit arity: /N",
                line,
            )
        raise EelError(
            "attribute access is not supported (stdlib methods are called as "
            "value.method(...), modules as Module.function(...))",
            line,
        )

    def analyze_binop(self, node: ast.BinOp, scope: Scope) -> None:
        line = node.lineno
        op = node.op
        if not isinstance(
            op,
            (
                ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod,
                ast.Pow, ast.BitOr,
            ),
        ):
            raise EelError(f"operator {type(op).__name__} is not supported", line)

        if isinstance(op, ast.Div):
            right = node.right
            if (
                isinstance(right, ast.Constant)
                and type(right.value) is int
                and right.value >= 0
            ):
                left = node.left
                if isinstance(left, ast.Name):
                    name = left.id
                    if name[0:1].isupper():
                        # atom / N — an ordinary division
                        self.analyze_expr(left, scope)
                        self.analyze_expr(right, scope)
                        return
                    if name == "Timeout":
                        raise EelError(TIMEOUT_ONLY, line)
                    if name in (MATCH_MARKER, ATOM_KEY_MARKER):
                        raise EelError(
                            f"name {name!r} is reserved by the compiler", line
                        )
                    if name == "_":
                        raise EelError(
                            "wildcard '_' cannot be read as a variable", line
                        )
                    if name in RESERVED_BINDINGS:
                        raise EelError(
                            f"name {name!r} is reserved by the compiler", line
                        )
                    status = self.lookup_var(scope, name, line)
                    if status is not None:
                        nested_arity = self.lookup_fun_arity(scope, name)
                        if nested_arity is not None:
                            if right.value == nested_arity:
                                node._eel_funref = ("var", name, right.value)
                                return
                            raise EelError(
                                f"function {name}/{right.value} is not defined "
                                f"(nested {name}/{nested_arity})",
                                line,
                            )
                        self.analyze_expr(left, scope)
                        self.analyze_expr(right, scope)
                        return
                    self.check_declared_unbound(name, line)
                    if name in self.module_arities:
                        arities = self.module_arities[name]
                        if right.value not in arities:
                            raise EelError(
                                f"function {name}/{right.value} is not defined "
                                f"(have: {listing(name, arities)})",
                                line,
                            )
                        node._eel_funref = ("local", name, right.value)
                        return
                    if name in self.imports:
                        imp = self.imports[name]
                        node._eel_funref = (
                            "remote", imp.module, imp.function, right.value
                        )
                        return
                    if name in BUILTINS:
                        raise EelError(
                            f"builtin {name!r} is not a value — wrap it in a lambda",
                            line,
                        )
                    raise EelError(f"function {name}/{right.value} is not defined", line)
                if isinstance(left, ast.Attribute):
                    if isinstance(left.value, ast.Name) and left.value.id[:1].isupper():
                        module_atom = validate_module_name(left.value.id, left.lineno)
                        self.validate_function_attr(left.attr, left.lineno)
                        node._eel_funref = (
                            "remote", module_atom, left.attr, right.value
                        )
                        return
                    if isinstance(left.value, ast.Name) and \
                            left.value.id == ATOM_KEY_MARKER:
                        raise EelError(
                            f"name {ATOM_KEY_MARKER!r} is reserved by the compiler",
                            left.lineno,
                        )
        self.analyze_expr(node.left, scope)
        self.analyze_expr(node.right, scope)

    def analyze_lambda(self, node: ast.Lambda, scope: Scope) -> None:
        params = self.validate_params(node.args, node.lineno)
        child = Scope(parent=scope)
        for name in params:
            if name != "_":
                child.bound.add(name)
        self.analyze_expr(node.body, child)

    def analyze_comprehension(self, node, scope: Scope, analyze_element) -> None:
        comp = Scope(parent=scope)
        for gen in node.generators:
            if gen.is_async:
                raise EelError("async generator is not supported", gen.target.lineno)
            self.analyze_expr(gen.iter, comp)
            self.bind_comprehension_target(gen.target, comp)
            for condition in gen.ifs:
                self.analyze_expr(condition, comp)
        analyze_element(node, comp)

    # --- calls ---

    def analyze_call(self, node: ast.Call, scope: Scope) -> None:
        line = node.lineno
        if node.keywords:
            raise EelError("named arguments are not supported", line)
        for arg in node.args:
            if isinstance(arg, ast.Starred):
                raise EelError("starred arguments are not supported", line)
        func = node.func
        if isinstance(func, ast.Name):
            name = func.id
            if name == "receive":
                if node.args or node.keywords:
                    raise EelError(
                        "receive takes no arguments (use `case Timeout(ms):` for a "
                        "timeout)",
                        line,
                    )
                raise EelError(
                    "receive is only allowed as `match receive():`", line
                )
            if name == "Timeout":
                raise EelError(TIMEOUT_ONLY, line)
            if name in (MATCH_MARKER, ATOM_KEY_MARKER):
                raise EelError(f"name {name!r} is reserved by the compiler", line)
            if name[0].isupper():
                raise EelError(
                    "capitalized names are atoms — they take no arguments", line
                )
            if name == "_":
                raise EelError("wildcard '_' cannot be called", line)
            if name in RESERVED_BINDINGS:
                raise EelError(f"name {name!r} is reserved by the compiler", line)
            status = self.lookup_var(scope, name, line)
            if status is not None:
                for arg in node.args:
                    self.analyze_expr(arg, scope)
                node._eel_call = ("var", name)
                return
            self.check_declared_unbound(name, line)
            if name in self.module_arities:
                arities = self.module_arities[name]
                if len(node.args) not in arities:
                    raise EelError(
                        f"function {name}/{len(node.args)} is not defined "
                        f"(have: {listing(name, arities)})",
                        line,
                    )
                node._eel_call = ("module", name)
                for arg in node.args:
                    self.analyze_expr(arg, scope)
                return
            if name in self.imports:
                imp = self.imports[name]
                node._eel_call = ("import", imp)
                for arg in node.args:
                    self.analyze_expr(arg, scope)
                return
            if name in BUILTINS:
                self.check_builtin_arity(name, len(node.args), line)
                node._eel_call = ("builtin", name)
                for arg in node.args:
                    self.analyze_expr(arg, scope)
                return
            raise EelError(
                f"name {name!r} is not defined (function {name}/{len(node.args)})",
                line,
            )
        if isinstance(func, ast.Attribute):
            if isinstance(func.value, ast.Name) and (
                func.value.id[:1].isupper()
            ):
                module_atom = validate_module_name(func.value.id, line)
                self.validate_function_attr(func.attr, line)
                node._eel_call = ("remote", module_atom, func.attr)
                for arg in node.args:
                    self.analyze_expr(arg, scope)
                return
            # a standard-library method call
            name = func.attr
            arity = len(node.args)
            if not self.is_known_method(name, arity):
                raise EelError(
                    f"method {name}/{arity} is not supported (standard library only)",
                    line,
                )
            self.analyze_expr(func.value, scope)
            node._eel_call = ("method", name)
            for arg in node.args:
                self.analyze_expr(arg, scope)
            return
        raise EelError(
            "a call is only allowed on a name, Module.function or a method", line
        )

    def is_known_method(self, name: str, arity: int) -> bool:
        return any((name, arity) in table for table in _METHOD_TABLES)

    def check_builtin_arity(self, name: str, arity: int, line: int) -> None:
        if name == "print":
            if arity != 1:
                raise EelError(
                    f"print takes exactly one argument, got {arity}", line
                )
        elif name == "repr":
            if arity != 1:
                raise EelError(f"repr takes one argument, got {arity}", line)
        elif name == "bool":
            if arity != 1:
                raise EelError(f"bool takes one argument, got {arity}", line)
        elif name == "enumerate":
            if arity not in (1, 2):
                raise EelError(
                    f"enumerate takes one or two arguments, got {arity}", line
                )
        elif name == "len":
            if arity != 1:
                raise EelError(f"len takes one argument, got {arity}", line)
        elif name == "send":
            if arity != 2:
                raise EelError(
                    f"send takes a pid and a message, got {arity} arguments", line
                )
        elif name == "self":
            if arity != 0:
                raise EelError(
                    f"self takes no arguments, got {arity}", line
                )
        elif name == "spawn":
            if arity != 1:
                raise EelError(
                    f"spawn takes one function, got {arity} arguments", line
                )
        elif name == "spawn_link":
            if arity != 1:
                raise EelError(
                    f"spawn_link takes one function, got {arity} arguments", line
                )
        elif name == "spawn_monitor":
            if arity != 1:
                raise EelError(
                    f"spawn_monitor takes one function, got {arity} arguments", line
                )
        elif name == "whereis":
            if arity != 1:
                raise EelError(
                    f"whereis takes one name, got {arity} arguments", line
                )
        elif name == "exit":
            if arity != 1:
                raise EelError(
                    f"exit takes one reason, got {arity} arguments", line
                )
        elif name == "sleep":
            if arity != 1:
                raise EelError(
                    f"sleep takes one number of milliseconds, got {arity} arguments",
                    line,
                )
        elif name == "app":
            if arity != 1:
                raise EelError(
                    f"app takes one application name, got {arity} arguments", line
                )
        elif name == "apps":
            if arity != 0:
                raise EelError(
                    f"apps takes no arguments, got {arity}", line
                )
        elif name == "range":
            if not 1 <= arity <= 3:
                raise EelError(
                    f"range takes one to three arguments, got {arity}", line
                )
        elif name == "map":
            if arity != 2:
                raise EelError(
                    f"map takes exactly two arguments, got {arity}", line
                )
        elif name == "filter":
            if arity != 2:
                raise EelError(
                    f"filter takes exactly two arguments, got {arity}", line
                )
        elif name == "reduce":
            if arity not in (2, 3):
                raise EelError(
                    f"reduce takes two or three arguments, got {arity}", line
                )

    # --- guards ---

    def analyze_guard(self, expr: ast.AST, scope: Scope, value_pos: bool = False) -> None:
        line = getattr(expr, "lineno", 1)
        if isinstance(expr, ast.Constant):
            self.check_literal_constant(expr.value, line)
            return
        if isinstance(expr, ast.Name):
            name = expr.id
            if name == "Timeout":
                raise EelError(TIMEOUT_ONLY, line)
            if name in (MATCH_MARKER, ATOM_KEY_MARKER):
                raise EelError(f"name {name!r} is reserved by the compiler", line)
            if name == "_":
                raise EelError("wildcard '_' cannot be read as a variable", line)
            if name[:1].isupper():
                return
            if name in RESERVED_BINDINGS:
                raise EelError(f"name {name!r} is reserved by the compiler", line)
            if self.lookup_var(scope, name, line) is None:
                self.check_declared_unbound(name, line)
                raise EelError(f"name {name!r} is not defined", line)
            return
        if isinstance(expr, (ast.Tuple, ast.List)):
            for item in expr.elts:
                if isinstance(item, ast.Starred):
                    raise EelError("a guard cannot compute", line)
                self.analyze_guard(item, scope, True)
            return
        if isinstance(expr, ast.Dict):
            for key, value in zip(expr.keys, expr.values):
                if key is None:
                    raise EelError("a guard cannot compute", line)
                self.analyze_guard(key, scope, True)
                self.analyze_guard(value, scope, True)
            return
        if isinstance(expr, ast.UnaryOp):
            if isinstance(expr.op, ast.Not):
                self.analyze_guard(expr.operand, scope, False)
                return
            if isinstance(expr.op, ast.USub):
                self.analyze_guard(expr.operand, scope, True)
                return
            raise EelError("a guard cannot compute", line)
        if isinstance(expr, ast.BinOp):
            if isinstance(expr.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
                self.analyze_guard(expr.left, scope, True)
                self.analyze_guard(expr.right, scope, True)
                return
            if isinstance(expr.op, ast.Mod):
                raise EelError(
                    "`%` is not allowed in a guard — move the computation into "
                    "the branch body",
                    line,
                )
            if isinstance(expr.op, ast.FloorDiv):
                raise EelError(
                    "`//` is not allowed in a guard — move the computation into "
                    "the branch body",
                    line,
                )
            if isinstance(expr.op, ast.Pow):
                raise EelError(
                    "`**` is not allowed in a guard — move the computation into "
                    "the branch body",
                    line,
                )
            raise EelError("a guard cannot compute", line)
        if isinstance(expr, ast.BoolOp):
            if value_pos or not isinstance(expr.op, (ast.And, ast.Or)):
                raise EelError("a guard cannot compute", line)
            for value in expr.values:
                self.analyze_guard(value, scope, False)
            return
        if isinstance(expr, ast.Compare):
            if len(expr.ops) != 1:
                raise EelError("a guard cannot compute", line)
            if not isinstance(
                expr.ops[0], (ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE)
            ):
                raise EelError("a guard cannot compute", line)
            self.analyze_guard(expr.left, scope, True)
            self.analyze_guard(expr.comparators[0], scope, True)
            return
        raise EelError("a guard cannot compute", line)




def analyze(module: ParsedModule) -> ParsedModule:
    Analyzer(module).run()
    module._eel_analyzed = True
    return module
