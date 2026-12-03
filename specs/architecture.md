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
- Variables map to Erlang names by version: the first binding of a name minted in a function
  is `X`, every next one `X@1`, `X@2`, … (`x = x + 1` → `X@1 = X + 1`). Versions are minted in
  emission order — in every branch of their own — and only grow: a name is never minted twice
  in a function. A name captured by a lambda or a nested `def` cannot be rebound in the same
  scope (compile error) — capture is by value at the definition point.

### Values and atoms

- A string `"..."` (also `'...'`, `'''...'''`, with `r`/`u` prefixes) → the binary
  `<<"..."/utf8>>`. The quote style does not matter.
- **A capitalized name is an atom literal**: `Ok` → the atom `ok`, `MyError` → `my_error`,
  `MY_CONST` → `my_const`, `HTTPServer` → `http_server` — the spelling in lower case, with a
  word boundary wherever an uppercase letter follows a lowercase one or a digit, or a run of
  capitals ends; underscores are kept as written. The rule holds in expression position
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
- Literals are strict (`=:=`): `case 1` does not match `1.0`; a signed number is one literal
  (`case -1:` is the integer −1). `*` — one, at the end, lists only. Or-patterns: the
  alternatives must bind the same names — each is its own clause with the same body — and a
  type pattern may be one of them. Repeating a name inside one pattern is a compile error.
- No pattern matched — `case_clause` (in `match`) or `badmatch` (in `=`), the process dies.
  The compiler does not require exhaustiveness — "let it crash".
- A name read after a branch must come out of every path — bound before the branch or assigned
  in every branch; otherwise a compile error (`'x' is assigned only in some branches and may be
  unbound after`), never a stale value. The branch then hands on exactly the names read after
  it (the join, §Generator); a name assigned in a branch and never read afterwards stays there.

### Branching and guards

- `if c:` / `elif` / `else` and `match` are statements. Last in a body (or in a notebook cell)
  they return the value of the executed branch; `else` is optional, and the path without `else`
  yields `nil`. Branches may end in anything — an assignment, a call, a `return`. **A branch
  that is the last statement of a block continues that block**: its value and its names go on,
  so a trailing `elif` followed by code, a nested `if` and the last branch of a notebook cell
  all keep their bindings. An `if`/`elif` chain is one statement with a flat list of branches
  (a hand-written `else: if …` is flattened the same way).
- `return` is allowed only in tail position — the last statement of a body or of a branch that
  is itself in tail position. Otherwise a compile error.
- **Truthiness is Python's**: false are `False`, `None`, `0`, `0.0` and empty string, list,
  tuple, dict; everything else is true. One rule for `if`, guards, comprehension filters and
  `and`/`or`/`not`. `and`/`or` return an operand (evaluated lazily), `not` returns a boolean.
- **Control flow is always a `case`**: `and`/`or`, a condition of `if`, a conditional
  expression, a filter of a comprehension — never a runtime call with eagerly evaluated
  arguments. `and`/`or` are lazy and return an operand; a left operand that cannot be repeated
  (a call) is bound by an anonymous fun applied exactly once.
- **A guard is an Erlang guard**: comparisons and arithmetic over names and numbers,
  `and`/`or`/`not`, a name's truthiness (`case x if x:`). It goes into the clause as it is — no
  eel code runs in it, so a selective receive stays selective. Calls, `in`, indexing, `%`,
  `//`, `**` in a guard are compile errors (move the computation into the branch body), and a
  guard that cannot be evaluated is false, as in Erlang. **Inside a guard the comparisons
  follow Erlang's term order** — `5 < "zzz"` is true — where the same comparison outside would
  crash (a documented deviation). **The truth of the whole guard expression is Python's**: a
  name expands into a comparison chain (`X =:= false orelse X =:= nil orelse X =:= <<>> orelse
  X =:= [] orelse X =:= {} orelse (is_map(X) andalso map_size(X) =:= 0) orelse X == 0`), a
  literal is decided at compile time (`x and 1` with `x = 1` is true), a number is compared
  with zero.

### Functions, closures, decorators

- `def f(a, b): …` → `f(A, B) -> …`; a function's value is its last statement, and a last
  assignment is its right-hand side (`def f(): x = 5` returns `5`). Every module function is
  exported. Arity is part of a function's identity: `def f(x)` and `def f(x, y)` are `f/1` and
  `f/2`; a duplicate (name, arity) is a compile error.
