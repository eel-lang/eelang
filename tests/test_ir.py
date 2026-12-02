"""The one IR walker is complete (REVIEW-MASTER §9.1).

Every pass finds names through :mod:`eel.visit`; a node class the walker does not see whole
would mis-compile a user's program silently. So the completeness is a test, in three layers:

- static — every field that can hold a node or a tuple of them is declared with a role;
- per node — ``children`` yields exactly the nodes directly inside, checked against an
  independent reference (the plain dataclass fields);
- per class — a corpus program that uses every construct reaches every IR class from the
  module root, emits without a compiler bug, and every statement class has an assignment
  and a definite-assignment rule.
"""

from __future__ import annotations

import dataclasses
import typing

import pytest

from eel import analysis, emit, frontend, ir, visit
from eel.errors import CompilerBug
from eel.term import Atom

# --- a program with every construct of the language ---

CORPUS = '''
from lists import reverse
import lists as l

def dec(fn):
    lambda x: fn(x)

@dec
@lists.member([1])
def decorated(x):
    x

@l.reverse
def plain():
    1

def everything(a, b, c, m, s):
    n = 1
    f = 2.5
    t = "text"
    atom = Ok
    flag = True
    nothing = None
    pair = (a, b)
    items = [a, b]
    table = {"k": a, Ok: b}
    neg = -a
    plus = +a
    notflag = not flag
    arith = a + b * 2 - 3 / 4 // 5 % 6 ** 7
    less = a < b
    same = a == b
    has = a in items
    lacks = a not in items
    m |= {"x": 1}
    both = a and b or c
    rev = reverse(items)
    upper = s.upper()
    first = items[0]
    cond = a if flag else b
    fn = lambda x, y: x + y
    fn(1, 2)
    msg = receive()
    squares = [x * x for x in items if x]
    pairs = {k: v for k, v in m.items()}
    h, *rest = items
    {"k": z} = {"k": 9}
    if a:
        r = 1
    elif c:
        r = 2
    else:
        r = 3
    match a:
        case 1 | 2:
            q = "one"
        case [x, int()] if x > 0:
            q = "list"
        case {"k": v}:
            q = "map"
        case _:
            q = "other"
    match receive():
        case (Ok, v):
            w = v
        case Timeout(a):
            w = "timeout"
    def nested(p):
        p + n
    if nested(a):
        return 1
    else:
        return 0
'''

#: The classes that are only base classes; everything else is a concrete node.
BASES = {ir.Node, ir.Expr, ir.Stmt, ir.Pattern}

ROLES = {ir.EXPR, ir.BLOCK, ir.PATTERN, ir.PARAMS, ir.QUAL}


def concrete_types() -> list:
    return [cls for cls in visit.all_types() if cls not in BASES]


def reference_children(node) -> list:
    """The nodes directly inside a node, read from the dataclass fields without the walker:
    every node-valued field, and every node inside a tuple/list field, in field order."""
    out = []
    for spec in dataclasses.fields(node):
        value = getattr(node, spec.name)
        if isinstance(value, ir.Node):
            out.append(value)
        elif isinstance(value, (tuple, list)):
            out.extend(item for item in value if isinstance(item, ir.Node))
    return out


def hints(cls) -> dict:
    return typing.get_type_hints(cls, globalns=vars(ir))


def holds_nodes(hint) -> bool:
    origin = typing.get_origin(hint)
    if origin is typing.Union:
        return any(holds_nodes(arg) for arg in typing.get_args(hint))
    return isinstance(hint, type) and issubclass(hint, ir.Node)


def _module() -> ir.Module:
    return frontend.parse_module(CORPUS, "src/m.eel", "m")


# --- static: every node-bearing field has a role ---


@pytest.mark.parametrize("cls", concrete_types(), ids=lambda c: c.__name__)
def test_every_node_field_is_declared_with_a_role(cls):
    declared = hints(cls)
    for spec in dataclasses.fields(cls):
        hint = declared[spec.name]
        if hint is tuple or holds_nodes(hint):
            assert spec.metadata.get("role") in ROLES, f"{cls.__name__}.{spec.name} has no role"


@pytest.mark.parametrize(
    "cls", [c for c in concrete_types() if issubclass(c, (ir.Expr, ir.Pattern))],
    ids=lambda c: c.__name__,
)
def test_every_value_and_pattern_carries_a_line(cls):
    """The `.eel` line of every expression and pattern is what the generated forms — and so
    the error positions and stack traces — are annotated with."""
    assert "line" in hints(cls)


