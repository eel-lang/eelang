---
id: eel-architecture
type: architecture-design
title: "Eel — the compiler: architecture"
status: active
parent: eel-goal-and-requirements
---

# Eel — the compiler: architecture

Two parts: the language rules — how eel maps onto Erlang — and the shape of the compiler (the
`.eel` → `.beam` pipeline).

## Language rules

### Names and modules

- A module is the path of its file under `src/`: `src/x/y.eel` → the Erlang module `x@y` (the
  `@` separator, as in Gleam). The full name always matches the file location.
- `from x.y import z as u` — the name `z` (all its arities) from module `x@y`, called as
  `u(...)`; `import x.y.z as u` — the module, calls `u.f(...)`. `as` may be omitted; the alias
  is then the last component of the path. The OTP standard library imports the same way:
  `from lists import reverse`. Calling a module by name without importing it is a compile error.
  `import *` and relative imports are errors.
- Function and variable names are **lowercase**: a capitalized name is an atom (§Atoms), never a
  binding or a definition (`def F():`, parameter `Ok` — compile errors).
- Variables map as in Gleam: the first binding of a name is `X`, every further rebinding is
  `X@1`, `X@2`, … (`x = x + 1` → `X@1 = X + 1`). A name captured by a lambda or a nested `def`
  cannot be rebound in the same scope (compile error) — capture is by value at the definition
  point.

### Values and atoms

- A string `"..."` (also `'...'`, `'''...'''`, with `r`/`u` prefixes) → the binary
  `<<"..."/utf8>>`. The quote style does not matter.
