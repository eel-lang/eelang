"""The CPython differential oracle (see specs/architecture.md, "Verification").

One program, valid in both worlds, must print the same under CPython and under eel.
Capitalized names are atoms in eel, so for the CPython run they are rewritten into
`atoms.<name>` constants; the shim compares them to their name string and prints
as the bare name. True/False/None are left alone. Programs that want eel's atoms
under CPython therefore just use capitalized names.
"""

from __future__ import annotations

import contextlib
import io
import re
import tokenize

#: Names that CPython keeps for itself (they print as True/False/None, not true/false/nil).
KEPT = {"True", "False", "None"}

_CAPS = re.compile(r"^[A-Z][a-zA-Z0-9_]*$")


class Atom:
    """A bare atom constant: compares equal to its name string, prints as the name."""

    __slots__ = ("name",)

    def __init__(self, name: str):
        self.name = name

    def __eq__(self, other):
        if isinstance(other, Atom):
            return self.name == other.name
        return self.name == other

    def __hash__(self):
        return hash(self.name)

    def __str__(self):
        return self.name

    def __repr__(self):
        return self.name


def snake_case(name: str) -> str:
    """The same mapping eel applies to a capitalized atom name: `Ok` → `ok`."""
    out = []
    boundary = True
    for ch in name:
        if ch in "_ ":
            boundary = True
            continue
        if ch.isupper():
            boundary = True
        if boundary:
            if out:
                out.append("_")
            boundary = False
        out.append(ch.lower())
    return "".join(out)


class _Atoms:
    """`atoms.Ok` — the atom `ok`; any capitalized name resolves to its snake_case atom."""

    def __getattr__(self, name: str) -> Atom:
        return Atom(snake_case(name))


atoms = _Atoms()


def rewrite_for_cpython(source: str) -> str:
    """`Ok` → `atoms.Ok` for every capitalized NAME token, leaving strings alone."""
    out = []
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type == tokenize.NAME and _CAPS.match(tok.string) and tok.string not in KEPT:
            out.append((tokenize.NAME, "atoms." + tok.string))
        else:
            out.append((tok.type, tok.string))
    return tokenize.untokenize(out)


def run_cpython(source: str, function: str = "main") -> str:
    """Run the program's function under CPython with the atom shim; return stdout."""
    code = compile(rewrite_for_cpython(source), "<differential>", "exec")
    ns = {"atoms": atoms}
    exec(code, ns)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        ns[function]()
    return buf.getvalue()
