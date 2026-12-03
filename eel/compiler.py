"""The compilation pipeline: source → IR → checks → forms → .beam."""

from __future__ import annotations

import atexit
import base64
import hashlib
import json
import os
import pathlib
import socket
import subprocess
import time

from . import checks, emit, etf, frontend, toolchain
from .errors import CompilerBug, EelError, nesting_limit
from .term import Atom, term_to_erlang

ESCRIPT = pathlib.Path(__file__).parent / "eel_compile.escript"
RUNTIME = pathlib.Path(__file__).parent / "runtime" / "eel_rt.erl"

#: The "client ↔ escript" protocol version; on a mismatch the daemon is restarted.
PROTOCOL = 2

#: The build-artefact format version: bump it and the old manifest is invalidated.
BUILD_FORMAT = 2

#: Sources that affect the build result: their hash invalidates the manifest.
_BUILDER_SOURCES = (
    "compiler.py",
    "frontend.py",
    "ir.py",
    "visit.py",
    "analysis.py",
    "emit.py",
    "forms.py",
    "checks.py",
    "etf.py",
    "term.py",
    "eel_compile.escript",
)

_FINGERPRINT: str | None = None

_CACHE = pathlib.Path(
    os.environ.get("XDG_CACHE_HOME") or pathlib.Path.home() / ".cache"
) / "eel"


def parse_source(source: str, path: str, name: str):
    """A source → IR; every error carries the `.eel` path."""
    with nesting_limit(path):
        try:
            module = frontend.parse_module(source, path, name)
            checks.check(module)
            return module
        except EelError as e:
            msg = str(e)
            if not msg.startswith(f"{path}:"):
                raise EelError(f"{path}:{msg}") from e
            raise


def compile_source(source: str, path: str, name: str) -> list:
    """A source → Erlang forms (Python values)."""
    with nesting_limit(path):
        return emit.module_forms(parse_source(source, path, name))


def module_name(relative_path: pathlib.PurePath) -> str:
    """``src/a/b/c.eel`` → ``a@b@c``; ``src/hello.eel`` → ``hello``."""
    return "@".join(relative_path.with_suffix("").parts)


def builder_fingerprint() -> str:
    """A hash of the compiler sources: change code generation and everything is rebuilt."""
    global _FINGERPRINT
    if _FINGERPRINT is None:
        digest = hashlib.sha256()
        package = pathlib.Path(__file__).parent
        for name in _BUILDER_SOURCES:
            digest.update((package / name).read_bytes())
        _FINGERPRINT = digest.hexdigest()
    return _FINGERPRINT


def _load_manifest(path: pathlib.Path, builder: str) -> dict:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    if data.get("format") != BUILD_FORMAT or data.get("builder") != builder:
        return {}
    modules = data.get("modules")
    return modules if isinstance(modules, dict) else {}


def _save_manifest(path: pathlib.Path, builder: str, modules: dict) -> None:
    payload = {"format": BUILD_FORMAT, "builder": builder, "modules": dict(sorted(modules.items()))}
    path.write_text(json.dumps(payload, indent=1) + "\n")


def _install_key() -> str:
    """A key by escript path: different eel installations get different daemons."""
    return hashlib.sha1(str(ESCRIPT.resolve()).encode("utf-8")).hexdigest()[:12]


def daemon_socket() -> pathlib.Path:
    return _CACHE / f"compiler-{_install_key()}.sock"


def daemon_pid_file() -> pathlib.Path:
    return _CACHE / f"compiler-{_install_key()}.pid"


def daemon_log() -> pathlib.Path:
    return _CACHE / f"compiler-{_install_key()}.log"


def _daemon_pid() -> str | None:
    """The pid the pid file names — None when there is no pid file."""
    try:
        return daemon_pid_file().read_text().strip()
    except OSError:
        return None


class DaemonUnavailable(RuntimeError):
    """The daemon is unreachable — we may silently fall back to an in-process escript."""


def _escript() -> str:
    """The escript executable — the one lookup both compilers share."""
    found = toolchain.find_escript()
    if found is None:
        raise EelError("escript is not found — install Erlang/OTP or add its bin to PATH")
    return found


def _payload(reply: str) -> str:
    """The text behind an ``OK …`` / ``ERR …`` reply: base64 of UTF-8."""
    return base64.b64decode(reply.split(" ", 1)[1]).decode("utf-8").strip()


def _error(text: str) -> EelError:
    """The escript's text as an error: the generated Erlang being rejected is never
    the user's fault."""
    if "this is a compiler bug" in text:
        return CompilerBug(text)
    return EelError(text)


