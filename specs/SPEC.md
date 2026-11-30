---
id: eel-compiler-package
type: module-design
title: Eel — the compiler package
status: active
parent: eel-architecture
---

# Eel — the compiler package

The `eel/` package turns an `.eel` source into the Erlang Abstract Format and a `.beam`. The
language rules live in architecture.md (patterns in `eel-patterns`); here — the package's
responsibilities, boundaries and stages.

## Responsibilities

- `python -m eel build DIR` compiles the `src/**` tree into `build/dev/erlang/<app>/ebin`
  (`<app>` is the project directory name). The manifest and the ETF blob of forms live in
  `build/dev/erlang/<app>/_eel_artefacts/`; `.erl`/`.abstr` only with `--erl`/`--dump-forms`.
- Compile errors are `eel: <path>:<line>: <text>` on stderr, exit 1, no traceback, errors of
  all modules collected in one run. The message text is English (lowercase, no trailing
  period); so are the docs, comments and docstrings.
- The package shells out only to `escript` (the compilation driver) and to `erl` (for `eel
  run`). The parser is the stock `ast.parse` from CPython 3.15; `compile()` is never called.
- The runtime is one Erlang module, `eel/runtime/eel_rt.erl`, compiled into the project's ebin
  by the build. The only names the language reserves are the module `eel_rt` and the rewrite
  marker `__eel_match__`.

## Stages

- **frontend.py** — rewrite → `ast.parse` → IR. Before parsing, a dictionary pattern as an
  assignment target is rewritten into the marker call `__eel_match__(Target, Expr)`. The
  frontend then reads the Python AST: capitalized `Name`s are atom literals everywhere
  (expressions and patterns — `MatchAs` with a capitalized name is a literal, not a capture);
  `MatchMapping`/`MatchSequence` become patterns; `MatchClass` becomes a type pattern for the
  seven builtin checkers (`int/float/bool/str/list/tuple/dict`, no arguments, nothing bound)
  and `Timeout(ms)` inside `match receive():` becomes the timeout clause; the subject tuple of
  `match x, y:` lowers into a pair of subjects; `from x.y import z as u` and
  `import x.y.z as u` resolve to `x@y`/`x@y@z` remote references. Rejected here: `for`,
  `while`, `del`, augmented assignment other than `|=`, assignment through an index/
  attribute, `import *` and relative imports, classes, bytes literals, capitalized `def`
  names/parameters, a single-branch `match`, early `return`, a guard call or `%`/`//`/`**`
  in a guard, a possibly unbound live name, a captured name being rebound.
- **ir.py** — the IR nodes, every one carrying the `.eel` line; separates the backend from the
  Python AST.
- **checks.py** — semantics that are not syntax: duplicate (name, arity) pairs, the reserved
  names (`eel_rt`, `__eel_match__`, `receive`, `Timeout`).
- **gen.py** — IR → Erlang Abstract Format, as pure functions: `gen_block(stmts, env, live_after, ctx)` over
  an immutable environment of name versions, the join of live names after a mid-body branch,
  tail normalization (trailing expression → `return`), guards with the inlined truthiness
  chain, comprehensions through `eel_rt:iter`, stdlib methods from the backend's table,
  decorators of the two kinds (module: `persistent_term` + `-on_load`; local: applied at the
  definition), `match receive():` → a real Erlang `receive` with an `after` timeout. The
  compile attribute repeats Gleam's (`no_auto_import, nowarn_ignored, nowarn_unused_vars,
  nowarn_unused_function, nowarn_nomatch, inline`).
- **term.py** — `Atom` and term printing to text (float/string escapes), for `file:consult`
  and tests.
- **etf.py** — the External Term Format encoder: forms → a blob, no dependencies, arbitrary
  precision ints, zlib when it pays off.
- **eel_compile.escript** — the compiler server on stdin: `{EtfPath, ErlFlag}.` requests, `OK`
  / `ERR <base64>` answers; decodes the ETF, calls `compile:forms` with `[return, debug_info,
  {source, Path}]`, writes `.beam` (and `.erl` with the flag); known `erl_lint` errors are
  formatted `path:line: text`, unknown ones are wrapped as "the generated Erlang was rejected
  — this is a compiler bug"; no dump ever reaches the outside.
- **build.py** — the project model: the `src/` tree, the module name from the file path, the
  manifest `build.json` with per-module source hash, imports and exports (name → arities),
  incremental rebuild of a module and its transitive dependents, the cross-module call check
  against the export index, the compile order by imports, `eel_rt` compilation into ebin,
  `--force`, a missing `src/` as an error.
- **server.py + client.py** — the build server (one Python process, the escript compiler as
  its child over stdin/stdout, TCP on 127.0.0.1, a token file in the cache directory, a thread
  per connection, fingerprint check → `restart`) and the thin client (socket/pathlib, no
  compiler import) with the in-process fallback.
- **cli.py** — `build`, `run` (build + `erl` invocation with the code path), `shell`,
  `daemon start|stop|status`.
- **repl.py + repl.escript** — the REPL: one request per line, live bindings, `print` output
  in an `OUT` frame, the runtime compiled from `eel_rt.erl` at startup; values in eel syntax.
  **session.py** — shell mode: a cell → forms, state between cells. **kernel.py** — the thin
  ipykernel declaring `language_info.name = "python"`, with `Runner` holding the session and
  tested without Jupyter.

## Boundaries and limits

- The top level allows `def` and the two import forms. The tree is `src/**` (module `x@y`).
  Out of scope: `import *` and relative imports, generator expressions, classes, sets,
  slices, `is`/`is not`, loops and mutation (forbidden), exceptions, f-strings.
- There are no types: annotations are documentation, no `-spec` is generated.
- The parser is CPython's; eel never replaces it (see architecture.md — the one rewrite).