def test_a_node_field_without_a_role_is_a_compiler_bug():
    @dataclasses.dataclass(frozen=True)
    class HalfSeen(ir.Node):
        inner: ir.Expr            # nodes, no role: the walker must refuse it

    with pytest.raises(CompilerBug, match=r"HalfSeen\.inner has no role"):
        list(visit.fields(HalfSeen(ir.Int(1, 1))))


def test_an_empty_container_needs_a_role_too():
    @dataclasses.dataclass(frozen=True)
    class Empty(ir.Node):
        items: tuple              # empty now, nodes later — the role goes in now

    with pytest.raises(CompilerBug, match=r"Empty\.items has no role"):
        list(visit.fields(Empty(())))


def test_a_container_mixing_nodes_and_plain_values_is_a_compiler_bug():
    @dataclasses.dataclass(frozen=True)
    class Mixed(ir.Node):
        items: tuple = dataclasses.field(metadata={"role": ir.EXPR})

    with pytest.raises(CompilerBug, match=r"Mixed\.items mixes nodes and plain values"):
        list(visit.fields(Mixed((ir.Int(1, 1), "x"))))


def test_a_field_of_an_unknown_kind_is_a_compiler_bug():
    @dataclasses.dataclass(frozen=True)
    class Odd(ir.Node):
        blob: object = None

    with pytest.raises(CompilerBug, match=r"Odd\.blob is not a node or plain data"):
        list(visit.fields(Odd(object())))


# --- per node: children == every node directly inside ---


def test_children_are_exactly_the_nodes_inside():
    for node in visit.walk(_module()):
        expected = [id(n) for n in reference_children(node)]
        actual = [id(n) for n, _ in visit.children(node)]
        assert actual == expected, type(node).__name__


def test_children_carry_the_declared_role():
    for node in visit.walk(_module()):
        declared = {spec.name: spec.metadata.get("role") for spec in dataclasses.fields(node)}
        for name, value, role in visit.fields(node):
            if value is None or role is None:
                continue
            assert declared[name] == role, (type(node).__name__, name)


def test_optional_fields_hold_none_and_are_skipped():
    """`case p:` has no guard and a `match` has no timeout: None in a role field is nothing
    to visit — not a crash (the walker used to try to iterate it)."""
    module = frontend.parse_module(
        "def f(v):\n    match v:\n        case 1:\n            'one'\n"
        "        case _:\n            'other'\n",
        "src/m.eel", "m")
    match = module.functions[0].body[0]
    assert match.after is None and all(case.guard is None for case in match.cases)
    # the case's children are its pattern and its body — there is no guard to visit
    assert [type(n).__name__ for n, _ in visit.children(match.cases[0])] == ["Int", "ExprStmt"]
    assert len(list(visit.walk(match))) == 10


def test_parameters_are_names_not_nodes():
    fn = _module().functions[-1]
    assert fn.params == ("a", "b", "c", "m", "s")
    inside = [n for n, _ in visit.children(fn)]
    assert all(isinstance(n, ir.Node) for n in inside)
    assert len(inside) == len(fn.body) + len(fn.decorators)  # statements and decorators only


# --- per class: the corpus reaches everything, and everything emits ---


def test_the_corpus_reaches_every_ir_class():
    reached = {type(node) for node in visit.walk(_module())}
    assert reached == set(concrete_types())


def test_the_corpus_emits_and_indexes_without_a_compiler_bug():
    module = _module()
    forms = emit.module_forms(module)
    names = [f[2] for f in forms if f[0] == Atom("function")]
    assert names == ["dec", "decorated@impl", "decorated", "plain@impl", "plain", "everything",
                     "eel_on_load"]
    for function in module.functions:
        assert isinstance(emit.calls_of(function), list)


def test_every_statement_has_assignment_rules():
    statements = {cls for cls in concrete_types() if issubclass(cls, ir.Stmt)}
    assert statements == {ir.Assign, ir.NestedDef, ir.If, ir.Match, ir.ExprStmt, ir.Return}
    assert set(analysis.ASSIGN_RULES) == statements
    assert set(analysis.DEFINITE_RULES) == statements


def test_an_unknown_statement_is_a_compiler_bug():
    """A new statement class cannot be silently mis-analysed: it has to bring its rules."""
    @dataclasses.dataclass(frozen=True)
    class NewStmt(ir.Stmt):
        line: int

    with pytest.raises(CompilerBug, match="no assignment rule for statement NewStmt"):
        analysis.assigned(NewStmt(1))
    with pytest.raises(CompilerBug, match="no definite-assignment rule for statement NewStmt"):
        analysis.definitely(NewStmt(1))
