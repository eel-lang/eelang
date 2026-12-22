"""Frontend: rewrite → ast.parse → a parsed module.

The stock ``ast.parse`` from CPython >= 3.11; ``compile()`` is not called, so Python's
checks do not get in the way of eel's semantics.

The rules this file owns:

- a capitalized name is an **atom literal** — ``Ok`` → the atom ``ok``, ``MyError`` →
  ``my_error``, ``MY_CONST`` → ``my_const``, ``HTTPServer`` → ``http_server``;
- module names are canonical CapWords (``HttpServer``), file names lowercase snake_case;
- the only eel rewrite outside Python's grammar is the dictionary target in ``=``
  (``{"k": x} = d`` → ``__eel_match__({"k": x}, d)``), the atom key of a ``case`` mapping
  (``{Ok: x}`` → ``{__eel_key__.Ok: x}``) and the expression inside ``case Timeout(expr):``;
- ``match/case`` patterns are read from the Python AST; dictionary targets are recovered
  from the marker call;
- top-level is only ``def`` and ``from Module import function``.
"""

from __future__ import annotations

import ast
import dataclasses
import io
import pathlib
import re
import tokenize

from .errors import EelError

#: The type patterns: `list()` … — a type check that binds nothing.
TYPE_CHECKERS = ("int", "float", "bool", "str", "list", "tuple", "dict")

_EXCEPT_HINT = (
    "except expects an error kind atom (e.g. Badarith, Error) "
    "or a tuple of error kinds"
)

#: The error-kind atoms that can be named in an ``except`` selector.  The
#: runtime raises these directly or as the first element of a reason tuple;
#: ``Error`` is handled separately as the catch-all selector.
ERROR_KINDS = frozenset({
    "badarg", "badarith", "badmatch", "function_clause", "undef", "badfun",
    "badmap", "badkey", "badrecord", "badbool", "system_limit", "noproc",
    "timeout", "case_clause", "if_clause", "try_clause",
    "bad_argument", "bad_receiver", "bad_compare", "bad_generator", "bad_index",
    "not_found", "application_error", "link_server_down", "link_server_timeout",
    "link_server_start_failed",
})

#: The pattern-assignment marker: `{"k": x} = expr` is rewritten into
#: `__eel_match__({"k": x}, expr)`, because CPython rejects a dict literal as a target.
MATCH_MARKER = "__eel_match__"

#: The atom-key marker in a `case` mapping: `case {Ok: x}:` is rewritten into
#: `case {__eel_key__.Ok: x}:` because CPython rejects a bare capitalized key.
ATOM_KEY_MARKER = "__eel_key__"

TIMEOUT_ONLY = "Timeout is only allowed inside `match receive():`"

#: Built-in functions: available until the user defines the name themselves.
BUILTINS = frozenset({
    "print", "repr", "zip", "enumerate", "range", "len", "map", "reduce",
    "send", "self", "spawn", "spawn_link", "spawn_monitor", "whereis", "exit",
    "sleep", "app", "apps",
})

#: Names reserved by the compiler in every role.
RESERVED_NAMES = frozenset({
    "receive", "Timeout", "eel_rt", "eel_on_load", MATCH_MARKER, ATOM_KEY_MARKER,
})

#: Names that cannot be a variable / parameter / import alias / function.
RESERVED_BINDINGS = frozenset({
    "receive", "eel_rt", MATCH_MARKER, ATOM_KEY_MARKER,
})

_KEPT = frozenset({"True", "False", "None"})
_SNAKE_PART = re.compile(r"^[a-z][a-z0-9]*$")
_CAP_WORD = r"[A-Z][a-z0-9]*"
_CANONICAL = re.compile(rf"^(?:{_CAP_WORD})+$")

#: Module atoms that cannot be referenced or defined (the language reserves them).
RESERVED_MODULE_ATOMS = frozenset({"eel_rt", "receive", "timeout"})


def snake_case(name: str) -> str:
    """An atom's name from its capitalized spelling.

    A word boundary is a lowercase letter or a digit followed by an uppercase one, or the
    last capital of a run followed by a lowercase one (``MyError`` → ``my_error``,
    ``HTTPServer`` → ``http_server``, ``IOError`` → ``io_error``). Underscores are kept as
    written: ``MY_CONST`` → ``my_const``.
    """
    first = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    second = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", first)
    return re.sub(r"_+", "_", second).lower()


