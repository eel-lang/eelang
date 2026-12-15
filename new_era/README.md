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
- `eel.kernel` is the ipykernel subclass (`language_info.name == "python"`), and
  `eel.debug` bridges PyCharm's Jupyter DAP (`debug_request`) to `edb dap` for Debug Cell.
