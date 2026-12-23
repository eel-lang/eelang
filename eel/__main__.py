"""The eel CLI: compile, build, run (the new era).

``eel compile`` respects the plugin contract: in ``--forms`` mode stdout is exactly one
ETF term; diagnostics are ``eel: path:line: text`` on stderr and a non-zero exit code.
"""

from __future__ import annotations

import argparse
import io
import pathlib
import tokenize
import re
import subprocess
import sys

_MODULE_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_FUNCTION_RE = re.compile(r"^[a-z_][a-z0-9_]*$")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="eel")
    sub = parser.add_subparsers(dest="command", required=True)

    c = sub.add_parser("compile", help="compile one .eel file")
    c.add_argument("file", help="the .eel source file")
    c.add_argument("-o", dest="output", default=None, help="write the .beam here")
    c.add_argument(
        "--forms", action="store_true", help="print ETF forms to stdout (no Erlang needed)"
    )
    c.add_argument(
        "--erl", action="store_true", help="print Erlang text to stdout (needs Erlang)"
    )

    b = sub.add_parser("build", help="compile src/*.eel into build/dev/erlang/<app>/ebin")
    b.add_argument("dir", nargs="?", default=".", help="project root (default: .)")
    b.add_argument("--force", action="store_true", help="accepted as a no-op")
    b.add_argument("--no-daemon", action="store_true", help="accepted as a no-op")
    # Kept as harmless compatibility flags from the old CLI.
    b.add_argument("--erl", action="store_true", help=argparse.SUPPRESS)
    b.add_argument("--dump-forms", action="store_true", help=argparse.SUPPRESS)

    r = sub.add_parser("run", help="build the project and run a function")
    r.add_argument("dir", nargs="?", default=".", help="project root (default: .)")
    r.add_argument("module", help="the module name (src/<module>.eel)")
    r.add_argument("function", help="the function to call")
    r.add_argument("arguments", nargs="*", help="arguments passed as UTF-8 strings")
    r.add_argument("--no-daemon", action="store_true", help="accepted as a no-op")
    r.add_argument("--force", action="store_true", help="accepted as a no-op")

    sh = sub.add_parser("shell", help="an interactive eel session (the REPL in the terminal)")
    sh.add_argument("dir", nargs="?", default=None, help="project root (accepted for compatibility)")

    rn = sub.add_parser("run-notebook", help="run code cells of a notebook by cell id")
    rn.add_argument("file", help="path to the .ipynb file")

    k = sub.add_parser("install-kernel", help="register the eel kernelspec for Jupyter")
    k.add_argument("action", nargs="?", choices=["install"], default="install")
    k.add_argument(
        "--prefix",
        default=None,
        help="install into this environment (<prefix>/share/jupyter/kernels)",
    )

    args = parser.parse_args(argv)
    if args.command == "compile":
        return _compile(args)
    if args.command == "build":
        return _build(args)
    if args.command == "run":
        return _run(args)
    if args.command == "run-notebook":
        return _run_notebook(args)
    if args.command == "shell":
        return _shell(args)
    if args.command == "install-kernel":
        return _install_kernel(args.prefix)
    return 1


def _error(message: str) -> int:
    print(f"eel: {message}", file=sys.stderr)
    return 1


def _compile(args) -> int:
    from . import compiler, etf, frontend
    from .errors import CompilerBug, EelError

    if args.forms and args.erl:
        return _error("--forms and --erl are mutually exclusive")
    if (args.forms or args.erl) and args.output:
        return _error("-o cannot be combined with --forms or --erl")
    if not args.forms and not args.erl and not args.output:
        return _error("-o OUT.beam is required (or use --forms / --erl)")

    path = pathlib.Path(args.file)
    try:
        source = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        return _error(f"cannot read {args.file}: {exc}")
    try:
        try:
            canonical, _atom = frontend.module_from_file(path)
        except EelError as exc:
            if exc.line is not None:
                return _error(f"{args.file}:{exc.line}: {exc.message}")
            return _error(f"{args.file}: {exc.message}")
        forms = compiler.compile_source(
            source, args.file, canonical, abs_path=str(path.resolve())
        )
    except (EelError, CompilerBug) as exc:
        return _error(str(exc))

    try:
        if args.forms:
            sys.stdout.buffer.write(etf.encode(forms))
            sys.stdout.buffer.flush()
            return 0
        if args.erl:
            sys.stdout.write(compiler.forms_to_erl_text(forms, args.file))
            sys.stdout.flush()
            return 0
        compiler.compile_forms_to_beam(forms, args.file, pathlib.Path(args.output))
        return 0
    except (EelError, OSError) as exc:
        return _error(str(exc))


