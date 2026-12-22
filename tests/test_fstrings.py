"""f-strings: interpolation with ``str`` (as in Python: a string as it is, any other
value as ``repr`` shows it); no format specifiers or conversions."""

from __future__ import annotations

import pytest

from eel.compiler import compile_source
from eel.errors import EelError
from platform_support import needs_erl, run_module


@needs_erl
def test_fstrings_interpolate_values():
    src = r'''
def values(x):
    name = "мир"
    d = {"a": 1}
    (f"привет, {name}!" == "привет, мир!",
     f"{1 + 2}" == "3",
     f"{True}-{False}-{None}" == "True-False-None",
     f"{Ok}" == "Ok",
     f"{x}" == "7",
     f"{[1, 2]}" == "[1, 2]",
     f"{[1, 'a']}" == "[1, 'a']",
     f"{(1, 2)}" == "(1, 2)",
     f"{(Ok, 'a')}" == "(Ok, 'a')",
     f"{d}" == "{'a': 1}",
     f"a{x}b" == "a7b")

def literals():
    (f"" == "", f"{{x}}" == "{x}", f"a{{b}}c" == "a{b}c",
     f"{'a'}" == "a", f"{1}{2}{3}" == "123",
     f"""a{1}""" == "a1")

def assigned(x):
    s = f"<{x}>"
    s == "<7>"

def nested(x):
    xs = [0, 1, 2, 3]
    (f"{xs[1:3]}" == "[1, 2]", f"{f'<{x}>'}" == "<7>")
'''
    assert run_module(src, [
        "m:values(7)", "m:literals()", "m:assigned(7)", "m:nested(7)",
    ]) == [
        "{true,true,true,true,true,true,true,true,true,true,true}",
        "{true,true,true,true,true,true}",
        "true",
        "{true,true}",
    ]


@needs_erl
def test_fstring_fields_are_evaluated_once_left_to_right():
    src = """
def tick(x):
    print(x)
    x

def f():
    f"{tick(1)}-{tick(2)}" == "1-2"
"""
    assert run_module(src, ["m:f()"]) == ["1", "2", "true"]


def test_fstring_names_are_analyzed():
    with pytest.raises(EelError, match="not defined"):
        compile_source('def f():\n    f"{missing}"\n', "src/m.eel", "m")
    with pytest.raises(EelError, match="guard"):
        compile_source(
            'def f(x):\n    match x:\n        case _ if f"{x}":\n            1\n',
            "src/m.eel", "m",
        )


def test_fstring_conversions_and_formatting_are_rejected():
    for source, message in [
        ('def f(x):\n    f"{x!r}"\n', "conversion"),
        ('def f(x):\n    f"{x!s}"\n', "conversion"),
        ('def f(x):\n    f"{x!a}"\n', "conversion"),
        ('def f(x):\n    f"{x=}"\n', "conversion"),
        ('def f(x):\n    f"{x:>10}"\n', "formatting"),
        ('def f(x):\n    f"{x:}"\n', "formatting"),
    ]:
        with pytest.raises(EelError, match=message):
            compile_source(source, "src/m.eel", "m")
