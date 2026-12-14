"""The compiler's shell mode (the notebook and `eel shell`): a cell → one Erlang expression.

A cell is the same thing as a function body — the same generator, the same rules — with
one difference, written into its continuation: the names it assigns escape to the next
cells (``Kont(value=True, escape=assigned_names)``). The expression is an anonymous
function whose parameters are the names the cell reads; it returns
``{eel_cell, Value, [{Name, Value}, …]}`` with every assigned name, and the REPL stores
them. So a binding made in the last branch of a cell survives it exactly like any other,
and a cell that dies at runtime leaves the session as it was (:meth:`Session.failed`).
"""

from __future__ import annotations

import ast

from . import analysis, emit, frontend, ir
from .errors import EelError, nesting_limit
from .forms import atom, call_, clause, fun_, list_, match_, tuple_, var


class Session:
    def __init__(self):
        self.imports: dict = {}
        self.gen = emit.Gen(emit.Ctx(module_name="cell", shell=True))
        self.scope = emit.Scope(self.gen.names, None, frozenset(), is_function=True)
        self.locals: set = set()
        self._pending = ((), {})  # the last compiled cell: its names, and their old versions

    def compile(self, source: str) -> tuple[list, bool]:
        """A cell source → (forms, suppress_output).

        ``suppress_output`` is True when the cell only defines (def/import). On any error
        the session is exactly as it was before the cell.
        """
        source = frontend.rewrite_case_atom_keys(frontend.rewrite_dict_targets(source))
        toks = frontend._SourceChars(source)
        tree = ast.parse(source)

        ctx = self.gen.ctx
        ctx.imports = self.imports
        ctx.later_defs = {
            (node.name, len(node.args.args))
            for node in tree.body
            if isinstance(node, ast.FunctionDef)
        }
        saved = (dict(self.scope.vars), self.scope.locals, dict(self.scope.fun_arities))
        try:
            with nesting_limit(f"{tree.body[0].lineno if tree.body else 1}"):
                return self._compile(tree, toks)
        except Exception:
            self.scope.vars, self.scope.locals, self.scope.fun_arities = saved
            raise

    def _compile(self, tree: ast.Module, toks) -> tuple[list, bool]:
        stmts, only_definitions = [], False
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                if node.name in emit.RESERVED_NAMES:
                    raise EelError(
                        f"{node.lineno}: name {node.name!r} is reserved by the compiler"
                    )
                stmts.append(frontend._nested_def(node, toks))
                only_definitions = True
            elif isinstance(node, ast.ClassDef):
                raise EelError(f"{node.lineno}: classes are not supported — eel has no types")
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                self.imports.update(frontend._collect_imports(tree))
                only_definitions = True
            else:
                stmt = frontend._statement(node, toks)
                if stmt is not None:
                    stmts.append(stmt)
                    only_definitions = False
        stmts = tuple(stmts)
        line = tree.body[0].lineno if tree.body else 1
        frontend._check_returns(stmts, True, line)

        scope, gen = self.scope, self.gen
        assigned = analysis.assigned(stmts)
        scope.locals = frozenset(self.locals | assigned)
        defs = analysis.fun_arities((), stmts)
        for name in assigned:
            if name not in defs:
                scope.fun_arities.pop(name, None)  # no longer only a nested def
        for name, arities in defs.items():
            scope.fun_arities.setdefault(name, set()).update(arities)

        start = dict(scope.vars)  # the names and versions the cell starts from
        free = analysis.reads(stmts, frozenset(assigned))
        params = [var(line, start[n]) for n in start if n in free or n in assigned]  # old versions of assigned names too: a trailing branch's untouched path hands them on
        escape = tuple([n for n in start if n in assigned]
                       + sorted(set(assigned) - set(start)))
        forms = gen.emit_block(scope, stmts, emit.Kont(True, escape), line)

        # fun(Read…) -> Body, {eel_cell, Value, [{Name, Value}…]} end(Read…). Only the
        # names the cell reads go in, only the names it assigns come out — through fresh
        # temps, because after a trailing branch every path carries its own version.
        self.locals |= assigned
        result = gen.names.fresh("cell")
        after = {n: gen.names.version(n) for n in escape}
        temps = {n: gen.names.fresh("x") for n in escape}
        exports = tuple_(line, [var(line, temps[n]) for n in escape])
        whole = tuple_(line, [var(line, result), exports]) if escape else var(line, result)
        # The wrapper `match` is marked with the last statement's line, not the first: the
        # first line is already marked by its own statement, and the debugger's line
        # markers deduplicate — so marking the wrapper with the first line steals the
        # marker the last statement needs for its breakpoint.
        last_line = tree.body[-1].lineno if tree.body else line
        forms = forms[:-1] + [match_(last_line, whole, forms[-1])]
        pairs = [tuple_(line, [atom(line, after[n]), var(line, temps[n])]) for n in escape]
        forms.append(tuple_(line, [atom(line, "eel_cell"), var(line, result), list_(line, pairs)]))
        self._pending = (escape, {n: start.get(n) for n in escape})
        scope.vars.update(after)
        cell = call_(line, fun_(line, [clause(line, params, [], forms)]), params)
        return [cell], only_definitions

    def failed(self) -> None:
        """The last compiled cell died at runtime: the REPL kept its previous bindings,
        so the names the cell assigned are not defined (again) here either."""
        escape, before = self._pending
        for name, version in before.items():
            if version is None:
                self.scope.vars.pop(name, None)
            else:
                self.scope.vars[name] = version
        self._pending = ((), {})


def compile_cell(source: str, session: Session) -> tuple[list, bool]:
    return session.compile(source)