- **A capitalized name is an atom literal**: `Ok` → the atom `ok`, `MyError` → `my_error`
  (snake_case, as a Gleam constructor's tag). The rule holds in expression position
  (`x = Ok`, `{Ok: 1}` — an atom key) and in pattern position (`Ok = f()`, `case Ok:` — a
  literal, not a capture). `True`/`False`/`None` are the same mechanism: the atoms
  `true`/`false`/`nil`. Atoms with punctuation cannot be written. `Ok(...)` with arguments in a
  pattern is a compile error (no types in this release). Bytes literals are a compile error.
- `int`/`float` → an Erlang number. A tuple `(a, b)` → `{a, b}`; a list `[a, b]` → `[a, b]`;
  a dict `{'k': v}` → `#{<<"k">> => v}` (binary key), `{Ok: v}` → `#{ok => v}` (atom key).

### Patterns

A pattern binds names and checks the value: names (lowercase), `_`, literals, atoms
(capitalized), tuples, lists, dictionaries, type patterns, alternatives.

- **One pattern is an assignment**: `Pattern = expr`. Valid Python parses as is; a dictionary
  pattern as a target is not valid Python, so the source is rewritten before parsing:
  `{"key": [x, y, z]} = data` → `__eel_match__({"key": [x, y, z]}, data)` (the marker name is
  reserved; line positions are preserved). A mismatch crashes the process with `badmatch`.
- **`match..case` needs two or more branches**; a single branch is a compile error pointing at
  `=`. `case` patterns: the same forms plus `|` alternatives and a guard (`case p if g:`).
  Python's parser reads dictionary patterns (`MatchMapping`) and sequence patterns natively —
  no rewrite inside `match`.
- **`match x, y:`** matches a pair of values: the subjects become the tuple `{X, Y}` (each
  subject computed once), and comma-separated case patterns match it element-wise:
  `case 1, list():` → `{1, L} when is_list(L)`. `match (x, y):` is the same (the AST does not
  tell them apart, and the semantics coincide).
- **Type patterns** check the type and bind nothing: `int()` `float()` `bool()` `str()`
  `list()` `tuple()` `dict()` → the guard BIFs `is_integer`, `is_float`, `is_boolean`,
  `is_binary`, `is_list`, `is_tuple`, `is_map`. Arguments are a compile error; an unknown
  pattern call (`case foo(x):`) is a compile error listing the type patterns.
- Literals are strict (`=:=`): `case 1` does not match `1.0`. `*` — one, at the end, lists
  only. Or-patterns bind names only if every alternative binds the same ones. Repeating a name
  inside one pattern is a compile error.
- No pattern matched — `case_clause` (in `match`) or `badmatch` (in `=`), the process dies.
  The compiler does not require exhaustiveness — "let it crash".
- Bindings made inside a branch do not leak out of it: after a branch in the middle of a body
  only the live names survive (the join, §Generator).

### Branching and guards

- `if c:` / `elif` / `else` and `match` are statements. Last in a body (or in a notebook cell)
  they return the value of the executed branch; `else` is optional, and the path without `else`
  yields `nil`. Branches may end in anything — an assignment, a call, a `return`.
- `return` is allowed only in tail position — the last statement of a body or of a branch that
  is itself in tail position. Otherwise a compile error.
- **Truthiness is Python's**: false are `False`, `None`, `0`, `0.0` and empty string, list,
  tuple, dict; everything else is true. One rule for `if`, guards, comprehension filters and
  `and`/`or`/`not`. `and`/`or` return an operand (evaluated lazily), `not` returns a boolean.
- **A guard** is what Erlang accepts as a guard, plus a name's truthiness: comparisons and
  arithmetic over names and numbers, `and`/`or`/`not`, `case x if x:`. Calls, `%`, `//`, `**`
  in a guard are compile errors (move the computation into the branch body). A guard that
  fails evaluates to false, as in Erlang — so `1 < "a"` crashes outside a guard and is simply
  false inside one (a documented deviation). A name's truthiness expands into a comparison
  chain (`X =:= false orelse X =:= nil orelse X =:= <<>> orelse X =:= [] orelse X =:= {}
  orelse X =:= #{} orelse X == 0`) — no calls, so the clause stays a real guard.

### Functions, closures, decorators

- `def f(a, b): …` → `f(A, B) -> …`; a function's value is its last statement, and a last
  assignment is its right-hand side (`def f(): x = 5` returns `5`). Every module function is
  exported. Arity is part of a function's identity: `def f(x)` and `def f(x, y)` are `f/1` and
  `f/2`; a duplicate (name, arity) is a compile error.
- **Decorators** — on functions only, Python syntax; applied once, a chain inside out. In a
  module the body moves into a private `f@impl/N`, `f/N` wraps the value from
  `persistent_term`, and `eel_on_load/0` (`-on_load`) applies the decorators at load time. In
  the shell/notebook a nested `def` is decorated immediately at the definition
  (`F = Dec(fun …)`). A decorator is a function of arity 1 resolved as: a variable/nested
  function from scope, an imported name (`fun mod:dec/1`), or a module function.
- **A nested `def`** is an ordinary nested function: a `fun` bound to a name as a value, with
  recursion (`named_fun`). The name is an ordinary variable; capture is by value, and a
  captured name cannot be rebound. A call before the definition is a compile error.
- `lambda x: e` → `fun(X) -> E end`, capturing by value.

### Operators and basic operations

- `+` adds numbers and concatenates two strings or two lists; anything else crashes.
  `- * /` — as in Erlang; `/` is float division. `// % **` — Python semantics through
  `eel_rt` (int and float; division by zero crashes). `==`/`!=` are total, as in Python:
  `1 == 1.0` is true, mixed types are simply unequal (`1 == "a"` is false). Ordering
  comparisons (`< <= > >=`) of values of different types crash the process (in a guard:
  false).
  `is`/`is not` are compile errors. `|=` merges maps (`maps:merge`).
- `xs[i]`, `d['k']`, `len(x)`, `y in x`, `a if c else b` — dispatched on the
  runtime type by `eel_rt` (Python semantics, with one deliberate deviation: `in`
  compares strictly — see the deviations list):

  | Write | List | Tuple | Dict | String |
  |---|---|---|---|---|
  | `x[i]` | element, negative from the end | element | value; missing key crashes | one character |
  | `len(x)` | elements | elements | keys | `string:length` — characters, not bytes |
  | `y in x` | element | element | key | substring |

  An out-of-range index and a missing key crash the process (Python raises `IndexError`/
  `KeyError`; eel has no exceptions). Slices are not in this release.

### Comprehensions

- `[e for x in l if c]` → `[E || X <- eel_iter(L), truthy(C)]`; `{k: v for …}` → a map
  comprehension. Generators, filters and nesting transfer in order; a pattern target of a
  generator skips non-matching elements; a filter keeps on truthiness (Python's rule — the
  filter is a guard, so a name's truthiness expands into the comparison chain, and a filter
  call is a compile error like any guard call). `for k, v in m.items()` → the map generator
  `K := V <- M`; a dict iterates by keys (`eel_iter`: map → keys, list → elements, anything
  else → `bad_generator`). A set comprehension is a compile error.

### Standard-library methods

- Only on stdlib structures, non-mutating; the list is a compiler whitelist — unknown name or
  arity is a compile error, a wrong receiver crashes the process with a named reason
  (`{bad_receiver, Method, Value}`). The set is unchanged from the previous language:
  strings — `startswith/endswith/lower/upper/strip/lstrip/rstrip/split/join/replace/
  splitlines` (`string:*` under an `is_binary` check, `join` checks its parts are strings);
  dicts — `keys/values/items/get` (`maps:*`, a missing key in `get` gives `nil`); lists and
  tuples — `count` (by `=:=`). `m.items()` outside a generator → `maps:to_list(M)`. No
  mutating methods exist.

### Processes and messages

- `match receive():` is a selective receive: the clauses compile into an Erlang `receive` as a
  whole, a message that did not match stays in the mailbox, and with no matching clause the
  process waits. `case Timeout(ms):` is the timeout branch (`after ms -> …`); it must be the
  last clause, takes no guard, and may be the only clause.
- `receive` and `Timeout` are **reserved**: redefining `receive` or using `Timeout` outside
  `match receive():` is a compile error, not a silent hijack. `Timeout` is the only
  capitalized name that is not an atom.
- `send(pid, msg)` → `Pid ! Msg`; `self()` → the pid; `spawn(lambda: …)` → a new process.
  `send`/`self`/`spawn` are ordinary redefinable builtins (the fallback of name resolution).

### Built-in functions

- `print(x)` — output to stdout with Python-like display (a string as text, an atom as a bare
  name — `ok`, `True`, `False`, `None` for the three built-in atoms, numbers, lists/tuples/
  dicts in Python form), exactly one argument, returns `nil`.
- `print`, `zip`, `enumerate`, `range` are ordinary names: a user `def` wins over the builtin
  in that scope. `range(...)` — Python semantics, eager (a list), integers only; `zip`/
  `enumerate` — eager, lists only (otherwise `{bad_argument, Name, Value}`); all three live in
  `eel_rt` and work as ordinary generators in comprehension heads.

## The compiler

```
src/x/y.eel ──rewrite──▶ ast.parse ──▶ IR ──▶ checks ──▶ abstract forms ──ETF──▶ compile:forms ──▶ .beam
```

- **Rewrite** (before parsing) — the only place where eel syntax leaves Python: a dictionary
  pattern as an assignment target becomes the marker call `__eel_match__(Target, Expr)`. The
  token scan finds the first `=` at bracket depth zero (skipping `== != <= >=`); if the target
  side contains `{`, the statement is rewritten with positions preserved. `__eel_match__` is a
  reserved name.
- **Frontend** — the stock `ast.parse` from CPython 3.15; `compile()` is not called. The
  frontend reads the Python AST into the IR: capitalized `Name`s become atom literals (in
  expressions and in patterns — for `case Ok:` CPython gives a capture `MatchAs`, eel reads a
  literal), `MatchMapping`/`MatchSequence`/`MatchClass` become patterns (type patterns from
  the builtin checker names), `match x, y:` lowers its subject tuple into a pair, imports of
  the two kinds resolve to `x@y` remote calls. Forbidden syntax (`for`/`while`/`del`/mutation/
  `import *`/bytes literals/classes) is rejected here with a position.
- **IR** — our own tree without types, carrying the `.eel` line on every node; the backend
  never sees the Python AST.
- **Generator** — the heart of the backend. A function body is generated by a pure function
  over an immutable environment: `gen_block(stmts, env, tail_ok, live_after)`. Assignment
  binds a fresh version (`X`, `X@1`, …) without mutating the environment. Bodies are
  normalized first: a trailing expression becomes `return`; a trailing `if`/`match` recurses
  into its branches; a trailing assignment stays (its RHS is the value). A branch in tail
  position is an ordinary `case` whose value is the block's value. A branch in the middle of a
  body falls through and returns a join tuple of the **live** names — those read after the
  branching and assigned in at least one branch; a live name assigned in only some branches
  and unbound before is a compile error ("may be unbound after"); a name assigned in a branch
  and never read after it stays local to the branch. Every generated name is unique within
  the function.
- **`eel_rt`** — one Erlang module, shipped as source (`eel/runtime/eel_rt.erl`), compiled
  into the project's ebin by the build (if absent or older). It holds the Python-semantics
  helpers: `truthy/1`, `add/2`, `compare/2`, `mod/2`, `floordiv/2`, `pow/2`, `iter/1`,
  `range/3`, `zip/2`, `enumerate/2`, `join/2`, `print/1`, `str/1`, `at/2`, `length/1`,
  `contains/2`. Cheap checks (a guard's truthiness) are inlined into the forms; everything
  else is a call. The only reserved runtime names are `eel_rt` and `__eel_match__`; the
  compiler and the REPL execute the same code.
- **Diagnostics** — `EelError(code, path, line, col, message)`: Python `SyntaxError`s are
  translated to `eel: path:line: text`; known `erl_lint` errors are translated, unknown ones
  reported as "the generated Erlang was rejected — this is a compiler bug" with a position;
  an internal crash prints `eel: internal compiler error at path:line` and logs the traceback;
  one run collects the errors of all modules. Fuzzing enforces the invariant: forms or
  `EelError`, nothing else.
- **Build** — `eel build [DIR]` compiles `src/**` into `build/dev/erlang/<app>/ebin` (`<app>`
  is the project directory name); forms travel as an ETF blob
  (`_eel_artefacts/forms.etf`); `.erl` only with `--erl` (`erl_pp`), readable forms with
  `--dump-forms`. The manifest `_eel_artefacts/build.json` stores each module's source hash,
  its imports and its exported functions (name → arities). A changed module rebuilds itself
  and every dependent, transitively; modules compile in import order; a cross-module call to a
  project module is checked against the index (`module x@y has no function f/1 (has f/2)`).
  A directory without `src/` is an error. `--force` rebuilds everything. Removed `.eel` files
  drop their artefacts.
- **Build server** — one live Python process; the Erlang compiler (escript) is its child
  process, started with the server and stopped with it, so it never outlives its parent.
  Clients speak JSON lines over a unix socket (Windows runs eel through WSL). Two rules keep
  it alive: **a thread per connection** — a client that connects and says nothing cannot block
  the others, and a ping is answered while a build runs — and **a caller may leave** — every
  write is guarded, so a broken pipe ends that connection only. Builds are serialised by a
  lock; `stop` waits for the process to disappear and removes only its own endpoint files.
  `--no-daemon` runs an escript inside the process — the reference path the server is checked
  against, and the fallback for the library `build()`. Deferred: TCP on 127.0.0.1 with a
  token file (the transport unix sockets already give, at the price of WSL-only Windows) and
  answering `restart` on a changed package fingerprint (a rebuild of the compiler still needs
  a manual `eel daemon stop`).
- **CLI** — `eel build [DIR] [--erl] [--dump-forms] [--no-daemon] [--force]`,
  `eel run DIR MODULE FUNCTION [ARG …]` (builds and runs the function; the arguments travel
  as eel strings, that is UTF-8 binaries), `eel shell` (the REPL in a terminal),
  `eel install-kernel` (write the Jupyter kernelspec), `eel daemon start|stop|status`.

## REPL and notebook

- **REPL** — a persistent escript that reads one request per line and answers `OK value` /
  `ERR reason`, with what the cell printed arriving first as an `OUT` frame; the runtime is
  the same `eel_rt` module the build uses (the escript compiles it from source at startup).
  Values print in eel syntax (`ok`, `"hi"`, `(1, 2)`, `{ok: 1}`). A cell is the same block as
  a function body; a `def` in a cell is a nested definition (a named fun in a variable),
  decorators apply at once. Deferred: evaluating a cell in a monitored process so that an
  interrupt kills the cell instead of the session (today a blocked `receive()` still hangs the
  REPL until it is restarted).
- **Notebook** — a thin ipykernel subclass that declares `language_info.name = "python"`:
  highlighting, completion and the Python LSP keep working on the plain-Python text of the
  cells, while execution goes through the eel REPL. Empty cells, error marks and cells run
  without the extension are handled by the kernel itself.

## Verification

- **Differential tests** (`tests/differential/`) — a program valid in both worlds runs under
  CPython and under eel; the printed output must match. Capitalized atom names make this
  cheap: a token rewrite maps every capitalized name except `True`/`False`/`None` to
  `atoms.<name>`, and the `atoms` shim returns atom constants that compare equal to their
  name and print as it. Constructs where the CPython meaning differs by construction (`case
  Ok:`, `Ok = expr`, type patterns, processes) are covered by hand-written tests and by
  snapshots of the generated Erlang (`tests/snapshots/`), read and reviewed as code.
- **Rejection tests** — one per forbidden construct: early `return`, a guard call, a possibly
  unbound live name, a single-branch `match`, a capitalized `def`.
- **Runtime** — EUnit tables for `eel_rt` (truthiness, operators, indexing, `len`, `in`).
- **Build and server** — against fakes: a slow escript, a silent client, a client that left,
  a second server; the REVIEW §5 races reproduced deterministically.
- **Fuzzing** — the diagnostics invariant above. **ruff and CI on Linux** from the first
  commit; the suite skips (not fails) without `erl` in `PATH`.