def canonical_module_from_snake(stem: str) -> str:
    """``http_server`` → ``HttpServer``; ``a1`` → ``A1``."""
    return "".join(part[0].upper() + part[1:] for part in stem.split("_"))


def validate_snake_filename(stem: str, line: int | None = None) -> None:
    if not stem:
        raise EelError("a module file name is empty", line)
    for part in stem.split("_"):
        if not _SNAKE_PART.match(part):
            raise EelError(
                f"invalid module file name {stem!r}: parts between '_' must start with "
                "a lowercase letter and contain only lowercase letters and digits",
                line,
            )


def is_canonical_module(name: str) -> bool:
    # CapWords must survive the round trip through the snake_case atom: HTTPServer
    # would otherwise parse as H, T, T, P, Server; its canonical spelling is HttpServer.
    if not _CANONICAL.match(name):
        return False
    return canonical_module_from_snake(snake_case(name)) == name


def canonical_suggestion(name: str) -> str:
    snake = snake_case(name)
    parts = [p for p in snake.split("_") if p]
    return "".join(p[0].upper() + p[1:] for p in parts) or name


def validate_module_name(name: str, line: int, *, allow_atom: bool = False) -> str:
    """Validate a module name and return its Erlang atom.

    Module names are written in canonical CapWords.  For the compiler API a lowercase
    snake_case atom is accepted as an internal spelling too (``allow_atom``)."""
    if name in RESERVED_MODULE_ATOMS or name in RESERVED_NAMES:
        if name == "Timeout" or snake_case(name) == "timeout":
            raise EelError(f"module name {name!r} is reserved", line)
        raise EelError(f"module name {name!r} is reserved", line)
    if allow_atom and all(_SNAKE_PART.match(p) for p in name.split("_")):
        atom = name
        canonical = canonical_module_from_snake(name)
        if not is_canonical_module(canonical):
            raise EelError(
                f"invalid module name {name!r} — use the canonical spelling "
                f"{canonical_suggestion(name)!r}",
                line,
            )
        if atom in RESERVED_MODULE_ATOMS:
            raise EelError(f"module name {name!r} is reserved", line)
        return atom
    if is_canonical_module(name):
        atom = snake_case(name)
        if atom in RESERVED_MODULE_ATOMS or name in RESERVED_NAMES:
            raise EelError(f"module name {name!r} is reserved", line)
        return atom
    raise EelError(
        f"invalid module name {name!r} — a module name is CapWords like "
        f"{canonical_suggestion(name)!r}",
        line,
    )


def module_from_file(path: str | pathlib.Path) -> tuple[str, str]:
    """``src/http_server.eel`` → (canonical ``HttpServer``, atom ``http_server``)."""
    stem = pathlib.Path(path).stem
    validate_snake_filename(stem)
    canonical = canonical_module_from_snake(stem)
    if not is_canonical_module(canonical):
        raise EelError(
            f"invalid module file name {stem!r} — its module name is "
            f"{canonical_suggestion(stem)!r}, which is not canonical CapWords",
            1,
        )
    if stem in RESERVED_MODULE_ATOMS:
        raise EelError(f"module name {stem!r} is reserved", 1)
    return canonical, stem


@dataclasses.dataclass(frozen=True)
class Import:
    """``from Module import function as alias`` — a compile-time alias."""

    module: str
    function: str
    alias: str


@dataclasses.dataclass
class ParsedModule:
    """What the frontend hands to checks, analysis and the emitter."""

    atom: str
    canonical: str
    path: str
    abs_path: str
    tree: ast.Module
    imports: dict
    functions: list
    chars: "_SourceChars"


class _SourceChars:
    """The source character at a node's position: the bracket of a match sequence.

    The AST position (``col_offset``) is a UTF-8 byte offset, so the index is taken by bytes.
    """

    def __init__(self, source: str):
        self.lines = source.splitlines(keepends=True)

    def get(self, pos, default=None):
        row, col = pos
        if not 0 < row <= len(self.lines):
            return default
        line = self.lines[row - 1].encode("utf-8")
        return chr(line[col]) if 0 <= col < len(line) else default


