"""The CPython differential oracle.

One program, valid in both worlds, must print the same under CPython and under eel.
Capitalized names are atoms in eel, so for the CPython run they are rewritten into
`atoms.<name>` constants; the shim compares them to their atom name and displays them
as the capitalized spelling, which is what `print` and `repr` show in eel. True/False/
None are left alone.
"""

from __future__ import annotations

import contextlib
import io
import re
import sys
import tokenize
import types

from eel.frontend import snake_case

#: Names that CPython keeps for itself (they print as True/False/None, not true/false/nil).
KEPT = {"True", "False", "None"}

_CAPS = re.compile(r"^[A-Z][a-zA-Z0-9_]*$")


class Atom:
    """A bare atom constant: it compares by its atom name (`ok`) and is displayed as its
    capitalized spelling (`Ok`) — in eel `str` and `repr` of an atom are the same."""

    __slots__ = ("name", "spelling")

    def __init__(self, spelling: str):
        self.spelling = spelling
        self.name = snake_case(spelling)

    def __eq__(self, other):
        if isinstance(other, Atom):
            return self.name == other.name
        return self.name == other

    def __hash__(self):
        return hash(self.name)

    def __str__(self):
        return self.spelling

    def __repr__(self):
        return self.spelling


class _Atoms:
    """`atoms.Ok` — the atom `ok`; any capitalized name resolves to its snake_case atom."""

    def __getattr__(self, name: str) -> Atom:
        return Atom(name)


atoms = _Atoms()

#: Capitalized module names known to the oracle → Python shim functions.
#: Minimum set from the spec: Lists.map/2.
MODULE_SHIMS: dict[str, dict[str, object]] = {
    "Lists": {"map": lambda f, xs: [f(x) for x in xs]},
}


def rewrite_for_cpython(source: str) -> str:
    """`Ok` → `atoms.Ok` for every capitalized NAME token, leaving strings alone.

    A capitalized name that is a known module (`Lists.map(...)`) stays a module name;
    the shim module is put into the namespace by the runner."""
    out = []
    tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    for i, tok in enumerate(tokens):
        if (
            tok.type == tokenize.NAME
            and _CAPS.match(tok.string)
            and tok.string not in KEPT
            and tok.string not in MODULE_SHIMS
        ):
            out.append((tokenize.NAME, "atoms." + tok.string))
        else:
            out.append((tok.type, tok.string))
    return tokenize.untokenize(out)


def _make_module_shims() -> dict:
    out = {}
    for name, funcs in MODULE_SHIMS.items():
        module = types.SimpleNamespace(**funcs)
        out[name] = module
    return out


def run_cpython(source: str, function: str = "main") -> str:
    """Run the program's function under CPython with the atom shim; return stdout."""
    code = compile(rewrite_for_cpython(source), "<differential>", "exec")
    ns = {"atoms": atoms, **_make_module_shims()}
    exec(code, ns)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        ns[function]()
    return buf.getvalue()
