"""Erlang abstract-form constructors.

The forms stay plain tuples (``etf.py`` encodes tuples); nothing outside this module
builds them by hand — the emitter and the tests call these functions, so the shape
of a form lives in exactly one place and nobody indexes into a form blindly.
"""

from __future__ import annotations

from .term import Atom


def atom(line: int, name: str) -> tuple:
    return (Atom("atom"), line, Atom(name))


def var(line: int, name) -> tuple:
    return (Atom("var"), line, Atom(name))


def int_(line: int, value: int) -> tuple:
    return (Atom("integer"), line, value)


def float_(line: int, value: float) -> tuple:
    return (Atom("float"), line, value)


def string(line: int, text: str) -> tuple:
    """A charlist element of a string literal: `{string, L, "chars"}`."""
    return (Atom("string"), line, text)


def bin_element(line: int, text: str) -> tuple:
    return (Atom("bin_element"), line, string(line, text), Atom("default"), [Atom("utf8")])


def bin_(line: int, text: str) -> tuple:
    return (Atom("bin"), line, [bin_element(line, text)])


def empty_bin(line: int) -> tuple:
    return (Atom("bin"), line, [])


def nil(line: int) -> tuple:
    return (Atom("nil"), line)


def cons(line: int, head: tuple, tail: tuple) -> tuple:
    return (Atom("cons"), line, head, tail)


def tuple_(line: int, items) -> tuple:
    return (Atom("tuple"), line, list(items))


def list_(line: int, forms) -> tuple:
    """A list literal: a cons chain."""
    out = nil(line)
    for form in reversed(list(forms)):
        out = cons(line, form, out)
    return out


def map_field_assoc(line: int, key: tuple, value: tuple) -> tuple:
    return (Atom("map_field_assoc"), line, key, value)


def map_field_exact(line: int, key: tuple, value: tuple) -> tuple:
    return (Atom("map_field_exact"), line, key, value)


def map_(line: int, fields) -> tuple:
    return (Atom("map"), line, list(fields))


def op(line: int, symbol: str, left: tuple, right: tuple) -> tuple:
    return (Atom("op"), line, Atom(symbol), left, right)


def unary_op(line: int, symbol: str, operand: tuple) -> tuple:
    return (Atom("op"), line, Atom(symbol), operand)


def remote_zero(line: int, module: str, function: str) -> tuple:
    """A remote reference whose module/function atoms carry the line 0 — the shape the
    from-import lowering has always used."""
    return (Atom("remote"), line, atom(0, module), atom(0, function))


def call_(line: int, callee: tuple, args) -> tuple:
    return (Atom("call"), line, callee, list(args))


def local_call(line: int, name: str, args) -> tuple:
    return call_(line, atom(line, name), args)


def remote(line: int, module: str, function: str) -> tuple:
    return (Atom("remote"), line, atom(line, module), atom(line, function))


def remote_call(line: int, module: str, function: str, args) -> tuple:
    return call_(line, remote(line, module, function), args)


def match_(line: int, pattern: tuple, value: tuple) -> tuple:
    return (Atom("match"), line, pattern, value)


def clause(line: int, patterns, guard, body) -> tuple:
    return (Atom("clause"), line, list(patterns), list(guard), list(body))


def case_(line: int, subject: tuple, clauses) -> tuple:
    return (Atom("case"), line, subject, list(clauses))


def try_(line: int, body, of_clauses, catch_clauses, after_body) -> tuple:
    return (
        Atom("try"),
        line,
        list(body),
        list(of_clauses),
        list(catch_clauses),
        list(after_body),
    )


def receive_(line: int, clauses, timeout=None, after_body=None) -> tuple:
    if timeout is None:
        return (Atom("receive"), line, list(clauses))
    return (Atom("receive"), line, list(clauses), timeout, list(after_body))


def fun_(line: int, clauses) -> tuple:
    return (Atom("fun"), line, (Atom("clauses"), list(clauses)))


def named_fun(line: int, name: Atom, clauses) -> tuple:
    return (Atom("named_fun"), line, name, list(clauses))


def local_fun(line: int, function: str, arity: int) -> tuple:
    """`fun name/arity` — a local fun reference (works during -on_load too).

    The arity is a plain integer in this form (unlike a remote fun)."""
    return (Atom("fun"), line, (Atom("function"), Atom(function), arity))


def remote_fun(line: int, module: str, function: str, arity: int) -> tuple:
    return (
        Atom("fun"),
        line,
        (Atom("function"), atom(line, module), atom(line, function), int_(line, arity)),
    )


def lc(line: int, element: tuple, qualifiers) -> tuple:
    return (Atom("lc"), line, element, list(qualifiers))


def mc(line: int, key: tuple, value: tuple, qualifiers) -> tuple:
    return (Atom("mc"), line, map_field_assoc(line, key, value), list(qualifiers))


def generate(line: int, pattern: tuple, iterable: tuple) -> tuple:
    return (Atom("generate"), line, pattern, iterable)


def m_generate(line: int, key_pattern: tuple, value_pattern: tuple, map_form: tuple) -> tuple:
    return (Atom("m_generate"), line, map_field_exact(line, key_pattern, value_pattern), map_form)


def function_(line: int, name: Atom, arity: int, clauses) -> tuple:
    return (Atom("function"), line, name, arity, list(clauses))


def attribute(line: int, name: str, value) -> tuple:
    return (Atom("attribute"), line, Atom(name), value)


def key_form(line: int, head: str, name: str, arity: int) -> tuple:
    """The decorator key `{head, name, arity}` as an expression form."""
    return tuple_(line, [atom(line, head), atom(line, name), int_(line, arity)])
