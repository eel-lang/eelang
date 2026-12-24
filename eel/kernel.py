"""The eel Jupyter kernel.

A thin `ipykernel` subclass that declares its language as **python**: the front-ends pick
Python highlighting, completion and the Python LSP from `language_info.name`, so a cell stays
plain Python text, while execution goes through eel's compiler and the Erlang REPL.

Everything that is not Jupyter machinery lives in `Runner`, which the tests drive directly.
"""

from __future__ import annotations

import importlib.util
import json
import logging
import math
import os
import pathlib
import queue
import subprocess
import sys
import threading
from dataclasses import dataclass, field

from . import __version__
from .errors import EelError

#: How long a kernel process waits for a lazily saved cell by default (see
#: `Runner.save_wait`).
DEFAULT_SAVE_WAIT = 20.0


#: Returned for all subsequent cells once the REPL process / frame channel is dead.
FATAL_RUNTIME_TEXT = "runtime process is no longer running; restart the kernel"


class Runner:
    """A notebook session: `NotebookSession` model + one persistent Erlang REPL.

    One cell returns ``(status, printed, value)``: `status` is ``"ok"`` or ``"error"``;
    `printed` is captured cell output (never global `sys.stdout` redirection); `value`
    is the cell's eel repr text (or error text for `status == "error"`, already prefixed
    with `eel runtime error: ` for runtime errors or `eel: ...` for compile/model errors).
    """

    def __init__(self, notebook: str | None = None, *, save_wait: float = 0.0,
                 pool_size: int | None = None):
        from .notebook import NotebookSession
        from .repl import ErlangRepl

        self.session = NotebookSession(notebook)
        self.repl = ErlangRepl(pool_size=pool_size)
        self.save_wait = max(0.0, float(save_wait))
        #: Optional callable(seconds) called once when a save wait starts.
        self.on_save_wait = None
        self.execution_count = 0
        self._fatal_error: str | None = None

    def run(self, code: str, cell_id: str | None = None, *,
            execution_count: int | None = None,
            save_wait: float | None = None) -> tuple[str, str, str]:
        """Run one committing cell (`Commit = True` in the REPL)."""
        return self._run(code, cell_id, execution_count, debug=None, save_wait=save_wait)

    def run_debug(
        self, code: str, cell, bridge, cell_id: str | None = None, *,
        execution_count: int | None = None, save_wait: float | None = None,
    ) -> tuple[str, str, str]:
        """Debug Cell path: compile+load into a pool slot, retarget/apply breakpoints, run slot."""
        return self._run(
            code, cell_id, execution_count, debug=(cell, bridge), save_wait=save_wait
        )

    def _number(self, execution_count: int | None) -> int:
        if execution_count is None:
            self.execution_count += 1
            return self.execution_count
        self.execution_count = execution_count
        return execution_count

    @staticmethod
    def _format_compile_exc(exc: Exception) -> str:
        from .session import error_text

        if isinstance(exc, EelError):
            return error_text(exc)
        if isinstance(exc, SyntaxError):
            return f"eel: {exc.msg} (line {exc.lineno})"
        return f"eel: {exc}"

    def _run(self, code: str, cell_id: str | None, execution_count: int | None,
             debug, save_wait: float | None) -> tuple[str, str, str]:
        from .session import error_text

        if self._fatal_error is not None:
            return "error", "", f"eel runtime error: {self._fatal_error}"

        self._number(execution_count)
        if save_wait is None:
            save_wait = self.save_wait
        try:
            prepared = self.session.prepare(
                code, cell_id, self.execution_count, save_wait=save_wait,
                on_wait=self.on_save_wait,
            )
            compiled = self.session.compile(prepared)
        except (EelError, SyntaxError) as exc:
            return "error", "", self._format_compile_exc(exc)

        # Empty and import-only cells also have compiled.forms (body [Pass()]); there is
        # a single execution path committing removals with the cell run itself.
        from .emit import variable_name

        snap_atoms = sorted(str(variable_name(n)) for n in compiled.input_names)
        if debug is None:
            status, printed, value = self._eval(
                lambda: self.repl.eval_cell(
                    compiled.forms, prepared.removals, True,
                    cell_id=prepared.target, snap_names=snap_atoms,
                )
            )
        else:
            cell, bridge = debug
            try:
                slot_index, source_path, _mod_name = self.repl.compile_cell(
                    compiled.forms,
                    cells_dir=str(bridge.cells_dir),
                    removals=prepared.removals,
                    commit=True,
                    cell_id=prepared.target,
                    snap_names=snap_atoms,
                )
            except EelError as exc:
                return "error", "", error_text(exc)
            except RuntimeError:
                self._fatal_error = FATAL_RUNTIME_TEXT
                return "error", "", f"eel runtime error: {self._fatal_error}"

            bridge.retarget_source(cell[2], source_path)
            bridge.apply_breakpoints(source_path)
            status, printed, value = self._eval(lambda: self.repl.run_cell(slot_index))

        if status == "error":
            # Neither REPL Bindings nor NotebookSession were changed; `last` unchanged.
            return status, printed, value

        # Pure in-memory Python commit: no RPC, no sockets, no disk I/O.
        self.session.commit(prepared, compiled)
        if compiled.only_definitions or value == "None":
            value = ""
        return "ok", printed, value

    def run_service(self, code: str) -> tuple[str, str, str]:
        """`silent=True` without `cellId`: compile against live environment, execute with
        `Commit = False`, never call `prepare`/`commit`/`_number` and never touch `last`."""
        if self._fatal_error is not None:
            return "error", "", f"eel runtime error: {self._fatal_error}"
        try:
            compiled = self.session.compile_service(code)
        except (EelError, SyntaxError) as exc:
            return "error", "", self._format_compile_exc(exc)
        status, printed, value = self._eval(
            lambda: self.repl.eval_cell(compiled.forms, (), False)
        )
        if status == "ok" and (compiled.only_definitions or value == "None"):
            value = ""
        return status, printed, value

    def _eval(self, evaluate) -> tuple[str, str, str]:
        try:
            status, printed, value = evaluate()
        except KeyboardInterrupt:
            # Synchronous KeyboardInterrupt raised inside this Python thread (real SIGINT
            # is routed to _sigint, never here). Fire-and-forget interrupt without drain.
            try:
                self.repl.interrupt()
            except Exception:
                pass
            return "error", "", "eel runtime error: interrupted"
        except RuntimeError:
            # Channel broken / escript died: Bindings died with it; mark session fatal.
            self._fatal_error = FATAL_RUNTIME_TEXT
            return "error", "", f"eel runtime error: {self._fatal_error}"
        printed = (printed or "").replace("\r\n", "\n")
        if status == "error":
            return "error", printed, f"eel runtime error: {value}"
        return "ok", printed, value

    def eval_user_expressions(self, expressions) -> dict:
        """Evaluate `user_expressions` with `Commit = False` on post-commit Bindings."""
        if not expressions or not isinstance(expressions, dict):
            return {}
        from .notebook import compile_expression

        result: dict = {}
        live_values = dict(self.session.values)
        live_imports = {
            name: binding.entry
            for name, binding in self.session.imports.items()
            if binding.entry is not None
        }
        for name, expr_str in expressions.items():
            try:
                forms = compile_expression(
                    expr_str, live_values, live_imports,
                    result_history=self.session.result_history,
                )
            except (EelError, SyntaxError) as exc:
                text = self._format_compile_exc(exc)
                if text.startswith("eel: "):
                    text = exc.message if isinstance(exc, EelError) else text[5:]
                result[name] = {
                    "status": "error", "ename": "EelError",
                    "evalue": text, "traceback": [text],
                }
                continue
            try:
                status, _printed, value = self.repl.eval_cell(forms, (), False)
            except RuntimeError:
                self._fatal_error = FATAL_RUNTIME_TEXT
                text = FATAL_RUNTIME_TEXT
                result[name] = {
                    "status": "error", "ename": "EelError",
                    "evalue": text, "traceback": [text],
                }
                continue
            if status == "ok":
                result[name] = {
                    "status": "ok", "data": {"text/plain": value}, "metadata": {},
                }
            else:
                result[name] = {
                    "status": "error", "ename": "EelError",
                    "evalue": value, "traceback": [value],
                }
        return result

    def close(self) -> None:
        self.repl.close()

    def _compute_inspect_hint(self, code, cursor_pos, cell_id=None) -> dict:
        from .hover import compute_inspect_hint

        return compute_inspect_hint(self, code, cursor_pos, cell_id=cell_id)


