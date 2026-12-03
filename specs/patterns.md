---
id: eel-patterns
type: module-design
title: Eel — patterns (pattern matching)
status: active
parent: eel-architecture
---

# Eel — patterns

A pattern is the shape of a value: it binds names and checks that the value matches. A mismatch
**crashes the process** ("let it crash") — `badmatch` for an assignment, `case_clause` for
`match`. The compiler does not require exhaustiveness. Patterns live in the frontend (parsing
and checks) and the generator (forms).

## Where patterns are allowed

- **Assignment** `Pattern = expr` — the form for a single pattern: names, `_`, literals,
  atoms, tuples, lists, dictionaries. Type patterns do not fit here (they bind nothing) and
  are `match`/`case` only. Valid Python parses as is; a dictionary
  target does not (Python: "cannot assign to dict literal"), so it is rewritten before
  parsing — see below.
- **`match`/`case`** — two or more branches; the same pattern forms plus `|` alternatives and
  a guard (`case p if g:`). A single branch is a compile error pointing at `=`.
- **`match x, y:`** — the subjects are a pair; comma-separated `case` patterns match it
  element-wise.
- **Function parameters and comprehension targets** — irrefutable patterns (a name; a
  tuple/list pattern in a comprehension target, which skips non-matching elements as in
  Python).

## The pattern forms

| Pattern | Erlang |
|---|---|
| `name` (lowercase) | `{var, 'Name'}` — a new binding; on rebinding — `X@N` |
| `_` | `{var, '_'}` |
| `Ok`, `MyError`, `MY_CONST` (capitalized) | `{atom, ok}`, `{atom, my_error}`, `{atom, my_const}` — a literal, **not** a binding |
| `True`/`False`/`None` | `{atom, true}`/`{atom, false}`/`{atom, nil}` |
| literal | `{integer, …}`, `{float, …}`, `{bin, …}` — strict (`=:=`): `case 1` does not match `1.0`; a signed number is one literal: `case -1:` is `{integer, -1}` |
| `(a, b)` | `{tuple, [A, B]}` |
| `[h, *t]` | `{cons, H, T}`; `[a, b]` → `{cons, A, {cons, B, nil}}` |
| `{"k": v}` | `{map, [{map_field_exact, <<"k">>, V}]}` — binary key |
| `{Ok: v}` | `{map, [{map_field_exact, ok, V}]}` — atom key |
| `int()` … `dict()` | a guard BIF: `is_integer` … `is_map` — checks, binds nothing |
| `p1 \| p2` | one clause per alternative, sharing the body |

A type pattern takes no arguments; `case foo(x):` (any other pattern call) is a compile error
listing the seven checkers: `int() float() bool() str() list() tuple() dict()`. `Ok(...)` with
arguments is a compile error (no types in this release). `Timeout(ms)` is the timeout clause
and only exists inside `match receive():`; the name `Timeout` is reserved everywhere else.

## Rules

- **Binding**: every lowercase name becomes a new Erlang variable. Repeating a name inside one
  pattern is a compile error (Erlang would silently compare distinct variables); in `match`
  Python's own parser catches it first. `x, x = …` rebinds, as in Python.
- **Capitalized names never bind**: `Ok = f()` checks that `f()` returned the atom `ok` and
  binds nothing. The frontend reads CPython's capture `MatchAs` for `case Ok:` as a literal.
- **The value** of an assignment is the RHS (Erlang's match evaluates to it).
- **Or-patterns**: the alternatives must bind the same names — otherwise a compile error
  (`or-pattern alternatives must bind the same names`). Each alternative is its own clause
  with the same body and the same guard; a type pattern may be an alternative
  (`case list() | tuple():`) and brings its own check into its clause.
- **Literals are strict**: numbers of different types are different values.
- **`*`** — one, at the end, lists only.
- **Multi-subject**: `match x, y:` lowers to the pair `{X, Y}` (each subject computed once);
  `case 1, list():` → `{1, L} when is_list(L)`. `match (x, y):` behaves identically (the AST
  does not distinguish, and the semantics coincide).
- **What survives a branch**: a name read after a branch must come out of every path — bound
  before the branch or in every branch (a name bound by the pattern counts for its own
  `case`); otherwise a compile error, `'x' is assigned only in some branches and may be
  unbound after`. A name bound only in some branches and never read afterwards simply stays
  in them (the join, architecture.md §Generator).
- **The timeout**: `case Timeout(ms):` takes any expression, evaluated before the wait.

## The dictionary-target rewrite

`{"key": [x, y, z]} = data` is not valid Python, so before `ast.parse` the statement becomes
`__eel_match__({"key": [x, y, z]}, data)` — a valid call the frontend reads as an assignment
with a dictionary pattern. The token scan looks for the first `=` at bracket depth zero
(skipping `==`, `!=`, `<=`, `>=`); a `{` anywhere in the target side triggers the rewrite.
Nested dictionaries inside tuple/list targets rewrite too. Positions are preserved (the
statement stays one line). `__eel_match__` is a reserved name. The same mechanism served the
old constructor patterns.

An atom key of a `case` mapping leaves Python the same way: `case {Ok: x}:` is not valid
Python (a mapping key is a literal or a value pattern, and a bare capitalized name is
neither), so it is rewritten into `case {__eel_key__.Ok: x}:` before parsing and read back
as the atom `ok`. `__eel_key__` is a reserved name. These two rewrites are the only places
eel syntax leaves Python.

## Not supported

`as` patterns; named fields `T(x=…)`; a non-literal dict key in a pattern; `*` anywhere but
the end, and more than one; class patterns (no types).
