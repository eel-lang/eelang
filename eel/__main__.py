"""The eel CLI (in the spirit of gleam): subcommands; the first release knows only build."""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m eel")
    sub = parser.add_subparsers(dest="command", required=True)

    b = sub.add_parser("build", help="compile the src/ tree into build/dev/erlang")
    b.add_argument("dir", nargs="?", default=".", help="project root (default: .)")
    b.add_argument(
        "--erl",
        action="store_true",
        help="also write .erl source next to each .beam",
    )
    b.add_argument(
        "--dump-forms",
        action="store_true",
        help="also write readable .abstr forms (debugging)",
    )
    b.add_argument(
        "--no-daemon",
        action="store_true",
        help="compile in this process (no background server)",
    )
    b.add_argument(
        "--force",
        action="store_true",
        help="rebuild every module, ignoring the incremental manifest",
    )

    r = sub.add_parser("run", help="build the project and run a function of a module")
    r.add_argument("dir", nargs="?", default=".", help="project root (default: .)")
    r.add_argument("module", help="the module name (src/<module>.eel)")
    r.add_argument("function", help="the function to call")
    r.add_argument("arguments", nargs="*", help="arguments passed as strings")
    r.add_argument("--no-daemon", action="store_true", help="compile in this process")
    r.add_argument("--force", action="store_true", help="rebuild every module")

    sh = sub.add_parser("shell", help="an interactive eel session (the REPL in the terminal)")
    sh.add_argument("dir", nargs="?", default=None, help="project root to put on the code path")

    k = sub.add_parser("install-kernel", help="register the eel kernelspec for Jupyter")
    k.add_argument("action", nargs="?", choices=["install"], default="install")

    d = sub.add_parser("daemon", help="background build server and compiler daemon")
    d.add_argument("action", choices=["start", "stop", "status"])

    args = parser.parse_args(argv)
    if args.command == "build":
        return _build(args)
    if args.command == "run":
        return _run(args)
    if args.command == "shell":
        return _shell(args)
    if args.command == "install-kernel":
        return _install_kernel()
    if args.command == "daemon":
        return _daemon(args.action)
    return 1


def _install_kernel() -> int:
    """Write the kernelspec so `jupyter notebook` offers the Eel kernel."""
    try:
        from .kernel import install_kernelspec
    except ImportError as exc:  # ipykernel/jupyter_core are optional
        print(f"eel: {exc} — pip install ipykernel", file=sys.stderr)
        return 1
    print(f"kernelspec: {install_kernelspec()}")
    return 0


def _ebin(root) -> "pathlib.Path":
    import pathlib

    root = pathlib.Path(root).resolve()
    return root / "build" / "dev" / "erlang" / root.name / "ebin"


_MODULE_NAME = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_@"


def _run(args) -> int:
    """`eel run DIR MODULE FUNCTION [ARG …]` — build, then call the function with erl."""
    import shutil
    import subprocess

    from .compiler import build
    from .errors import EelError

    if not args.module or not all(c in _MODULE_NAME for c in args.module):
        print(f"eel: invalid module name {args.module!r}", file=sys.stderr)
        return 1
    if not args.function or not all(c in _MODULE_NAME and not c.isupper() for c in args.function):
        print(f"eel: invalid function name {args.function!r}", file=sys.stderr)
        return 1
    try:
        build(args.dir, daemon=not args.no_daemon, force=args.force)
    except EelError as exc:
        print(f"eel: {exc}", file=sys.stderr)
        return 1
    ebin = _ebin(args.dir)
    if not (ebin / f"{args.module}.beam").exists():
        print(f"eel: no module {args.module!r} in {args.dir}", file=sys.stderr)
        return 1
    erl = shutil.which("erl")
    if erl is None:
        print("eel: erl is not in PATH", file=sys.stderr)
        return 1
    arguments = ", ".join(_erl_string(a) for a in args.arguments)
    call = f"{args.module}:{args.function}({arguments})"
    script = f'io:format("~p~n", [{call}]), halt().'
    out = subprocess.run(
        [erl, "-noshell", "-pa", str(_ebin(args.dir)), "-eval", script]
    )
    return out.returncode


