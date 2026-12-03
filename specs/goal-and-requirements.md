---
id: eel-goal-and-requirements
type: goal-and-requirements
title: Eel — Python syntax on the BEAM
status: active
---

# Eel

A language for the BEAM (the Erlang VM) with Python syntax and Erlang semantics: immutability,
pattern matching, processes — written like Python. Sources are `.eel` files; the compiler parses
them with the stock CPython 3.15 parser and emits the Erlang Abstract Format, then `.beam` files.

## Overview

Eel is a subset of Python syntax with Erlang/Gleam semantics. A program that is valid eel and valid
Python gives the same result, except for a short list of documented deviations (below) — the test
suite enforces this with a CPython differential oracle. The language is deliberately small: no
loops, no mutation, no classes, no exceptions. What Python's tooling can offer — the parser, the
syntax — is reused; what would drag in Python's runtime semantics is redefined in Erlang terms.

## The problem

The author wants Erlang's semantics — immutability, pattern matching, processes, "let it crash" —
in a language with Python syntax, parsed and formatted by Python's own tools. Gleam has the right
model but an ML-like syntax and a type system that gets in the way; Erlang has the right semantics
but an unfamiliar syntax. Eel takes Gleam's model of compiling to the BEAM (immutability, the
module system, the code generation into the Abstract Erlang Format) and expresses it in Python
syntax.

## Capabilities

The first useful release is an eel → BEAM compiler for the language below.

- **Compilation to the BEAM.** `.eel` sources compile to the Abstract Erlang Format and then to
  Erlang modules; every form carries the `.eel` line, so stack traces point into the eel source.
- **Syntax is plain Python.** Parsed by the stock CPython 3.15 parser. The only constructs that
  are not valid Python are rewritten before parsing: a dictionary pattern as an assignment target
  (`{"key": [x, y, z]} = data`) becomes a marker call `__eel_match__(...)`.
- **No mutating operations.** There are no `for` loops, no `while`, no `del`, no augmented
  assignment (except the `|=` map merge, which returns a new map). Rebinding is allowed:
  `x = x + 1` is a new Erlang name.
- **Atoms are bare capitalized names.** `Ok`, `MyError` — literals in expressions and in
  patterns. `Ok` is the atom `ok`, `MyError` the atom `my_error`. The atom's name is the
  spelling in lower case with a word boundary wherever an uppercase letter follows a
  lowercase one or a digit, or a run of capitals ends; underscores are kept as written:
  `MY_CONST` → `my_const`, `HTTPServer` → `http_server`, `IOError` → `io_error`. `'ok'` and
  `"ok"` are both strings. `True`/`False`/`None` are the atoms `true`/`false`/`nil`.
  Function and variable names are lowercase.
- **Patterns.** Names (lowercase), `_`, literals (a signed number is one literal: `case -1:`),
  atoms, tuples, lists with one trailing `*rest`, dictionaries, type patterns (`int()`,
  `float()`, `bool()`, `str()`, `list()`, `tuple()`, `dict()` — a type check that binds
  nothing), alternatives `p1 | p2`. The alternatives must bind the same names — each is
  its own clause with the same body — and a type pattern may be one of them. A single
  pattern is an assignment: `Pattern = expr`; a mismatch crashes the process (`badmatch`).
  `match..case` requires two or more branches; `match x, y:` matches a pair of values
  against comma-separated case patterns (`case 1, list():`). No pattern matched —
  `case_clause`, the process dies ("let it crash").
- **if/match are statements.** Last in a body they return the value of the executed branch;
  `else` is optional, the missing path yields `nil`. A name read after a branch must come
  out of every path — bound before the branch, or assigned in every branch; otherwise it is
  a compile error, never a stale value. `return` is allowed only in tail position (last
  statement of a body or of a branch in tail position). The value of a body ending in an
  assignment is the assignment's right-hand side: `def f(): x = 5` returns `5`.
- **Truthiness as in Python.** False are `False`, `None`, `0`, `0.0` and empty string, list,
  tuple, dict; everything else is true. One rule for `if`, guards, comprehension filters and
  `and`/`or`/`not`; `and`/`or` are lazy and return an operand, `not` returns a boolean.
- **Processes and messages.** `match receive():` is a selective receive; `case Timeout(ms):`
  is its timeout branch — the timeout is any expression, a name included. Plus `send(pid,
  msg)`, `self()`, `spawn(lambda: …)`.
- **Standard-library methods.** `d.keys()`, `s.split(",")`, `xs.count(1)` — Python's method-call
  syntax on stdlib values (`str`, `dict`, `list`, `tuple`). These are calls to OTP functions, not
  objects: the method list is closed (a compiler whitelist), and there are no mutating methods.
- **Redefinable builtins.** `print`, `zip`, `enumerate`, `range`, `send`, `self`, `spawn` are
  ordinary names: a user `def` with the same name wins, as in Python.
- **range, zip, enumerate.** `range(...)` — Python semantics, eager (a list). `zip(a, b)` — pairs
  up to the shorter list; `enumerate(xs[, start])` — `(index, value)` pairs; both eager and
  list-only.
