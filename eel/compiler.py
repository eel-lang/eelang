"""The compilation pipeline: source → frontend/checks/analysis → forms → .beam.

There is no IR, no daemon and no incremental manifest: a build compiles every file in
``src/`` and ``eel_rt`` into the project's ebin.
"""

from __future__ import annotations

import atexit
import base64
import pathlib
import re
import subprocess
import tempfile

from . import analysis, checks, emit, etf, frontend, toolchain
from .errors import CompilerBug, EelError, nesting_limit
from .term import Atom, term_to_erlang

ESCRIPT = pathlib.Path(__file__).parent / "eel_compile.escript"

# The runtime is an OTP application next to the Python package; the old package-data
# location is kept as a fallback for an installed wheel.
_PACKAGE = pathlib.Path(__file__).resolve().parent
_RUNTIME_CANDIDATES = (
    _PACKAGE.parent / "eel_rt" / "src" / "eel_rt.erl",
    _PACKAGE / "runtime" / "eel_rt.erl",
)

#: Compatibility alias: the runtime source file when it exists.
RUNTIME = next(
    (candidate for candidate in _RUNTIME_CANDIDATES if candidate.exists()),
    _RUNTIME_CANDIDATES[0],
)


def _runtime_path() -> pathlib.Path:
    for candidate in _RUNTIME_CANDIDATES:
        if candidate.exists():
            return candidate
    raise EelError("eel_rt.erl is not found next to the compiler")


def _wrap(path: str, exc: EelError) -> EelError:
    msg = str(exc)
    if msg.startswith(f"{path}:"):
        return exc
    if exc.line is not None:
        return EelError(f"{path}:{exc.line}: {msg}", exc.line)
    return EelError(f"{path}: {msg}", exc.line)


def parse_source(
    source: str, path: str, name: str | None = None, *, abs_path: str | None = None
):
    """A source → a checked, analysed :class:`frontend.ParsedModule`."""
    try:
        with nesting_limit(path):
            module = frontend.parse_module(source, path, name, abs_path=abs_path)
            checks.check(module)
            analysis.analyze(module)
            return module
    except EelError as exc:
        wrapped = _wrap(path, exc)
        if wrapped is exc:
            raise
        raise wrapped from exc


def compile_source(
    source: str, path: str, name: str | None = None, *, abs_path: str | None = None
) -> list:
    """A source → Erlang abstract forms (as Python values)."""
    try:
        module = parse_source(source, path, name, abs_path=abs_path)
        with nesting_limit(path):
            return emit.module_forms(module)
    except EelError as exc:
        wrapped = _wrap(path, exc)
        if wrapped is exc:
            raise
        raise wrapped from exc


def module_name(relative_path: pathlib.PurePath) -> str:
    """``src/hello.eel`` → ``hello`` (a module's Erlang atom)."""
    return pathlib.Path(relative_path).stem


def _escript() -> str:
    found = toolchain.find_escript()
    if found is None:
        raise EelError("escript is not found — install Erlang/OTP or add its bin to PATH")
    return found


def _payload(reply: str) -> str:
    return base64.b64decode(reply.split(" ", 1)[1]).decode("utf-8").strip()


def _error(text: str) -> EelError:
    if "this is a compiler bug" in text:
        return CompilerBug(text)
    return EelError(text)


