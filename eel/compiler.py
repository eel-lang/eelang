"""The compilation pipeline: source → frontend/checks/analysis → forms → .beam.

There is no IR, no daemon and no incremental manifest: a build compiles every file in
``src/`` and ``eel_rt`` into the project's ebin.
"""

from __future__ import annotations

import atexit
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import threading

from . import __version__, analysis, checks, emit, etf, frontend, toolchain
from .rpc import FrameClient, RpcError, accept_loopback, listen_loopback
from .errors import CompilerBug, EelError, nesting_limit
from .term import Atom, term_to_erlang

ESCRIPT = pathlib.Path(__file__).parent / "eel_compile.escript"

# Runtime source candidates: inside an installed wheel package first, then the checkout.
_PACKAGE = pathlib.Path(__file__).resolve().parent
_RUNTIME_CANDIDATES = (
    _PACKAGE / "runtime" / "eel_rt.erl",
    _PACKAGE.parent / "eel_rt" / "src" / "eel_rt.erl",
)


def _runtime_path() -> pathlib.Path:
    for candidate in _RUNTIME_CANDIDATES:
        if candidate.exists():
            return candidate
    raise EelError("eel_rt runtime source not found in package or checkout")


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


def _error(text: str) -> EelError:
    if "this is a compiler bug" in text:
        return CompilerBug(text)
    return EelError(text)


