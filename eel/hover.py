"""Read-only value hints for hover and Quick Documentation (spec.md §27.3).

The synchronous engine here serves both `EelKernel.do_inspect` and
`EelKernel.inspect_request`.  It never mutates `NotebookSession`, `Bindings` or
`snapshots`, never starts a worker and never sets `Runner._fatal_error`.
"""

from __future__ import annotations

import ast
import io
import tokenize

from .cell import parse_cell
from .emit import variable_name
from .notebook import (
    _is_result_ref_name,
    _result_binding_atom,
    _target_name_nodes,
    same_code,
)

_MISSING = object()
_IGNORED_TOKEN_TYPES = frozenset({
    tokenize.ENCODING,
    tokenize.NL,
    tokenize.NEWLINE,
    tokenize.INDENT,
    tokenize.DEDENT,
    tokenize.COMMENT,
    tokenize.ENDMARKER,
})


def _not_found() -> dict:
    return {"status": "ok", "found": False, "data": {}, "metadata": {}}


def _found(text: str) -> dict:
    return {"status": "ok", "found": True, "data": {"text/plain": text}, "metadata": {}}


def _runtime_alive(runner) -> bool:
    if getattr(runner, "_fatal_error", None) is not None:
        return False
    repl = getattr(runner, "repl", None)
    if repl is None or getattr(repl, "_closed", False):
        return False
    client = getattr(repl, "_client", None)
    if client is not None and getattr(client, "_closed", False):
        return False
    return True


def _is_arg_at(a, name: str, row: int, col_bytes: int, name_bytes: int) -> bool:
    return (
        isinstance(a, ast.arg)
        and a.arg == name
        and a.lineno == row
        and a.col_offset <= col_bytes < a.col_offset + name_bytes
    )


def _has_arg_at(tree: ast.Module, name: str, row: int, col_bytes: int, name_bytes: int) -> bool:
    return any(
        _is_arg_at(node, name, row, col_bytes, name_bytes) for node in ast.walk(tree)
    )


def _is_result_ref_position(name: str, prev_tok, next_tok, tree: ast.Module,
                            row: int, col_bytes: int, name_bytes: int,
                            pos_tree: ast.Module | None = None) -> bool:
    if next_tok is not None and next_tok.string == "=":
        return False
    if prev_tok is not None and prev_tok.string in ("case", "as", "import", "for"):
        return False
    if _has_arg_at(pos_tree if pos_tree is not None else tree,
                   name, row, col_bytes, name_bytes):
        return False
    target_ids: set[int] = set()
    for node in ast.walk(tree):
        targets = []
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
        elif isinstance(node, (ast.AnnAssign, ast.NamedExpr, ast.For, ast.AsyncFor)):
            targets = [node.target]
        elif isinstance(node, ast.comprehension):
            targets = [node.target]
        for target in targets:
            for name_node in _target_name_nodes(target):
                target_ids.add(id(name_node))
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Name)
            and node.id == name
            and isinstance(node.ctx, ast.Load)
            and node.lineno == row
            and id(node) not in target_ids
        ):
            return True
    return False


def _is_snapshot_scope_allowed(name: str, tree: ast.Module, row: int,
                               col_bytes: int, name_bytes: int,
                               tok_start_bytes: int, tok_end_bytes: int) -> bool:
    for node in ast.walk(tree):
        if _is_arg_at(node, name, row, col_bytes, name_bytes):
            return False
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            body_end = max(
                getattr(s, "end_lineno", s.lineno) or s.lineno for s in node.body
            )
            if node.body[0].lineno <= row <= body_end:
                return False
        elif isinstance(node, ast.Lambda):
            lam_end_line = node.end_lineno or node.lineno
            lam_end_col = (
                node.end_col_offset
                if node.end_col_offset is not None else col_bytes + name_bytes
            )
            if (
                (node.lineno, node.col_offset) <= (row, tok_start_bytes)
                and (row, tok_end_bytes) <= (lam_end_line, lam_end_col)
            ):
                return False
        elif isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            if node.lineno <= row <= (node.end_lineno or node.lineno):
                return False
        elif isinstance(node, ast.Try):
            if node.lineno <= row <= (node.end_lineno or node.lineno):
                for h in node.handlers:
                    if h.name is not None and h.name == name:
                        return False
    return True


def _import_hint_text(entry, execution_count: int) -> str | None:
    module = getattr(entry, "module", None)
    function = getattr(entry, "function", None)
    alias = getattr(entry, "alias", None)
    if module is None or function is None or alias is None:
        return None
    if alias != function:
        return f"from {module} import {function} as {alias}  (In [{execution_count}])"
    return f"from {module} import {function}  (In [{execution_count}])"


