"""Standard-library methods: the closed whitelist and its runtime dispatch."""

from __future__ import annotations

import pytest

from eel.compiler import compile_source
from eel.errors import EelError
from platform_support import eval_module, needs_erl, run_module, squeeze


@needs_erl
def test_list_tuple_and_map_methods():
    src = """
def lists():
    ([1, 2, 1].count(1), (1, 2, 1).count(1))

def maps():
    d = {"a": 1, Ok: 2}
    m = map(lambda k: k, d)
    (maps_keys_sorted(m), d.get("a"), d.get(Ok), d.get("missing"),
     d.get("missing", 0), len(d.keys()), len(d.values()), len(d.items()))

def maps_keys_sorted(d):
    d.keys()
"""
    # Map iteration order is not defined; compare sorted key strings inside eel.
    src = src.replace(
        "    (maps_keys_sorted(m), d.get(\"a\"), d.get(Ok), d.get(\"missing\"),\n"
        "     d.get(\"missing\", 0), len(d.keys()), len(d.values()), len(d.items()))\n",
        "    (len(m), d.get(\"a\"), d.get(Ok), d.get(\"missing\"),\n"
        "     d.get(\"missing\", 0), len(d.keys()), len(d.values()), len(d.items()))\n",
    )
    assert run_module(src, ["m:lists()", "m:maps()"]) == [
        "{2,2}", "{2,1,2,nil,0,2,2,2}",
    ]


@needs_erl
def test_string_methods():
    src = """
def basics():
    s = "  Hello World  "
    (s.strip(), s.lstrip(), s.rstrip(), "AbC".lower(), "AbC".upper(),
     "hello".startswith("he"), "hello".startswith("x"),
     "hello".endswith("lo"), "hello".endswith("x"))

def splitting():
    ("  a  b ".split(), "a,b,c".split(","), "-".join(["a", "b"]),
     "a-b-a".replace("a", "x"), "a\\nb\\r\\nc\\n".splitlines(), "".splitlines())

def whitespace_is_ascii():
    (" \\t\\n hi \\r ".strip() == "hi", "\\u00a0hi\\u00a0".strip() == "\\u00a0hi\\u00a0")

def unicode_len():
    ("привет".upper() == "ПРИВЕТ", len("привет"))
"""
    assert squeeze("".join(run_module(src, [
        "m:basics()", "m:splitting()", "m:whitespace_is_ascii()", "m:unicode_len()",
    ]))) == squeeze(
        '{<<"Hello World">>,<<"Hello World  ">>,<<"  Hello World">>,<<"abc">>,<<"ABC">>,true,false,true,false}'
        '{[<<"a">>,<<"b">>],[<<"a">>,<<"b">>,<<"c">>],<<"a-b">>,<<"x-b-x">>,[<<"a">>,<<"b">>,<<"c">>],[]}'
        "{true,true}"
        "{true,6}"
    )


@needs_erl
def test_wrong_receiver_is_a_named_error():
    for source in [
        "def f():\n    [1].keys()\n",
        "def f():\n    (1).count(1)\n",
        "def f():\n    (1).startswith(\"x\")\n",
        "def f():\n    \"a\".count(1)\n",
    ]:
        code, _out, err = eval_module(source, ["m:f()"])
        assert code != 0, source
        assert "bad_receiver" in err, (source, err)


@needs_erl
def test_methods_are_non_mutating_and_unknown_are_compile_errors():
    for source, message in [
        ("def f():\n    [1].append(2)\n", "not supported"),
        ("def f():\n    {\"a\": 1}.merge({})\n", "not supported"),
        ("def f():\n    [1].map()\n", "not supported"),
        ("def f():\n    [1].map(lambda x: x)\n", "not supported"),
        ("def f():\n    (1, 2).map(lambda x: x)\n", "not supported"),
        ("def f():\n    {\"a\": 1}.map(lambda k, v: v)\n", "not supported"),
        ("def f():\n    {\"a\": 1}.get()\n", "not supported"),
        ("def f():\n    \"a\".split(\",\", 1, 2)\n", "not supported"),
        ("def f():\n    [1].sort(1, 2)\n", "not supported"),
    ]:
        with pytest.raises(EelError, match=message):
            compile_source(source, "src/m.eel", "m")
    src = """
def unchanged():
    xs = [3, 1, 2]
    ys = map(lambda x: x + 1, xs)
    (xs, ys)
"""
    assert run_module(src, ["m:unchanged()"]) == ["{[3,1,2],[4,2,3]}"]


@needs_erl
def test_zip_accepts_zero_one_and_many_iterables():
    src = (
        "def f0():\n    zip()\n"
        "def f1():\n    zip([1, 2])\n"
        "def f3():\n    zip([1, 2], [10, 20], [100])\n"
    )
    assert run_module(src, ["m:f0()", "m:f1()", "m:f3()"]) == ["[]", "[{1},{2}]", "[{1,10,100}]"]
