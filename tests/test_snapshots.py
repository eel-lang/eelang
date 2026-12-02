"""Inline snapshots of the generated Erlang (REVIEW-MASTER §3.10, §9.9).

The text is what `eel build --erl` writes: the forms pretty-printed by `erl_pp`, read and
reviewed as code. This is the level where a missing join and a name minted twice are
visible at a glance. The comparison squeezes whitespace — a new OTP's indentation must not
break it — and pins everything else: every name, every version, every form.
"""

from __future__ import annotations

import pathlib
import shutil
import tempfile

import pytest

from platform_support import build, needs_erl

# every snapshot is the text of a build: the whole module needs Erlang/OTP
pytestmark = needs_erl


def _erl(source: str) -> str:
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="eel-snap-"))
    (tmp / "src").mkdir()
    (tmp / "src" / "m.eel").write_text(source)
    out = build(tmp, erl=True)
    return (out / "ebin" / "m.erl").read_text()


def _function(text: str, name: str) -> str:
    """The source of one function: from its head to the line that ends it."""
    lines, inside = [], False
    for line in text.splitlines():
        if line.startswith(f"{name}("):
            inside = True
        if inside:
            lines.append(line)
            if line.endswith("."):
                return "\n".join(lines)
    raise AssertionError(f"no function {name} in the generated Erlang")


def _squeeze(text: str) -> str:
    return " ".join(text.split())


def _snap(source: str, name: str, expected: str) -> None:
    assert _squeeze(_function(_erl(source), name)) == _squeeze(expected)


def test_an_elif_chain_is_one_case_with_one_join():
    """The first branch is `V`, `elif` and `else` are nested in `false` — each with its own
    version — and one join `V@3` receives them all."""
    _snap(
        "def sign(n):\n    if n > 0:\n        v = 'pos'\n    elif n < 0:\n        v = 'neg'\n"
        "    else:\n        v = 'zero'\n    v\n",
        "sign",
        """
sign(N) ->
    V@3 =
        case eel_rt:gt(N, 0) of
            true ->
                V = <<"pos"/utf8>>,
                V;
            false ->
                case eel_rt:lt(N, 0) of
                    true ->
                        V@1 = <<"neg"/utf8>>,
                        V@1;
                    false ->
                        V@2 = <<"zero"/utf8>>,
                        V@2
                end
        end,
    V@3.
""")


def test_the_missing_else_path_is_none():
    _snap("def may(c):\n    if c:\n        1\n", "may",
          """
may(C) ->
    case eel_rt:truthy(C) of
        true ->
            1;
        false ->
            nil
    end.
""")


def test_a_conditional_expression_and_or_are_cases_over_truthiness():
    source = ("def pick(c, a, b):\n    a if c else b\n"
              "def either(a, b):\n    a or b\n")
    text = _erl(source)
    assert _squeeze(_function(text, "pick")) == _squeeze("""
pick(C, A, B) ->
    case eel_rt:truthy(C) of
        true -> A;
        false -> B
    end.
""")
    assert _squeeze(_function(text, "either")) == _squeeze("""
either(A, B) ->
    case eel_rt:truthy(A) of
        true -> A;
        false -> B
    end.
""")


def test_an_impure_left_operand_runs_once_through_an_anonymous_fun():
    _snap("def once(f):\n    f(1) or 2\n", "once",
          """
once(F) ->
    fun(_eel@b1) ->
           case eel_rt:truthy(_eel@b1) of
               true ->
                   _eel@b1;
               false ->
                   2
           end
    end(F(1)).
""")


def test_a_guard_is_a_real_guard():
    _snap(
        "def positive(v):\n    match v:\n        case n if n > 0:\n            'positive'\n"
        "        case _:\n            'other'\n",
        "positive",
        """
positive(V) ->
    case V of
        N when N > 0 ->
            <<"positive"/utf8>>;
        _ ->
            <<"other"/utf8>>
    end.
""")


def test_a_name_guard_is_the_truthiness_chain():
    text = _erl("def truthy(v):\n    match v:\n        case x if x:\n            'truthy'\n"
                "        case _:\n            'falsy'\n")
    assert _squeeze(_function(text, "truthy")) == _squeeze("""
truthy(V) ->
    case V of
        X
            when
                not ((((((X =:= false
                          orelse
                          X =:= nil)
                         orelse
                         X =:= <<>>)
                        orelse
                        X =:= [])
                       orelse
                        X =:= {})
                      orelse
                      is_map(X)
                      andalso
                      map_size(X) =:= 0)
                     orelse
                     X == 0) ->
            <<"truthy"/utf8>>;
        _ ->
            <<"falsy"/utf8>>
    end.
""")