def _save_wait_seconds() -> float:
    """The save grace period of a real kernel process.

    PyCharm sends no cellId and does not save a notebook before executing one of its
    cells.  A non-silent execution therefore waits up to this many seconds for the
    exact code to appear in the saved notebook (PyCharm's idle autosave normally does
    that within seconds).  ``EEL_SAVE_WAIT`` overrides the default; 0 disables the wait.
    A value that is not a finite number of seconds falls back to the default: `inf`
    would wait forever and `nan` would turn the wait off without a word.
    """
    raw = os.environ.get("EEL_SAVE_WAIT")
    if raw is None:
        return DEFAULT_SAVE_WAIT
    try:
        seconds = float(raw)
    except ValueError:
        seconds = math.nan
    if not math.isfinite(seconds):
        logging.getLogger(__name__).warning(
            "EEL_SAVE_WAIT=%r is not a finite number of seconds; "
            "waiting up to %.0f s for a save", raw, DEFAULT_SAVE_WAIT,
        )
        return DEFAULT_SAVE_WAIT
    return max(0.0, seconds)


class _InterruptDispatcher:
    """Single daemon thread draining an interrupt action queue (SimpleQueue)."""

    _STOP = object()

    def __init__(self, action):
        self._action = action
        self._q: queue.SimpleQueue = queue.SimpleQueue()
        self._thread = threading.Thread(
            target=self._loop, name="eel-interrupt-dispatch", daemon=True
        )
        self._thread.start()

    def _loop(self) -> None:
        while True:
            item = self._q.get()
            if item is self._STOP:
                return
            try:
                self._action()
            except Exception:
                logging.getLogger(__name__).debug("interrupt action failed", exc_info=True)

    def submit(self) -> None:
        try:
            self._q.put(True)
        except Exception:
            pass

    def close(self) -> None:
        try:
            self._q.put(self._STOP)
        except Exception:
            pass
        try:
            self._thread.join(timeout=5)
        except Exception:
            pass


