"""The compiler's shell mode for Jupyter: a cell → Erlang expressions (not a module).

A cell is a sequence of statements, like a function body. The state (the name mapping
`X@N`, the closures' captured names, and imports) lives between cells in :class:`Session`
as an explicit generator environment — see `eel/gen.py`.
"""

from __future__ import annotations

import ast

from . import frontend, gen, ir
from .errors import EelError


class Session:
    def __init__(self):
        self.imports: dict[str, tuple] = {}
        self.env = gen.Env()

    def compile(self, source: str) -> tuple[list, bool]:
        """A cell source → (forms, suppress_output).

        ``suppress_output`` is True when the cell only defines (def/import).
        """
        source = frontend.rewrite_dict_targets(source)
        toks = frontend._SourceChars(source)
        tree = ast.parse(source)

        ctx = gen.Ctx(
            imports=self.imports,
            module_name="cell",
            shell=True,
            later_defs={
                (node.name, len(node.args.args))
                for node in tree.body
                if isinstance(node, ast.FunctionDef)
            },
        )
        saved_env = self.env
        try:
            return self._compile_body(tree, toks, ctx)
        except Exception:
            self.env = saved_env
            raise

    def _compile_body(self, tree: ast.Module, toks: dict, ctx: gen.Ctx) -> tuple[list, bool]:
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
        env = self.env
        for i, stmt in enumerate(stmts):
            if isinstance(stmt, ir.Def) and stmt.decorators:
                more, env = gen.decorated_def_forms(stmt, env, ctx)
                forms.extend(more)
                continue
            rest = stmts[i + 1:]
            if isinstance(stmt, (ir.If, ir.Match)) and not rest:
                form, env = gen.tail_branch(stmt, env, ctx)
            elif isinstance(stmt, (ir.If, ir.Match)):
                form, env = gen.join_branch(stmt, env, gen._live_after(rest, set()), ctx)
            else:
                form, env = gen.stmt_form(stmt, env, ctx)
            forms.append(form)
        self.env = env
        return forms, last_is_definition

    def _def(self, node: ast.FunctionDef, toks: dict) -> ir.Def:
        if node.name in gen.RESERVED_NAMES:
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
        return ir.Def(
            name=node.name,
            params=tuple(arg.arg for arg in node.args.args),
            statements=frontend._normalize(frontend._statements(node.body, toks), True, node.lineno),
            line=node.lineno,
            decorators=frontend._decorators(node, toks),
        )


def compile_cell(source: str, session: Session) -> tuple[list, bool]:
    return session.compile(source)