class CompilerProcess:
    """Binary ETF frame compiler helper process over FrameClient."""

    def __init__(self) -> None:
        self._proc: subprocess.Popen | None = None
        self._client: FrameClient | None = None
        self._lock = threading.RLock()
        self.starts = 0

    def _ensure(self) -> FrameClient:
        with self._lock:
            if (
                self._client is not None
                and not self._client._closed
                and self._proc is not None
                and self._proc.poll() is None
            ):
                return self._client
            if self._client is not None:
                try:
                    self._client.close()
                except Exception:
                    pass
            lsock, port = listen_loopback()
            self._proc = subprocess.Popen(
                [_escript(), str(ESCRIPT), str(port)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            try:
                sock = accept_loopback(lsock, timeout=15.0)
            except Exception:
                try:
                    self._proc.kill()
                    self._proc.wait(timeout=5)
                except Exception:
                    pass
                raise EelError("compiler process did not connect over loopback")
            client = FrameClient(self._proc, default_timeout=30.0, sock=sock)
            self._client = client
            self.starts += 1
            return client

    def _drop_client(self) -> None:
        client, self._client = self._client, None
        self._proc = None
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    def _call(self, tail: tuple, timeout: float):
        with self._lock:
            client = self._ensure()
            try:
                status, payload, _extra = client.request(tail, timeout=timeout)
            except RpcError as exc:
                self._drop_client()
                label = "compiler process timed out" if "timed out" in str(exc) else "compiler process exited"
                raise EelError(f"{label}: {exc}") from exc
            if status == Atom("ok"):
                return payload
            if isinstance(payload, (bytes, bytearray)):
                text = bytes(payload).decode("utf-8", errors="replace")
            else:
                text = str(payload)
            raise _error(text)

    def compile(self, forms_path: pathlib.Path, erl: bool) -> None:
        self._call(
            (Atom("compile"), str(forms_path), Atom("true") if erl else Atom("false")),
            timeout=120.0,
        )

    def runtime(self, source: str, ebin: str) -> None:
        self._call((Atom("runtime"), str(source), str(ebin)), timeout=30.0)

    def pp(self, forms_path: pathlib.Path) -> str:
        payload = self._call((Atom("pp"), str(forms_path)), timeout=30.0)
        text = bytes(payload).decode("utf-8")
        if not text:
            return ""
        return text if text.endswith("\n") else text + "\n"

    def close(self) -> None:
        with self._lock:
            client, self._client = self._client, None
            proc, self._proc = self._proc, None
            if client is not None:
                try:
                    client.close()
                except Exception:
                    pass
            elif proc is not None:
                try:
                    if proc.stdin is not None:
                        proc.stdin.close()
                    proc.wait(timeout=5)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass


COMPILER = CompilerProcess()
atexit.register(COMPILER.close)


def compile_forms_to_beam(
    forms: list, source_path: str, out_beam: pathlib.Path
) -> None:
    """Write a single module's forms to ``out_beam`` through the Erlang helper."""
    out_beam = pathlib.Path(out_beam)
    out_beam.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="eel-compile-") as d:
        stage_base = pathlib.Path(d) / out_beam.stem
        blob = pathlib.Path(d) / "forms.etf"
        blob.write_bytes(etf.encode([(str(stage_base), forms, source_path)]))
        COMPILER.compile(blob, False)
        actual = pathlib.Path(str(stage_base) + ".beam")
        shutil.move(str(actual), str(out_beam))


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
    """Atomically build ``src/*.eel`` and ``eel_rt`` into ``ebin`` via a staging dir.

    ``daemon`` and ``force`` are compatibility no-ops.
    """
    root = pathlib.Path(root).resolve()
    src = root / "src"
    if not src.is_dir():
        raise EelError(f"no src/ directory in {root}")
    app = root.name
    out = root / "build" / "dev" / "erlang" / app
    artefacts = out / "_eel_artefacts"
    ebin = out / "ebin"
    artefacts.mkdir(parents=True, exist_ok=True)

    stage = artefacts / "stage"
    shutil.rmtree(stage, ignore_errors=True)
    stage_ebin = stage / "ebin"
    stage_ebin.mkdir(parents=True, exist_ok=True)
    try:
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
            try:
                source = path.read_text(encoding="utf-8-sig")
            except (OSError, UnicodeError) as exc:
                raise EelError(f"cannot read {display}: {exc}", 1) from exc
            forms = compile_source(
                source, display, canonical, abs_path=str(path.resolve())
            )
            jobs.append((str(stage_ebin / atom), forms, display))
            modules.append(atom)
            if dump_forms:
                abstr[atom] = "".join(term_to_erlang(form) + ".\n" for form in forms)

        forms_path = stage / "forms.etf"
        forms_path.write_bytes(etf.encode(jobs))
        COMPILER.compile(forms_path, erl)

        runtime = _runtime_path()
        COMPILER.runtime(str(runtime), str(stage_ebin))
        _write_runtime_app(runtime, stage_ebin)

        app_spec = (
            Atom("application"),
            Atom(app),
            [
                (Atom("vsn"), __version__),
                (Atom("modules"), [Atom(m) for m in modules]),
                (Atom("registered"), []),
                (Atom("applications"), [Atom("kernel"), Atom("stdlib"), Atom("eel_rt")]),
            ],
        )
        (stage_ebin / f"{app}.app").write_text(
            term_to_erlang(app_spec) + ".\n", encoding="utf-8"
        )
        for atom, text in abstr.items():
            (artefacts / f"{atom}.abstr").write_text(text, encoding="utf-8")

        ebin.mkdir(parents=True, exist_ok=True)
        patterns = ["*.beam", "*.app"] + (["*.erl"] if erl else [])
        for pattern in patterns:
            for src_file in sorted(stage_ebin.glob(pattern)):
                os.replace(str(src_file), str(ebin / src_file.name))
        current = set(modules)
        for stale in list(ebin.glob("*.beam")) + list(ebin.glob("*.erl")):
            if stale.stem not in current and stale.stem != "eel_rt":
                stale.unlink(missing_ok=True)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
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
        text = re.sub(r'\{vsn\s*,\s*"[^"]*"\}', f'{{vsn, "{__version__}"}}', text, count=1)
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
            (Atom("vsn"), __version__),
            (Atom("registered"), []),
            (Atom("applications"), [Atom("kernel"), Atom("stdlib")]),
            (Atom("env"), []),
            (Atom("modules"), [Atom("eel_rt")]),
        ],
    )
    (ebin / "eel_rt.app").write_text(term_to_erlang(app_spec) + ".\n")
