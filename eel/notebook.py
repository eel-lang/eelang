"""Notebook cells: the executed cells in the runtime are the source of truth.

This module implements the model of part II of `spec.md` (§13–§27):

* the kernel keeps a record of every executed cell: its `cell_id`, the names its last
  successful execution declared (variables, functions, import aliases) and the Jupyter
  execution number of its last run (for diagnostics);
* cells of the saved `.ipynb` that were not executed do not participate in ownership or
  in any other check.  The document is read only to identify a target cell when the
  frontend did not send a `cellId`;
* `D(C)` — the names a cell definitely exports on every path — is computed by a
  binding-only pass that does not resolve names or run the language checks;
* declarations are fresh bindings: a cell never reads the old value of a name it
  declares.  A live name has at most one owner (`origin`): a cell cannot declare a
  name held by another executed cell, regardless of `last`;
* an owning cell may re-run at any time, whether or not it is currently `last`: it can
  reassign names declared by this same cell's previous successful version (`origin ==
  target`), add new free names, and drop its old names that its new `D(C)` omits;
* a successful execution replaces the cell's record with its new `D(C)` and makes the
  target `last`.  A failed, interrupted or ownership-rejected execution leaves the
  REPL `Bindings` and the model entries exactly as they were (`numbers[target]` still
  records the run's number).  Deleting a cell from the notebook does not remove its
  names: they go only when its owner re-runs without them or the kernel restarts.
  Derived values of other cells are never recomputed and can go stale.

The language itself (syntax, values, scopes, branches, functions, imports) is in
part I of `spec.md`; cells only add the ownership and freshness rules on top of it.
"""

from __future__ import annotations

import ast
import contextlib
import json
import os
import pathlib
import re
import time

from . import analysis, checks, frontend
from .cell import cell_defs, cell_form, mentioned_names, parse_cell, synthetic_function
from .emit import variable_name
from .errors import CompilerBug, EelError, nesting_limit
from .frontend import Import

# ---- the saved document ------------------------------------------------------------


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def same_code(saved: str, requested: str) -> bool:
    """The comparison between a saved cell and the executed code.

    Trailing newlines are not significant (one is stripped from each side); all other
    characters, including indentation and spaces, are.
    """
    def strip(text: str) -> str:
        return normalize_newlines(text).removesuffix("\n")

    return strip(saved) == strip(requested)


def _cell_source(raw) -> str:
    source = raw.get("source", "")
    if source is None:
        source = ""
    if isinstance(source, list):
        if any(not isinstance(part, str) for part in source):
            raise EelError("invalid notebook: a code cell source list has a non-string item")
        source = "".join(source)
    elif not isinstance(source, str):
        raise EelError("invalid notebook: a code cell source is not a string")
    return normalize_newlines(source)


class Cell:
    __slots__ = ("id", "ordinal", "source")

    def __init__(self, id: str, source: str, ordinal: int):
        self.id = id
        self.source = source
        #: 1-based position among the code cells; diagnostics only, not semantics.
        self.ordinal = ordinal

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Cell({self.id!r}, {self.source!r}, ordinal={self.ordinal})"