class CompilerProcess:
    """An escript inside the process: requests go over stdin, replies over stdout."""

    def __init__(self) -> None:
        self._proc: subprocess.Popen | None = None
        self.starts = 0

    def _ensure(self) -> subprocess.Popen:
        if self._proc is None or self._proc.poll() is not None:
            self._proc = subprocess.Popen(
                [_escript(), str(ESCRIPT)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
            )
            self.starts += 1
        return self._proc

    def runtime(self, source: str, ebin: str) -> None:
        """Compile `eel_rt.erl` into ebin through the in-process escript."""
        self._send((Atom("runtime"), str(source), str(ebin)))

    def compile(self, forms_path: pathlib.Path, erl: bool) -> None:
        """Compile an ETF blob of forms; errors are EelError with the escript's text."""
        self._send(
            (Atom("compile"), str(forms_path), Atom("true") if erl else Atom("false"))
        )

    def pp(self, forms_path: pathlib.Path) -> str:
        """Pretty-print an ETF blob of forms with `erl_pp:form/1`."""
        reply = self._request((Atom("pp"), str(forms_path)))
        if reply == "OK":
            return ""
        if reply.startswith("OK "):
            text = _payload(reply)
            return text if text.endswith("\n") else text + "\n"
        if reply.startswith("ERR "):
            raise _error(_payload(reply))
        raise EelError(f"unexpected compiler reply: {reply!r}")

    def _request(self, request) -> str:
        proc = self._ensure()
        encoded = term_to_erlang(request) + ".\n"
        try:
            proc.stdin.write(encoded)
            proc.stdin.flush()
            line = proc.stdout.readline()
        except (BrokenPipeError, OSError) as exc:
            raise EelError("compiler process died") from exc
        if not line:
            stderr = proc.stderr.read().strip() if proc.stderr else ""
            raise EelError(stderr or "compiler process exited")
        return line.rstrip("\n")

    def _send(self, request) -> None:
        reply = self._request(request)
        if reply == "OK":
            return
        if reply.startswith("ERR "):
            raise _error(_payload(reply))
        raise EelError(f"unexpected compiler reply: {reply!r}")

    def close(self) -> None:
        if self._proc is None:
            return
        try:
            self._proc.stdin.close()
        except OSError:
            pass
        try:
            self._proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self._proc.kill()
        self._proc = None


COMPILER = CompilerProcess()
atexit.register(COMPILER.close)


def _null_daemon() -> None:
    """Compatibility placeholder: the new era has no compiler daemon."""


class _NoDaemon:
    @staticmethod
    def ping():
        return None

    @staticmethod
    def stop():
        return False


DAEMON = _NoDaemon()
DaemonUnavailable = RuntimeError


def compile_forms_to_beam(
    forms: list, source_path: str, out_beam: pathlib.Path
) -> None:
    """Write a single module's forms to ``out_beam`` through the Erlang helper."""
    out_beam = pathlib.Path(out_beam)
    out_beam.parent.mkdir(parents=True, exist_ok=True)
    base = out_beam
    if base.suffix == ".beam":
        base = base.with_suffix("")
    with tempfile.TemporaryDirectory(prefix="eel-compile-") as d:
        blob = pathlib.Path(d) / "forms.etf"
        blob.write_bytes(etf.encode([(str(base), forms, source_path)]))
        COMPILER.compile(blob, False)
    actual = pathlib.Path(str(base) + ".beam")
    if actual != out_beam and actual.exists() and not out_beam.exists():
        actual.replace(out_beam)


def forms_to_erl_text(forms: list, source_path: str) -> str:
    """Pretty-print forms with the Erlang helper (`--erl`)."""
    with tempfile.TemporaryDirectory(prefix="eel-pp-") as d:
        blob = pathlib.Path(d) / "forms.etf"
        blob.write_bytes(etf.encode(forms))
        return COMPILER.pp(blob)


def build(
    root: str | pathlib.Path,
    *,
    erl: bool = False,
    dump_forms: bool = False,
    daemon: bool = True,
    force: bool = False,
) -> pathlib.Path:
    """Compile ``src/*.eel`` (flat) plus ``eel_rt`` into
    ``build/dev/erlang/<project>/ebin``.  ``force`` and ``daemon`` are accepted as
    compatibility no-ops."""
    root = pathlib.Path(root).resolve()
    src = root / "src"
    if not src.is_dir():
        raise EelError(f"no src/ directory in {root}")
    app = root.name
    out = root / "build" / "dev" / "erlang" / app
    artefacts = out / "_eel_artefacts"
    ebin = out / "ebin"
    artefacts.mkdir(parents=True, exist_ok=True)
    ebin.mkdir(parents=True, exist_ok=True)

    jobs = []
    modules = []
    abstr = {}
    for path in sorted(src.glob("*.eel"), key=lambda p: p.name):
        if not path.is_file():
            continue
        display = path.relative_to(root).as_posix()
        try:
            canonical, atom = frontend.module_from_file(path)
        except EelError as exc:
            raise _wrap(display, exc) from exc
        source = path.read_text(encoding="utf-8")
        forms = compile_source(
            source, display, canonical, abs_path=str(path.resolve())
        )
        jobs.append((str(ebin / atom), forms, display))
        modules.append(atom)
        if dump_forms:
            abstr[atom] = "".join(
                term_to_erlang(form) + ".\n" for form in forms
            )

    if jobs:
        forms_path = artefacts / "forms.etf"
        forms_path.write_bytes(etf.encode(jobs))
        COMPILER.compile(forms_path, erl)
    else:
        (artefacts / "forms.etf").write_bytes(etf.encode([]))
    for atom, text in abstr.items():
        (artefacts / f"{atom}.abstr").write_text(text)

    runtime = _runtime_path()
    COMPILER.runtime(str(runtime), str(ebin))
    _write_runtime_app(runtime, ebin)

    # remove stale beams/erls from modules that disappeared (never eel_rt)
    current = set(modules)
    for stale in list(ebin.glob("*.beam")) + list(ebin.glob("*.erl")):
        if stale.stem not in current and stale.stem != "eel_rt":
            stale.unlink(missing_ok=True)

    app_spec = (
        Atom("application"),
        Atom(app),
        [
            (Atom("vsn"), "0.1.0"),
            (Atom("modules"), [Atom(m) for m in modules]),
            (Atom("registered"), []),
            (Atom("applications"), [Atom("kernel"), Atom("stdlib"), Atom("eel_rt")]),
        ],
    )
    (ebin / f"{app}.app").write_text(term_to_erlang(app_spec) + ".\n")
    return out


def _write_runtime_app(runtime: pathlib.Path, ebin: pathlib.Path) -> None:
    """Write ``eel_rt.app`` next to the runtime beam.

    The project application lists ``eel_rt`` among its dependencies, and the
    application API (``app(EelRt).ensure_started()`` and friends) looks the
    resource up through the code path.  The source of truth for its metadata is
    ``eel_rt.app.src``; only the (empty) module list is filled in here.
    """
    source = runtime.with_name("eel_rt.app.src")
    if source.exists():
        text = source.read_text(encoding="utf-8")
        text = re.sub(
            r"\{modules\s*,\s*\[\s*\]\}", "{modules, [eel_rt]}", text, count=1
        )
        (ebin / "eel_rt.app").write_text(text, encoding="utf-8")
        return
    app_spec = (
        Atom("application"),
        Atom("eel_rt"),
        [
            (Atom("description"), "eel language runtime"),
            (Atom("vsn"), "0.5.0"),
            (Atom("registered"), []),
            (Atom("applications"), [Atom("kernel"), Atom("stdlib")]),
            (Atom("env"), []),
            (Atom("modules"), [Atom("eel_rt")]),
        ],
    )
    (ebin / "eel_rt.app").write_text(term_to_erlang(app_spec) + ".\n")
