"""The compiler's shell mode for Jupyter: a cell → Erlang expressions (not a module).

A cell is a sequence of statements, like a function body. The state (the name mapping
`X@N` and imports) lives between cells in :class:`Session`.
"""

from __future__ import annotations

import ast

from . import backend, frontend, ir
from .errors import EelError


class Session:
    def __init__(self):
        self.imports: dict[str, tuple] = {}
        self._gen = backend._Gen()
        self._gen._shell_mode = True
        self._gen._imports = self.imports

    def compile(self, source: str) -> tuple[list, bool]:
        """A cell source → (forms, suppress_output).

        ``suppress_output`` is True when the cell only defines (def/import).
        """
        source = frontend.rewrite_dict_targets(source)
        toks = frontend._SourceChars(source)
        tree = ast.parse(source)

        gen = self._gen
        saved = (dict(gen._scope), dict(gen._taken), dict(gen._defs))
        gen._later_defs = {
            (node.name, len(node.args.args))
            for node in tree.body
            if isinstance(node, ast.FunctionDef)
        }
        try:
            return self._compile_body(tree, toks)
        except Exception:
            gen._scope, gen._taken, gen._defs = saved
            raise

    def _compile_body(self, tree: ast.Module, toks: dict) -> tuple[list, bool]:
        stmts = []
        last_is_definition = False
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                stmts.append(self._def(node, toks))
                last_is_definition = True
            elif isinstance(node, ast.ClassDef):
                raise EelError(
                    f"{node.lineno}: classes are not supported — eel has no types"
                )
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                self.imports.update(frontend._collect_imports(tree))
                last_is_definition = True
            else:
                stmt = frontend._statement(node, toks)
                if stmt is not None:
                    stmts.append(stmt)
                    last_is_definition = False

        line = tree.body[0].lineno if tree.body else 1
        stmts = frontend._normalize(tuple(stmts), True, line)
        forms = []
        for i, stmt in enumerate(stmts):
            if isinstance(stmt, ir.Def) and stmt.decorators:
                forms.extend(self._gen.decorated_def_forms(stmt))
                continue
            rest = stmts[i + 1:]
            if isinstance(stmt, (ir.If, ir.Match)) and not rest:
                forms.append(self._gen._tail_branch(stmt))
            elif isinstance(stmt, (ir.If, ir.Match)):
                forms.append(
                    self._gen._join_branch(stmt, backend._live_after(rest, set()))
                )
            else:
                forms.append(self._gen.stmt_form(stmt))
        return forms, last_is_definition

    def _def(self, node: ast.FunctionDef, toks: dict) -> ir.Def:
        if node.name in backend.RESERVED_NAMES:
            raise EelError(
                f"{node.lineno}: name {node.name!r} is reserved by the compiler"
            )
        frontend._check_params(node)
        if node.name[0].isupper():
            raise EelError(
                f"{node.lineno}: capitalized names are atoms — a function name is lowercase"
            )
        if node.name == "receive":
            raise EelError(f"{node.lineno}: 'receive' is reserved by the compiler")
        body = frontend._normalize(frontend._statements(node.body, toks), True, node.lineno)
        return ir.Def(
            name=node.name,
            params=tuple(arg.arg for arg in node.args.args),
            statements=body,
            line=node.lineno,
            decorators=frontend._decorators(node, toks),
        )


def compile_cell(source: str, session: Session) -> tuple[list, bool]:
    return session.compile(source)