def read_cells(path: str | None) -> tuple[Cell, ...]:
    """The code cells of the saved notebook.

    Cells that were never executed are not semantically important, so this check is
    deliberately weak: it only requires a readable notebook with a code-cell list.
    Missing or duplicate ids are a problem only for a cell that actually has to be
    identified by its code (see `NotebookSession._target_id`).
    """
    if not path:
        raise EelError("notebook path is not configured")
    try:
        text = pathlib.Path(path).read_text(encoding="utf-8")
    except UnicodeError as exc:
        # an editor that saved the notebook in a single-byte encoding
        raise EelError(
            f"cannot read notebook {path!r}: it is not UTF-8 text ({exc})"
        ) from exc
    except OSError as exc:
        raise EelError(f"cannot read notebook {path!r}: {exc}") from exc
    try:
        data = json.loads(text)
    except ValueError as exc:  # a JSONDecodeError, a number Python refuses to parse, …
        raise EelError(f"invalid notebook {path!r}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("cells"), list):
        raise EelError(f"invalid notebook {path!r}: no cell list")

    cells: list[Cell] = []
    for raw in data["cells"]:
        if not isinstance(raw, dict):
            raise EelError(f"invalid notebook {path!r}: a cell is not an object")
        if raw.get("cell_type") != "code":
            continue
        cell_id = raw.get("id")
        source = _cell_source(raw)
        cells.append(Cell(
            cell_id if isinstance(cell_id, str) else "", source, len(cells) + 1
        ))
    if not cells:
        raise EelError("notebook has no code cells")

    return tuple(cells)


def _cell_list(cells) -> str:
    parts = [
        f"cell {cell.ordinal} (id {cell.id})" if cell.id else f"cell {cell.ordinal} (no id)"
        for cell in cells
    ]
    if len(parts) <= 1:
        return parts[0] if parts else ""
    if len(parts) == 2:
        return f"{parts[0]} and {parts[1]}"
    return ", ".join(parts[:-1]) + ", and " + parts[-1]


# ---- D(C): names definitely exported, bindings only --------------------------------


_RESULT_COUNT_NAME = re.compile(r"_\d+")
_RESULT_PARAM_PREFIX = "_eel_result_"


def _is_result_ref_name(name: str) -> bool:
    return (
        name in ("_", "__")
        or _RESULT_COUNT_NAME.fullmatch(name) is not None
    )


def _binding_name(name: str | None) -> bool:
    # A capitalized identifier is an atom literal; `_` is the wildcard; `__` and `_<n>`
    # name cell results and are never declarations.
    return (
        bool(name) and not _is_result_ref_name(name) and not name[0].isupper()
    )


def _target_names(node: ast.AST) -> set[str]:
    names: set[str] = set()
    if isinstance(node, ast.Name):
        if _binding_name(node.id):
            names.add(node.id)
    elif isinstance(node, (ast.Tuple, ast.List)):
        for item in node.elts:
            names |= _target_names(item)
    elif isinstance(node, ast.Starred):
        names |= _target_names(node.value)
    elif isinstance(node, ast.Dict):
        for value in node.values:
            names |= _target_names(value)
    return names


def _pattern_names(pat: ast.AST) -> set[str]:
    if isinstance(pat, ast.MatchAs):
        # An as-pattern is outside the language (a language error when the cell is
        # compiled), so its name is not a declaration.
        if pat.pattern is not None:
            return set()
        return {pat.name} if _binding_name(pat.name) else set()
    if isinstance(pat, ast.MatchStar):
        return {pat.name} if _binding_name(pat.name) else set()
    if isinstance(pat, ast.MatchSequence):
        names: set[str] = set()
        for item in pat.patterns:
            names |= _pattern_names(item)
        return names
    if isinstance(pat, ast.MatchMapping):
        names = set()
        for item in pat.patterns:
            names |= _pattern_names(item)
        return names
    if isinstance(pat, ast.MatchOr):
        alternatives = [_pattern_names(alt) for alt in pat.patterns]
        if not alternatives:
            return set()
        common = set(alternatives[0])
        for alt in alternatives[1:]:
            common &= alt
        return common
    if isinstance(pat, ast.MatchClass):
        # In eel only `Timeout(...)` and the type checkers (`int()`, ...) are valid
        # class patterns; neither binds a name.  Arguments of a capitalized pattern are
        # a language error and are not declarations.
        return set()
    return set()


def _scan_block(stmts, bound: set[str], *, top_level: bool,
                import_names: set[str]) -> set[str]:
    for stmt in stmts:
        if isinstance(stmt, ast.FunctionDef):
            if _binding_name(stmt.name):
                bound.add(stmt.name)
        elif isinstance(stmt, ast.Assign):
            # `a = b = …` is outside the language: its names are not declarations.
            if len(stmt.targets) == 1:
                bound |= _target_names(stmt.targets[0])
        elif isinstance(stmt, ast.AnnAssign):
            if stmt.value is not None:
                bound |= _target_names(stmt.target)
        elif isinstance(stmt, ast.ImportFrom):
            if top_level:
                for alias in stmt.names:
                    if alias.name == "*":
                        continue
                    local = alias.asname or alias.name
                    if _binding_name(local):
                        bound.add(local)
                        import_names.add(local)
        elif isinstance(stmt, ast.Import):
            # `import X` is outside the language; its names are not declarations.
            continue
        elif isinstance(stmt, ast.If):
            paths = []
            current = stmt
            while True:
                branch = set(bound)
                _scan_block(current.body, branch, top_level=False, import_names=import_names)
                paths.append(branch)
                if len(current.orelse) == 1 and isinstance(current.orelse[0], ast.If):
                    current = current.orelse[0]
                    continue
                other = set(bound)
                if current.orelse:
                    _scan_block(current.orelse, other, top_level=False,
                                import_names=import_names)
                paths.append(other)
                break
            bound = set.intersection(*paths)
        elif isinstance(stmt, ast.Match):
            paths = []
            for case in stmt.cases:
                branch = set(bound) | _pattern_names(case.pattern)
                _scan_block(case.body, branch, top_level=False, import_names=import_names)
                paths.append(branch)
            if paths:
                bound = set.intersection(*paths)
        elif isinstance(stmt, ast.Try):
            body_bound = set(bound)
            _scan_block(stmt.body, body_bound, top_level=False, import_names=import_names)
            paths = []
            if stmt.orelse:
                normal_bound = set(body_bound)
                _scan_block(stmt.orelse, normal_bound, top_level=False,
                            import_names=import_names)
                paths.append(normal_bound)
            else:
                paths.append(body_bound)
            for handler in stmt.handlers:
                branch = set(bound)
                if _binding_name(handler.name):
                    branch.add(handler.name)
                _scan_block(handler.body, branch, top_level=False,
                            import_names=import_names)
                paths.append(branch)
            merged = set.intersection(*paths)
            if stmt.finalbody:
                final_bound = set(bound)
                _scan_block(stmt.finalbody, final_bound, top_level=False,
                            import_names=import_names)
                bound = merged | final_bound
            else:
                bound = merged
        # Expr/Return/Pass bind nothing; constructs outside the language (for, while,
        # class, with, assert, ...) contribute no declarations.
    return bound


class DeclarationScan:
    __slots__ = ("imports", "names")

    def __init__(self, names: frozenset[str], imports: frozenset[str]):
        self.names = names
        #: Names declared by a top-level `from ... import ...` in this cell.
        self.imports = imports


class _ScanMarkers(frontend._MarkerToAssign):
    """The scan's marker → assignment rewrite.

    A user call of the reserved marker is a language error of that one statement, not of
    the whole cell: the statement is left alone and the other statements are still read.
    """

    def visit_Expr(self, node: ast.Expr):
        try:
            return super().visit_Expr(node)
        except EelError:
            return node


def _parse_for_scan(source: str) -> ast.Module:
    """Parse a cell for the binding-only pass: rewrites, but no language checks."""
    text = source
    try:
        text, timeouts = frontend.rewrite_timeout_expressions(text, "cell")
    except EelError:
        # an invalid Timeout expression is a language error of that cell, not a
        # syntax error for the binding-only scan
        timeouts = {}
    text = frontend.rewrite_pattern_assignments(text)
    text = frontend.rewrite_positive_pattern_numbers(text)
    text = frontend.rewrite_case_atom_keys(text)
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        raise EelError(exc.msg, exc.lineno or 1) from exc
    # the scan does not need the Timeout expression itself
    with contextlib.suppress(Exception):
        frontend._attach_timeout_exprs(tree, timeouts)
    tree = _ScanMarkers().visit(tree)
    ast.fix_missing_locations(tree)
    return tree


def scan_declarations(source: str) -> DeclarationScan:
    tree = _parse_for_scan(source)
    imports: set[str] = set()
    bound = _scan_block(tree.body, set(), top_level=True, import_names=imports)
    return DeclarationScan(frozenset(bound), frozenset(imports))


# ---- runtime state -----------------------------------------------------------------


class RuntimeBinding:
    __slots__ = ("arity", "entry", "origin")

    def __init__(self, origin: str, *, arity: int | None = None,
                 entry: Import | None = None):
        self.origin = origin
        #: For a function bound by a cell-level `def`: its arity.
        self.arity = arity
        #: For an import alias: the import; None for a value binding.
        self.entry = entry


class CompiledCell:
    __slots__ = (
        "declarations", "forms", "fun_arities", "imports", "only_definitions", "input_names",
    )

    def __init__(self, forms: list, only_definitions: bool, declarations: frozenset[str],
                 imports: dict[str, Import], fun_arities: dict[str, int],
                 input_names: frozenset[str] = frozenset()):
        self.forms = forms
        self.only_definitions = only_definitions
        self.declarations = declarations
        #: The cell's own top-level imports (alias -> Import).
        self.imports = imports
        self.fun_arities = fun_arities
        #: User input names captured for hover hints (spec.md §27); empty unless captured.
        self.input_names = input_names


class InputSnapshot:
    """Metadata of a cell's last successful committing run (values live in BEAM `snapshots`)."""

    __slots__ = ("source", "execution_count", "input_names", "declarations", "imports")

    def __init__(self, source: str, execution_count: int,
                 input_names: frozenset[str], declarations: frozenset[str],
                 imports: dict[str, Import]):
        self.source = source
        self.execution_count = execution_count
        self.input_names = input_names
        self.declarations = declarations
        self.imports = imports


class PreparedCell:
    __slots__ = ("declarations", "execution_count", "removals", "source", "target")

    def __init__(self, target: str, source: str, scan: DeclarationScan,
                 removals: list[str], execution_count: int):
        self.target = target
        self.source = source
        self.declarations = scan.names
        #: Old value bindings of the target that its new code no longer declares as
        #: values.  The REPL drops them only after the execution succeeds.
        self.removals = removals
        self.execution_count = execution_count


def _format_wait_seconds(seconds: float) -> str:
    text = f"{seconds:.2f}".rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"


class NotebookSession:
    """The runtime state of one notebook kernel.

    The document is used only to resolve a target `cell_id` when the frontend did not
    send one.  Everything about names, owners and their values is kept here; ownership
    and live bindings change only on a successful execution (a run's `numbers` entry
    is recorded when its attempt starts).
    """

    def __init__(self, notebook: str | None = None):
        self.notebook = notebook
        #: name -> RuntimeBinding for values and cell-level functions.
        self.values: dict[str, RuntimeBinding] = {}
        #: name -> RuntimeBinding for import aliases.
        self.imports: dict[str, RuntimeBinding] = {}
        #: cell_id -> execution_count of its last run (successful or not).  This is the
        #: user-facing cell number in diagnostics, like Jupyter's In [n].
        self.numbers: dict[str, int] = {}
        #: The cell whose successful execution was the most recent one.  Tracked by
        #: `cell_id` and updated by every successful commit, but it does not restrict
        #: ownership or re-execution of an owner's own names (see spec.md §13, §15.3).
        self.last: str | None = None
        #: Execution counts of successful committing runs in chronological order.  Each
        #: run's cell result lives in the REPL `Bindings` under its own variable atom
        #: (see `_result_binding_atom`), so `_`, `__` and `_<n>` are just parameter reads.
        self.result_history: list[int] = []
        #: cell_id -> metadata of the last successful committing snapshot (§27.1).
        self.input_snapshots: dict[str, InputSnapshot] = {}
        self._scan_cache: dict[str, DeclarationScan | EelError] = {}

    @property
    def names(self) -> set[str]:
        """The live runtime names (values, functions and import aliases)."""
        return set(self.values) | set(self.imports)

    @property
    def functions(self) -> dict[str, int]:
        """The live cell-level functions: name -> arity (for `f/N`)."""
        return {
            name: binding.arity
            for name, binding in self.values.items()
            if binding.arity is not None
        }

    # --- paths and reading ---

    def notebook_path(self) -> str | None:
        # EEL_NOTEBOOK has priority over the launcher's explicit configuration;
        # JPY_SESSION_NAME (jupyter_server's undocumented variable) is the fallback.
        env = os.environ.get("EEL_NOTEBOOK")
        if env:
            return env
        if self.notebook:
            return str(self.notebook)
        fallback = os.environ.get("JPY_SESSION_NAME")
        return fallback or None

    def _read_cells(self) -> tuple[Cell, ...]:
        return read_cells(self.notebook_path())

    def _scan(self, source: str) -> DeclarationScan:
        cached = self._scan_cache.get(source)
        if isinstance(cached, DeclarationScan):
            return cached
        if isinstance(cached, EelError):
            raise cached
        try:
            with nesting_limit("cell"):
                scan = scan_declarations(source)
        except EelError as exc:
            self._scan_cache[source] = exc
            raise
        self._scan_cache[source] = scan
        return scan

    def _target_id(self, code: str, cell_id: str | None,
                   save_wait: float = 0.0, on_wait=None) -> str:
        if cell_id is not None:
            return cell_id
        path = self.notebook_path()
        if not path:
            raise EelError("notebook path is not configured")

        deadline = time.monotonic() + save_wait
        notified = False
        did_wait = False
        last_read_error: EelError | None = None
        while True:
            read_failed = False
            try:
                cells = self._read_cells()
                last_read_error = None
            except EelError as exc:
                read_failed = True
                last_read_error = exc
                cells = ()

            if not read_failed:
                matches = [cell for cell in cells if same_code(cell.source, code)]
                if len(matches) > 1:
                    raise EelError(
                        f"cannot identify the executed cell: {_cell_list(matches)} have the "
                        "same source"
                    )
                if len(matches) == 1:
                    target = matches[0]
                    if not target.id:
                        raise EelError(
                            f"executed cell (code cell {target.ordinal}) has no id"
                        )
                    return target.id

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            if on_wait is not None and not notified:
                on_wait(remaining)
                notified = True
            did_wait = True
            time.sleep(min(0.2, remaining))

        waited = (
            f" after waiting {_format_wait_seconds(save_wait)} s for the notebook to be saved"
            if did_wait and save_wait > 0 else ""
        )
        if last_read_error is not None:
            reason = (
                "cannot read the saved notebook "
                f"({last_read_error.message})"
            )
        else:
            reason = "no code cell has the executed source"
        raise EelError(
            f"cannot identify the executed cell: {reason}{waited}; "
            "pass the cell id or save the notebook"
        )

    # --- the checks before an execution ---

    def _owner_text(self, origin: str) -> str:
        return f"cell {self.numbers.get(origin, 0)} (id {origin})"

    def _owned_live_names(self, target: str) -> set[str]:
        return {
            name for name, binding in self.values.items() if binding.origin == target
        } | {
            name for name, binding in self.imports.items() if binding.origin == target
        }

    def _taken_name_conflict(self, name: str, origin: str) -> str:
        """The message for a name of another cell that the target wants to declare."""
        owner = self._owner_text(origin)
        return (
            f"name {name!r} is already defined in {owner}; "
            "change it in that cell or use another name"
        )

    def prepare(self, code: str, cell_id: str | None,
                execution_count: int, *, save_wait: float = 0.0,
                on_wait=None) -> PreparedCell:
        target = self._target_id(code, cell_id, save_wait, on_wait)
        self.numbers[target] = execution_count
        scan = self._scan(code)
        conflicts: list[str] = []
        for name in sorted(scan.names):
            binding = self.values.get(name) or self.imports.get(name)
            if binding is not None and binding.origin != target:
                conflicts.append(self._taken_name_conflict(name, binding.origin))
        if conflicts:
            raise EelError("; ".join(conflicts))
        old_values = {
            name for name, binding in self.values.items() if binding.origin == target
        }
        new_values = scan.names - scan.imports
        removals = sorted(name for name in old_values if name not in new_values)
        return PreparedCell(target, code, scan, removals, execution_count)

    # --- compilation and commit ---

    def compile(self, prepared: PreparedCell) -> CompiledCell:
        target = prepared.target
        live_values = {
            name: binding for name, binding in self.values.items()
            if binding.origin != target
        }
        live_imports = {
            name: binding.entry for name, binding in self.imports.items()
            if binding.origin != target and binding.entry is not None
        }
        return compile_cell_language(
            prepared.source, prepared.declarations, live_values, live_imports,
            result_history=self.result_history,
            save_result_count=prepared.execution_count,
            capture_inputs=True,
        )


    def compile_service(self, code: str) -> CompiledCell:
        """Language pass for `silent=True` without `cellId`: no ownership (`prepare`) check,
        no model mutation (except the read-only `_scan_cache`), `declarations` from this code."""
        scan = self._scan(code)
        live_values = dict(self.values)
        live_imports = {
            name: binding.entry
            for name, binding in self.imports.items()
            if binding.entry is not None
        }
        return compile_cell_language(
            code, scan.names, live_values, live_imports,
            result_history=self.result_history,
        )

    def commit(self, prepared: PreparedCell, compiled: CompiledCell) -> None:
        origin = prepared.target
        for name, binding in list(self.values.items()):
            if binding.origin == origin:
                del self.values[name]
        for name, binding in list(self.imports.items()):
            if binding.origin == origin:
                del self.imports[name]
        for name in compiled.declarations:
            own_import = compiled.imports.get(name)
            if own_import is not None:
                self.imports[name] = RuntimeBinding(origin, entry=own_import)
            else:
                self.values[name] = RuntimeBinding(
                    origin, arity=compiled.fun_arities.get(name)
                )
        self.last = origin
        count = prepared.execution_count
        if count in self.result_history:
            self.result_history.remove(count)
        self.result_history.append(count)
        self.input_snapshots[origin] = InputSnapshot(
            source=prepared.source,
            execution_count=prepared.execution_count,
            input_names=compiled.input_names,
            declarations=frozenset(prepared.declarations),
            imports={
                name: b.entry
                for name, b in self.imports.items()
                if b.origin != origin and b.entry is not None
            },
        )


# ---- compiling one cell against the live runtime -----------------------------------


def _result_param_name(count: int) -> str:
    return f"{_RESULT_PARAM_PREFIX}{count}"


def _result_binding_atom(count: int):
    # `variable_name` is the identity on `_eel_result_<n>`: the Erlang variable atom in
    # the cell's clause is also the key of the result binding in the REPL `Bindings`.
    return variable_name(_result_param_name(count))


def _is_reserved_result_binding(name: str) -> bool:
    return (
        name == "__"
        or _RESULT_COUNT_NAME.fullmatch(name) is not None
        or name.startswith(_RESULT_PARAM_PREFIX)
    )


def _target_name_nodes(target: ast.AST) -> list[ast.Name]:
    if isinstance(target, ast.Name):
        return [target]
    names: list[ast.Name] = []
    for child in ast.iter_child_nodes(target):
        names.extend(_target_name_nodes(child))
    return names


def _check_result_names_unbound(tree: ast.Module) -> None:
    target_nodes: set[int] = set()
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
                target_nodes.add(id(name_node))

    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            if node.id.startswith(_RESULT_PARAM_PREFIX):
                raise EelError(
                    f"name {node.id!r} is reserved by the compiler", node.lineno
                )
            if id(node) in target_nodes and _is_reserved_result_binding(node.id):
                raise EelError(
                    f"name {node.id!r} is reserved for cell results", node.lineno
                )
        elif isinstance(node, ast.arg) and _is_reserved_result_binding(node.arg):
            raise EelError(
                f"name {node.arg!r} is reserved for cell results", node.lineno
            )
        elif isinstance(node, ast.ExceptHandler) and node.name and (
            _is_reserved_result_binding(node.name)
        ):
            raise EelError(
                f"name {node.name!r} is reserved for cell results", node.lineno
            )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
            _is_reserved_result_binding(node.name)
        ):
            raise EelError(
                f"name {node.name!r} is reserved for cell results", node.lineno
            )
        elif isinstance(node, ast.alias):
            local = node.asname or node.name.split(".")[0]
            if _is_reserved_result_binding(local):
                raise EelError(
                    f"name {local!r} is reserved for cell results",
                    getattr(node, "lineno", None) or 1,
                )


