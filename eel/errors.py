"""Eel compile errors: a broken language rule, invalid code — or a compiler bug.

The text is ``<line>: <message>`` inside a module; :func:`eel.compiler.parse_source` adds
the path in front (``eel: src/x.eel:3: text``). ``line`` is kept as a field for tools.
"""

from __future__ import annotations

import sys
from contextlib import contextmanager


class EelError(Exception):
    """A compile error: a broken language rule or invalid code."""

    def __init__(self, message: str, line: int | None = None):
        super().__init__(message)
        self.message = message
        self.line = line

    def __str__(self) -> str:
        return self.message


class CompilerBug(EelError):
    """The generated Erlang was rejected — always a bug of the compiler, never of the user."""


@contextmanager
def nesting_limit(where: str):
    """The frontend, the analysis and the generator go over the tree by recursion: a
    nesting of several hundred levels exhausts the Python stack. That is a property of
    the program, so it is reported as one — with its place — never as a traceback."""
    old_limit = sys.getrecursionlimit()
    changed = old_limit < 10000
    if changed:
        sys.setrecursionlimit(10000)
    try:
        yield
    except RecursionError as exc:
        raise EelError(f"{where}: the code is nested too deeply") from exc
    finally:
        if changed:
            try:
                sys.setrecursionlimit(old_limit)
            except RecursionError:
                pass
