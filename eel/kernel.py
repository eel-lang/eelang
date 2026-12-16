"""The eel Jupyter kernel.

A thin `ipykernel` subclass that declares its language as **python**: the front-ends pick
Python highlighting, completion and the Python LSP from `language_info.name`, so a cell stays
plain Python text, while execution goes through eel's compiler and the Erlang REPL
(see specs/architecture.md, "REPL and notebook").

Everything that is not Jupyter machinery lives in `Runner`, which the tests drive directly.
"""

from __future__ import annotations

import contextlib
import io
import pathlib
import threading

from . import __version__
from .errors import EelError


class Runner:
    """A notebook session: the executed cells' runtime plus one persistent Erlang REPL.

    One `Runner` holds the runtime state of the executed cells (`NotebookSession`) and
    the Erlang process (`ErlangRepl`). A cell returns (status, printed, value): status
    is "ok" or "error"; `printed` is what the cell printed; `value` is the cell's value
    in eel display form ("" when there is nothing to show).

    `notebook` is the launcher's explicit path; `EEL_NOTEBOOK` has priority over it and
    `JPY_SESSION_NAME` is the fallback (see `cells-spec.md` §3.1). The saved notebook
    is read only when a cell has to be identified by its code: the frontend's `cellId`
    is enough to execute a cell that was not saved yet.
    """

    def __init__(self, notebook: str | None = None):
        from .notebook import NotebookSession
        from .repl import ErlangRepl

        self.session = NotebookSession(notebook)
        self.repl = ErlangRepl()
        #: The last execution number this Runner saw.  The kernel passes its own
        #: ipykernel `execution_count`; standalone users get a Jupyter-like counter.
        self.execution_count = 0

    def run(self, code: str, cell_id: str | None = None, *,
            execution_count: int | None = None) -> tuple[str, str, str]:
        return self._run(code, cell_id, execution_count, debug=None)

    def run_debug(
        self, code: str, cell, bridge, cell_id: str | None = None, *,
        execution_count: int | None = None,
    ) -> tuple[str, str, str]:
        """The debug path: compile the cell into a fresh module (its module loads),
        apply the breakpoint the debugger recorded for it, then run it."""
        return self._run(code, cell_id, execution_count, debug=(cell, bridge))

    def _number(self, execution_count: int | None) -> int:
        if execution_count is None:
            self.execution_count += 1
            return self.execution_count
        self.execution_count = execution_count
        return execution_count

    def _run(self, code: str, cell_id: str | None, execution_count: int | None,
             debug) -> tuple[str, str, str]:
        from .session import error_text

        number = self._number(execution_count)
        try:
            prepared = self.session.prepare(code, cell_id, number)
        except EelError as exc:
            return "error", "", error_text(exc)
        except SyntaxError as exc:
            return "error", "", f"eel: {exc.msg} (line {exc.lineno})"

        try:
            compiled = self.session.compile(prepared)
        except EelError as exc:
            return "error", "", error_text(exc)
        except SyntaxError as exc:
            return "error", "", f"eel: {exc.msg} (line {exc.lineno})"

        if not compiled.forms:
            # empty cell or imports only: nothing to run, but its imports are fixed
            try:
                self._drop_removals(prepared)
            except (EelError, RuntimeError) as exc:
                return "error", "", f"eel runtime error: {exc}"
            self.session.commit(prepared, compiled)
            return "ok", "", ""

        if debug is None:
            status, printed, value = self._eval(
                lambda: self.repl.eval_forms(compiled.forms)
            )
        else:
            cell, bridge = debug
            # Every execution gets a fresh module (a fresh Erlang code version): old
            # processes and function values keep using the module they were created in.
            n = self.repl.reserve_cell()
            old_source_path = cell[2]
            # edb maps a breakpoint path to the module named after the path's basename,
            # so the new module's source path must carry the new module number too.
            source_path = str(
                pathlib.Path(old_source_path).with_name(f"eel_cell_{n}.eel")
            )
            retarget = getattr(bridge, "retarget_source", None)
            if retarget is not None:
                retarget(old_source_path, source_path)
            try:
                self.repl.compile_cell(compiled.forms, n, source_path)
            except EelError as exc:
                return "error", "", error_text(exc)
            # absolute path: edb reports the source path as-is (a relative {source, ...}
            # would be joined with the REPL's process cwd, not the cells dir).
            bridge.apply_breakpoints(source_path)
            status, printed, value = self._eval(lambda: self.repl.run_cell(n))

        if status == "error":
            # nothing is fixed: the REPL keeps the old bindings of this cell too
            return status, printed, value
        try:
            self._drop_removals(prepared)
        except (EelError, RuntimeError) as exc:
            return "error", "", f"eel runtime error: {exc}"
        self.session.commit(prepared, compiled)
        if compiled.only_definitions or value == "nil":
            value = ""
        return "ok", printed, value

    def _drop_removals(self, prepared) -> None:
        """Remove the old bindings the cell's new code no longer declares as values.

        Called only after a successful execution: a failed cell leaves its previous
        record and bindings untouched.
        """
        if prepared.removals:
            self.repl.drop_bindings(prepared.removals)

    def _eval(self, evaluate) -> tuple[str, str, str]:
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                status, value = evaluate()
        except KeyboardInterrupt:
            # the signal itself never reaches the REPL (the kernel's default handler
            # raises here instead): kill the running cell and drain its reply
            self.repl.interrupt(drain=True)
            return "error", "", "eel runtime error: interrupted"
        # Erlang's io:format turns a newline into CRLF on Windows; a stream
        # message carries a plain newline
        printed = out.getvalue().replace("\r\n", "\n")
        if status == "error":
            return "error", printed, f"eel runtime error: {value}"
        return "ok", printed, value

    def close(self) -> None:
        self.repl.close()


