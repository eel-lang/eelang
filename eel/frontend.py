"""Frontend: rewrite → ast.parse → IR.

The stock ``ast.parse`` from CPython 3.15; ``compile()`` is not called, so Python's
checks do not get in the way of eel's semantics (see specs/architecture.md).

The language rules this file owns:

- a capitalized name is an **atom literal** — ``Ok`` → the atom ``ok``, ``MyError`` →
  ``my_error``, ``MY_CONST`` → ``my_const``, ``HTTPServer`` → ``http_server`` — in
  expression and in pattern position alike; quotes never matter: ``'a'`` and ``"a"`` are
  the same string;
- an ``if``/``elif`` chain is one statement with a flat list of branches (a hand-written
  ``else: if …`` is flattened the same way — the semantics are identical);
- a dictionary pattern as an assignment target is not valid Python, so it is rewritten
  into the marker call ``__eel_match__(Target, Expr)`` before parsing; an atom key of a
  ``case`` mapping (``case {Ok: x}:``) is rewritten into ``__eel_key__.Ok`` the same way —
  the two places eel syntax leaves Python;
- list and tuple *match* patterns are told apart by their brackets — the AST does not keep
  them, so the frontend recovers the bracket with the tokenizer;
- ``match x, y:`` matches a pair of values; ``case 1, list():`` uses a type pattern (a
  check, not a binding); ``case Timeout(ms):`` takes any expression;
- ``receive``, ``Timeout``, ``__eel_match__`` and ``__eel_key__`` are reserved; ``return`` only in tail
  position.
"""

from __future__ import annotations

import ast
import io
import re
import tokenize

from . import ir
from .errors import EelError

_BINOP = {
    ast.Add: "Add",
    ast.Sub: "Sub",
    ast.Mult: "Mult",
    ast.Div: "Div",
    ast.FloorDiv: "FloorDiv",
    ast.Mod: "Mod",
    ast.Pow: "Pow",
}
_CMP = {
    ast.Eq: "Eq",
    ast.NotEq: "NotEq",
    ast.Lt: "Lt",
    ast.LtE: "LtE",
    ast.Gt: "Gt",
    ast.GtE: "GtE",
}
_BOOL = {ast.And: "And", ast.Or: "Or"}
_UNARY = {ast.USub: "USub", ast.UAdd: "UAdd", ast.Not: "Not"}

#: The type patterns: `list()` … — a type check that binds nothing.
TYPE_CHECKERS = ("int", "float", "bool", "str", "list", "tuple", "dict")

#: The pattern-assignment marker: `{"k": x} = expr` is rewritten into
#: `__eel_match__({"k": x}, expr)`, because CPython rejects a dict literal as a target.
MATCH_MARKER = "__eel_match__"

#: The atom-key marker in a `case` mapping: `case {Ok: x}:` is rewritten into
#: `case {__eel_key__.Ok: x}:` because CPython rejects a bare capitalized key, and
#: `_mapping_key` reads it back as the atom `ok`.
ATOM_KEY_MARKER = "__eel_key__"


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


def parse_module(source: str, path: str, name: str) -> ir.Module:
    source = rewrite_case_atom_keys(rewrite_dict_targets(source))
    toks = _SourceChars(source)
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        # the error contract: `eel: path:line: text`, never a Python traceback
        raise EelError(f"{path}:{exc.lineno or 0}: {exc.msg}") from exc
    imports = _collect_imports(tree)

    functions = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            functions.append(_function(node, toks))
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            continue  # imports only resolve names
        elif isinstance(node, ast.ClassDef):
            raise EelError(
                f"{path}:{node.lineno}: classes are not supported — eel has no types"
            )
        else:
            raise EelError(
                f"{path}:{node.lineno}: only def/from…import/import are allowed at the top level"
            )
    return ir.Module(name=name, path=path, functions=tuple(functions), imports=imports)


