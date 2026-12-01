"""Eel compile errors: a broken language rule, invalid code — or a compiler bug.

The text is ``<line>: <message>`` inside a module; :func:`eel.compiler.parse_source` adds the
path in front (``eel: src/x.eel:3: text``). ``line`` is kept as a field for tools.
"""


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