- **Nested functions and lambdas.** `def` inside a body is a closure value (`fun`) with
  recursion; `lambda` — an anonymous fun. Capture is by value at the definition point: a name
  captured by a lambda or a nested `def` cannot be rebound afterwards (compile error).
- **Functions are values.** A module function of one arity is a value (`g = helper`,
  `by_argument(helper)`); with several arities a bare name cannot choose one — a compile
  error. An import and a builtin are not values: wrap them in a lambda.
- **Calls are by name.** `f(x)` calls a local closure, an import, a module function or a
  builtin, all resolved by name. Calling an arbitrary expression (`(lambda: 1)()`) is not
  supported.
- **Hierarchical modules.** The module name is the file path: `src/x/y.eel` → module `x@y`.
  Imports: `from x.y import z as u` (a function, all arities) and `import x.y.z as u`
  (a module, calls `u.f(...)`); `as` may be omitted. Erlang's stdlib imports the same way:
  `from lists import reverse`.
- **Basic operations.** `xs[0]`, `d['k']`, `len(x)`, `y in x`, `a if c else b` — mostly as in
  Python: negative indices; `len` of a string counts characters; `in` dispatches on the
  structure (element for list/tuple, key for dict, substring for string); lists and tuples
  compare element by element; a string iterates by its characters; out-of-range indices
  and missing keys crash the process. `in` compares strictly, not by `==` (a deviation).
- **print.** `print(x)` writes to stdout with Python-like display, returns `nil`.

## Deviations from Python

Each one is a documented decision, enforced by a differential or rejection test:

1. Atoms are bare capitalized names; `'a'` is a string, `'a' == "a"` is true; atoms with
   punctuation cannot be written.
2. A body's value: the last expression and the last assignment return a value (Python: `None`).
3. Early `return` is a compile error.
4. A guard is what Erlang accepts as a guard, and inside it the comparisons follow Erlang's
   term order: `5 < "zzz"` is true, `ok > 100` is true, while the same comparison outside a
   guard crashes. The truth of the whole guard expression is Python's (`case x if x and 1:`
   with `x = 1` is true; an empty list is false). Calls, `in`, indexing, `%`, `//`, `**` are
   compile errors; a guard that cannot be evaluated is false.
5. Functions overload by arity: two `def`s with the same name and different arities are two
   functions (Python keeps the last). A module function is a value only when it has one arity.
6. Capture is by value; rebinding a captured name is a compile error.
7. `match..case` with a single branch is a compile error — use `=`.
8. Ordering comparisons (`< <= > >=`): numbers with numbers, strings with strings, lists and
   tuples element by element — as in Python; values of different types crash the process
   (in a guard: Erlang's term order, deviation 4). `==`/`!=` are total — mixed types are
   simply unequal, as in Python.
9. A failed pattern match, a missing key, an out-of-range index crash the process (Python
   raises; eel has no exceptions).
10. `match x, y:` matches a pair of values; type patterns (`list()`, …) exist only in eel.
11. `True`/`False`/`None` are atoms, so arithmetic on them (`True + 1`) crashes instead of
    Python's bool arithmetic.
12. `y in x` compares **strictly**: lists and tuples use `=:=` (`1.0 in [1]` is false),
    dict keys use `maps:is_key`. Python uses `==`. Exact Python membership is not a goal;
    the strict rule matches how eel patterns compare.
13. A dict keeps the order of Erlang's terms, not the insertion order: `{"b": 1, "a": 2}`
    iterates as `a`, then `b`, and prints that way.
14. A name read after a branch must be bound on every path — in Python it is a run-time
    `UnboundLocalError`, in eel a compile error.

## Technical notes

- **Implemented in Python.** The parser is the stock `ast.parse` from CPython 3.15; `compile()`
  is not called, so Python's own checks do not get in the way of eel's semantics.
- **Forms go to Erlang as an ETF blob** (`binary_to_term`), not as text — an order of magnitude
  faster to decode; readable `.erl`/`.abstr` only under `--erl`/`--dump-forms`.
- **One runtime module `eel_rt`** (Erlang) holds the Python-semantics helpers (`truthy`, `mod`,
  `floordiv`, `pow`, `iter`, `range`, `zip`, `enumerate`, `print`, indexing, `len`, `in`); the
  compiler and the REPL share it.
- **The oracle is CPython.** A differential test runs one program under CPython (after a trivial
  rewrite of capitalized names into atom constants) and under eel and compares the output;
  a grammatical fuzzer does the same with random programs of assignments and branches —
  the shapes where a silently wrong join would hide. Constructs with no CPython counterpart
  (atom patterns, processes) are covered by snapshots of the generated Erlang and
  hand-written tests. Parity with Gleam is gone.
- **Errors are `eel: <path>:<line>: <text>`**, no traceback; the compiler never crashes — it
  returns forms or an `EelError` (the Erlang compiler rejecting the generated forms is
  reported as a bug of eel, never as the user's error).