def _kernel_class():
    """Build the Kernel subclass; ipykernel is imported only when a kernel is actually run."""
    from ipykernel.kernelbase import Kernel
    from ipykernel.jsonutil import json_clean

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
            self.runner = Runner(save_wait=_save_wait_seconds())
            self.runner.on_save_wait = self._notice_save_wait
            from .debug import EelDebugBridge

            self.debug_bridge = EelDebugBridge(
                self, self.runner, self.runner.repl.node_name, self.runner.repl.cookie
            )
            self._interrupt_dispatcher = _InterruptDispatcher(self._deliver_interrupt)
            import signal

            signal.signal(signal.SIGINT, self._sigint)

        def _notice_save_wait(self, seconds: float) -> None:
            try:
                self.send_response(self.iopub_socket, "stream", {
                    "name": "stderr",
                    "text": (
                        "eel: the executed source is not in the saved notebook yet; "
                        f"waiting up to {seconds:.0f} s for it to be saved "
                        "(Ctrl+S saves immediately)\n"
                    ),
                })
            except Exception:
                # a notification is optional; the execution itself must go on
                pass

        def _sigint(self, _signum, _frame):
            """Signal-safe handler: only enqueue an action (or run it inline in `__new__` unit tests)."""
            dispatcher = getattr(self, "_interrupt_dispatcher", None)
            if dispatcher is not None:
                dispatcher.submit()
            else:
                self._deliver_interrupt()

        def _deliver_interrupt(self):
            bridge = self.debug_bridge
            if bridge is not None and bridge.is_stopped():
                # Resumes edb via continue and then calls repl.interrupt() (in debug.py).
                bridge.interrupt_paused()
                return
            self.runner.repl.interrupt()

        @staticmethod
        def _is_silent_debug_cell(code: str) -> bool:
            """The two quiet cells PyCharm sends around a debug session — they must answer
            `ok` without reaching eel (eel would fail on them and cancel the debug).

            They are recognised only as *silent* requests (see `do_execute`): a real
            notebook cell whose source is exactly ``pass`` is a normal cell and must
            reach the model, where its successful execution makes it the last cell.
            """
            s = code.strip().replace("\r\n", "\n")
            return s in ("pass", "import debugpy\ndebugpy.debug_this_thread()")

        def do_execute(self, code, silent, store_history=True,
                       user_expressions=None, allow_stdin=False,
                       *, cell_meta=None, cell_id=None):
            if silent and self._is_silent_debug_cell(code):
                return {"status": "ok", "execution_count": self.execution_count,
                        "payload": [], "user_expressions": {}}

            effective_cell_id = cell_id
            if not effective_cell_id and isinstance(cell_meta, dict):
                effective_cell_id = cell_meta.get("cellId")
            if effective_cell_id == "":
                effective_cell_id = None

            try:
                if silent and not effective_cell_id:
                    # Branch 2: service execution with Commit=False, no model/prepare/commit.
                    status, printed, value = self.runner.run_service(code)
                else:
                    # Branch 3: normal cells and `silent` with cellId (save_wait=0 for silent).
                    status, printed, value = self._run_cell(
                        code, effective_cell_id, save_wait=0.0 if silent else None
                    )
            except Exception as exc:  # the front-end must always get a reply
                self.log.exception("eel: the cell failed with an internal error")
                status, printed, value = "error", "", f"eel: internal error: {exc!r}"

            ue = {}
            if status == "ok" and user_expressions:
                eval_ue = getattr(self.runner, "eval_user_expressions", None)
                if eval_ue is not None:
                    try:
                        ue = eval_ue(user_expressions)
                    except Exception:
                        self.log.exception("eel: user_expressions failed")
                        ue = {}

            if not silent:
                if printed:
                    self.send_response(self.iopub_socket, "stream",
                                       {"name": "stdout", "text": printed})
                if status == "error":
                    self.send_response(self.iopub_socket, "stream",
                                       {"name": "stderr", "text": value + "\n"})
                elif value:
                    self.send_response(self.iopub_socket, "execute_result", {
                        "execution_count": self.execution_count,
                        "data": {"text/plain": value},
                        "metadata": {},
                    })

            if status == "error":
                return {
                    "status": "error",
                    "execution_count": self.execution_count,
                    "ename": "EelError",
                    "evalue": value,
                    "traceback": [value],
                    "payload": [],
                    "user_expressions": {},
                }
            return {"status": "ok", "execution_count": self.execution_count,
                    "payload": [], "user_expressions": ue}

        def _run_cell(self, code, cell_id, *, save_wait=None):
            """The cell's (status, printed, value), by the debug or plain path."""
            cell = self.debug_bridge.cell_for(code, cell_id)
            self.debug_bridge._log(
                f"EXECUTE cell={'HIT' if cell is not None else 'plain'} "
                f"silent_helper={self._is_silent_debug_cell(code)} code={repr(code)[:160]}"
            )
            if cell is not None:
                return self.runner.run_debug(
                    code, cell, self.debug_bridge, cell_id=cell_id,
                    execution_count=self.execution_count, save_wait=save_wait,
                )
            return self.runner.run(
                code, cell_id=cell_id, execution_count=self.execution_count,
                save_wait=save_wait,
            )

        def _compute_inspect_hint(self, code, cursor_pos, cell_id=None) -> dict:
            from .hover import compute_inspect_hint

            return compute_inspect_hint(self.runner, code, cursor_pos, cell_id=cell_id)

        async def do_inspect(self, code, cursor_pos, detail_level=0, omit_sections=()):
            return self._compute_inspect_hint(code, cursor_pos, cell_id=None)

        async def inspect_request(self, stream, ident, parent):
            if not self.session:
                return
            content = parent["content"]
            meta = content.get("metadata")
            if (
                isinstance(meta, dict)
                and isinstance(meta.get("cellId"), str)
                and meta.get("cellId") != ""
            ):
                cell_id = meta["cellId"]
            else:
                cell_id = None
            reply_content = self._compute_inspect_hint(
                content["code"], content["cursor_pos"], cell_id=cell_id
            )
            reply_content = json_clean(reply_content)
            msg = self.session.send(stream, "inspect_reply", reply_content, parent, ident)
            self.log.debug("%s", msg)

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
            dispatcher = getattr(self, "_interrupt_dispatcher", None)
            if dispatcher is not None:
                dispatcher.close()
            self.debug_bridge.terminate()
            self.runner.close()
            return {"status": "ok", "restart": restart}

    return EelKernel


