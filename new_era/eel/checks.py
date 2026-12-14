"""Module-level checks: function names, duplicates, imports, exports."""

from __future__ import annotations

import ast

from .errors import EelError
from .frontend import RESERVED_NAMES, ParsedModule


def function_arity(node: ast.FunctionDef) -> int:
    return len(node.args.posonlyargs) + len(node.args.args)


def check(module: ParsedModule) -> None:
    """Duplicates are keyed by (name, arity). All user functions are exported and a
    module without a single function has nothing to export."""
    if not module.functions:
        raise EelError("a module must define at least one function", 1)
    seen = set()
    for function in module.functions:
        name = function.name
        line = function.lineno
        if not name:
            raise EelError("function name is empty", line)
        if name == "_":
            raise EelError("function name '_' is reserved", line)
        if name[0].isupper():
            raise EelError(
                "capitalized names are atoms — a function name is lowercase", line
            )
        if name in RESERVED_NAMES:
            raise EelError(f"name {name!r} is reserved by the compiler", line)
        if name in module.imports:
            raise EelError(f"defining imported function {name!r}", line)
        arity = function_arity(function)
        key = (name, arity)
        if key in seen:
            raise EelError(
                f"duplicate definition of function {name}/{arity}", line
            )
        seen.add(key)
