"""One way to walk the IR: every node's children with their roles.

The passes (analysis, the generator, the call index) never name a field to find a child —
they ask :func:`fields`. A field holding nodes must be declared with a role in :mod:`eel.ir`
(``EXPR``, ``BLOCK``, ``PATTERN``, ``PARAMS``, ``QUAL``); one declared without a role raises
here, so a new node cannot be half-seen.
"""

from __future__ import annotations

import dataclasses

from . import ir
from .errors import CompilerBug


def _has_node(value) -> bool:
    if isinstance(value, ir.Node):
        return True
    return isinstance(value, (tuple, list)) and any(isinstance(v, ir.Node) for v in value)


def fields(node):
    """``(name, value, role)`` for every field of the node. A field that holds nodes
    must have a role; a plain data field (a string, a number, a boolean, None) has none."""
    for spec in dataclasses.fields(node):
        value = getattr(node, spec.name)
        role = spec.metadata.get("role")
        if isinstance(value, ir.Node) or (isinstance(value, (tuple, list)) and (not value or _has_node(value))):
            if role is None:
                raise CompilerBug(f"IR field {type(node).__name__}.{spec.name} has no role")
        elif value is not None and not isinstance(value, (str, int, float, bool)):
            raise CompilerBug(f"IR field {type(node).__name__}.{spec.name} is not a node or plain data")
        yield spec.name, value, role


def children(node):
    """``(child, role)`` for every node directly inside this one, in field order."""
    for _, value, role in fields(node):
        if role is None:
            continue
        if isinstance(value, ir.Node):
            yield value, role
        else:
            for item in value:
                yield item, role


def walk(node):
    """The node and every node below it, in field order (patterns and blocks included)."""
    yield node
    for child, _ in children(node):
        yield from walk(child)


def all_types():
    """Every IR node class, in definition order."""
    return [cls for cls in vars(ir).values() if isinstance(cls, type) and issubclass(cls, ir.Node)]