def _kernel_class():
    """Build the Kernel subclass; ipykernel is imported only when a kernel is actually run."""
    from ipykernel.kernelbase import Kernel

    class EelKernel(Kernel):
        implementation = "eel"
        implementation_version = __version__
        # The front-end chooses highlighting, completion and the LSP by this name.
        language_info = {
            "name": "python",
            "version": "3",
            "mimetype": "text/x-python",
            "file_extension": ".py",
            "pygments_lexer": "ipython3",
        }
        banner = "eel — Python syntax on the BEAM"

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.runner = Runner()
            from .debug import EelDebugBridge

            self.debug_bridge = EelDebugBridge(
                self, self.runner, self.runner.repl.node_name, self.runner.repl.cookie
            )
            # The app's SIGINT handler raises KeyboardInterrupt in the main thread — the
            # blocked shell thread would never see it. Route the interrupt into the REPL
            # instead: the running cell's process dies, its reply reports the interrupt,
            # and the session survives. `__init__` runs on the main thread, after the
            # app has installed its own handler.
            import signal

            signal.signal(signal.SIGINT, self._sigint)

        def _sigint(self, _signum, _frame):
            # While the debugger holds the node frozen (a stop/pause is active) a stdin
            # interrupt never reaches the REPL and is applied late, after Resume, killing
            # the cell (REVIEW-DEBUGGING.md §3.3). Resume the node first, then interrupt.
            if self.debug_bridge.is_stopped():
                threading.Thread(target=self.debug_bridge.interrupt_paused, daemon=True).start()
            else:
                self.runner.repl.interrupt()

        @staticmethod
        def _is_silent_debug_cell(code: str) -> bool:
            """The two quiet cells PyCharm sends around a debug session — they must answer
            `ok` without reaching eel (eel would fail on them and cancel the debug)."""
            s = code.strip().replace("\r\n", "\n")
            return s in ("pass", "import debugpy\ndebugpy.debug_this_thread()")

        def do_execute(self, code, silent, store_history=True,
                       user_expressions=None, allow_stdin=False,
                       *, cell_meta=None, cell_id=None):
            if self._is_silent_debug_cell(code):
                return {"status": "ok", "execution_count": self.execution_count,
                        "payload": [], "user_expressions": {}}
            try:
                status, printed, value = self._run_cell(code, cell_id)
            except Exception as exc:  # the front-end must always get a reply
                # A reply is the only way the front-end learns that the cell is over: an
                # exception escaping `do_execute` leaves it waiting on a kernel that is
                # in fact idle (it gets the `idle` status, but no `execute_reply`).
                self.log.exception("eel: the cell failed with an internal error")
                status, printed, value = "error", "", f"eel: internal error: {exc!r}"
            if printed and not silent:
                self.send_response(self.iopub_socket, "stream",
                                   {"name": "stdout", "text": printed})
            if status == "error":
                if not silent:
                    self.send_response(self.iopub_socket, "stream",
                                       {"name": "stderr", "text": value + "\n"})
                return {
                    "status": "error",
                    "execution_count": self.execution_count,
                    "ename": "EelError",
                    "evalue": value,
                    "traceback": [value],
                }
            if value and not silent:
                self.send_response(self.iopub_socket, "execute_result", {
                    "execution_count": self.execution_count,
                    "data": {"text/plain": value},
                    "metadata": {},
                })
            return {"status": "ok", "execution_count": self.execution_count,
                    "payload": [], "user_expressions": {}}

        def _run_cell(self, code, cell_id):
            """The cell's (status, printed, value), by the plain or the debug path."""
            cell = self.debug_bridge.cell_for(code)
            self.debug_bridge._log(
                f"EXECUTE cell={'HIT' if cell is not None else 'plain'} "
                f"silent={self._is_silent_debug_cell(code)} code={repr(code)[:160]}"
            )
            if cell is not None:
                return self.runner.run_debug(
                    code, cell, self.debug_bridge, cell_id=cell_id,
                    execution_count=self.execution_count,
                )
            return self.runner.run(
                code, cell_id=cell_id, execution_count=self.execution_count
            )

        async def do_debug_request(self, msg):
            """A Jupyter debug_request (the payload is DAP JSON): proxy it to `edb dap`.

            The shell and control channels run on separate threads (ipykernel), and the
            bridge's transport is thread-safe, so both `do_execute` and this handler can
            talk to edb.
            """
            try:
                return self.debug_bridge.process_request(msg)
            except Exception as exc:  # noqa: BLE001 — a broken debugger must not kill the kernel
                self.log.error("debug request failed: %s", exc)
                return {"type": "response", "request_seq": msg.get("seq"), "success": False,
                        "command": msg.get("command"), "message": str(exc)}

        def do_shutdown(self, restart):
            # Terminate the debugger first: edb's death resumes the node, so the REPL can
            # then be closed instead of timing out on a frozen node (REVIEW-DEBUGGING.md §3.2).
            self.debug_bridge.terminate()
            self.runner.close()
            return {"status": "ok", "restart": restart}

    return EelKernel


