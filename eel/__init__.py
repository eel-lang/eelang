"""Eel — Python syntax, Erlang semantics (the new era compiler)."""

from importlib import metadata
from pathlib import Path
import tomllib


def _version() -> str:
    try:
        return metadata.version("eelang")
    except metadata.PackageNotFoundError:
        pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
        return tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["version"]


__version__ = _version()