def main() -> None:
    """The kernel entry point (`python -m eel.kernel -f {connection_file}`)."""
    try:
        from ipykernel.kernelapp import IPKernelApp
    except ImportError:
        print(
            'eel: Jupyter kernel support is not installed — pip install "eelang[notebook]"',
            file=sys.stderr,
        )
        raise SystemExit(1) from None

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

    package_dir = pathlib.Path(__file__).resolve().parent
    package_root = package_dir.parent
    in_site = any(part in ("site-packages", "dist-packages") for part in package_dir.parts)
    env = {}
    if not in_site:
        env["PYTHONPATH"] = os.pathsep.join(
            [str(package_root)] + ([os.environ["PYTHONPATH"]] if os.environ.get("PYTHONPATH") else [])
        )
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
        "interrupt_mode": "signal",
        "env": env,
    }
    text = json.dumps(spec, indent=1) + chr(10)
    (directory / "kernel.json").write_text(text, encoding="utf-8")
    return directory


def _jupyter_python(prefix: str | None) -> str:
    """The interpreter whose ``jupyter`` command should see the installed kernelspec."""
    if prefix is not None:
        root = pathlib.Path(prefix)
        for candidate in (
            root / "Scripts" / "python.exe", root / "bin" / "python", root / "python.exe"
        ):
            if candidate.is_file():
                return str(candidate)
    return sys.executable