class CompilerDaemon:
    """A background escript on a unix socket: it lives until asked to stop.

    The first `build` starts it, later commands (from other processes too)
    reuse the Erlang VM already running. The daemon is detached — it outlives
    the command that started it — and exits by itself after an idle period.

    It serves one request at a time, so a reply can take long: a big build
    compiles for more than a few seconds, and a second client waits for the
    first one's job. The client waits for the reply (:attr:`timeout`) instead
    of giving up — an impatient timeout made it compile everything again
    in-process, beside the daemon still doing the same work.
    """

    #: How long to wait for a reply. A daemon that died is known at once (the
    #: socket closes); this only bounds the wait for one that is busy or hung.
    timeout = 600.0

    def __init__(self) -> None:
        self._proc: subprocess.Popen | None = None

    # --- transport ---

    def _connect(self) -> socket.socket:
        try:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        except (AttributeError, OSError) as exc:  # a platform without unix sockets
            raise DaemonUnavailable(str(exc)) from exc
        sock.settimeout(self.timeout)
        try:
            sock.connect(str(daemon_socket()))
        except OSError as exc:
            sock.close()
            raise DaemonUnavailable(str(exc)) from exc
        return sock

    def _request(self, term) -> str:
        """Send a request and return the reply line (``OK …`` / ``ERR …``)."""
        line = term_to_erlang(term) + ".\n"
        try:
            sock = self._connect()
        except DaemonUnavailable:
            raise
        try:
            sock.sendall(line.encode("utf-8"))
            chunks = []
            while not chunks or not chunks[-1].endswith(b"\n"):
                chunk = sock.recv(65536)
                if not chunk:
                    raise DaemonUnavailable("compiler daemon closed the connection")
                chunks.append(chunk)
        except OSError as exc:
            raise DaemonUnavailable(str(exc)) from exc
        finally:
            sock.close()
        return b"".join(chunks).decode("utf-8").rstrip("\n")

    # --- control ---

    @staticmethod
    def available() -> bool:
        """Whether this platform has unix sockets — the daemon's transport."""
        return hasattr(socket, "AF_UNIX")

    @classmethod
    def fingerprint(cls) -> str:
        """The escript's own source: a daemon of another build is restarted, never reused."""
        return hashlib.sha1(ESCRIPT.read_bytes()).hexdigest()[:12]

    def ping(self) -> dict | None:
        """``{"version": "2", "compiled": "5", "build": "…"}``, or None when the daemon
        does not answer."""
        try:
            reply = self._request((Atom("ping"),))
        except DaemonUnavailable:
            return None
        if not reply.startswith("OK"):
            return None
        info = {}
        for chunk in _payload(reply).split():
            key, _, value = chunk.partition("=")
            info[key] = value
        return info

    def start(self) -> dict:
        """Start the daemon and wait until it is ready."""
        daemon_socket().parent.mkdir(parents=True, exist_ok=True)
        for stale in (daemon_socket(), daemon_pid_file()):
            try:
                stale.unlink()
            except FileNotFoundError:
                pass
        with open(daemon_log(), "ab") as log:
            # detached: no stdin pipe to tie the daemon to this process — it serves the
            # next commands too, and exits by itself when none comes for a while
            self._proc = subprocess.Popen(
                [_escript(), str(ESCRIPT), "--daemon", str(daemon_socket()),
                 str(daemon_pid_file()), self.fingerprint()],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=log,
                start_new_session=True,
                close_fds=True,
            )
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            info = self.ping()
            if info is not None:
                return info
            time.sleep(0.02)
        raise DaemonUnavailable(
            f"compiler daemon did not start (see {daemon_log()})"
        )

    def ensure(self) -> dict:
        """A live daemon of the right version — or start a new one."""
        info = self.ping()
        if info is not None and info.get("version") == str(PROTOCOL):
            if info.get("build") == self.fingerprint():
                return info
        if info is not None:  # another protocol version or another escript — restart it
            self.stop()
        return self.start()

    def stop(self) -> bool:
        """Ask the daemon to exit. It removes its own socket and pid file; they are
        removed here only when it did not — and no other daemon has taken its place."""
        owner = _daemon_pid()
        stopped = False
        try:
            stopped = self._request((Atom("stop"),)) == "OK"
        except DaemonUnavailable:
            pass
        if self._proc is not None:
            try:
                self._proc.wait(timeout=5)  # a daemon this process started: reap it
            except subprocess.TimeoutExpired:
                self._proc.kill()
            self._proc = None
        if _daemon_pid() == owner:  # nobody else's: the daemon left it behind, or never existed
            for path in (daemon_socket(), daemon_pid_file()):
                try:
                    path.unlink()
                except FileNotFoundError:
                    pass
        return stopped

    def runtime(self, source: str, ebin: str, *, autostart: bool = False) -> None:
        """Compile the runtime module through the daemon (``autostart`` as in :meth:`compile`)."""
        if self.ping() is None:
            if not autostart:
                raise DaemonUnavailable("compiler daemon is not running")
            self.ensure()
        self._request((Atom("runtime"), source, ebin))

    def compile(self, forms_path: pathlib.Path, erl: bool, *, autostart: bool = False) -> None:
        """Compile a blob through the daemon.

        ``autostart`` — start the daemon when none is running (a build does); without it a
        missing daemon is `DaemonUnavailable`, and the caller builds in-process.
        """
        if self.ping() is None:
            if not autostart:
                raise DaemonUnavailable("compiler daemon is not running")
            self.ensure()
        reply = self._request(
            (Atom("compile"), str(forms_path), Atom("true") if erl else Atom("false"))
        )
        if reply == "OK":
            return
        if reply.startswith("ERR "):
            raise _error(_payload(reply))
        raise DaemonUnavailable(f"unexpected compiler reply: {reply!r}")