def pattern_bracket(node: ast.AST, chars: _SourceChars) -> str:
    """``[`` for a list pattern, ``(`` for a tuple pattern."""
    return "[" if chars.get((node.lineno, node.col_offset), "(") == "[" else "("


def parse_module(
    source: str, path: str, name: str | None = None, abs_path: str | None = None
) -> ParsedModule:
    """Parse a source string into a :class:`ParsedModule`.

    ``name`` is the module name: canonical CapWords (``HttpServer``) or, for the compiler
    API, its lowercase snake_case atom.  Without it the name comes from the file stem.
    """
    if name is None:
        canonical, atom = module_from_file(path)
    else:
        # The compiler API has always passed the Erlang module atom; accept both forms.
        if is_canonical_module(name):
            canonical = name
            atom = validate_module_name(name, 1)
        else:
            canonical = canonical_module_from_snake(name) if all(
                _SNAKE_PART.match(p) for p in name.split("_")
            ) else ""
            if canonical and is_canonical_module(canonical):
                atom = validate_module_name(name, 1, allow_atom=True)
            else:
                # A non-canonical spelling such as HTTPServer gets the helpful hint.
                raise EelError(
                    f"invalid module name {name!r} — a module name is CapWords like "
                    f"{canonical_suggestion(name)!r}",
                    1,
                )
        if atom in RESERVED_MODULE_ATOMS:
            raise EelError(f"module name {name!r} is reserved", 1)

    abs_path = str(pathlib.Path(abs_path or path).resolve())

    _check_reserved_markers(source)
    source, timeouts = rewrite_timeout_expressions(source, path)
    source = rewrite_pattern_assignments(source)
    source = rewrite_positive_pattern_numbers(source)
    source = rewrite_case_atom_keys(source)
    chars = _SourceChars(source)
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise EelError(exc.msg, exc.lineno or 1) from exc

    tree = _MarkerToAssign().visit(tree)
    ast.fix_missing_locations(tree)
    _attach_timeout_exprs(tree, timeouts)

    imports = _collect_imports(tree)
    functions: list = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            functions.append(node)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            continue  # imports only resolve names
        elif isinstance(node, ast.ClassDef):
            raise EelError("classes are not supported — eel has no types", node.lineno)
        elif isinstance(node, ast.AsyncFunctionDef):
            raise EelError("async functions are not supported", node.lineno)
        else:
            raise EelError(
                "only def and from … import are allowed at the top level", node.lineno
            )

    return ParsedModule(
        atom=atom,
        canonical=canonical,
        path=path,
        abs_path=abs_path,
        tree=tree,
        imports=imports,
        functions=functions,
        chars=chars,
    )


# --- reserved names in the source ---


def _check_reserved_markers(source: str) -> None:
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError):
        return
    for tok in tokens:
        if tok.type == tokenize.NAME and tok.string in (MATCH_MARKER, ATOM_KEY_MARKER):
            raise EelError(
                f"name {tok.string!r} is reserved by the compiler", tok.start[0]
            )


# --- token helpers ---


def _line_offsets(source: str) -> list:
    lines = source.splitlines(keepends=True)
    starts, acc = [], 0
    for line in lines:
        starts.append(acc)
        acc += len(line)
    return starts


def _offset(starts: list, source: str, pos) -> int:
    row, col = pos
    return (starts[row - 1] if 0 < row <= len(starts) else len(source)) + col


_IGNORED = {
    tokenize.NL, tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT, tokenize.ENCODING,
}


def _logical_segments(tokens: list) -> list:
    """Token slices per logical line, split further on top-level ``;``."""
    segments, current, depth = [], [], 0
    for i, tok in enumerate(tokens):
        if tok.type in _IGNORED:
            continue
        if tok.type == tokenize.NEWLINE:
            if current:
                segments.append(current)
            current, depth = [], 0
            continue
        if tok.type == tokenize.OP:
            if tok.string in ("(", "[", "{"):
                depth += 1
            elif tok.string in (")", "]", "}"):
                depth = max(0, depth - 1)
            elif tok.string == ";" and depth == 0:
                if current:
                    segments.append(current)
                current = []
                continue
        current.append(tok)
    if current:
        segments.append(current)
    return segments