class _CellResultRewriter(ast.NodeTransformer):
    """Read-position `_`, `__` and `_<n>` become reads of the extra input parameters."""

    def __init__(self, result_history):
        self.history = list(result_history)
        self.counts = set(self.history)
        self.used_params: set[str] = set()

    # `parse_cell` rewrites `=` via a call and turns it back into `ast.Assign`, leaving
    # target `Name` nodes with `Load` context: never visit assignment targets here.
    def visit_Assign(self, node: ast.Assign):
        node.value = self.visit(node.value)
        return node

    def visit_AnnAssign(self, node: ast.AnnAssign):
        if node.value is not None:
            node.value = self.visit(node.value)
        return node

    def visit_NamedExpr(self, node: ast.NamedExpr):
        node.value = self.visit(node.value)
        return node

    def visit_comprehension(self, node: ast.comprehension):
        node.iter = self.visit(node.iter)
        node.ifs = [self.visit(test) for test in node.ifs]
        return node

    def visit_Name(self, node: ast.Name):
        if not isinstance(node.ctx, ast.Load) or not _is_result_ref_name(node.id):
            return node
        line = node.lineno
        if node.id == "_":
            if not self.history:
                raise EelError(
                    "cannot read '_' — no cell has been executed successfully yet", line
                )
            count = self.history[-1]
        elif node.id == "__":
            if len(self.history) < 2:
                raise EelError(
                    "cannot read '__' — fewer than two cells have been executed "
                    "successfully yet", line,
                )
            count = self.history[-2]
        else:
            count = int(node.id[1:])
            if count not in self.counts:
                raise EelError(
                    f"cannot read {node.id!r} — no result for cell {count} "
                    "(no successful execution with that number)", line,
                )
        param = _result_param_name(count)
        self.used_params.add(param)
        return ast.copy_location(ast.Name(id=param, ctx=ast.Load()), node)


