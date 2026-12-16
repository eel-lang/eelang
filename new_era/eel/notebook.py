"""Notebook cells: the saved `.ipynb` is the source of truth.

This module implements the model of `cells-spec.md`:

* a document is the list of code cells of the saved notebook (`id` and source);
* `D(C)` — the names a cell definitely exports on every path — is computed by a
  binding-only pass that does not resolve names or run the language checks, so a
  language error in one cell does not block the others;
* every declaration has exactly one owner among the current cells, and runtime
  bindings (values, function arities, import aliases) carry the `cell_id` they came
  from; a binding is live only while its cell still owns the name (and, for an import
  alias, while the cell still declares it as an import);
* before every execution the runtime is synchronized with the document: names that
  lost their owner (or change between value and import) are removed, and only then is
  the target cell compiled and executed.

The language itself (syntax, values, scopes, branches, functions, imports) is in
`spec.md`; cells only add the ownership and freshness rules on top of it.
"""

from __future__ import annotations

import ast
import contextlib
import json
import os
import pathlib

from . import analysis, checks, frontend
from .cell import cell_defs, cell_form, mentioned_names, parse_cell, synthetic_function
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

    missing = [cell.ordinal for cell in cells if not cell.id]
    duplicates: dict[str, list[int]] = {}
    for cell in cells:
        if cell.id:
            duplicates.setdefault(cell.id, []).append(cell.ordinal)
    duplicate_descriptions = [
        f"duplicate cell id {cell_id!r} in cells {_ordinals(ordinals)}"
        for cell_id, ordinals in duplicates.items()
        if len(ordinals) > 1
    ]
    problems = []
    if missing:
        plural = "cells" if len(missing) > 1 else "cell"
        problems.append(f"code {plural} {_ordinals(missing)} have no id" if len(missing) > 1
                        else f"code cell {missing[0]} has no id")
    problems.extend(duplicate_descriptions)
    if problems:
        raise EelError("invalid notebook: " + "; ".join(problems))
    return tuple(cells)


def _ordinals(ordinals: list[int]) -> str:
    if len(ordinals) <= 1:
        return str(ordinals[0]) if ordinals else ""
    if len(ordinals) == 2:
        return f"{ordinals[0]} and {ordinals[1]}"
    return ", ".join(str(n) for n in ordinals[:-1]) + f" and {ordinals[-1]}"


def _cell_list(cells) -> str:
    parts = [f"cell {cell.ordinal} (id {cell.id})" for cell in cells]
    if len(parts) <= 1:
        return parts[0] if parts else ""
    if len(parts) == 2:
        return f"{parts[0]} and {parts[1]}"
    return ", ".join(parts[:-1]) + ", and " + parts[-1]


# ---- D(C): names definitely exported, bindings only --------------------------------


def _binding_name(name: str | None) -> bool:
    # A capitalized identifier is an atom literal; `_` is the wildcard.
    return bool(name) and name != "_" and not name[0].isupper()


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
        # Expr/Return/Pass bind nothing; constructs outside the language (for, while,
        # class, try, with, assert, ...) contribute no declarations.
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
        # syntax error of the document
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


# ---- document state and runtime state ----------------------------------------------


class Document:
    def __init__(self, cells: tuple[Cell, ...], scans: dict[str, DeclarationScan],
                 owners: dict[str, str]):
        self.cells = cells
        self.scans = scans
        self.owners = owners

    def is_import(self, cell_id: str, name: str) -> bool:
        scan = self.scans.get(cell_id)
        return scan is not None and name in scan.imports

    def cell_by_id(self, cell_id: str) -> Cell | None:
        for cell in self.cells:
            if cell.id == cell_id:
                return cell
        return None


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
    __slots__ = ("declarations", "forms", "fun_arities", "imports", "only_definitions")

    def __init__(self, forms: list, only_definitions: bool, declarations: frozenset[str],
                 imports: dict[str, Import], fun_arities: dict[str, int]):
        self.forms = forms
        self.only_definitions = only_definitions
        self.declarations = declarations
        #: The cell's own top-level imports (alias -> Import).
        self.imports = imports
        self.fun_arities = fun_arities


class PreparedCell:
    __slots__ = ("document", "removals", "target")

    def __init__(self, document: Document, target: Cell, removals: list[str]):
        self.document = document
        self.target = target
        #: Value bindings the synchronization removed; the REPL must drop them too.
        self.removals = removals