def _pattern_region(sig: list) -> tuple[int, int]:
    """For a ``case`` statement's significant tokens: the pattern token range.

    The tokens before ``sig[0]`` are not included; ``sig[0]`` is ``case``.  Returns
    ``(start, end)`` indices into ``sig``, where ``end`` is exclusive."""
    depth = 0
    for i in range(1, len(sig)):
        tok = sig[i]
        if tok.type == tokenize.OP:
            if tok.string in ("(", "[", "{"):
                depth += 1
            elif tok.string in (")", "]", "}"):
                depth = max(0, depth - 1)
            elif depth == 0 and tok.string == ":":
                return 1, i
        elif depth == 0 and tok.type == tokenize.NAME and tok.string == "if":
            return 1, i
    return 1, len(sig)


# --- rewrite: Timeout(expr) in a case pattern ---


def rewrite_timeout_expressions(source: str, path: str = "<source>") -> tuple[str, dict]:
    """Replace the expression inside ``case Timeout(expr):`` by a placeholder name and
    parse the expression separately.  Returns the rewritten source and
    ``{placeholder: ast.expr}``.

    The placeholder keeps the line count of the replaced text, so every later form and
    diagnostic keeps its original line."""
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError):
        return source, {}
    starts = _line_offsets(source)
    used = {t.string for t in tokens if t.type == tokenize.NAME}
    timeouts: dict = {}
    edits = []
    counter = 0

    for sig in _logical_segments(tokens):
        if len(sig) < 2 or not (
            sig[0].type == tokenize.NAME and sig[0].string == "case"
        ):
            continue
        start, end = _pattern_region(sig)
        i = start
        while i < end:
            tok = sig[i]
            if not (
                tok.type == tokenize.NAME
                and tok.string == "Timeout"
                and i + 1 < end
                and sig[i + 1].type == tokenize.OP
                and sig[i + 1].string == "("
            ):
                i += 1
                continue
            open_idx = i + 1
            depth = 0
            close_idx = None
            for k in range(open_idx, end):
                t = sig[k]
                if t.type == tokenize.OP and t.string == "(":
                    depth += 1
                elif t.type == tokenize.OP and t.string == ")":
                    depth -= 1
                    if depth == 0:
                        close_idx = k
                        break
            if close_idx is None:
                i += 1
                continue
            inner_start = _offset(starts, source, sig[open_idx].end)
            inner_end = _offset(starts, source, sig[close_idx].start)
            inner = source[inner_start:inner_end]
            expr = _parse_timeout_expression(inner, tok.start[0], path)
            counter += 1
            placeholder = f"__eel_timeout_{counter}"
            while placeholder in used:
                counter += 1
                placeholder = f"__eel_timeout_{counter}"
            used.add(placeholder)
            timeouts[placeholder] = expr
            replacement = placeholder + ("\n" * inner.count("\n"))
            edits.append((inner_start, inner_end, replacement))
            i = close_idx + 1

    for begin, finish, replacement in sorted(edits, reverse=True):
        source = source[:begin] + replacement + source[finish:]
    return source, timeouts


def _parse_timeout_expression(inner: str, base_line: int, path: str) -> ast.expr:
    fake = "f(" + inner + ")"
    try:
        tree = ast.parse(fake, filename=path, mode="eval")
    except SyntaxError as exc:
        line = base_line + (exc.lineno or 1) - 1
        raise EelError(f"invalid Timeout expression: {exc.msg}", line) from exc
    call = tree.body
    if not isinstance(call, ast.Call):
        raise EelError("Timeout expects a value in milliseconds", base_line)
    if call.keywords:
        raise EelError("Timeout takes no keyword arguments", base_line)
    if len(call.args) != 1 or isinstance(call.args[0], ast.Starred):
        raise EelError(
            "Timeout takes exactly one positional argument (milliseconds)", base_line
        )
    expr = call.args[0]
    ast.increment_lineno(expr, base_line - 1)
    return expr