def _rewrite_cell_results(tree: ast.Module, result_history) -> frozenset[str]:
    _check_result_names_unbound(tree)
    rewriter = _CellResultRewriter(result_history)
    rewriter.visit(tree)
    return frozenset(rewriter.used_params)


def compile_cell(
    source: str,
    declarations: frozenset[str],
    live_values: dict[str, RuntimeBinding],
    live_imports: dict[str, Import],
) -> CompiledCell:
    """Compatibility name for the cell language pass (`compile_cell_language`)."""
    return compile_cell_language(source, declarations, live_values, live_imports)


def compile_cell_language(
    source: str,
    declarations: frozenset[str],
    live_values: dict[str, RuntimeBinding],
    live_imports: dict[str, Import],
    *,
    result_history=(),
    save_result_count: int | None = None,
    capture_inputs: bool = False,
) -> CompiledCell:
    """Language pass of a cell without notebook ownership (`prepare`) and without running.

    Used by `NotebookSession.compile`, `compile_service`, conformance and example tests.
    Empty / import-only cells get body `[Pass()]` and `only_definitions=True`, so `Runner`
    always executes one `Forms` call and commits removals atomically in the REPL.
    """
    with nesting_limit("1"):
        tree, chars = parse_cell(source)
    extra_inputs = _rewrite_cell_results(tree, result_history)
    own_imports = frontend._collect_imports(tree)
    remaining = [
        node for node in tree.body
        if not isinstance(node, (ast.Import, ast.ImportFrom))
    ]
    only_definitions = not remaining or all(
        isinstance(node, ast.FunctionDef) for node in remaining
    )
    body_nodes = remaining if remaining else [ast.Pass(lineno=1, col_offset=0)]
    value_names = sorted(
        name for name in declarations if name not in own_imports
    )
    save_result = (
        _result_binding_atom(save_result_count)
        if save_result_count is not None else None
    )
    return _compile_nodes(
        tree, chars, body_nodes, declarations, own_imports,
        live_values, live_imports, value_names, only_definitions,
        extra_inputs=extra_inputs, save_result=save_result,
        capture_inputs=capture_inputs,
    )