class NotebookSession:
    """The document and runtime state of one notebook kernel."""

    def __init__(self, notebook: str | None = None):
        self.notebook = notebook
        #: name -> RuntimeBinding for values and cell-level functions.
        self.values: dict[str, RuntimeBinding] = {}
        #: name -> RuntimeBinding for import aliases.
        self.imports: dict[str, RuntimeBinding] = {}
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

    def _scan(self, cell: Cell) -> DeclarationScan:
        cached = self._scan_cache.get(cell.source)
        if isinstance(cached, DeclarationScan):
            return cached
        if isinstance(cached, EelError):
            raise EelError(
                f"in cell {cell.ordinal} (id {cell.id}): {cached.message}", cached.line
            )
        try:
            with nesting_limit("cell"):
                scan = scan_declarations(cell.source)
        except EelError as exc:
            self._scan_cache[cell.source] = exc
            raise EelError(
                f"in cell {cell.ordinal} (id {cell.id}): {exc.message}", exc.line
            ) from exc
        self._scan_cache[cell.source] = scan
        return scan

    def _document(self) -> Document:
        cells = self._read_cells()
        scans: dict[str, DeclarationScan] = {}
        for cell in cells:
            scans[cell.id] = self._scan(cell)

        by_name: dict[str, list[Cell]] = {}
        for cell in cells:
            for name in scans[cell.id].names:
                by_name.setdefault(name, []).append(cell)
        conflicts = [
            (name, group) for name, group in sorted(by_name.items()) if len(group) > 1
        ]
        if conflicts:
            messages = [
                f"name {name!r} is declared in {_cell_list(group)}"
                for name, group in conflicts
            ]
            raise EelError("; ".join(messages))
        owners = {
            name: group[0].id for name, group in by_name.items()
        }
        return Document(cells, scans, owners)

    # --- the synchronization steps before an execution ---

    def prepare(self, code: str, cell_id: str | None) -> PreparedCell:
        document = self._document()
        target = _identify(document, code, cell_id)
        removals = self._prune(document)
        return PreparedCell(document, target, removals)

    def _prune(self, document: Document) -> list[str]:
        removed_values: list[str] = []
        for name, binding in list(self.values.items()):
            owner = document.owners.get(name)
            if (
                owner is None
                or owner != binding.origin
                or document.is_import(owner, name)
            ):
                del self.values[name]
                removed_values.append(name)
        for name, binding in list(self.imports.items()):
            owner = document.owners.get(name)
            if (
                owner is None
                or owner != binding.origin
                or not document.is_import(owner, name)
            ):
                del self.imports[name]
        return sorted(removed_values)

    # --- compilation and commit ---

    def compile(self, prepared: PreparedCell) -> CompiledCell:
        target = prepared.target
        declarations = prepared.document.scans[target.id].names
        live_values = {
            name: binding for name, binding in self.values.items()
            if name not in declarations
        }
        live_imports = {
            name: binding.entry for name, binding in self.imports.items()
            if name not in declarations and binding.entry is not None
        }
        return compile_cell(
            target.source, declarations, live_values, live_imports
        )

    def commit(self, prepared: PreparedCell, compiled: CompiledCell) -> None:
        origin = prepared.target.id
        for name in compiled.declarations:
            own_import = compiled.imports.get(name)
            if own_import is not None:
                self.values.pop(name, None)
                self.imports[name] = RuntimeBinding(origin, entry=own_import)
            else:
                self.imports.pop(name, None)
                self.values[name] = RuntimeBinding(
                    origin, arity=compiled.fun_arities.get(name)
                )


def _identify(document: Document, code: str, cell_id: str | None) -> Cell:
    # The kernel reads the saved notebook only: an edited or new cell that was not saved
    # yet is the everyday case of both errors (cells-spec.md §1.1).
    save_first = "; save the notebook before running the cell"
    if cell_id is not None:
        target = document.cell_by_id(cell_id)
        if target is None:
            raise EelError(
                f"executed cell is not in the saved notebook (cell id {cell_id!r})"
                + save_first
            )
        if not same_code(target.source, code):
            raise EelError(
                f"executed cell is not in the saved notebook: the saved source of "
                f"cell {target.ordinal} (id {target.id}) does not match the executed code"
                + save_first
            )
        return target
    matches = [cell for cell in document.cells if same_code(cell.source, code)]
    if not matches:
        raise EelError(
            "cannot identify the executed cell: no code cell has the executed source"
            + save_first
        )
    if len(matches) > 1:
        raise EelError(
            f"cannot identify the executed cell: {_cell_list(matches)} have the same source"
        )
    return matches[0]


# ---- compiling one cell against the live runtime -----------------------------------


def compile_cell(
    source: str,
    declarations: frozenset[str],
    live_values: dict[str, RuntimeBinding],
    live_imports: dict[str, Import],
) -> CompiledCell:
    """Compile the target cell.

    Declarations are fresh bindings (no old value is an input); live values the cell
    mentions become parameters; live import aliases and the cell's own imports are
    compile-time aliases.  Names declared here are hidden from the builtin and runtime
    fallbacks in the analyzer, so reading one before binding is a compile error.
    """
    with nesting_limit("1"):
        tree, chars = parse_cell(source)
    own_imports = frontend._collect_imports(tree)
    remaining = [
        node for node in tree.body
        if not isinstance(node, (ast.Import, ast.ImportFrom))
    ]
    if not remaining:
        return CompiledCell([], True, declarations, own_imports, {})

    input_values = {
        name: binding for name, binding in live_values.items()
        if name not in declarations
    }
    input_imports = {
        name: entry for name, entry in live_imports.items()
        if name not in declarations
    }

    defs: dict[str, tuple[int, int]] = {}
    for name, line, _arity, top_level in cell_defs(remaining):
        if name in defs:
            raise EelError(f"name {name!r} is already defined in this cell", line)
        if (name in input_values or name in input_imports) and not top_level:
            raise EelError(
                f"name {name!r} is already defined — only a top-level def can replace it",
                line,
            )
        defs[name] = (line, _arity)

    mentioned = mentioned_names(remaining)
    params = sorted(name for name in input_values if name in mentioned)
    fn = synthetic_function(remaining, params)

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
    # The analyzer resolves live cell-level functions for the explicit `f/N` syntax
    # and refuses to fall back to builtins/runtime for names this cell declares.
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
    value_names = sorted(
        name for name in declarations if name not in own_imports
    )
    for name in value_names:
        if name not in bound:
            raise CompilerBug(
                f"declaration {name!r} is not bound after analysis"
            )

    only_definitions = all(isinstance(node, ast.FunctionDef) for node in remaining)
    return CompiledCell(
        cell_form(remaining, fn, module, params, value_names),
        only_definitions, declarations, own_imports, fun_arities,
    )