def _collect_imports(tree: ast.Module) -> dict:
    """Imports → {alias: kind}:

    - ``from a.b import f as g`` → ``{g: ('fun', 'a@b', 'f')}`` — a function (all arities);
    - ``import a.b.c as u`` → ``{u: ('mod', 'a@b@c')}`` — a module, calls ``u.f(...)``.

    ``as`` may be omitted; a from-import alias is then the name, a module alias the last
    component of the path.
    """
    imports = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            if node.level != 0:
                raise EelError(f"{node.lineno}: relative imports are not supported")
            if not node.module:
                raise EelError(f"{node.lineno}: import without a module name")
            for alias in node.names:
                if alias.name == "*":
                    raise EelError(f"{node.lineno}: import * is not supported")
                imports[alias.asname or alias.name] = (
                    "fun",
                    node.module.replace(".", "@"),
                    alias.name,
                )
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("."):
                    raise EelError(f"{node.lineno}: relative imports are not supported")
                imports[alias.asname or alias.name.split(".")[-1]] = (
                    "mod",
                    alias.name.replace(".", "@"),
                )
    return imports


def rewrite_dict_targets(source: str) -> str:
    """``{"key": x} = expr`` → ``__eel_match__({"key": x}, expr)``.

    CPython rejects a dict literal as an assignment target, so a statement whose target
    side contains ``{`` is rewritten into a marker call. The newlines inside the braces
    stay, so the line count is preserved.
    """
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError):
        return source

    lines = source.splitlines(keepends=True)
    starts, acc = [], 0
    for line in lines:
        starts.append(acc)
        acc += len(line)

    def offset(pos):
        row, col = pos
        return (starts[row - 1] if 0 < row <= len(starts) else len(source)) + col

    def ranges():
        start = 0
        for i, t in enumerate(tokens):
            if t.type == tokenize.NEWLINE:
                yield start, i
                start = i + 1
        yield start, len(tokens)

    edits = []
    for beg, end in ranges():
        stmt = [t for t in tokens[beg:end] if t.type not in (
            tokenize.NL, tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT)]
        if len(stmt) < 3:
            continue
        depth, eq, seen_brace = 0, None, False
        for t in stmt:
            if t.type != tokenize.OP:
                continue
            if t.string in "([{":
                depth += 1
                seen_brace = seen_brace or t.string == "{"
            elif t.string in ")]}":
                depth -= 1
            elif t.string == "=" and depth == 0:
                eq = t
                break
        if eq is None or not seen_brace:
            continue
        start_off = offset(stmt[0].start)
        end_off = offset(stmt[-1].end)
        eq_off = offset(eq.start)
        lhs = source[start_off:eq_off].rstrip()
        rhs = source[eq_off + 1:end_off].strip()
        edits.append((start_off, end_off, f"{MATCH_MARKER}({lhs}, {rhs})"))

    for start_off, end_off, replacement in reversed(edits):
        source = source[:start_off] + replacement + source[end_off:]
    return source


def rewrite_case_atom_keys(source: str) -> str:
    """``case {Ok: x}:`` → ``case {__eel_key__.Ok: x}:``.

    A capitalized key of a mapping pattern is an atom — but CPython's parser reads a bare
    capitalized name there as a capture, which a mapping key cannot be, and rejects the
    program with ``invalid syntax``. The key is rewritten into the dotted value pattern
    ``__eel_key__.Ok`` (which CPython accepts as a value pattern), and ``_mapping_key``
    reads it back as the atom ``ok``. Nested mappings rewrite too.
    """
    if "case" not in source:
        return source
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError):
        return source

    lines = source.splitlines(keepends=True)
    starts, acc = [], 0
    for line in lines:
        starts.append(acc)
        acc += len(line)

    def offset(pos):
        row, col = pos
        return (starts[row - 1] if 0 < row <= len(starts) else len(source)) + col

    def ranges():
        start = 0
        for i, t in enumerate(tokens):
            if t.type == tokenize.NEWLINE:
                yield start, i
                start = i + 1
        yield start, len(tokens)

    edits = []
    for beg, end in ranges():
        stmt = [t for t in tokens[beg:end] if t.type not in (
            tokenize.NL, tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT)]
        if not stmt or not (stmt[0].type == tokenize.NAME and stmt[0].string == "case"):
            continue
        stack = []
        for i, t in enumerate(stmt):
            if t.type == tokenize.OP:
                if t.string in "([{":
                    stack.append(t.string)
                elif t.string in ")]}" and stack:
                    stack.pop()
                continue
            # a capitalized NAME directly inside `{…}` followed by `:` is an atom key
            if (
                t.type == tokenize.NAME
                and stack
                and stack[-1] == "{"
                and t.string[0].isupper()
                and t.string not in ("True", "False", "None")
                and i + 1 < len(stmt)
                and stmt[i + 1].type == tokenize.OP
                and stmt[i + 1].string == ":"
            ):
                edits.append((offset(t.start), offset(t.end), f"{ATOM_KEY_MARKER}.{t.string}"))

    for start_off, end_off, replacement in reversed(edits):
        source = source[:start_off] + replacement + source[end_off:]
    return source


