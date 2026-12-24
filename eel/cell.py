"""One cell → one callable expression: what the shell session and the notebook kernel share.

A cell is the body of a function whose parameters are the session names it mentions and
whose successful result is ``{eel_cell, Value, [{Name, Value}, …]}``: only the names a
cell binds on every path are exported.  :mod:`eel.session` (the notebook-less shell) and
:mod:`eel.notebook` (the notebook kernel's runtime and ownership model) decide which
names are parameters and which are exported; this module turns that decision into the
form the persistent Erlang REPL evaluates (see ``repl.escript``).
"""

from __future__ import annotations

import ast

from . import emit, frontend
from .errors import EelError
from .forms import atom, call_, clause, fun_, list_, match_, tuple_, var


def parse_cell(source: str) -> tuple[ast.Module, frontend._SourceChars]:
    """The cell's AST with the same eel rewrites the module frontend performs."""
    frontend._check_reserved_markers(source)
    source, timeouts = frontend.rewrite_timeout_expressions(source, "cell")
    source = frontend.rewrite_pattern_assignments(source)
    source = frontend.rewrite_positive_pattern_numbers(source)
    source = frontend.rewrite_case_atom_keys(source)
    chars = frontend._SourceChars(source)
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise EelError(exc.msg, exc.lineno or 1) from exc
    tree = frontend._MarkerToAssign().visit(tree)
    ast.fix_missing_locations(tree)
    frontend._attach_timeout_exprs(tree, timeouts)
    return tree, chars


def synthetic_function(body: list[ast.stmt], params: list[str]) -> ast.FunctionDef:
    """A function with a name no user code can write (so it never shadows a cell name)."""
    fn = ast.FunctionDef(
        name="@cell",
        args=ast.arguments(
            posonlyargs=[],
            args=[ast.arg(arg=name) for name in params],
            vararg=None,
            kwonlyargs=[],
            kw_defaults=[],
            kwarg=None,
            defaults=[],
        ),
        body=body,
        decorator_list=[],
        returns=None,
        type_comment=None,
        type_params=[],
    )
    fn.lineno = body[0].lineno if body else 1
    fn.col_offset = 0
    ast.fix_missing_locations(fn)
    return fn


def mentioned_names(body: list[ast.stmt]) -> set[str]:
    names: set[str] = set()
    for node in body:
        for child in ast.walk(node):
            if isinstance(child, ast.Name):
                names.add(child.id)
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                names.add(child.name)
    return names


def cell_defs(body: list[ast.stmt]) -> list[tuple[str, int, int, bool]]:
    """The defs that execute in the cell's own scope (not inside a def/lambda/comprehension).

    The last element says whether the def is a direct statement of the cell: only those
    can replace a binding from an earlier cell.
    """
    found: list[tuple[str, int, int, bool]] = []

    def walk(statements, top_level: bool) -> None:
        for node in statements:
            if isinstance(node, ast.FunctionDef):
                arity = len(node.args.posonlyargs) + len(node.args.args)
                found.append((node.name, node.lineno, arity, top_level))
                continue
            if isinstance(node, ast.If):
                walk(node.body, False)
                walk(node.orelse, False)
            elif isinstance(node, ast.Match):
                for case in node.cases:
                    walk(case.body, False)
            elif isinstance(node, ast.Try):
                walk(node.body, False)
                for handler in node.handlers:
                    walk(handler.body, False)
                walk(node.orelse, False)
                walk(node.finalbody, False)

    walk(body, True)
    return found


def cell_form(remaining: list, fn: ast.FunctionDef, module, params: list[str],
              exported: list[str], save_result=None,
              input_hint_names: list[str] | None = None) -> list:
    """``[call(fun(inputs) -> …, inputs)]``: the cell as one expression.

    ``remaining`` are the cell's statements except imports, ``fn`` the synthetic function
    around them and ``exported`` the names whose values leave the cell: the result is
    ``{eel_cell, Value, [{Name, Value}, …]}`` (or ``{eel_cell, Value, Pairs, InputPairs}``
    when ``input_hint_names`` is given — see spec.md §27.2).  ``save_result`` is an extra
    binding key atom (in addition to ``exported``) under which ``Value`` itself is stored
    on commit.
    """
    emitter = emit.Emitter(module)
    emitter.temp = 0
    body = emitter.emit_block(fn.body)
    last_line = remaining[-1].lineno
    result = emitter.fresh("cell")
    pairs = [
        tuple_(
            last_line,
            [atom(last_line, emit.variable_name(name)), var(last_line, emit.variable_name(name))],
        )
        for name in exported
    ]
    if save_result is not None:
        pairs.append(
            tuple_(last_line, [atom(last_line, save_result), var(last_line, result)])
        )
    if input_hint_names is None:
        result_tuple = tuple_(
            last_line,
            [atom(last_line, "eel_cell"), var(last_line, result), list_(last_line, pairs)],
        )
    else:
        input_pairs = [
            tuple_(
                last_line,
                [
                    atom(last_line, emit.variable_name(name)),
                    var(last_line, emit.variable_name(name)),
                ],
            )
            for name in input_hint_names
        ]
        result_tuple = tuple_(
            last_line,
            [
                atom(last_line, "eel_cell"),
                var(last_line, result),
                list_(last_line, pairs),
                list_(last_line, input_pairs),
            ],
        )
    wrapped = body[:-1] + [
        match_(last_line, var(last_line, result), body[-1]),
        result_tuple,
    ]
    first_line = remaining[0].lineno
    param_vars = [var(first_line, emit.variable_name(name)) for name in params]
    return [call_(
        first_line,
        fun_(first_line, [clause(first_line, param_vars, [], wrapped)]),
        param_vars,
    )]