def _attach_timeout_exprs(tree: ast.Module, timeouts: dict) -> None:
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.MatchClass)
            and isinstance(node.cls, ast.Name)
            and node.cls.id == "Timeout"
        ):
            if (
                len(node.patterns) == 1
                and isinstance(node.patterns[0], ast.MatchAs)
                and node.patterns[0].pattern is None
                and node.patterns[0].name in timeouts
            ):
                node._eel_timeout_expr = timeouts[node.patterns[0].name]


# --- rewrite: dictionary target in `=` ---


def rewrite_dict_targets(source: str) -> str:
    """``{"key": x} = expr`` → ``__eel_match__({"key": x}, expr)``.

    CPython rejects a dict literal as an assignment target, so a statement whose target
    side contains ``{`` is rewritten into a marker call.  The newlines inside the braces
    stay, so the line count is preserved.
    """
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError):
        return source
    starts = _line_offsets(source)
    edits = []

    for sig in _logical_segments(tokens):
        if not sig:
            continue
        depth = 0
        eq_idx = None
        last_colon = None
        for idx, tok in enumerate(sig):
            if tok.type == tokenize.OP:
                if tok.string in ("(", "[", "{"):
                    depth += 1
                elif tok.string in (")", "]", "}"):
                    depth = max(0, depth - 1)
                elif depth == 0 and tok.string == ":":
                    last_colon = idx
                elif depth == 0 and tok.string == "=":
                    eq_idx = idx
                    break
        if eq_idx is None:
            continue
        target_start = last_colon + 1 if last_colon is not None else 0
        if target_start >= eq_idx:
            continue
        if not any(
            t.type == tokenize.OP and t.string == "{"
            for t in sig[target_start:eq_idx]
        ):
            continue
        start_off = _offset(starts, source, sig[target_start].start)
        end_off = _offset(starts, source, sig[-1].end)
        eq_off = _offset(starts, source, sig[eq_idx].start)
        lhs = source[start_off:eq_off].rstrip()
        rhs = source[eq_off + 1:end_off].strip()
        edits.append((start_off, end_off, f"{MATCH_MARKER}({lhs}, {rhs})"))

    for start_off, end_off, replacement in sorted(edits, reverse=True):
        source = source[:start_off] + replacement + source[end_off:]
    return source


_SUITE_KEYWORDS = frozenset({
    "if", "elif", "else", "def", "class", "while", "for", "try", "except",
    "finally", "with", "case", "match",
})


def rewrite_pattern_assignments(source: str) -> str:
    """Rewrite every simple assignment statement into ``__eel_match__(Target, Expr)``.

    ``{"k": x} = expr`` is only the best-known case: Python also rejects a literal,
    ``True``/``None`` or a signed number on the left of ``=``, while eel's ``=`` is a
    pattern match (``1 = x`` matches the value of ``x``).  Chained assignments and
    annotated assignments are left for the parser/analysis to reject or accept as
    specified."""
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError):
        return source
    starts = _line_offsets(source)
    edits = []

    for sig in _logical_segments(tokens):
        if not sig:
            continue
        depth = 0
        eq_indices = []
        colon_indices = []
        for idx, tok in enumerate(sig):
            if tok.type == tokenize.OP:
                if tok.string in ("(", "[", "{"):
                    depth += 1
                elif tok.string in (")", "]", "}"):
                    depth = max(0, depth - 1)
                elif depth == 0 and tok.string == ":":
                    colon_indices.append(idx)
                elif depth == 0 and tok.string == "=":
                    eq_indices.append(idx)
        if len(eq_indices) != 1:
            continue
        eq_idx = eq_indices[0]
        target_start = 0
        colons_before = [c for c in colon_indices if c < eq_idx]
        if colons_before:
            first_name = sig[0].string if sig[0].type == tokenize.NAME else ""
            if first_name not in _SUITE_KEYWORDS:
                continue  # an annotated assignment: x: int = 1
            suite_colon = colons_before[0]
            if any(c > suite_colon for c in colons_before):
                continue  # an annotated assignment inside an inline suite
            target_start = suite_colon + 1
        if target_start >= eq_idx:
            continue
        start_off = _offset(starts, source, sig[target_start].start)
        end_off = _offset(starts, source, sig[-1].end)
        eq_off = _offset(starts, source, sig[eq_idx].start)
        lhs = source[start_off:eq_off].rstrip()
        rhs = source[eq_off + 1:end_off].strip()
        if not lhs or not rhs:
            continue  # a malformed assignment must stay a syntax error
        # Parenthesise both sides: a tuple/list target or a tuple RHS has a top-level
        # comma that would otherwise split the marker call's arguments.
        edits.append((start_off, end_off, f"{MATCH_MARKER}(({lhs}), ({rhs}))"))

    for start_off, end_off, replacement in sorted(edits, reverse=True):
        source = source[:start_off] + replacement + source[end_off:]
    return source