def _as_match(node: ast.AST, toks: dict):
    """The marker call from ``rewrite_dict_targets`` → an assignment with a pattern."""
    if not (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == MATCH_MARKER
        and len(node.args) == 2
        and not node.keywords
    ):
        return None
    if isinstance(node.args[0], ast.Constant):
        raise EelError(f"{node.lineno}: {MATCH_MARKER!r} is reserved by the compiler")
    target = _expr_to_pattern(node.args[0], toks)
    _check_pattern_names(target)
    return ir.Assign(target=target, value=_expr(node.args[1], toks), line=node.lineno)


def _check_pattern_names(pat, seen=None) -> set:
    """A repeated name in one pattern is an error (Erlang would silently compare variables)."""
    if seen is None:
        seen = set()
    if isinstance(pat, (ir.PName, ir.PStar)):
        if pat.name in seen:
            raise EelError(f"{pat.line}: duplicate name {pat.name!r} in a pattern")
        seen.add(pat.name)
    elif isinstance(pat, (ir.PList, ir.PTuple)):
        for item in pat.items:
            _check_pattern_names(item, seen)
    elif isinstance(pat, ir.PMap):
        for item in pat.items:
            _check_pattern_names(item.value, seen)
    return seen


def _expr_to_pattern(node: ast.AST, toks: dict):
    """An expression parsed where a pattern belongs (the `=` target after the rewrite)."""
    if isinstance(node, ast.Name):
        return _name_pattern(node.id, node.lineno)
    if isinstance(node, ast.Starred):
        return _starred(node)
    if isinstance(node, ast.Tuple):
        return ir.PTuple(
            items=tuple(_expr_to_pattern(e, toks) for e in node.elts), line=node.lineno
        )
    if isinstance(node, ast.List):
        return ir.PList(
            items=tuple(_expr_to_pattern(e, toks) for e in node.elts), line=node.lineno
        )
    if isinstance(node, ast.Dict):
        if any(k is None for k in node.keys):
            raise EelError(f"{node.lineno}: ** in a pattern is not supported")
        items = tuple(
            ir.MapField(key=_expr(k, toks), value=_expr_to_pattern(v, toks))
            for k, v in zip(node.keys, node.values)
        )
        return ir.PMap(items=items, line=node.lineno)
    if isinstance(node, ast.Constant):
        return _expr(node, toks)
    raise EelError(f"{node.lineno}: unsupported assignment pattern: {type(node).__name__}")


def _name_pattern(name: str, line: int):
    """A name in pattern position: a capitalized one is an atom literal, `_` a wildcard."""
    if name == "Timeout":
        raise EelError(f"{line}: {TIMEOUT_ONLY}")
    if name[0].isupper():
        return ir.AtomLit(name=snake_case(name), line=line)
    return ir.Wildcard(line=line) if name == "_" else ir.PName(name=name, line=line)


def _starred(node: ast.Starred):
    if not isinstance(node.value, ast.Name) or node.value.id[0].isupper():
        raise EelError(f"{node.lineno}: star is only allowed for a lowercase name")
    return ir.PStar(name=node.value.id, line=node.lineno)


