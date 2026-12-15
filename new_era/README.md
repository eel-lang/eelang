# Eel — new era

The new era compiler: Python syntax, Erlang semantics (one binding per name, flat
modules, `eel_rt` runtime). See `spec.md`.

    python -m eel compile FILE --forms
    python -m eel build DIR
    python -m eel run DIR MODULE FUNCTION [ARG ...]
    python -m eel shell
    python -m eel install-kernel [--prefix ENV]

Cells and the Jupyter kernel are the second stage:

- a cell is a function of the session names it mentions; only names bound on every path
  are exported to the next cell, assignments to an existing name are matches, and a
  top-level `def` in a later cell replaces the earlier binding (a `def` inside a branch
  cannot);
- imports are compile-time aliases and are idempotent across cells;
- `eel.kernel` is the ipykernel subclass (`language_info.name == "python"`), and
  `eel.debug` bridges PyCharm's Jupyter DAP (`debug_request`) to `edb dap` for Debug Cell.