# --- rewrite: atom keys in case mappings ---


def rewrite_case_atom_keys(source: str) -> str:
    """``case {Ok: x}:`` → ``case {__eel_key__.Ok: x}:``.

    A capitalized key of a mapping pattern is an atom — but CPython's parser reads a bare
    capitalized name there as a capture, which a mapping key cannot be, and rejects the
    program with ``invalid syntax``.  The key is rewritten into the dotted value pattern
    ``__eel_key__.Ok`` (which CPython accepts as a value pattern), and the mapping key
    reader turns it back into the atom ``ok``.  Nested mappings rewrite too."""
    if "case" not in source:
        return source
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError):
        return source
    starts = _line_offsets(source)
    edits = []

    for sig in _logical_segments(tokens):
        if not sig or not (sig[0].type == tokenize.NAME and sig[0].string == "case"):
            continue
        start, end = _pattern_region(sig)
        stack: list = []
        for i in range(start, end):
            tok = sig[i]
            if tok.type == tokenize.OP:
                if tok.string in "([{":
                    stack.append(tok.string)
                elif tok.string in ")]}" and stack:
                    stack.pop()
                continue
            if (
                tok.type == tokenize.NAME
                and stack
                and stack[-1] == "{"
                and tok.string[0].isupper()
                and tok.string not in _KEPT
                and i + 1 < end
                and sig[i + 1].type == tokenize.OP
                and sig[i + 1].string == ":"
            ):
                begin = _offset(starts, source, tok.start)
                finish = _offset(starts, source, tok.end)
                edits.append((begin, finish, f"{ATOM_KEY_MARKER}.{tok.string}"))

    for begin, finish, replacement in sorted(edits, reverse=True):
        source = source[:begin] + replacement + source[finish:]
    return source


# --- rewrite: unary plus on a numeric pattern (Python 3.11–3.13) ---


def rewrite_positive_pattern_numbers(source: str) -> str:
    """``case +2:`` → ``case  2:``.

    Eel treats a signed number as one literal in a pattern, but CPython's pattern grammar
    before 3.14 accepts ``-1`` and rejects ``+2``.  The ``+`` is dropped (the parsed
    pattern is the same positive number); the replacement keeps the column."""
    if "case" not in source:
        return source
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError):
        return source
    starts = _line_offsets(source)
    edits = []
    for sig in _logical_segments(tokens):
        if not sig or not (sig[0].type == tokenize.NAME and sig[0].string == "case"):
            continue
        start, end = _pattern_region(sig)
        for i in range(start, end - 1):
            tok = sig[i]
            if (
                tok.type == tokenize.OP
                and tok.string == "+"
                and sig[i + 1].type == tokenize.NUMBER
            ):
                begin = _offset(starts, source, tok.start)
                finish = _offset(starts, source, tok.end)
                edits.append((begin, finish, " "))
    for begin, finish, replacement in sorted(edits, reverse=True):
        source = source[:begin] + replacement + source[finish:]
    return source


# --- marker call → assignment ---


class _MarkerToAssign(ast.NodeTransformer):
    def visit_Expr(self, node: ast.Expr):
        value = node.value
        if (
            isinstance(value, ast.Call)
            and isinstance(value.func, ast.Name)
            and value.func.id == MATCH_MARKER
        ):
            if len(value.args) != 2 or value.keywords:
                raise EelError(
                    f"{MATCH_MARKER!r} is reserved by the compiler", node.lineno
                )
            assign = ast.Assign(targets=[value.args[0]], value=value.args[1], type_comment=None)
            ast.copy_location(assign, node)
            return assign
        return self.generic_visit(node)