def test_an_or_pattern_with_a_binding_is_one_clause_per_alternative():
    _snap(
        "def unwrap(v):\n    match v:\n        case (Ok, r) | (Error, r):\n            r\n"
        "        case _:\n            'none'\n",
        "unwrap",
        """
unwrap(V) ->
    case V of
        {ok, R} ->
            R;
        {error, R} ->
            R;
        _ ->
            <<"none"/utf8>>
    end.
""")


def test_a_receive_with_a_timeout_from_a_name():
    _snap(
        "def wait(ms):\n    match receive():\n        case (Ok, v):\n            v\n"
        "        case Timeout(ms):\n            TimedOut\n",
        "wait",
        """
wait(Ms) ->
    receive
        {ok, V} ->
            V
    after
        Ms -> timed_out
    end.
""")


def test_a_join_then_a_dict_pattern():
    _snap(
        "def after_branch(c, d):\n    if c:\n        y = 1\n    else:\n        y = 2\n"
        "    {\"k\": z} = {\"k\": 3}\n    (y, z)\n",
        "after_branch",
        """
after_branch(C, D) ->
    Y@2 =
        case eel_rt:truthy(C) of
            true ->
                Y = 1,
                Y;
            false ->
                Y@1 = 2,
                Y@1
        end,
    #{<<"k"/utf8>> := Z} = #{<<"k"/utf8>> => 3},
    {Y@2, Z}.
""")


def test_a_lambda_captures_and_a_nested_def_recurses_by_its_name():
    source = ("def adder(n):\n    lambda x: x + n\n"
              "def counter(start):\n    def step():\n        start + 1\n    step()\n")
    text = _erl(source)
    assert _squeeze(_function(text, "adder")) == _squeeze("""
adder(N) ->
    fun(X) ->
           eel_rt:add(X, N)
    end.
""")
    assert _squeeze(_function(text, "counter")) == _squeeze("""
counter(Start) ->
    Step =
        fun Step() ->
                eel_rt:add(Start, 1)
        end,
    Step().
""")


def test_a_comprehension_with_a_lazy_filter():
    assert _squeeze(_function(_erl("def squares(xs):\n    [x * x for x in xs if x]\n"), "squares")) == (
        "squares(Xs) -> [ X * X || X <- eel_rt:iter(Xs), eel_rt:truthy(X) ].")


def test_the_module_header():
    """No auto-import (a user's `length` stays theirs), the unused warnings off (a body's
    value is its last expression), the `.eel` path for the stack traces."""
    header = _erl("def f():\n    1\n").split("-file")[0]
    assert _squeeze(header) == _squeeze("""
-module(m).
-compile([no_auto_import, nowarn_ignored, nowarn_unused_vars,
          nowarn_unused_function, nowarn_nomatch, inline]).
-export([f/0]).
-export_type([]).
""")
    assert '-file("src/m.eel", 0).' in _erl("def f():\n    1\n")


def test_the_generated_erl_is_valid_erlang():
    """The `.erl` written for humans compiles on its own — it is a faithful image of the
    forms, not a separate rendering."""
    if not shutil.which("erlc"):
        pytest.skip("erlc is not in PATH")
    import subprocess
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="eel-snap-"))
    (tmp / "src").mkdir()
    (tmp / "src" / "m.eel").write_text(
        "def sign(n):\n    if n > 0:\n        v = 'pos'\n    elif n < 0:\n        v = 'neg'\n"
        "    else:\n        v = 'zero'\n    v\n"
        "def wait(ms):\n    match receive():\n        case (Ok, v):\n            v\n"
        "        case Timeout(ms):\n            TimedOut\n")
    out = build(tmp, erl=True)
    text = (out / "ebin" / "m.erl").read_text()
    alone = tmp / "alone"
    alone.mkdir()
    (alone / "m.erl").write_text(text)          # the file name must be the module's
    compiled = subprocess.run(["erlc", "-o", str(alone), str(alone / "m.erl")],
                              capture_output=True, text=True)
    assert compiled.returncode == 0, compiled.stdout + compiled.stderr