class _SourceChars:
    """The source character at a node's position: the bracket of a match sequence (`[`/`(`).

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


def _decorators(node: ast.FunctionDef, toks: dict) -> tuple:
    return tuple(_decorator(dec, toks) for dec in node.decorator_list)


def _decorator(node: ast.AST, toks: dict):
    """An expression in a decorator position: `dec`, `mod.dec`, `dec(args)`, `mod.dec(args)`."""
    if isinstance(node, ast.Name):
        if node.id[0].isupper():
            raise EelError(f"{node.lineno}: capitalized names are atoms — not decorators")
        return ir.FunRef(name=node.id, line=node.lineno)
    if isinstance(node, ast.Attribute):
        if not isinstance(node.value, ast.Name):
            raise EelError(f"{node.lineno}: decorator must be a name or module.function")
        return ir.RemoteFunRef(module=node.value.id, name=node.attr, line=node.lineno)
    if isinstance(node, ast.Call):
        if node.keywords:
            raise EelError(f"{node.lineno}: named decorator arguments are not supported")
        args = tuple(_expr(a, toks) for a in node.args)
        func = node.func
        if isinstance(func, ast.Name):
            if func.id[0].isupper():
                raise EelError(
                    f"{node.lineno}: capitalized names are atoms — not decorators"
                )
            return ir.Call(name=func.id, args=args, line=node.lineno)
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            return ir.RemoteCall(
                module=func.value.id, name=func.attr, args=args, line=node.lineno
            )
    raise EelError(
        f"{node.lineno}: decorator must be a name, module.function or a call of them"
    )


TIMEOUT_ONLY = "Timeout is only allowed inside `match receive():`"


def _function(node: ast.FunctionDef, toks: dict) -> ir.Function:
    decorators = _decorators(node, toks)
    body = _statements(node.body, toks)
    _check_returns(body, True, node.lineno)
    return ir.Function(
        name=_function_name(node),
        params=_params(node),
        body=body,
        line=node.lineno,
        decorators=decorators,
    )


def _function_name(node: ast.FunctionDef) -> str:
    if node.name[0].isupper():
        raise EelError(
            f"{node.lineno}: capitalized names are atoms — a function name is lowercase"
        )
    if node.name == "receive":
        raise EelError(f"{node.lineno}: name {node.name!r} is reserved by the compiler")
    return node.name


def _nested_def(node: ast.FunctionDef, toks: dict) -> ir.NestedDef:
    """A `def` inside a function body: a closure value, not a module function."""
    body = _statements(node.body, toks)
    _check_returns(body, True, node.lineno)
    return ir.NestedDef(
        name=_function_name(node),
        params=_params(node),
        body=body,
        line=node.lineno,
        decorators=_decorators(node, toks),
    )


def _params(node: ast.FunctionDef) -> tuple:
    a = node.args
    if a.posonlyargs or a.kwonlyargs or a.vararg or a.kwarg or a.defaults:
        raise EelError(
            f"{node.lineno}: parameters with defaults/vararg are not supported yet"
        )
    for arg in a.args:
        if arg.arg[0].isupper():
            raise EelError(
                f"{node.lineno}: capitalized names are atoms — a parameter name is lowercase"
            )
    return tuple(arg.arg for arg in a.args)


def _statements(body: list, toks: dict) -> tuple:
    out = []
    for stmt in body:
        s = _statement(stmt, toks)
        if s is not None:
            out.append(s)
    return tuple(out)


def _check_returns(stmts: tuple, tail: bool, line: int) -> None:
    """`return` is allowed only as the last statement of a tail block (or of a branch
    that is itself in tail position)."""
    for i, s in enumerate(stmts):
        sub_tail = tail and i == len(stmts) - 1
        if isinstance(s, ir.Return):
            if not sub_tail:
                raise EelError(f"{s.line}: return is allowed only in tail position")
        elif isinstance(s, ir.If):
            for b in s.branches:
                _check_returns(b.body, sub_tail, s.line)
            _check_returns(s.orelse, sub_tail, s.line)
        elif isinstance(s, ir.Match):
            for c in s.cases:
                _check_returns(c.body, sub_tail, c.line)
            if s.after is not None:
                _check_returns(s.after.body, sub_tail, s.line)


def _statement(node: ast.stmt, toks: dict):
    if isinstance(node, ast.FunctionDef):
        return _nested_def(node, toks)
    if isinstance(node, ast.Assign):
        if len(node.targets) != 1:
            raise EelError(f"{node.lineno}: chained assignment a = b = … is not supported")
        return ir.Assign(
            target=_target(node.targets[0]),
            value=_expr(node.value, toks),
            line=node.lineno,
        )
    if isinstance(node, ast.AnnAssign):
        if node.value is None:
            raise EelError(f"{node.lineno}: annotation without a value is not supported")
        if not isinstance(node.target, ast.Name):
            raise EelError(f"{node.lineno}: annotation is only allowed on a name")
        return ir.Assign(
            target=_target(node.target),
            value=_expr(node.value, toks),
            line=node.lineno,
        )
    if isinstance(node, ast.AugAssign):
        if isinstance(node.op, ast.BitOr):
            if not isinstance(node.target, ast.Name):
                raise EelError(f"{node.lineno}: |= is only allowed on a name")
            return ir.Assign(
                target=ir.PName(name=node.target.id, line=node.target.lineno),
                value=ir.Merge(
                    left=_expr(node.target, toks),
                    right=_expr(node.value, toks),
                    line=node.lineno,
                ),
                line=node.lineno,
            )
        raise EelError(
            f"{node.lineno}: mutating assignment {type(node.op).__name__} is not supported"
        )
    if isinstance(node, ast.Expr):
        assign = _as_match(node.value, toks)
        if assign is not None:
            return assign
        return ir.ExprStmt(value=_expr(node.value, toks), line=node.lineno)
    if isinstance(node, ast.Return):
        value = ir.Nil(line=node.lineno) if node.value is None else _expr(node.value, toks)
        return ir.Return(value=value, line=node.lineno)
    if isinstance(node, ast.Pass):
        return None
    if isinstance(node, ast.If):
        return _if(node, toks)
    if isinstance(node, ast.Match):
        return _match(node, toks)
    if isinstance(node, (ast.For, ast.While)):
        raise EelError(f"{node.lineno}: loop {type(node).__name__} is forbidden — eel has no mutation")
    if isinstance(node, ast.Delete):
        raise EelError(f"{node.lineno}: del is forbidden")
    raise EelError(f"{node.lineno}: operator {type(node).__name__} is not supported")


def _if(node: ast.If, toks: dict) -> ir.If:
    """`if`/`elif`/`else` — a flat list of branches. `else: if …` (the only statement of
    the else) is the same chain and is flattened too."""
    line = node.lineno
    branches = []
    while True:
        branches.append(ir.Branch(
            condition=_expr(node.test, toks),
            body=_statements(node.body, toks),
            line=node.lineno,
        ))
        if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
            node = node.orelse[0]
            continue
        return ir.If(branches=tuple(branches), orelse=_statements(node.orelse, toks), line=line)


def _target(node: ast.AST) -> object:
    """An assignment target: a name, a tuple or a list of targets."""
    if isinstance(node, ast.Name):
        return _name_pattern(node.id, node.lineno)
    if isinstance(node, ast.Tuple):
        items = tuple(_target_elt(e) for e in node.elts)
    elif isinstance(node, ast.List):
        items = tuple(_target_elt(e) for e in node.elts)
    else:
        raise EelError(f"{node.lineno}: unsupported assignment target (index/attribute)")

    stars = [i for i, it in enumerate(items) if isinstance(it, ir.PStar)]
    if stars and (len(stars) != 1 or stars[0] != len(items) - 1):
        raise EelError(f"{node.lineno}: only one star, and at the end of the pattern")
    if stars or isinstance(node, ast.List):
        return ir.PList(items=items, line=node.lineno)
    return ir.PTuple(items=items, line=node.lineno)


def _target_elt(node: ast.AST) -> object:
    if isinstance(node, ast.Starred):
        return _starred(node)
    return _target(node)


def _match(node: ast.Match, toks: dict) -> ir.Match:
    subject = _expr(node.subject, toks)
    is_receive = isinstance(subject, ir.Receive)
    cases = []
    after = None
    for index, c in enumerate(node.cases):
        timeout = _timeout_clause(c.pattern, toks) if is_receive else None
        if timeout is not None:
            if index != len(node.cases) - 1:
                raise EelError(f"{c.pattern.lineno}: the Timeout clause must be the last one")
            if c.guard is not None:
                raise EelError(f"{c.pattern.lineno}: the Timeout clause takes no guard")
            after = ir.After(timeout=timeout, body=_statements(c.body, toks), line=c.pattern.lineno)
            continue
        cases.append(
            ir.Case(
                pattern=_match_pattern(c.pattern, toks),
                guard=_expr(c.guard, toks) if c.guard else None,
                body=_statements(c.body, toks),
                line=c.pattern.lineno,
            )
        )
    if after is None and not cases:
        raise EelError(f"{node.lineno}: match without case clauses")
    if cases and len(cases) < 2 and not is_receive:
        raise EelError(
            f"{node.lineno}: match needs two or more branches — "
            "for a single pattern use `Pattern = expr`"
        )
    return ir.Match(subject=subject, cases=tuple(cases), after=after, line=node.lineno)


def _timeout_clause(pattern: ast.AST, toks: dict):
    """`case Timeout(ms):` → the timeout expression; otherwise None (an ordinary pattern).

    The milliseconds may be any expression; a bare lowercase name is a read of that name —
    CPython's parser gives a capture there, which makes no sense in this position."""
    if not isinstance(pattern, ast.MatchClass):
        return None
    if not isinstance(pattern.cls, ast.Name) or pattern.cls.id != "Timeout":
        return None
    if pattern.kwd_patterns or len(pattern.patterns) != 1:
        raise EelError(
            f"{pattern.lineno}: Timeout takes exactly one positional argument (milliseconds)"
        )
    inner = pattern.patterns[0]
    if isinstance(inner, ast.MatchValue):
        return _expr(inner.value, toks)
    if isinstance(inner, ast.MatchAs):
        if inner.pattern is not None:
            raise EelError(f"{pattern.lineno}: as-pattern is not supported")
        if inner.name is not None and inner.name[0].islower():
            return ir.Var(name=inner.name, line=inner.lineno)
    raise EelError(f"{pattern.lineno}: Timeout expects a value in milliseconds")