# --- imports ---


def _check_function_identifier(name: str, line: int, what: str = "function") -> None:
    if not name:
        raise EelError(f"{what} name is empty", line)
    if name == "_":
        raise EelError(f"{what} name '_' is reserved", line)
    if name[0].isupper():
        raise EelError(
            f"capitalized names are atoms — a {what} name is lowercase", line
        )
    if name in RESERVED_NAMES:
        raise EelError(f"name {name!r} is reserved by the compiler", line)


def _collect_imports(tree: ast.Module) -> dict:
    imports: dict = {}
    for node in tree.body:
        if isinstance(node, ast.Import):
            raise EelError(
                "`import` is not supported — use from Module import function", node.lineno
            )
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.level:
            raise EelError("relative imports are not supported", node.lineno)
        if not node.module:
            raise EelError("import without a module name", node.lineno)
        if "." in node.module:
            raise EelError(
                "hierarchical imports are not supported — modules are flat", node.lineno
            )
        module_atom = validate_module_name(node.module, node.lineno)
        for alias in node.names:
            if alias.name == "*":
                raise EelError("import * is not supported", node.lineno)
            _check_function_identifier(alias.name, node.lineno, "imported function")
            local = alias.asname or alias.name
            if local[0].isupper():
                raise EelError(
                    "capitalized names are atoms — an import alias is lowercase", node.lineno
                )
            if local == "_":
                raise EelError("'_' cannot be an import alias", node.lineno)
            if local in RESERVED_NAMES:
                raise EelError(f"name {local!r} is reserved by the compiler", node.lineno)
            entry = Import(module=module_atom, function=alias.name, alias=local)
            existing = imports.get(local)
            if existing is not None:
                if (
                    existing.module == entry.module
                    and existing.function == entry.function
                    and existing.alias == entry.alias
                ):
                    continue
                raise EelError(
                    f"duplicate import of {local!r} "
                    f"(already from {existing.module} import {existing.function})",
                    node.lineno,
                )
            imports[local] = entry
    return imports


def is_receive_subject(node: ast.AST) -> bool:
    """``receive()`` as a match subject."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "receive"
        and not node.args
        and not node.keywords
    )


def exception_kinds(node: ast.expr | None) -> tuple[str, ...]:
    """The error-kind atoms named by an ``except`` clause.

    Eel has no exception classes: a handler names an error kind (the atom
    ``Badarith`` matches the Erlang reason ``badarith`` or a tuple reason starting
    with it).  A tuple or ``|`` lists alternatives; the atom ``Error`` is the
    catch-all kind.  ``None`` is a bare ``except:``.
    """
    if node is None:
        return ()
    if isinstance(node, ast.Tuple):
        if not node.elts:
            raise EelError(_EXCEPT_HINT, node.lineno)
        kinds: list[str] = []
        for item in node.elts:
            for kind in exception_kinds(item):
                if kind not in kinds:
                    kinds.append(kind)
        return tuple(kinds)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        kinds = []
        for side in (node.left, node.right):
            for kind in exception_kinds(side):
                if kind not in kinds:
                    kinds.append(kind)
        return tuple(kinds)
    if isinstance(node, ast.Name):
        name = node.id
        if name == "Error":
            return ("error",)
        if (
            name[:1].isupper()
            and name not in _KEPT
            and name not in RESERVED_NAMES
        ):
            return (resolve_error_kind(name, getattr(node, "lineno", 1)),)
    raise EelError(_EXCEPT_HINT, getattr(node, "lineno", 1))


def resolve_error_kind(name: str, line: int = 1) -> str:
    """Canonical error-kind atom for a selector name, accepting camel-case aliases."""
    kind = snake_case(name)
    if kind in ERROR_KINDS:
        return kind
    flat = kind.replace("_", "")
    matches = [known for known in ERROR_KINDS if known.replace("_", "") == flat]
    if len(matches) == 1:
        return matches[0]
    known = ", ".join(sorted(ERROR_KINDS))
    raise EelError(
        f"unknown error kind {name!r} (known kinds: {known})", line
    )