def compute_inspect_hint(runner, code, cursor_pos, cell_id=None) -> dict:
    """Synchronous Jupyter ``inspect_reply`` content for ``code`` at ``cursor_pos``."""
    if not _runtime_alive(runner):
        return _not_found()
    if not isinstance(code, str):
        return _not_found()
    if not isinstance(cursor_pos, int) or isinstance(cursor_pos, bool):
        return _not_found()
    if cursor_pos < 0 or cursor_pos > len(code):
        return _not_found()

    before = code[:cursor_pos]
    row = before.count("\n") + 1
    line_prefix = before.rsplit("\n", 1)[-1]
    col = len(line_prefix)
    col_bytes = len(line_prefix.encode("utf-8"))

    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(code).readline))
    except Exception:
        return _not_found()

    tok = None
    tok_index = -1
    for i, t in enumerate(tokens):
        if (
            t.type == tokenize.NAME
            and t.start[0] == t.end[0]
            and t.start[0] == row
            and t.start[1] <= col < t.end[1]
        ):
            tok = t
            tok_index = i
            break
    if tok is None:
        return _not_found()

    prev_tok = None
    for t in reversed(tokens[:tok_index]):
        if t.type not in _IGNORED_TOKEN_TYPES:
            prev_tok = t
            break
    next_tok = None
    for t in tokens[tok_index + 1:]:
        if t.type not in _IGNORED_TOKEN_TYPES:
            next_tok = t
            break

    name = tok.string
    if not name or not (name[0].islower() or name[0] == "_"):
        return _not_found()
    if prev_tok is not None and prev_tok.string == ".":
        return _not_found()

    try:
        tree = parse_cell(code)[0]
    except Exception:
        return _not_found()

    # parse_cell rewrites `=` to __eel_match__(...) before ast.parse, which shifts
    # col_offset on rewritten lines; lineno is preserved.  Use the plain AST of original
    # `code` (when it parses as Python) for byte-column checks (`ast.arg`, Lambda span).
    try:
        pos_tree = ast.parse(code)
    except Exception:
        pos_tree = tree

    name_bytes = len(name.encode("utf-8"))
    session = getattr(runner, "session", None)
    repl = getattr(runner, "repl", None)
    if session is None or repl is None:
        return _not_found()

    if _is_result_ref_name(name):
        if not _is_result_ref_position(
            name, prev_tok, next_tok, tree, row, col_bytes, name_bytes,
            pos_tree=pos_tree,
        ):
            return _not_found()
        history = session.result_history
        if name == "_":
            if not history:
                return _not_found()
            count = history[-1]
        elif name == "__":
            if len(history) < 2:
                return _not_found()
            count = history[-2]
        else:
            count = int(name[1:])
            if count not in history:
                return _not_found()
        key = str(_result_binding_atom(count))
        try:
            _snap_dict, live_dict = repl.inspect_values(
                None, snap_names=[], live_names=[key]
            )
        except Exception:
            return _not_found()
        value = live_dict.get(key, _MISSING)
        if value is _MISSING or not isinstance(value, str):
            return _not_found()
        return _found(f"{name} = {value}  (результат In [{count}])")

    line_text = code.split("\n")[row - 1]
    tok_start_bytes = len(line_text[:tok.start[1]].encode("utf-8"))
    tok_end_bytes = len(line_text[:tok.end[1]].encode("utf-8"))
    if not _is_snapshot_scope_allowed(
        name, pos_tree, row, col_bytes, name_bytes, tok_start_bytes, tok_end_bytes
    ):
        return _not_found()

    snapshots = session.input_snapshots
    if isinstance(cell_id, str) and cell_id != "":
        snap = snapshots.get(cell_id)
        if snap is None:
            return _not_found()
        snap_origin = cell_id
    else:
        matches = [
            (origin, s) for origin, s in snapshots.items()
            if same_code(s.source, code)
        ]
        if len(matches) != 1:
            return _not_found()
        snap_origin, snap = matches[0]

    if not same_code(snap.source, code):
        return _not_found()

    if name in snap.input_names:
        atom_name = str(variable_name(name))
        try:
            snap_dict, _live_dict = repl.inspect_values(
                snap_origin, snap_names=[atom_name], live_names=[]
            )
        except Exception:
            return _not_found()
        value = snap_dict.get(atom_name, _MISSING)
        if value is _MISSING or not isinstance(value, str):
            return _not_found()
        return _found(f"{name} = {value}  (In [{snap.execution_count}])")

    if name in snap.declarations:
        binding = session.imports.get(name)
        if (
            binding is not None
            and binding.origin == snap_origin
            and binding.entry is not None
        ):
            text = _import_hint_text(binding.entry, snap.execution_count)
            return _found(text) if text is not None else _not_found()
        atom_name = str(variable_name(name))
        try:
            _snap_dict, live_dict = repl.inspect_values(
                snap_origin, snap_names=[], live_names=[atom_name]
            )
        except Exception:
            return _not_found()
        value = live_dict.get(atom_name, _MISSING)
        if value is _MISSING or not isinstance(value, str):
            return _not_found()
        return _found(f"{name} = {value}  (In [{snap.execution_count}])")

    if name in snap.imports:
        entry = snap.imports[name]
        if entry is None:
            return _not_found()
        text = _import_hint_text(entry, snap.execution_count)
        return _found(text) if text is not None else _not_found()

    return _not_found()