def _value_pattern(node: ast.AST, toks: dict):
    """`case <value>:` — a constant. A signed number is one literal: CPython's AST gives
    `-1` as a negation of `1`, but a pattern holds literals only — there is nothing to
    compute in it."""
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        inner = node.operand
        if isinstance(inner, ast.Constant) and type(inner.value) in (int, float):
            value = -inner.value if isinstance(node.op, ast.USub) else inner.value
            literal = ir.Int if isinstance(value, int) else ir.Float
            return literal(value=value, line=node.lineno)
    return _expr(node, toks)


def _match_pattern(node: ast.AST, toks: dict) -> object:
    if isinstance(node, ast.MatchValue):
        return _value_pattern(node.value, toks)
    if isinstance(node, ast.MatchSingleton):
        if node.value is None:
            return ir.Nil(line=node.lineno)
        return ir.Bool(value=node.value, line=node.lineno)
    if isinstance(node, ast.MatchAs):
        if node.pattern is not None:
            raise EelError(f"{node.lineno}: as-pattern is not supported")
        if node.name is None:
            return ir.Wildcard(line=node.lineno)
        return _name_pattern(node.name, node.lineno)
    if isinstance(node, ast.MatchStar):
        if node.name is None:
            raise EelError(f"{node.lineno}: **rest in a pattern is not supported")
        if node.name[0].isupper():
            raise EelError(f"{node.lineno}: star is only allowed for a lowercase name")
        return ir.PStar(name=node.name, line=node.lineno)
    if isinstance(node, ast.MatchOr):
        return ir.OrPattern(
            patterns=tuple(_match_pattern(p, toks) for p in node.patterns),
            line=node.lineno,
        )
    if isinstance(node, ast.MatchSequence):
        bracket = toks.get((node.lineno, node.col_offset), "(")  # `1, 2` is a tuple
        items = tuple(_match_pattern(p, toks) for p in node.patterns)
        stars = [i for i, it in enumerate(items) if isinstance(it, ir.PStar)]
        if stars and (len(stars) != 1 or stars[0] != len(items) - 1):
            raise EelError(f"{node.lineno}: only one star, and at the end of the pattern")
        if bracket == "[":
            return ir.PList(items=items, line=node.lineno)
        return ir.PTuple(items=items, line=node.lineno)
    if isinstance(node, ast.MatchMapping):
        if node.rest:
            raise EelError(f"{node.lineno}: **rest in a pattern is not supported")
        items = tuple(
            ir.MapField(key=_mapping_key(k, toks), value=_match_pattern(p, toks))
            for k, p in zip(node.keys, node.patterns)
        )
        return ir.PMap(items=items, line=node.lineno)
    if isinstance(node, ast.MatchClass):
        if not isinstance(node.cls, ast.Name):
            raise EelError(f"{node.lineno}: pattern {type(node.cls).__name__} is not supported")
        name = node.cls.id
        if name == "Timeout":
            raise EelError(f"{node.lineno}: {TIMEOUT_ONLY}")
        if name in TYPE_CHECKERS:
            if node.patterns or node.kwd_patterns:
                raise EelError(f"{node.lineno}: {name}() takes no arguments")
            return ir.TypePattern(checker=name, line=node.lineno)
        if name[0].isupper():
            raise EelError(
                f"{node.lineno}: capitalized pattern takes no arguments — "
                "eel has no types in this release"
            )
        raise EelError(
            f"{node.lineno}: unknown pattern {name}(…) — "
            f"type patterns are {', '.join(TYPE_CHECKERS)}"
        )
    raise EelError(f"{node.lineno}: pattern {type(node).__name__} is not supported")


