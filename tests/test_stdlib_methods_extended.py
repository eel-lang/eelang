"""The extended stdlib: strings, lists and tuples, plus the shared dispatcher."""

from __future__ import annotations

import pytest

from eel import analysis, emit
from eel.compiler import compile_source
from eel.errors import EelError
from platform_support import eval_module, needs_erl, run_module


STRINGS = """
def search():
    ("hello".find("l") == 2 and "hello".find("z") == -1
     and "hello".rfind("l") == 3 and "hello".rfind("z") == -1
     and "abc".find("") == 0 and "abc".rfind("") == 3
     and "привет мир".find("мир") == 7
     and "banana".rfind("an") == 3)

def partitioning():
    ("a=b=c".partition("=") == ("a", "=", "b=c")
     and "a=b=c".rpartition("=") == ("a=b", "=", "c")
     and "abc".partition("-") == ("abc", "", "")
     and "abc".rpartition("-") == ("abc", "", ""))

def splitting():
    ("a,b,c,d".split(",", 2) == ["a", "b", "c,d"]
     and "a,b,c,d".split(",", 0) == ["a,b,c,d"]
     and "a,b".split(",", -1) == ["a", "b"]
     and "a,b,c".rsplit(",") == ["a", "b", "c"]
     and "a,,b".split(",", 1) == ["a", ",b"])

def stripping():
    ("xxhelloxx".strip("x") == "hello"
     and "xxhelloxx".lstrip("x") == "helloxx"
     and "xxhelloxx".rstrip("x") == "xxhello"
     and "abcba".strip("ab") == "c"
     and "--привет--".strip("-") == "привет"
     and "aabb".strip("") == "aabb")

def to_atom():
    "hello".to_atom() == Hello and "my_atom".to_atom() == MyAtom
"""


LISTS_AND_TUPLES = """
def filtering_and_reversing():
    xs = [3, 1, 2, 1]
    ([x for x in xs if x % 2 == 0] == [2]
     and xs.filter(lambda x: x > 1) == [3, 2]
     and [0, 1, 2, "", None].filter(lambda x: x) == [1, 2]
     and xs.reverse() == [1, 2, 1, 3]
     and xs == [3, 1, 2, 1])

def sorting():
    xs = [3, 1, 2, 1]
    pairs = [(1, "a"), (0, "b"), (1, "c"), (0, "d")]
    (xs.sort() == [1, 1, 2, 3]
     and xs.sort(lambda x: -x) == [3, 2, 1, 1]
     and xs.sort_desc() == [3, 2, 1, 1]
     and xs.sort_desc(lambda x: -x) == [1, 1, 2, 3]
     and ["bb", "a", "ccc"].sort(lambda s: len(s)) == ["a", "bb", "ccc"]
     and pairs.sort(lambda p: p[0]) == [(0, "b"), (0, "d"), (1, "a"), (1, "c")]
     and pairs.sort_desc(lambda p: p[0]) == [(1, "a"), (1, "c"), (0, "b"), (0, "d")]
     and xs == [3, 1, 2, 1])

def lists_more():
    ([10, 20, 30].index(20) == 1
     and (1, 20, 2).index(20) == 1
     and [1, [2, [3, []], 4]].flatten() == [1, 2, 3, 4]
     and [1, 2, 1, 3, 2].unique() == [1, 2, 3]
     and len([1, 1.0, 1].unique()) == 2
     and ["a", "b", "c"].join("-") == "a-b-c"
     and [].join(",") == ""
     and "-".join(["a", "b"]) == "a-b")

def tuples():
    t = (3, 1, 2, 1)
    (t.map(lambda x: x * 2) == (6, 2, 4, 2)
     and t.index(2) == 2
     and t.reverse() == (1, 2, 1, 3)
     and t.sort() == (1, 1, 2, 3)
     and t == (3, 1, 2, 1)
     and t.count(1) == 2
     and (1, 2).map(lambda x: x + 1) == (2, 3))
"""


@needs_erl
def test_extended_string_methods():
    assert run_module(STRINGS, [
        "m:search()", "m:partitioning()", "m:splitting()",
        "m:stripping()", "m:to_atom()",
    ]) == ["true"] * 5


@needs_erl
def test_extended_list_and_tuple_methods():
    assert run_module(LISTS_AND_TUPLES, [
        "m:filtering_and_reversing()", "m:sorting()", "m:lists_more()",
        "m:tuples()",
    ]) == ["true"] * 4


@needs_erl
def test_index_not_found_and_wrong_receivers_are_runtime_errors():
    cases = [
        ("def f():\n    [1, 2].index(9)\n", "not_found"),
        ("def f():\n    (1, 2).index(9)\n", "not_found"),
        ("def f():\n    (1).filter(lambda x: x)\n", "bad_receiver"),
        ("def f():\n    (1).sort()\n", "bad_receiver"),
        ("def f():\n    (1, 2).sort(lambda x: x)\n", "bad_receiver"),
        ("def f():\n    \"a\".get_info()\n", "bad_receiver"),
        ("def f():\n    (1).is_alive()\n", "bad_receiver"),
        ("def f():\n    (1).get_env()\n", "bad_receiver"),
    ]
    for source, tag in cases:
        code, _out, err = eval_module(source, ["m:f()"])
        assert code != 0, source
        assert tag in err.lower(), (source, err)


@needs_erl
def test_split_and_strip_need_their_argument_types():
    for source in [
        "def f():\n    \"a,b\".split(\"\", 1)\n",
        "def f():\n    \"a,b\".split(\",\", \"x\")\n",
        "def f():\n    \"abc\".strip(1)\n",
    ]:
        code, _out, err = eval_module(source, ["m:f()"])
        assert code != 0, source
        assert "bad_argument" in err, (source, err)


def test_the_compiler_and_emitter_whitelists_cover_each_other():
    """Every whitelisted method has an emitter path (inline or eel_rt:method/3)."""
    whitelist = set().union(
        analysis._STR_METHODS, analysis._LIST_METHODS,
        analysis._MAP_METHODS, analysis._TUPLE_METHODS,
        analysis._PID_METHODS, analysis._APP_METHODS,
    )
    inline = set(emit._STR_METHODS) | {
        ("keys", 0), ("values", 0), ("items", 0), ("get", 1), ("get", 2),
    }
    assert whitelist == inline | emit._GENERIC_METHODS


@needs_erl
def test_removed_from_the_whitelist_but_still_rejected():
    for source in [
        "def f():\n    [1].append(2)\n",
        "def f():\n    (1, 2).get()\n",
        "def f():\n    {\"a\": 1}.merge({})\n",
    ]:
        with pytest.raises(EelError, match="not supported"):
            compile_source(source, "src/m.eel", "m")
