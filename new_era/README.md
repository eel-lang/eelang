# Eel — new era

The new era compiler: Python syntax, Erlang semantics (one binding per name, flat
modules, `eel_rt` runtime). See `spec.md`.

    python -m eel compile FILE --forms
    python -m eel build DIR
    python -m eel run DIR MODULE FUNCTION [ARG ...]
    python -m eel shell
    python -m eel install-kernel [--prefix ENV]

Cells and the Jupyter kernel are the second stage:

- the cell and kernel model is specified in [cells-spec.md](cells-spec.md): a cell sees
  all successfully executed code regardless of position; declarations are unique among
  the current cells and contain only names exported on every path (variables, functions,
  import aliases); a cell cannot read the old value of a name it declares; the kernel
  reads the saved `.ipynb`; cell numbers are Jupyter execution counts, not identities;
- the kernel reads the saved notebook each time: save the notebook before running a
  cell. The notebook path comes from `EEL_NOTEBOOK`, the launcher's explicit path, or
  jupyter_server's `JPY_SESSION_NAME` fallback; the kernel never writes the `.ipynb`;
- cells are not reactive: there is no dependency graph, re-execution or stale marker.
  Values computed from an old name stay stale until their own cell is run again, and a
  function or process keeps the values and code version it was created with when the
  cell that defined it is edited, re-run or deleted;
- `eel.kernel` is the ipykernel subclass (`language_info.name == "python"`), and
  `eel.debug` bridges PyCharm's Jupyter DAP (`debug_request`) to `edb dap` for Debug Cell.