def _mapping_key(node: ast.AST, toks: dict):
    """A mapping-pattern key: a literal, or the atom ``rewrite_case_atom_keys`` spelled.

    ``case {Ok: x}:`` was rewritten to ``case {__eel_key__.Ok: x}:`` before parsing, so a
    dotted key rooted at the marker is the atom ``ok`` — not attribute access.
    """
    if (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == ATOM_KEY_MARKER
    ):
        return ir.AtomLit(name=snake_case(node.attr), line=node.lineno)
    return _expr(node, toks)


def _expr(node: ast.AST, toks: dict) -> object:
    if isinstance(node, ast.Constant):
        v = node.value
        if isinstance(v, bool):
            return ir.Bool(value=v, line=node.lineno)
        if isinstance(v, int):
            return ir.Int(value=v, line=node.lineno)
        if isinstance(v, float):
            return ir.Float(value=v, line=node.lineno)
        if v is None:
            return ir.Nil(line=node.lineno)
        if isinstance(v, str):
            return ir.String(value=v, line=node.lineno)
        raise EelError(f"{node.lineno}: unsupported literal {v!r}")

    if isinstance(node, ast.Name):
        if node.id == "Timeout":
            raise EelError(f"{node.lineno}: {TIMEOUT_ONLY}")
        if node.id[0].isupper():
            return ir.AtomLit(name=snake_case(node.id), line=node.lineno)
        return ir.Var(name=node.id, line=node.lineno)
    if isinstance(node, ast.Tuple):
        return ir.Tuple(items=tuple(_expr(e, toks) for e in node.elts), line=node.lineno)
    if isinstance(node, ast.List):
        return ir.List(items=tuple(_expr(e, toks) for e in node.elts), line=node.lineno)
    if isinstance(node, ast.Dict):
        if any(k is None for k in node.keys):
            raise EelError(f"{node.lineno}: dict unpacking is not supported")
        items = tuple(
            ir.DictPair(key=_expr(k, toks), value=_expr(v, toks))
            for k, v in zip(node.keys, node.values)
        )
        return ir.Dict(items=items, line=node.lineno)

    if isinstance(node, ast.UnaryOp):
        op = _UNARY.get(type(node.op))
        if op is None:
            raise EelError(f"{node.lineno}: operator {type(node.op).__name__} is not supported")
        return ir.UnaryOp(op=op, operand=_expr(node.operand, toks), line=node.lineno)

    if isinstance(node, ast.BinOp):
        op = _BINOP.get(type(node.op))
        if op is None:
            raise EelError(
                f"{node.lineno}: operator {type(node.op).__name__} is not supported"
            )
        return ir.BinOp(
            op=op,
            left=_expr(node.left, toks),
            right=_expr(node.right, toks),
            line=node.lineno,
        )

    if isinstance(node, ast.BoolOp):
        op = _BOOL.get(type(node.op))
        if op is None:
            raise EelError(f"{node.lineno}: boolean operator is not supported")
        return ir.BoolOp(
            op=op,
            operands=tuple(_expr(v, toks) for v in node.values),
            line=node.lineno,
        )

    if isinstance(node, ast.Compare):
        if len(node.ops) != 1:
            raise EelError(f"{node.lineno}: comparison chains are not supported yet")
        op = _CMP.get(type(node.ops[0]))
        if op is not None:
            return ir.BinOp(
                op=op,
                left=_expr(node.left, toks),
                right=_expr(node.comparators[0], toks),
                line=node.lineno,
            )
        if isinstance(node.ops[0], (ast.In, ast.NotIn)):
            return ir.Compare(
                op="In" if isinstance(node.ops[0], ast.In) else "NotIn",
                left=_expr(node.left, toks),
                right=_expr(node.comparators[0], toks),
                line=node.lineno,
            )
        raise EelError(f"{node.lineno}: comparison operator (is/is not) is not supported")

    if isinstance(node, ast.Subscript):
        if isinstance(node.slice, ast.Slice):
            raise EelError(f"{node.lineno}: slices are not supported yet")
        return ir.Subscript(
            value=_expr(node.value, toks),
            index=_expr(node.slice, toks),
            line=node.lineno,
        )

    if isinstance(node, ast.IfExp):
        return ir.IfExp(
            condition=_expr(node.test, toks),
            then_value=_expr(node.body, toks),
            else_value=_expr(node.orelse, toks),
            line=node.lineno,
        )

    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Attribute):
            if node.keywords:
                raise EelError(
                    f"{node.lineno}: named method arguments are not supported"
                )
            return ir.Method(
                receiver=_expr(node.func.value, toks),
                name=node.func.attr,
                args=tuple(_expr(a, toks) for a in node.args),
                line=node.lineno,
            )
        if not isinstance(node.func, ast.Name):
            raise EelError(f"{node.lineno}: call through an attribute is not supported")
        if node.func.id == "receive":
            if node.args or node.keywords:
                raise EelError(
                    f"{node.lineno}: receive takes no arguments (use `case Timeout(ms):` for a timeout)"
                )
            return ir.Receive(line=node.lineno)
        if node.func.id == "Timeout":
            raise EelError(f"{node.lineno}: {TIMEOUT_ONLY}")
        if node.func.id == MATCH_MARKER:
            raise EelError(f"{node.lineno}: {MATCH_MARKER!r} is reserved by the compiler")
        if node.func.id[0].isupper():
            raise EelError(
                f"{node.lineno}: capitalized names are atoms — they take no arguments"
            )
        if node.keywords or any(isinstance(a, ast.Starred) for a in node.args):
            raise EelError(f"{node.lineno}: named arguments are not supported")
        return ir.Call(
            name=node.func.id,
            args=tuple(_expr(a, toks) for a in node.args),
            line=node.lineno,
        )

    if isinstance(node, ast.Lambda):
        return ir.Lambda(
            params=_params(node),
            body=_expr(node.body, toks),
            line=node.lineno,
        )

    if isinstance(node, ast.ListComp):
        return ir.ListComp(
            element=_expr(node.elt, toks),
            qualifiers=_comprehensions(node.generators, toks),
            line=node.lineno,
        )
    if isinstance(node, ast.DictComp):
        return ir.DictComp(
            key=_expr(node.key, toks),
            value=_expr(node.value, toks),
            qualifiers=_comprehensions(node.generators, toks),
            line=node.lineno,
        )
    if isinstance(node, ast.SetComp):
        raise EelError(f"{node.lineno}: eel has no sets — set comprehension is not supported")
    if isinstance(node, ast.GeneratorExp):
        raise EelError(f"{node.lineno}: generator expressions are not supported yet")

    raise EelError(f"{node.lineno}: unsupported expression {type(node).__name__}")


def _is_items_call(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "items"
        and not node.args
        and not node.keywords
    )


def _comprehensions(generators: list, toks: dict) -> tuple:
    quals = []
    for c in generators:
        if c.is_async:
            raise EelError(f"{c.target.lineno}: async generator is not supported")
        target = _target(c.target)
        if (
            _is_items_call(c.iter)
            and isinstance(c.iter.func.value, ast.Name)
            and isinstance(target, ir.PTuple)
            and len(target.items) == 2
            and all(isinstance(i, ir.PName) for i in target.items)
        ):
            recv = c.iter.func.value
            quals.append(
                ir.MapGen(
                    key=target.items[0],
                    value=target.items[1],
                    map=ir.Var(name=recv.id, line=c.iter.lineno),
                    line=c.target.lineno,
                )
            )
        else:
            quals.append(
                ir.Gen(
                    target=target,
                    iter=_expr(c.iter, toks),
                    line=c.target.lineno,
                )
            )
        for f in c.ifs:
            quals.append(ir.Filter(expr=_expr(f, toks), line=f.lineno))
    return tuple(quals)
