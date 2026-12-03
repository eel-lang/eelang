"""One way to walk the IR: every node's children with their roles.

The passes (analysis, the generator, the call index) never name a field to find a child —
they ask :func:`fields`. A field holding nodes must be declared with a role in :mod:`eel.ir`
(``EXPR``, ``BLOCK``, ``PATTERN``, ``PARAMS``, ``QUAL``); one declared without a role raises
here, so a new node cannot be half-seen. The parameter names of a function scope are plain
strings: the role ``PARAMS`` marks the field, and there is nothing to visit inside it.
"""

from __future__ import annotations

import dataclasses

from . import ir
from .errors import CompilerBug


def _plain(value) -> bool:
    """A value with no node inside: a string, a number, a boolean, None — or a container
    of such values (the parameter names, the import table)."""
    if isinstance(value, dict):
        items = [*value.keys(), *value.values()]
    elif isinstance(value, (tuple, list)):
        items = list(value)
    else:
        return value is None or isinstance(value, (str, int, float, bool))
    return all(_plain(item) for item in items)


def fields(node):
    """``(name, value, role)`` for every field of the node. A field that holds nodes
    must have a role; a plain data field (a string, a number, a boolean, None, a tuple of
    them) has none. A container holds either nodes or plain values — never both."""
    for spec in dataclasses.fields(node):
        value = getattr(node, spec.name)
        role = spec.metadata.get("role")
        if isinstance(value, ir.Node):
            needs_role = True
        elif isinstance(value, (tuple, list)):
            if not value or any(isinstance(item, ir.Node) for item in value):
                # a container of nodes — or one that is empty *now* and will hold nodes later
                if value and not all(isinstance(item, ir.Node) for item in value):
                    raise CompilerBug(
                        f"IR field {type(node).__name__}.{spec.name} mixes nodes and plain values"
                    )
                needs_role = True
            else:
                needs_role = False  # the parameter names: plain strings
        elif not _plain(value):
            raise CompilerBug(f"IR field {type(node).__name__}.{spec.name} is not a node or plain data")
        else:
            needs_role = False
        if needs_role and role is None:
            raise CompilerBug(f"IR field {type(node).__name__}.{spec.name} has no role")
        yield spec.name, value, role


def children(node):
    """``(child, role)`` for every node directly inside this one, in field order. An
    optional field that is absent (``case p:`` has no guard) holds None — nothing to visit."""
    for _, value, role in fields(node):
        if value is None or role is None:
            continue
        if isinstance(value, ir.Node):
            yield value, role
        else:
            for item in value:
                if isinstance(item, ir.Node):
                    yield item, role


def walk(node):
    """The node and every node below it, in field order (patterns and blocks included)."""
    yield node
    for child, _ in children(node):
        yield from walk(child)


def all_types():
    """Every IR node class, in definition order."""
    return [cls for cls in vars(ir).values() if isinstance(cls, type) and issubclass(cls, ir.Node)]