- **A module function is a value when it has one arity**: `g = helper` is `fun helper/0`, and
  a call through a parameter works. With several arities a bare name cannot choose one — a
  compile error; an import and a builtin are not values (wrap them in a lambda). Calls are by
  name: `(lambda: 1)()` is not supported.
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
  comparisons (`< <= > >=`): numbers with numbers, strings with strings, lists and tuples
  element by element, as in Python; values of different types crash with `{bad_compare, A, B}`
  (in a guard: Erlang's term order).
  `is`/`is not` are compile errors. `|=` merges maps (`maps:merge`).
- `xs[i]`, `d['k']`, `len(x)`, `y in x`, `a if c else b` — dispatched on the
  runtime type by `eel_rt` (Python semantics, with one deliberate deviation: `in`
  compares strictly — see the deviations list):

  | Write | List | Tuple | Dict | String |
  |---|---|---|---|---|
  | `x[i]` | element, negative from the end | element | value; missing key crashes | one character |
  | `len(x)` | elements | elements | keys | `string:length` — characters, not bytes |
  | `y in x` | element | element | key | substring |
  | `for v in x` | elements | — | keys | characters |

  An out-of-range index and a missing key crash the process (Python raises `IndexError`/
  `KeyError`; eel has no exceptions). Slices are not in this release.

### Comprehensions

- `[e for x in l if c]` → `[E || X <- eel_rt:iter(L), eel_rt:truthy(C)]`; `{k: v for …}` → a
  map comprehension. Generators, filters and nesting transfer in order; a pattern target of a
  generator skips non-matching elements; a filter keeps on Python's truthiness — the same
  `case` as an `if` condition, so calls are allowed and `and`/`or` in a filter are lazy.
  `for k, v in m.items()` → the map generator `K := V <- M`; a dict iterates by keys
  (`eel_rt:iter`: map → keys, list → elements, string → characters, anything else →
  `bad_generator`). Comprehension targets are local to the comprehension. A set comprehension
  is a compile error.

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
  last clause, takes no guard, and may be the only clause. The timeout is any expression —
  a parameter or a variable included — evaluated before the wait.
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
- **Frontend** (`frontend.py`) — the stock `ast.parse` from CPython 3.15; `compile()` is not
  called. The frontend reads the Python AST into the IR: capitalized `Name`s become atom
  literals (in expressions and in patterns — for `case Ok:` CPython gives a capture `MatchAs`,
  eel reads a literal; a signed number is one literal — `case -1:`), an `if`/`elif` chain
  becomes one statement with a flat list of branches, `MatchMapping`/`MatchSequence`/
  `MatchClass` become patterns (type patterns from the builtin checker names), `match x, y:`
  lowers its subject tuple into a pair, `case Timeout(ms):` takes any expression as the
  timeout, imports of the two kinds resolve to `x@y` remote calls. Forbidden syntax
  (`for`/`while`/`del`/mutation/`import *`/bytes literals/classes) is rejected here with a
  position.
- **IR** (`ir.py`) — our own tree without types, carrying the `.eel` line on every node; the
  backend never sees the Python AST. The node classes are dataclasses whose fields carry
  roles (`EXPR`, `BLOCK`, `PATTERN`, `PARAMS`, `QUAL`): a field that can hold a node and has
  no role is a compiler bug, so a new node cannot be half-seen.
- **Walker** (`visit.py`) — one way to walk the tree: `fields`, `children`, `walk`, over the
  dataclass fields and their roles. No pass finds a child by naming a field.
- **Analysis** (`analysis.py`) — what a construct reads and assigns, as pure functions over the
  walker: `reads` (a `Var` in expression role is a read, a name in pattern role is a binding, a
  call reads its callee, a nested function contributes its free names), `assigned`,
  `definitely` (assigned on every path), `live_outs` (per statement: the names read after it
  and not reassigned first), `fun_arities` (the names bound only by nested `def`s). A statement
  class without an assignment rule and a definite-assignment rule is a compiler bug.
- **Generator** (`emit.py`) — the heart of the backend: IR → the Erlang Abstract Format,
  the forms built only through `forms.py`. Three things are kept apart on purpose:
  - *what a construct reads and assigns* comes from the analysis — nothing here walks a tree
    to find a name;
  - *whether a block's value and names are needed afterwards* is its continuation,
    `Kont(value, escape)`. A function body is `Kont(True, ())`: its value is the result and
    nothing outlives it. A branch in the middle of a body gets `Kont(False, join)`, where the
    join is *read after it* ∩ *assigned by it*. **A branch that is the last statement of a
    block continues with that block's continuation** — so a trailing `elif` in the middle of a
    function, a nested `if` and the last branch of a notebook cell all keep their bindings. A
    cell is `Kont(True, every name it assigns)`.
  - *the emission itself* only mints names and builds forms. A scope is flat — the parameters
    and everything assigned in the body — and its `vars` map a name to its current version;
    every branch works on its own fork of it. Expressions emit to exactly one form; only
    statements may prepend a binding.
  - The shapes: a branch in the middle of a body hands its join on as `V@3 = case … end` (one
    name) or `{A@2, B@2} = case … end` (several); a trailing branch with names to hand on
    returns `{Value, {A, B}}`. Every name the continuation needs must come out of every path —
    checked before the branch is emitted (`'x' is assigned only in some branches and may be
    unbound after`), never left to `erl_lint`. Only what is read afterwards is handed on: a
    name assigned in a branch and never read again stays in the branch.
  - An or-pattern is one clause per alternative sharing the body — the alternatives binding
    the same names. A guard is emitted as a real guard (`guard_form`): a name becomes the
    truthiness chain, a literal `true`/`false`, a number a comparison with zero; a type
    pattern brings `is_integer(B)` and the like into the guard sequence of its clause.
  - A name read before it is definitely assigned is a compile error (`name 'x' is used before
    it is assigned`), a name that is nobody's is `name 'x' is not defined`, a name captured by
    a closure cannot be rebound, and a nested `def` called with a foreign arity is caught
    statically.
- **`eel_rt`** — one Erlang module, shipped as source (`eel/runtime/eel_rt.erl`), compiled
  into the project's ebin by the build (if absent or older). It holds the Python-semantics
  helpers: `truthy/1`, `not_/1`, `add/2`, `lt/le/gt/ge/2` (over `cmp_`: numbers, strings,
  lists and tuples element by element), `mod/2`, `floordiv/2`, `pow/2`, `iter/1`, `range/3`,
  `zip/2`, `enumerate/2`, `join/2`, `at/2`, `length/1`, `contains/2`, `print/1`, `str/1`,
  `str_tuple/1`, `str_map/1`. Cheap checks (a guard's truthiness) are inlined into the forms;
  everything else is a call; control flow is never a call. The reserved names of the language
  are `eel_rt`, `__eel_match__`, `receive` and `Timeout`; the compiler and the REPL execute the
  same code.
- **Diagnostics** — a compile error is an `EelError` whose text is `<line>: <message>` inside
  a module and `<path>:<line>: <message>` at the build (`eel: src/x.eel:3: …` on stderr, exit
  1, no traceback; a `SyntaxError` of the parser is translated the same way). The first error
  stops the build. When the Erlang compiler rejects the forms eel generated it is never the
  user's fault: a `CompilerBug` — `path:line: the generated Erlang was rejected — this is a
  compiler bug (<the linter's own description>)`. The compiler does not crash either: code
  nested too deeply and a missing `escript` are errors like any other. The test suite and
  fuzzing enforce the invariant: forms or an `EelError`, nothing else.
- **Build** — `eel build [DIR]` compiles `src/**` into `build/dev/erlang/<app>/ebin` (`<app>`
  is the project directory name); forms travel as an ETF blob
  (`_eel_artefacts/forms.etf`); `.erl` only with `--erl` (`erl_pp`), readable forms with
  `--dump-forms`. The manifest `_eel_artefacts/build.json` stores each module's source hash,
  its imports and its exported functions (name → arities). A changed module rebuilds itself
  and every dependent, transitively; a cross-module call to a project module is checked
  against the index (`module x@y has no function f/1 (has f/2)`).
  A directory without `src/` is an error. `--force` rebuilds everything. Removed `.eel` files
  drop their artefacts.
- **Compiler daemon** (`eel_compile.escript --daemon`) — one escript on a unix socket, the
  only background process. A build starts it on demand; every later command — each a fresh
  Python process — reuses the Erlang VM, and no compiler code is ever served stale: `ping`
  answers with the fingerprint of the escript, and a daemon of another build is restarted,
  never reused. It is detached from the command that started it and exits by itself after an
  idle period (30 minutes; `EEL_DAEMON_IDLE_MS` overrides it) that starts when the last client
  was served; it removes only the files that are still its own. It serves one request at a
  time, so a client waits for a reply as long as it takes — a big build compiles for more than
  a few seconds, and a second client waits for the first one's job. `eel daemon
  start|stop|status` manage it. `--no-daemon` runs an escript inside the process — the
  fallback for a platform without unix sockets (Windows runs eel through WSL). Deferred: the
  start race — two clients starting a daemon at once give two daemons; the second takes over
  the socket, the first leaves when idle.
- **CLI** — `eel build [DIR] [--erl] [--dump-forms] [--no-daemon] [--force]`,
  `eel run DIR MODULE FUNCTION [ARG …]` (builds and runs the function; the arguments travel
  as eel strings, that is UTF-8 binaries), `eel shell` (the REPL in a terminal),
  `eel install-kernel` (write the Jupyter kernelspec), `eel daemon start|stop|status`.

## REPL and notebook

- **REPL** — a persistent escript that reads one request per line and answers `OK value` /
  `ERR reason`, with what the cell printed arriving first as an `OUT` frame; the runtime is
  the same `eel_rt` module the build uses (the escript compiles it from source at startup).
  Values print in eel syntax (`ok`, `"hi"`, `(1, 2)`, `{ok: 1}`). A cell is the body of a
  function — the same generator as a module's, with one difference written into its
  continuation: every name the cell assigns goes on to the next cells. The expression is an
  anonymous function whose parameters are the names the cell reads; it returns `{eel_cell,
  Value, [{Name, Value}, …]}` and the REPL stores the names. So a binding made in the last
  branch of a cell survives it like any other. A `def` in a cell is a nested definition (a
  named fun in a variable), decorators apply at once. A cell runs in its own process: an
  interrupt or a crash kills the cell, the session keeps the bindings it had — and the Python
  side is rolled back the same way (`Session.failed()`).
- **Notebook** — a thin ipykernel subclass that declares `language_info.name = "python"`:
  highlighting, completion and the Python LSP keep working on the plain-Python text of the
  cells, while execution goes through the eel REPL. Empty cells, error marks and cells run
  without the extension are handled by the kernel itself.

## Verification

- **Differential tests** (`tests/differential_programs/`) — a program valid in both worlds runs
  under CPython and under eel; the printed output must match. Capitalized atom names make this
  cheap: a token rewrite maps every capitalized name except `True`/`False`/`None` to
  `atoms.<name>`, and the `atoms` shim returns atom constants that compare equal to their
  name and print as it. Constructs where the CPython meaning differs by construction (`case
  Ok:`, `Ok = expr`, type patterns, processes) are covered by hand-written tests and by
  snapshots of the generated Erlang (`tests/test_snapshots.py`: the text `eel build --erl`
  writes, pretty-printed by `erl_pp`, read and reviewed as code).
- **The join, twice** — `test_analysis.py` checks what a construct reads, assigns and
  definitely assigns as sets, without Erlang; `test_joins.py` runs the same programs through a
  build and `erl`. Every way of reading a name after a branch is there: by name, through an
  index, `in`, a conditional expression, a call, a decorator, a dict pattern.
- **The walker** (`test_ir.py`) — every node class of a corpus program is reached through
  `fields`, every node-bearing field has a role, every statement class has its analysis rules;
  a class that breaks one of these is a compiler bug by construction.
- **Rejection tests** — one per forbidden construct: early `return`, a call in a guard, a name
  read after a branch that is not bound on every path, a single-branch `match`, a capitalized
  `def`, code nested too deeply.
- **The error contract** (`test_errors_contract.py`) — what the Erlang side reports reaches
  the user as `path:line: text`, never as a term dump or a traceback.
- **Fuzzing** (`test_fuzz.py`) — a grammatical fuzzer generates random programs of assignments,
  `if/elif/else` and `match` with guards, closed by reads of every kind, and compares eel with
  CPython (450 programs a run; `EEL_FUZZ_PROGRAMS` and `EEL_FUZZ_SEED` change it). In its
  first run it found two compiler bugs: a signed literal in a pattern, and the body of an
  or-pattern emitted once per alternative on the same scope.
- **Cells** (`test_cells.py`) — the notebook path through the real `Runner`: what a cell reads
  and hands on, a trailing branch, a runtime failure rolling the session back.
- **Runtime** — EUnit tables for `eel_rt` (truthiness, operators, ordering, indexing, `len`,
  `in`, iteration).
- **The daemon** (`test_daemon.py`) — started on demand, reused, restarted on another build,
  the idle exit, whose files are whose, a reply that takes long.
- **Not yet**: ruff and CI. Without Erlang/OTP the suite is skipped, not failed: 305 passed,
  207 skipped on a machine with no `erl` and no `escript` (`needs_erl` and `needs_escript` in
  `tests/platform_support.py`).
