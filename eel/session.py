"""The notebook-less shell session (`eel shell`): a cell → one callable expression for
the persistent Erlang REPL.

A cell is the body of a function whose parameters are the session names it mentions and
whose successful result is ``{eel_cell, Value, [{Name, Value}, …]}``.  Only the names the
cell binds on every path are exported; a name bound in one branch only stays local to
that branch.  Session names are passed in so ``x = …`` in a later cell stays a match.  A
top-level ``def`` in a cell always creates a fresh binding: if the name is already part
of the session, the old value is not passed into the cell and the new function replaces
it when the cell succeeds.  Imports are compile-time aliases and are merged into the
session.

The notebook kernel and its runtime/ownership model are in ``notebook.py`` (see part II
of ``spec.md``); this module is kept as the separate shell mode, unchanged by that model.
"""

from __future__ import annotations

import ast

from . import analysis, checks, frontend
from .cell import cell_defs, cell_form, mentioned_names, parse_cell, synthetic_function
from .errors import EelError, nesting_limit


class Session:
    """The names, imports and known function arities a sequence of cells continues from."""

    def __init__(self) -> None:
        self.names: set[str] = set()
        self.imports: dict = {}
        #: Names bound by a cell-level ``def``: name -> arity (so ``f/N`` works in later cells).
        self.functions: dict[str, int] = {}
        self._pending: tuple[set[str], dict[str, int]] | None = None

    def compile(self, source: str) -> tuple[list, bool]:
        """Compile one cell into ``[call(fun(inputs) -> …, inputs)]``.

        The second element is True when the cell consists only of definitions/imports
        (its value is not shown by the kernel/REPL).  On any error the session is exactly
        as it was before the cell.
        """
        saved_names = set(self.names)
        saved_imports = dict(self.imports)
        saved_functions = dict(self.functions)
        try:
            with nesting_limit("1"):
                tree, chars = parse_cell(source)
            first_line = tree.body[0].lineno if tree.body else 1
            with nesting_limit(str(first_line)):
                forms, only_definitions = self._compile_tree(tree, chars)
        except Exception:
            self.names = saved_names
            self.imports = saved_imports
            self.functions = saved_functions
            self._pending = None
            raise
        self._pending = (saved_names, saved_functions)
        return forms, only_definitions

    def _compile_tree(self, tree: ast.Module, chars: frontend._SourceChars) -> tuple[list, bool]:
        imports = [node for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom))]
        remaining = [
            node for node in tree.body if not isinstance(node, (ast.Import, ast.ImportFrom))
        ]

        if imports:
            import_tree = ast.Module(body=imports, type_ignores=[])
            cell_imports = frontend._collect_imports(import_tree)
            import_lines: dict[str, int] = {}
            for node in imports:
                if isinstance(node, ast.ImportFrom):
                    for alias in node.names:
                        import_lines.setdefault(alias.asname or alias.name, node.lineno)
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        local = alias.asname or alias.name.split(".")[0]
                        import_lines.setdefault(local, node.lineno)
            for local, entry in cell_imports.items():
                line = import_lines.get(local, 1)
                existing = self.imports.get(local)
                if existing is None:
                    if local in self.names:
                        raise EelError(
                            f"name {local!r} is an imported function and cannot be used as a variable",
                            line,
                        )
                    self.imports[local] = entry
                elif existing != entry:
                    raise EelError(
                        f"duplicate import of {local!r} "
                        f"(already from {existing.module} import {existing.function})",
                        line,
                    )

        if not remaining:
            return [], True

        defs_of_cell = cell_defs(remaining)
        defs: dict[str, tuple[int, int]] = {}
        for name, line, arity, top_level in defs_of_cell:
            if name in defs:
                raise EelError(f"name {name!r} is already defined in this cell", line)
            if name in self.names and not top_level:
                raise EelError(
                    f"name {name!r} is already defined — only a top-level def can replace it",
                    line,
                )
            defs[name] = (line, arity)

        # A top-level def that replaces a session binding is a fresh variable in this cell:
        # the old value must not be passed in as a parameter, or the def would become a
        # match against it instead of a binding.
        top_defs = {name for name, _, _, top in defs_of_cell if top}
        mentioned = mentioned_names(remaining)
        params = sorted(
            name for name in self.names if name in mentioned and name not in top_defs
        )
        fn = synthetic_function(remaining, params)
        module = frontend.ParsedModule(
            atom="cell",
            canonical="Cell",
            path="cell",
            abs_path="cell",
            tree=tree,
            imports=dict(self.imports),
            functions=[fn],
            chars=chars,
        )
        # analysis.py seeds these into the cell function's scope so a function defined in
        # an earlier cell still answers the explicit-arity `f/N` syntax.
        module.cell_functions = dict(self.functions)

        checks.check(module)
        analyzer = analysis.Analyzer(module)
        analyzer.run()
        bound = set(analyzer.last_scope.bound) if analyzer.last_scope is not None else set()
        exported = sorted(name for name in bound if name not in set(params))

        self.names.update(exported)
        for name in exported:
            if name in defs:
                self.functions[name] = defs[name][1]
        only_definitions = all(isinstance(node, ast.FunctionDef) for node in remaining)
        return cell_form(remaining, fn, module, params, exported), only_definitions

    def failed(self) -> None:
        """The last cell died at runtime: the REPL kept its old bindings, so roll back."""
        if self._pending is None:
            return
        names, functions = self._pending
        self.names = set(names)
        self.functions = dict(functions)
        self._pending = None

    def commit(self) -> None:
        """The last cell ran successfully; its bindings are now the session's."""
        self._pending = None


def compile_cell(source: str, session: Session) -> tuple[list, bool]:
    return session.compile(source)


def error_text(exc: EelError) -> str:
    """A cell error in the CLI/kernel's usual form: ``eel: <line>: <text>``."""
    if exc.line is not None:
        return f"eel: {exc.line}: {exc.message}"
    return f"eel: {exc.message}"