def _build(args) -> int:
    from .compiler import build
    from .errors import EelError

    try:
        build(
            args.dir,
            erl=getattr(args, "erl", False),
            dump_forms=getattr(args, "dump_forms", False),
            daemon=not args.no_daemon,
            force=args.force,
        )
        return 0
    except EelError as exc:
        return _error(str(exc))


def _ebin(root) -> pathlib.Path:
    root = pathlib.Path(root).resolve()
    return root / "build" / "dev" / "erlang" / root.name / "ebin"


def _run(args) -> int:
    from .compiler import build
    from .errors import EelError
    from .toolchain import find_erl

    if not _MODULE_RE.match(args.module):
        return _error(f"invalid module name {args.module!r}")
    if not _FUNCTION_RE.match(args.function):
        return _error(f"invalid function name {args.function!r}")
    try:
        build(args.dir, daemon=not args.no_daemon, force=args.force)
    except EelError as exc:
        return _error(str(exc))
    ebin = _ebin(args.dir)
    if not (ebin / f"{args.module}.beam").exists():
        return _error(f"no module {args.module!r} in {args.dir}")
    erl = find_erl()
    if erl is None:
        return _error("erl is not found — install Erlang/OTP or add its bin to PATH")
    arguments = ", ".join(_erl_binary(a) for a in args.arguments)
    call = f"{args.module}:{args.function}({arguments})"
    # A runtime error is caught here: an uncaught one would end `erl -eval` with
    # "Runtime terminating during boot", a crash dump in the current directory and
    # the same exit code anyway.  The reason is shown as the REPL shows it, with the
    # frame of the module that was run where the error passed last.
    script = f"""
try
    Text = eel_rt:repr({call}),
    io:format("~ts~n", [Text]),
    halt(0)
catch
    Class:Reason:Stack ->
        Where = case lists:keyfind({args.module}, 1, Stack) of
            false ->
                "";
            {{_, F, A, Info}} ->
                io_lib:format(" in ~s:~s/~p (~ts:~p)",
                              [{args.module}, F, A,
                               proplists:get_value(file, Info, ""),
                               proplists:get_value(line, Info, 0)])
        end,
        io:format(standard_error, "eel: runtime error: ~ts~ts~n",
                  [io_lib:format("~p", [{{Class, Reason}}]), Where]),
        halt(1)
end.
"""
    out = subprocess.run(
        [erl, "-noshell", "-pa", str(ebin), "-eval", script]
    )
    return out.returncode


def _install_kernel(prefix: str | None = None) -> int:
    try:
        from .kernel import install_kernelspec, kernelspec_problems, kernelspec_warnings
        path = install_kernelspec(prefix)
    except ImportError:  # ipykernel / jupyter_core / jupyter_client not installed
        return _error(
            'Jupyter kernel support is not installed — pip install "eelang[notebook]"'
        )
    print(f"kernelspec: {path}")
    problems = kernelspec_problems(path, prefix)
    for problem in problems:
        print(f"eel: {problem}", file=sys.stderr)
    for warning in kernelspec_warnings(prefix):
        print(f"eel: warning: {warning}", file=sys.stderr)
    return 1 if problems else 0


def _print_shell_error(text: str) -> None:
    line = text if text.startswith("eel") else f"eel: {text}"
    sys.stderr.write(line + "\n")
    sys.stderr.flush()