def kernelspec_problems(installed: pathlib.Path, prefix: str | None = None) -> list[str]:
    """Reasons a Jupyter frontend cannot use the kernelspec just installed.

    This deliberately runs the ``jupyter kernelspec list --json`` command instead of
    checking the files in-process: broken console-script launchers (a uv venv copied
    from another path, for example) are only visible when the real command is executed.
    An empty list means Jupyter resolves ``eel`` to *installed*.
    """
    env = os.environ.copy()
    if prefix is not None:
        share = str(pathlib.Path(prefix) / "share" / "jupyter")
        env["JUPYTER_PATH"] = os.pathsep.join(
            [share] + ([env["JUPYTER_PATH"]] if env.get("JUPYTER_PATH") else [])
        )
    command = [
        _jupyter_python(prefix), "-m", "jupyter", "kernelspec", "list", "--json"
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [f"cannot run `jupyter kernelspec list` using {command[0]}: {exc}"]
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        return [
            f"`jupyter kernelspec list` failed (exit {result.returncode}): {detail}",
            _jupyter_failure_hint(command[0], detail),
        ]
    try:
        listing = json.loads(result.stdout)
        kernels = listing.get("kernelspecs", listing)
        entry = kernels.get("eel")
    except (ValueError, AttributeError) as exc:
        return [
            f"cannot parse `jupyter kernelspec list --json`: {exc}: "
            f"{result.stdout[:200]!r}"
        ]
    if not entry:
        return [f"`jupyter kernelspec list` does not contain 'eel' after installing {installed}"]
    found = entry.get("resource_dir") if isinstance(entry, dict) else None
    if found is not None and pathlib.Path(found).resolve() != pathlib.Path(installed).resolve():
        return [f"Jupyter resolves 'eel' to {found}, not to the kernelspec just installed at {installed}"]
    return []


def _jupyter_failure_hint(python: str, detail: str) -> str:
    """What to do when the target environment's ``jupyter`` command did not run.

    An environment without Jupyter needs it installed; only a Jupyter that is there but
    cannot start is a broken launcher.
    """
    if "no module named jupyter" in detail.lower():
        return (
            "Jupyter is not installed in that environment, so no Jupyter server started "
            f"from it will see the kernel. Install it there, for example: {python} -m pip "
            "install jupyterlab"
        )
    return (
        "Jupyter will not see the kernel. If the message above mentions a broken "
        "launcher or trampoline, reinstall jupyter_core and jupyter_client in this "
        "environment (for example: uv pip install --reinstall jupyter-core jupyter-client)."
    )


def _same_interpreter(one: str, other: str) -> bool:
    left = os.path.normcase(os.path.abspath(one))
    right = os.path.normcase(os.path.abspath(other))
    return left == right


def _jupyterlab_installed(prefix: str | None) -> bool | None:
    """Whether JupyterLab is in the environment a Jupyter server is started from.

    That is the environment ``prefix`` names, not the one eel is installed into.  The
    answer is None when the environment cannot tell.
    """
    python = _jupyter_python(prefix)
    question = "import importlib.util; print(importlib.util.find_spec('jupyterlab') is not None)"
    if _same_interpreter(python, sys.executable):
        try:
            return importlib.util.find_spec("jupyterlab") is not None
        except (ImportError, ValueError):
            return None
    try:
        result = subprocess.run(
            [python, "-c", question],
            capture_output=True, text=True, timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    answer = result.stdout.strip()
    if result.returncode != 0 or answer not in ("True", "False"):
        return None
    return answer == "True"


def _in_jetbrains_ide() -> bool:
    """Whether this command runs inside a JetBrains IDE (its terminal, a run configuration)."""
    if os.environ.get("PYCHARM_HOSTED") or os.environ.get("IDEA_INITIAL_DIRECTORY"):
        return True
    return "JetBrains" in os.environ.get("TERMINAL_EMULATOR", "")


def kernelspec_warnings(prefix: str | None = None) -> list[str]:
    """Environment issues that commonly make a valid kernelspec unusable in a frontend.

    Nothing is installed or created here: the checks only look.
    """
    warnings: list[str] = []
    if _jupyterlab_installed(prefix) is False:
        where = "this environment" if prefix is None else repr(str(prefix))
        advice = (
            f"jupyterlab is not installed in {where}; a frontend that starts its own "
            "Jupyter server from there (`jupyter lab`, PyCharm's managed server) needs it"
        )
        if _in_jetbrains_ide():
            advice += (
                ". In PyCharm the IDE-Managed Server must use the JupyterLab execution "
                "mode: IPyKernel mode ignores custom kernelspecs"
            )
        warnings.append(advice)
    try:
        from jupyter_core.paths import jupyter_runtime_dir

        runtime = pathlib.Path(jupyter_runtime_dir())
    except (ImportError, OSError) as exc:
        warnings.append(f"cannot determine the Jupyter runtime directory ({exc})")
        return warnings
    # a missing directory is created by Jupyter itself: what matters is whether the
    # nearest existing one lets it
    existing = runtime
    while not existing.exists():
        existing = existing.parent
    if not os.access(existing, os.W_OK):
        warnings.append(
            f"the Jupyter runtime directory {runtime} is not writable ({existing}); "
            "JupyterLab may fail to start. Point JUPYTER_RUNTIME_DIR at a writable directory."
        )
    return warnings


@dataclass
class NotebookRunReport:
    exit_code: int
    #: Executed (or rejected missing-id) code cells in order: (cell_id, status, printed, text).
    entries: list[tuple[str, str, str, str]] = field(default_factory=list)
    #: Notebook-level error before/around loop (e.g. invalid JSON / no cell list), if any.
    error: str | None = None


def run_notebook_file(path) -> NotebookRunReport:
    """Run code cells of `.ipynb` in document order by `id` (spec.md §7 `run-notebook`)."""
    path = pathlib.Path(path)
    try:
        text = path.read_text(encoding="utf-8")
        data = json.loads(text)
    except (OSError, UnicodeError, ValueError) as exc:
        return NotebookRunReport(1, [], f"cannot read notebook {str(path)!r}: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("cells"), list):
        return NotebookRunReport(1, [], f"invalid notebook {str(path)!r}: no cell list")

    code_cells = [
        raw for raw in data["cells"]
        if isinstance(raw, dict) and raw.get("cell_type") == "code"
    ]
    entries: list[tuple[str, str, str, str]] = []
    exit_code = 0
    runner = Runner(notebook=str(path), save_wait=0.0)
    try:
        for ordinal, raw in enumerate(code_cells, start=1):
            cid = raw.get("id")
            if not isinstance(cid, str) or not cid:
                msg = f"executed cell (code cell {ordinal}) has no id"
                entries.append(("", "error", "", f"eel: {msg}"))
                exit_code = 1
                break
            src = raw.get("source", "")
            if isinstance(src, list):
                src = "".join(str(part) for part in src)
            elif not isinstance(src, str):
                src = ""
            src = src.replace("\r\n", "\n").replace("\r", "\n")
            status, printed, value = runner.run(
                src, cell_id=cid, execution_count=ordinal, save_wait=0.0
            )
            entries.append((cid, status, printed, value))
            if status == "error":
                exit_code = 1
                break
    finally:
        runner.close()
    return NotebookRunReport(exit_code, entries, None)

