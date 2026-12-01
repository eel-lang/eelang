"""Eel's intermediate representation: a syntax tree with eel's semantics.

Two rules keep every pass complete (REVIEW-MASTER §9.1):

- every node is a frozen dataclass, and every field that holds nodes is declared with a
  **role** — what the child is used for: an expression (read), a block of statements, a
  pattern (binds names), function parameters, or comprehension qualifiers;
- the passes never look at field names: they go through :mod:`eel.visit`, which yields the
  children with their roles. A new node therefore needs no walk of its own, and a role
  declared wrongly fails the completeness test (`tests/test_ir.py`), not a user's program.

The nodes carry the ``.eel`` line the generator puts into the annotation of the Erlang form.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

#: The roles of a field that holds nodes.
EXPR = "expr"            # evaluated (and read) in the enclosing scope
BLOCK = "block"          # a statement list; its bindings do not leak out unless joined
PATTERN = "pattern"      # binds the names inside it
PARAMS = "params"        # the parameters of a function scope (strings)
QUAL = "qual"            # comprehension qualifiers, bound left to right


def _role(role: str):
    return field(metadata={"role": role})


class Node:
    pass


class Expr(Node):
    """An expression: evaluates to a value in the scope where it is written. Every
    expression node has a ``line`` field."""


class Stmt(Node):
    pass


class Pattern(Node):
    pass


# --- literals and names ---


@dataclass(frozen=True)
class Int(Expr):
    value: int
    line: int


@dataclass(frozen=True)
class Float(Expr):
    value: float
    line: int


@dataclass(frozen=True)
class String(Expr):
    value: str
    line: int


@dataclass(frozen=True)
class AtomLit(Expr):
    """A capitalized name: the atom literal (``Ok`` → ``ok``)."""

    name: str
    line: int


@dataclass(frozen=True)
class Bool(Expr):
    value: bool
    line: int


@dataclass(frozen=True)
class Nil(Expr):
    line: int


@dataclass(frozen=True)
class Var(Expr):
    """A lowercase name: a read of a variable, a module function or a builtin."""

    name: str
    line: int


# --- expressions ---


@dataclass(frozen=True)
class Tuple(Expr):
    items: tuple = _role(EXPR)
    line: int


@dataclass(frozen=True)
class List(Expr):
    items: tuple = _role(EXPR)
    line: int


@dataclass(frozen=True)
class DictPair(Node):
    key: Expr = _role(EXPR)
    value: Expr = _role(EXPR)


@dataclass(frozen=True)
class Dict(Expr):
    items: tuple = _role(EXPR)  # (DictPair, ...)
    line: int


@dataclass(frozen=True)
class UnaryOp(Expr):
    op: str  # USub | UAdd | Not
    operand: Expr = _role(EXPR)
    line: int


@dataclass(frozen=True)
class BinOp(Expr):
    """``+ - * / // % **`` and the comparisons ``== != < <= > >=``; ``Merge`` is ``|=``."""

    op: str  # Add|Sub|Mult|Div|FloorDiv|Mod|Pow|Eq|NotEq|Lt|LtE|Gt|GtE
    left: Expr = _role(EXPR)
    right: Expr = _role(EXPR)
    line: int


@dataclass(frozen=True)
class Compare(Expr):
    """``x in y`` / ``x not in y`` — through the runtime (strict membership)."""

    op: str  # In | NotIn
    left: Expr = _role(EXPR)
    right: Expr = _role(EXPR)
    line: int


@dataclass(frozen=True)
class Merge(Expr):
    """``m |= d`` — a new map with ``d`` merged in."""

    left: Expr = _role(EXPR)
    right: Expr = _role(EXPR)
    line: int


@dataclass(frozen=True)
class BoolOp(Expr):
    """``a and b`` / ``a or c`` — returns an operand, evaluated lazily (lowered to a case)."""

    op: str  # And | Or
    operands: tuple = _role(EXPR)
    line: int


@dataclass(frozen=True)
class Call(Expr):
    """``f(args)`` — a local variable, an import, a module function or a builtin."""

    name: str
    args: tuple = _role(EXPR)
    line: int


@dataclass(frozen=True)
class FunRef(Expr):
    """A bare name in a decorator position → ``fun name/1``."""

    name: str
    line: int


@dataclass(frozen=True)
class RemoteFunRef(Expr):
    """``mod.name`` in a decorator position → ``fun mod:name/1``."""

    module: str
    name: str
    line: int


@dataclass(frozen=True)
class RemoteCall(Expr):
    """``mod.name(args)`` — a direct call of an Erlang module (decorators)."""

    module: str
    name: str
    args: tuple = _role(EXPR)
    line: int


@dataclass(frozen=True)
class Method(Expr):
    """A standard-library method call: ``recv.name(args)``."""

    receiver: Expr = _role(EXPR)
    name: str
    args: tuple = _role(EXPR)
    line: int


@dataclass(frozen=True)
class Subscript(Expr):
    """``x[i]`` — indexing, dispatched on the runtime type (see eel_rt:at/2)."""

    value: Expr = _role(EXPR)
    index: Expr = _role(EXPR)
    line: int


@dataclass(frozen=True)
class IfExp(Expr):
    """``a if c else b`` — Python's conditional expression."""

    condition: Expr = _role(EXPR)
    then_value: Expr = _role(EXPR)
    else_value: Expr = _role(EXPR)
    line: int