def _erl_string(value: str) -> str:
    """A command-line argument as an eel string: a UTF-8 binary literal."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return '<<"' + escaped + '"/utf8>>'


def _shell(args) -> int:
    """An interactive session: a line is compiled as a cell and evaluated in the REPL."""
    from .errors import EelError
    from .repl import ErlangRepl
    from .session import Session, compile_cell

    session = Session()
    repl = ErlangRepl()
    try:
        while True:
            try:
                line = input("eel> ")
            except KeyboardInterrupt:
                print("interrupted", file=sys.stderr)
                continue
            except EOFError:
                print()
                return 0
            if not line.strip():
                continue
            if line.strip() in ("quit", "exit", ":q"):
                return 0
            try:
                forms, only_definitions = compile_cell(line + "\n", session)
            except EelError as exc:
                print(f"eel: {exc}", file=sys.stderr)
                continue
            except SyntaxError as exc:
                print(f"eel: {exc}", file=sys.stderr)
                continue
            if not forms:
                continue
            try:
                status, value = repl.eval_forms(forms)
            except KeyboardInterrupt:
                # the blocked cell dies, its bindings stay, the session survives
                repl.interrupt(drain=True)
                print("interrupted", file=sys.stderr)
                continue
            if status == "error":
                if value == "interrupted":
                    print("interrupted", file=sys.stderr)
                else:
                    print(f"eel: {value}", file=sys.stderr)
            elif not only_definitions and value != "nil":
                print(value)
    finally:
        repl.close()


def _build(args) -> int:
    """The thin server client first; building in-process is the fallback."""
    from . import client
    from .errors import EelError

    if not args.no_daemon:
        try:
            if client.build_remote(
                args.dir, erl=args.erl, dump_forms=args.dump_forms, force=args.force
            ):
                return 0
        except EelError as exc:
            print(f"eel: {exc}", file=sys.stderr)
            return 1

    from .compiler import build

    try:
        build(
            args.dir,
            erl=args.erl,
            dump_forms=args.dump_forms,
            daemon=not args.no_daemon,
            force=args.force,
        )
        return 0
    except EelError as exc:
        print(f"eel: {exc}", file=sys.stderr)
        return 1


def _daemon(action: str) -> int:
    from . import client
    from .compiler import DAEMON, daemon_log, daemon_pid_file

    if action == "start":
        info = client.ensure()
        print(f"build server: running (pid {_pid(client.server_pid_file())}, socket {client.server_socket()})")
        print(f"  protocol {info.get('version')}, builds so far {info.get('builds')}")
        return 0

    if action == "stop":
        stopped_server = client.stop()
        stopped_compiler = DAEMON.stop()
        print(
            "build server: stopped" if stopped_server else "build server: not running"
        )
        print(
            "compiler daemon: stopped" if stopped_compiler else "compiler daemon: not running"
        )
        return 0

    info = client.ping()
    if info is None:
        print("build server: not running")
    else:
        print(
            f"build server: running (pid {_pid(client.server_pid_file())}, "
            f"socket {client.server_socket()})"
        )
        print(
            f"  protocol {info.get('version')}, builds {info.get('builds')}, "
            f"errors {info.get('errors')}"
        )
        print(f"  log {client.server_log()}")

    compiler_info = DAEMON.ping()
    if compiler_info is None:
        print("compiler daemon: not running")
    else:
        print(
            f"compiler daemon: running (pid {_pid(daemon_pid_file())}, "
            f"socket {daemon_socket_path()})"
        )
        print(
            f"  protocol {compiler_info.get('version')}, "
            f"compilations so far {compiler_info.get('compiled')}"
        )
        print(f"  log {daemon_log()}")
    return 0 if info is not None else 1


def daemon_socket_path():
    from .compiler import daemon_socket

    return daemon_socket()


def _pid(path) -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return "?"


if __name__ == "__main__":
    sys.exit(main())