def main() -> None:
    """The kernel entry point (`python -m eel.kernel -f {connection_file}`)."""
    from ipykernel.kernelapp import IPKernelApp

    IPKernelApp.launch_instance(kernel_class=_kernel_class())


if __name__ == "__main__":
    main()


def install_kernelspec(prefix=None) -> pathlib.Path:
    """Write the kernelspec and return its path.

    Without `prefix` it goes into the user's Jupyter data directory, where every Jupyter on
    the machine sees it. With `prefix` (an environment, or the `sys.prefix` of one) it goes
    into ``<prefix>/share/jupyter/kernels/eel`` — the per-environment location, which is
    what a Jupyter server started in that environment always reads (PyCharm's managed
    server is one: it lists the kernels of the `jupyter lab` it starts itself).

    The kernel runs on this interpreter, with the package on `PYTHONPATH` (eel may be
    used from a checkout) and Erlang's bin directory on `PATH` — Erlang is often
    installed without being put on PATH.
    """
    import json
    import os
    import pathlib
    import sys

    from jupyter_core.paths import jupyter_data_dir

    from .repl import erlang_bin

    package_root = pathlib.Path(__file__).resolve().parent.parent
    env = {"PYTHONPATH": os.pathsep.join(
        [str(package_root)] + ([os.environ["PYTHONPATH"]] if os.environ.get("PYTHONPATH") else [])
    )}
    directory_erl = erlang_bin()
    if directory_erl is not None:
        env["PATH"] = os.pathsep.join(
            [str(directory_erl), os.environ.get("PATH", "")]
        )

    if prefix is not None:
        directory = pathlib.Path(prefix) / "share" / "jupyter" / "kernels" / "eel"
    else:
        directory = pathlib.Path(jupyter_data_dir()) / "kernels" / "eel"
    directory.mkdir(parents=True, exist_ok=True)
    spec = {
        "argv": [sys.executable, "-m", "eel.kernel", "-f", "{connection_file}"],
        "display_name": "Eel",
        "language": "python",
        # PyCharm's remote debugger adapter requires `metadata.debugger` before it will
        # allow Debug Cell against an external Jupyter server (JupyterRemoteDebuggerAdapter).
        "metadata": {"debugger": True},
        "env": env,
    }
    text = json.dumps(spec, indent=1) + chr(10)
    (directory / "kernel.json").write_text(text, encoding="utf-8")
    return directory
