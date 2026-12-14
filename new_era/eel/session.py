"""Cells and the REPL are the second stage (see new_era/spec.md §1.3).

The module exists so the compiler's file layout is complete; the cell compiler (no
versions, definitely-bound export, no redefinition of def) will be built on the same
frontend/analysis/emit pipeline later.
"""

from __future__ import annotations

from .errors import EelError


class Session:
    """Placeholder for the future cell session."""

    def __init__(self) -> None:
        self.imports: dict = {}


def compile_cell(source: str, session: Session) -> tuple[list, bool]:
    raise EelError("cells are not supported yet (second stage)")
