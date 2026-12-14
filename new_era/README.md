# Eel — new era

The new era compiler: Python syntax, Erlang semantics (one binding per name, flat
modules, `eel_rt` runtime). See `spec.md`.

    python -m eel compile FILE --forms
    python -m eel build DIR
    python -m eel run DIR MODULE FUNCTION [ARG ...]
