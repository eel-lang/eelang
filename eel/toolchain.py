"""Where Erlang is: the one place that looks for `escript` and `erl`.

Erlang is often installed without being put on PATH (on Windows especially), so nothing
else in the package calls ``shutil.which`` on its own — the compiler, the REPL, the kernel
and `eel run` all come through here.
"""

from __future__ import annotations

import os
import pathlib
import shutil

#: Where Erlang keeps its executables; the PATH is tried first.
_ERLANG_DIRS = (
    "C:/Program Files/Erlang OTP",
    "C:/Program Files (x86)/Erlang OTP",
    "C:/Program Files/erl*",
    "C:/Program Files (x86)/erl*",
    "C:/tools/erlang*",
    "~/scoop/apps/erlang*/current",
    "~/AppData/Local/Programs/erlang*",
    "/usr/lib/erlang",
    "/usr/local/lib/erlang",
    "/opt/homebrew/opt/erlang",
    "/usr/local/opt/erlang",
    "~/.asdf/installs/erlang/*",
    "~/kerl/*",
)


def erlang_bin() -> pathlib.Path | None:
    """The directory holding `escript`/`erl`: PATH first, then the usual install locations."""
    found = shutil.which("escript")
    if found:
        return pathlib.Path(found).parent
    name = "escript.exe" if os.name == "nt" else "escript"
    for pattern in _ERLANG_DIRS:
        roots = (sorted(pathlib.Path(".").glob(pattern)) if "*" in pattern
                 else [pathlib.Path(pattern).expanduser()])
        for root in roots:
            candidate = root / "bin" / name
            if candidate.exists():
                return candidate.parent
            if (root / name).exists():
                return root
    return None


def find_escript() -> str | None:
    """The escript executable, or None when there is no Erlang to compile with."""
    return _find("escript")


def find_erl() -> str | None:
    """The erl executable, or None when there is no Erlang to run."""
    return _find("erl")


def _find(tool: str) -> str | None:
    found = shutil.which(tool)
    if found:
        return found
    directory = erlang_bin()
    if directory is None:
        return None
    name = f"{tool}.exe" if os.name == "nt" else tool
    candidate = directory / name
    return str(candidate) if candidate.exists() else None