@dataclass(frozen=True)
class Lambda(Expr):
    """``lambda x: e`` — an anonymous fun; its parameters are its own scope."""

    params: tuple = _role(PARAMS)
    body: Expr = _role(EXPR)
    line: int


@dataclass(frozen=True)
class Receive(Expr):
    """``receive()`` — the next message from the mailbox (blocking)."""

    line: int


# --- comprehensions ---


@dataclass(frozen=True)
class Gen(Node):
    """``for x in xs`` — a generator; its target binds inside the comprehension."""

    target: Pattern = _role(PATTERN)
    iter: Expr = _role(EXPR)
    line: int


@dataclass(frozen=True)
class MapGen(Node):
    """``for k, v in m.items()`` — the map generator ``K := V <- M``."""

    key: Pattern = _role(PATTERN)
    value: Pattern = _role(PATTERN)
    map: Expr = _role(EXPR)
    line: int


@dataclass(frozen=True)
class Filter(Node):
    expr: Expr = _role(EXPR)
    line: int


@dataclass(frozen=True)
class ListComp(Expr):
    element: Expr = _role(EXPR)
    qualifiers: tuple = _role(QUAL)  # (Gen | MapGen | Filter, ...)
    line: int


@dataclass(frozen=True)
class DictComp(Expr):
    key: Expr = _role(EXPR)
    value: Expr = _role(EXPR)
    qualifiers: tuple = _role(QUAL)
    line: int


# --- patterns ---


@dataclass(frozen=True)
class Wildcard(Pattern):
    line: int


@dataclass(frozen=True)
class PName(Pattern):
    """A lowercase name in a pattern: a binding."""

    name: str
    line: int


@dataclass(frozen=True)
class PStar(Pattern):
    """``*rest`` — one, at the end of a list pattern."""

    name: str
    line: int


@dataclass(frozen=True)
class PTuple(Pattern):
    items: tuple = _role(PATTERN)
    line: int


@dataclass(frozen=True)
class PList(Pattern):
    items: tuple = _role(PATTERN)  # a PStar may be the last item
    line: int


@dataclass(frozen=True)
class MapField(Node):
    """``key: pattern`` in a dictionary pattern: the key is a literal expression."""

    key: Expr = _role(EXPR)
    value: Pattern = _role(PATTERN)


@dataclass(frozen=True)
class PMap(Pattern):
    items: tuple = _role(PATTERN)  # (MapField, ...)
    line: int


@dataclass(frozen=True)
class TypePattern(Pattern):
    """``int()`` … ``dict()`` — a type check that binds nothing (match/case only)."""

    checker: str  # int|float|bool|str|list|tuple|dict
    line: int


@dataclass(frozen=True)
class OrPattern(Pattern):
    """``p1 | p2`` — every alternative must bind the same names."""

    patterns: tuple = _role(PATTERN)
    line: int


# --- statements ---


@dataclass(frozen=True)
class Assign(Stmt):
    """``pattern = value`` — a mismatch crashes the process (``badmatch``)."""

    target: Pattern = _role(PATTERN)  # literals (atoms among them) are allowed inside
    value: Expr = _role(EXPR)
    line: int


@dataclass(frozen=True)
class ExprStmt(Stmt):
    """An expression statement; the last one's value is the value of the body."""

    value: Expr = _role(EXPR)
    line: int


@dataclass(frozen=True)
class Return(Stmt):
    """``return e`` — allowed only in tail position."""

    value: Expr = _role(EXPR)
    line: int


@dataclass(frozen=True)
class NestedDef(Stmt):
    """``def f(x): …`` inside a body — a closure value bound to the name."""

    name: str
    params: tuple = _role(PARAMS)
    body: tuple = _role(BLOCK)
    decorators: tuple = _role(EXPR)
    line: int


@dataclass(frozen=True)
class Branch(Node):
    """``if``/``elif`` with its body; an ``elif`` chain is a flat list of branches."""

    condition: Expr = _role(EXPR)
    body: tuple = _role(BLOCK)
    line: int


@dataclass(frozen=True)
class If(Stmt):
    """``if c1: … elif c2: … else: …`` — the value of the branch that ran."""

    branches: tuple = _role(EXPR)  # (Branch, ...) — read here; their bodies are blocks
    orelse: tuple = _role(BLOCK)
    line: int


@dataclass(frozen=True)
class Case(Node):
    """A ``case`` clause: a pattern (or-patterns allowed), an optional guard, a body."""

    pattern: Pattern = _role(PATTERN)
    guard: Optional[Expr] = _role(EXPR)
    body: tuple = _role(BLOCK)
    line: int


@dataclass(frozen=True)
class After(Node):
    """``case Timeout(ms): …`` — the ``after`` branch of a receive."""

    timeout: Expr = _role(EXPR)
    body: tuple = _role(BLOCK)
    line: int


@dataclass(frozen=True)
class Match(Stmt):
    """``match subject:`` with two or more cases; with a ``Receive`` subject — a selective
    receive, and ``After`` is its timeout."""

    subject: Expr = _role(EXPR)
    cases: tuple = _role(EXPR)  # (Case, ...) — read here; their bodies are blocks
    after: Optional[After] = _role(EXPR)
    line: int


# --- modules ---


@dataclass(frozen=True)
class Function(Node):
    name: str
    params: tuple = _role(PARAMS)
    body: tuple = _role(BLOCK)
    line: int
    decorators: tuple = _role(EXPR)


@dataclass(frozen=True)
class Module(Node):
    name: str
    path: str
    functions: tuple = _role(EXPR)  # (Function, ...)
    imports: dict = field(default_factory=dict)