class CompilerProcess:
    """An escript inside the process: the fallback path and `--no-daemon`."""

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
        self._send((Atom("runtime"), source, ebin))

    def compile(self, forms_path: pathlib.Path, erl: bool) -> None:
        """Compile an ETF blob of forms; errors are EelError with the escript's text."""
        self._send(
            (Atom("compile"), str(forms_path), Atom("true") if erl else Atom("false"))
        )

    def _send(self, request) -> None:
        proc = self._ensure()
        request = term_to_erlang(request)
        try:
            proc.stdin.write(request + ".\n")
            proc.stdin.flush()
            line = proc.stdout.readline()
        except (BrokenPipeError, OSError) as exc:
            raise EelError("compiler process died") from exc
        if not line:
            stderr = proc.stderr.read().strip() if proc.stderr else ""
            raise EelError(stderr or "compiler process exited")
        reply = line.rstrip("\n")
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


DAEMON = CompilerDaemon()
COMPILER = CompilerProcess()
atexit.register(COMPILER.close)


def _beam_ok(ebin: pathlib.Path, name: str, artefacts: pathlib.Path, erl: bool, dump: bool) -> bool:
    """The artefacts a module needs are all present."""
    if not (ebin / f"{name}.beam").exists():
        return False
    if erl and not (ebin / f"{name}.erl").exists():
        return False
    if dump and not (artefacts / f"{name}.abstr").exists():
        return False
    return True


def _project_deps(module, sources: dict) -> set:
    """The project modules this one imports (Erlang modules are not project modules)."""
    out = set()
    for entry in module.imports.values():
        candidate = entry[1]  # ('fun', module, name) | ('mod', module)
        if candidate in sources:
            out.add(candidate)
    return out


def _with_dependents(changed: set, entries: dict) -> set:
    """`changed` plus every module that imports a changed one, transitively."""
    result = set(changed)
    while True:
        more = {
            name for name, entry in entries.items()
            if name not in result and set(entry["imports"]) & result
        }
        if not more:
            return result
        result |= more


def _check_cross_module_calls(parsed: dict, entries: dict) -> None:
    """A call of a project module's function is checked against the export index:
    both `from a import f` → `f(...)` and `import a as u` → `u.f(...)`.

    ``parsed`` — {name: ir.Module}, one parse per module per build."""
    for name, module in parsed.items():
        source_path = entries[name]["source"]
        for f in module.functions:
            with nesting_limit(source_path):
                records = emit.calls_of(f)
            for record in records:
                if record[0] == "call":
                    _, call, arity, line = record
                    for entry in module.imports.values():
                        if entry[0] != "fun" or entry[1] not in entries:
                            continue
                        if entry[2] != call:
                            continue
                        _check_export(entries[entry[1]], entry[1], call, arity,
                                      source_path, line)
                else:
                    _, receiver, call, arity, line = record
                    entry = module.imports.get(receiver)
                    if entry is None or entry[0] != "mod" or entry[1] not in entries:
                        continue
                    _check_export(entries[entry[1]], entry[1], call, arity,
                                  source_path, line)