def compile_expression(
    expr_str: str,
    live_values: dict[str, RuntimeBinding],
    live_imports: dict[str, Import],
    *,
    result_history=(),
) -> list:
    """Compile one `user_expressions` entry to cell `forms` with `value_names = []`.

    Wrapped in parentheses on separate lines and parsed by `parse_cell` (eel rewrites
    included; `compile()` is never called).  Only a single expression is accepted.
    """
    if not isinstance(expr_str, str):
        raise EelError("user expression must be a string", 1)
    wrapped = "(\n" + expr_str + "\n)\n"
    with nesting_limit("1"):
        tree, chars = parse_cell(wrapped)
    extra_inputs = _rewrite_cell_results(tree, result_history)
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.Expr):
        raise EelError("user expression must be a single expression", 1)
    body_nodes = [tree.body[0]]
    return _compile_nodes(
        tree, chars, body_nodes, frozenset(), {},
        live_values, live_imports, [], False,
        extra_inputs=extra_inputs,
    ).forms


def _compile_nodes(
    tree: ast.Module,
    chars,
    body_nodes: list,
    declarations: frozenset[str],
    own_imports: dict[str, Import],
    live_values: dict[str, RuntimeBinding],
    live_imports: dict[str, Import],
    value_names: list[str],
    only_definitions: bool,
    *,
    extra_inputs: frozenset[str] = frozenset(),
    save_result=None,
    capture_inputs: bool = False,
) -> CompiledCell:
    input_values = {
        name: binding for name, binding in live_values.items()
        if name not in declarations
    }
    input_imports = {
        name: entry for name, entry in live_imports.items()
        if name not in declarations
    }

    defs: dict[str, tuple[int, int]] = {}
    for name, line, _arity, top_level in cell_defs(body_nodes):
        if name in defs:
            raise EelError(f"name {name!r} is already defined in this cell", line)
        if (name in input_values or name in input_imports) and not top_level:
            raise EelError(
                f"name {name!r} is already defined — only a top-level def can replace it",
                line,
            )
        defs[name] = (line, _arity)

    mentioned = mentioned_names(body_nodes)
    param_names = {name for name in input_values if name in mentioned}
    param_names.update(name for name in extra_inputs if name in mentioned)
    params = sorted(param_names)
    fn = synthetic_function(body_nodes, params)

    imports = dict(input_imports)
    imports.update(own_imports)
    module = frontend.ParsedModule(
        atom="cell",
        canonical="Cell",
        path="cell",
        abs_path="cell",
        tree=tree,
        imports=imports,
        functions=[fn],
        chars=chars,
    )
    module.cell_functions = {
        name: binding.arity for name, binding in input_values.items()
        if binding.arity is not None
    }
    module.cell_declarations = set(declarations)

    checks.check(module)
    analyzer = analysis.Analyzer(module)
    analyzer.run()
    scope = analyzer.last_scope
    bound = set(scope.bound) if scope is not None else set()
    fun_arities = {
        name: arity for name, arity in (scope.fun_arities.items() if scope else [])
        if name in declarations and name not in own_imports
    }
    for name in value_names:
        if name not in bound:
            raise CompilerBug(
                f"declaration {name!r} is not bound after analysis"
            )

    hint_input_names = (
        sorted(name for name in params if name in input_values)
        if capture_inputs else None
    )
    return CompiledCell(
        cell_form(
            body_nodes, fn, module, params, value_names, save_result=save_result,
            input_hint_names=hint_input_names,
        ),
        only_definitions, declarations, own_imports, fun_arities,
        input_names=frozenset(hint_input_names or ()),
    )
