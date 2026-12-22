# Eel

Python syntax, Erlang semantics (one binding per name, flat modules, `eel_rt` runtime).
See `spec.md`.

    python -m eel compile FILE --forms
    python -m eel build DIR
    python -m eel run DIR MODULE FUNCTION [ARG ...]
    python -m eel shell
    python -m eel install-kernel [--prefix ENV]

`install-kernel` runs the target environment's `jupyter kernelspec list` after writing
the kernelspec and reports a missing Jupyter there, a broken Jupyter launcher, an `eel`
kernelspec shadowed by another location, missing JupyterLab (looked up in that same
environment), or an unwritable runtime directory; the check itself creates nothing.
The PyCharm advice (the IDE-Managed Server must use the JupyterLab execution mode:
IPyKernel mode ignores custom kernelspecs) is printed only inside a JetBrains IDE.

Cells and the Jupyter kernel are the second stage:

- the cell and kernel model is specified in [spec.md](spec.md) (part II, §13–§26): the
  successfully executed cells in the runtime are the source of truth, not unexecuted
  cells of the document. A cell sees all successfully executed cells regardless of
  position; declarations contain only names exported on every path (variables, functions,
  import aliases); a new cell cannot declare a name held by another executed cell, and
  only the last successfully executed cell can be executed again with its own names:
  re-executing it replaces its names after success. Every earlier cell is frozen until
  the kernel is restarted, and amending or removing one of its names returns an error
  that says so. A cell cannot read the old value of a name it declares; cell numbers are
  Jupyter execution counts, not identities;
- with a frontend `cellId` the executed code is used as-is and the saved `.ipynb` is not
  read. Without `cellId` (nbclient) the target is identified by an exact code match in
  the saved notebook. The notebook path comes from `EEL_NOTEBOOK`, the launcher's
  explicit path, or jupyter_server's `JPY_SESSION_NAME` fallback; the kernel never writes
  the `.ipynb`. PyCharm sends no `cellId` and saves its notebook lazily; the Eel plugin
  saves an eel notebook before it submits a cell. If the plugin is not installed or the
  save has not reached disk yet, a real cell without a saved match waits up to
  `EEL_SAVE_WAIT` seconds (default 20, `0` disables; a value that is not a finite
  number falls back to the default with a log line) for the exact source to appear, and
  the timeout error says that it waited; `Ctrl+S` before running avoids the wait. Silent
  helper cells never wait;
- editing a cell without executing it, or deleting it from the notebook, does not remove
  its runtime names; a failed or interrupted run leaves the runtime unchanged. Only a
  successful re-execution of the last executed cell (or a kernel restart) changes or
  removes names;
- cells are not reactive: there is no dependency graph, re-execution or stale marker.
  A function or process keeps the values and code version it was created with when the
  last cell is edited, re-run or deleted;
- `eel.kernel` is the ipykernel subclass (`language_info.name == "python"`), and
  `eel.debug` bridges PyCharm's Jupyter DAP (`debug_request`) to `edb dap` for Debug Cell.
- a cell result (like `eel run` output), `print` and f-strings show a value the same
  way, with Python-style `repr`: strings are quoted, atoms use their capitalized Eel
  spelling, and containers use Python brackets and punctuation (`'hello'`, `(Ok, 1)`,
  `{'a': 1}`); a string by itself is shown as it is, as in Python. Dictionary key
  order follows the Erlang map (`maps:to_list/1`), not Python insertion order, and is
  not guaranteed.