def _run_notebook(args) -> int:
    from .kernel import run_notebook_file

    report = run_notebook_file(args.file)
    for _cid, status, printed, value in report.entries:
        if printed:
            sys.stdout.write(printed)
            if not printed.endswith("\n"):
                sys.stdout.write("\n")
        if status == "ok" and value:
            sys.stdout.write(value + "\n")
        elif status == "error":
            _print_shell_error(value)
    sys.stdout.flush()
    if report.error is not None:
        _print_shell_error(report.error)
    return report.exit_code


def _has_open_tokens(buf: str) -> bool:
    try:
        list(tokenize.generate_tokens(io.StringIO(buf).readline))
    except (tokenize.TokenError, IndentationError):
        return True
    except SyntaxError:
        return False
    return False


def _significant_tokens(buf: str) -> list:
    tokens = []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(buf).readline):
            if tok.type in (
                tokenize.NEWLINE, tokenize.NL, tokenize.INDENT, tokenize.DEDENT,
                tokenize.COMMENT, tokenize.ENDMARKER, tokenize.ENCODING,
            ):
                continue
            tokens.append(tok)
    except (tokenize.TokenError, SyntaxError):
        pass
    return tokens


def _ends_with_colon(buf: str) -> bool:
    tokens = _significant_tokens(buf)
    if not tokens:
        return False
    last = tokens[-1]
    return last.type == tokenize.OP and last.string == ":"


def _read_shell_block(read_line=input) -> tuple[str | None, bool]:
    """Read one eel shell block -> `(block_text, reached_eof)`.

    Returns `(None, True)` only on EOF before any non-empty first line.  Ctrl+C at any
    prompt prints `interrupted` and starts again at a fresh `eel> `.
    """
    while True:
        buf_lines: list[str] = []
        eof_during_first = False
        while not buf_lines:
            try:
                line = read_line("eel> ")
            except KeyboardInterrupt:
                print("interrupted", file=sys.stderr)
                continue
            except EOFError:
                eof_during_first = True
                break
            if line.strip():
                buf_lines.append(line)
        if eof_during_first:
            return None, True

        buf = "\n".join(buf_lines)
        if not (_has_open_tokens(buf) or _ends_with_colon(buf)):
            return buf, False

        cancelled = False
        reached_eof = False
        while True:
            try:
                line = read_line("... ")
            except KeyboardInterrupt:
                print("interrupted", file=sys.stderr)
                cancelled = True
                break
            except EOFError:
                reached_eof = True
                break
            if line.strip() == "":
                break
            buf_lines.append(line)
        if cancelled:
            continue
        return "\n".join(buf_lines), reached_eof


def _shell(args) -> int:
    """Interactive eel shell on `session.py` with deterministic multiline blocks (§7)."""
    from .errors import EelError
    from .repl import ErlangRepl
    from .session import Session, compile_cell, error_text

    session = Session()
    repl = ErlangRepl()
    try:
        while True:
            block, eof = _read_shell_block(input)
            if block is None:
                print()
                return 0
            stripped = block.strip()
            if stripped and stripped in ("quit", "exit", ":q"):
                return 0
            try:
                forms, only_definitions = compile_cell(block + "\n", session)
            except EelError as exc:
                print(error_text(exc), file=sys.stderr)
                if eof:
                    return 0
                continue
            if not forms:
                session.commit()
                if eof:
                    return 0
                continue
            try:
                status, value = repl.eval_forms(forms)
            except KeyboardInterrupt:
                repl.interrupt()
                session.failed()
                print("interrupted", file=sys.stderr)
                if eof:
                    return 0
                continue
            if status == "error":
                session.failed()
                if value == "interrupted":
                    print("interrupted", file=sys.stderr)
                else:
                    print(f"eel: {value}", file=sys.stderr)
            else:
                session.commit()
                if not only_definitions and value != "None":
                    print(value)
            if eof:
                return 0
    finally:
        repl.close()


def _erl_binary(value: str) -> str:
    """A command-line argument as an eel string: a UTF-8 binary literal."""
    out = []
    for ch in value:
        o = ord(ch)
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\r":
            out.append("\\r")
        elif o < 0x20 or o > 0x7E:
            out.append("\\x{%X}" % o)
        else:
            out.append(ch)
    return '<<"' + "".join(out) + '"/utf8>>'


if __name__ == "__main__":
    sys.exit(main())