def _check_export(target_entry: dict, module: str, call: str, arity: int,
                  source_path: str, line: int) -> None:
    have = target_entry["exports"].get(call, [])
    if arity not in have:
        listing = ", ".join(f"{call}/{a}" for a in have) or "none"
        raise EelError(
            f"{source_path}:{line}: module {module} has no function "
            f"{call}/{arity} (has: {listing})"
        )


def _compile_runtime(source: str, ebin: str, daemon: bool) -> None:
    """Compile `eel_rt.erl` into the project's ebin (the runtime is plain Erlang source)."""
    if daemon:
        try:
            DAEMON.runtime(source, ebin, autostart=True)  # the first build starts the daemon
            return
        except DaemonUnavailable:
            pass
    COMPILER.runtime(source, ebin)


def build(
    root: str | pathlib.Path,
    *,
    erl: bool = False,
    dump_forms: bool = False,
    daemon: bool = True,
    force: bool = False,
) -> pathlib.Path:
    """Compile ``src/*.eel`` into ``build/dev/erlang/<app>/ebin``.

    ``erl`` — also write ``.erl`` next to each ``.beam``; ``dump_forms`` — write readable
    ``.abstr``; ``daemon`` — use the background daemon (otherwise an in-process escript);
    ``force`` — rebuild everything, ignoring the manifest (otherwise changed modules only).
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
    ebin.mkdir(parents=True, exist_ok=True)

    builder = builder_fingerprint()
    manifest_path = artefacts / "build.json"
    previous = _load_manifest(manifest_path, builder)  # {name: entry} or {}

    sources = {}
    for path in sorted(src.glob("**/*.eel")):
        rel = path.relative_to(src)
        # a module's path is written the same way on every platform: `src/a/b.eel`, as the
        # stack traces and the error messages show it
        sources[module_name(rel)] = (path, path.relative_to(root).as_posix(), path.read_text())

    modules = sorted(sources)
    current = {}
    jobs = []
    entries = {}
    parsed = {}
    for name in modules:
        path, source_path, source = sources[name]
        digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
        module = parse_source(source, str(source_path), name)   # one parse per module per build
        parsed[name] = module
        imports = _project_deps(module, sources)
        exports = {f.name: sorted({len(g.params) for g in module.functions if g.name == f.name})
                   for f in module.functions}
        entry = {
            "digest": digest,
            "imports": sorted(imports),
            "exports": {n: a for n, a in sorted(exports.items())},
            "source": str(source_path),
        }
        entries[name] = entry
        current[name] = entry

    changed = {name for name in modules
               if force or previous.get(name) != current[name]
               or not _beam_ok(ebin, name, artefacts, erl, dump_forms)}
    if changed:  # a changed module rebuilds everything that depends on it, transitively
        changed = _with_dependents(changed, current)

    for name in modules:
        if name in changed:
            _, source_path, _ = sources[name]
            with nesting_limit(str(source_path)):
                forms = emit.module_forms(parsed[name])
            jobs.append((name, forms, str(source_path)))
            if dump_forms:
                (artefacts / f"{name}.abstr").write_text(
                    "".join(term_to_erlang(form) + ".\n" for form in forms)
                )

    _check_cross_module_calls(parsed, entries)

    for gone in sorted(set(previous) - set(current)):   # the module was removed or renamed
        for stale in (ebin / f"{gone}.beam", ebin / f"{gone}.erl", artefacts / f"{gone}.abstr"):
            stale.unlink(missing_ok=True)

    runtime_beam = ebin / "eel_rt.beam"
    if force or not runtime_beam.exists() or runtime_beam.stat().st_mtime < RUNTIME.stat().st_mtime:
        _compile_runtime(str(RUNTIME), str(ebin), daemon)

    if jobs:
        forms_path = artefacts / "forms.etf"
        forms_path.write_bytes(
            etf.encode([(str(ebin / name), forms, source) for name, forms, source in jobs])
        )
        if daemon:
            try:
                DAEMON.compile(forms_path, erl, autostart=True)  # started on demand
            except DaemonUnavailable:
                COMPILER.compile(forms_path, erl)  # no unix sockets — build inside the process
        else:
            COMPILER.compile(forms_path, erl)

    _save_manifest(manifest_path, builder, current)

    app_spec = (
        Atom("application"),
        Atom(app),
        [
            (Atom("vsn"), "0.1.0"),
            (Atom("modules"), [Atom(m) for m in modules]),
            (Atom("registered"), []),
            (Atom("applications"), [Atom("kernel"), Atom("stdlib")]),
        ],
    )
    (ebin / f"{app}.app").write_text(term_to_erlang(app_spec) + ".\n")
    return out
