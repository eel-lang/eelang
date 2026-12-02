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
- Compile errors are `eel: <path>:<line>: <text>` on stderr, exit 1, no traceback. The first
  error stops the build. The message text is English (lowercase, no trailing period); so are
  the docs, comments and docstrings.
- The package shells out only to `escript` (the compilation driver) and to `erl` (for `eel
  run`) — both looked up in one place, `toolchain.py`. The parser is the stock `ast.parse`
  from CPython 3.15; `compile()` is never called.
- The runtime is one Erlang module, `eel/runtime/eel_rt.erl`, compiled into the project's ebin
  by the build. The names the language reserves are `eel_rt`, `__eel_match__`, `receive` and
  `Timeout`.

## Stages

- **toolchain.py** — the one place that looks for Erlang: `find_escript`, `find_erl`,
  `erlang_bin` (PATH first, then the standard install locations). Nothing else calls
  `shutil.which`.
- **frontend.py** — rewrite → `ast.parse` → IR. Before parsing, a dictionary pattern as an
  assignment target is rewritten into the marker call `__eel_match__(Target, Expr)` (the only
  place eel syntax leaves Python). The frontend then reads the Python AST: capitalized `Name`s
  are atom literals everywhere (expressions and patterns — `MatchAs` with a capitalized name is
  a literal, not a capture), a signed number is one literal; an `if`/`elif` chain is one
  statement with a flat list of branches; `MatchMapping`/`MatchSequence` become patterns;
  `MatchClass` becomes a type pattern for the seven builtin checkers (`int/float/bool/str/
  list/tuple/dict`, no arguments, nothing bound); `Timeout(ms)` inside `match receive():`
  becomes the timeout clause with any expression; the subject tuple of `match x, y:` lowers
  into a pair; `from x.y import z as u` and `import x.y.z as u` resolve to `x@y`/`x@y@z`
  remote references. Rejected here, with a position: `for`, `while`, `del`, augmented
  assignment other than `|=`, assignment through an index/attribute, `import *` and relative
  imports, classes, bytes and complex literals, capitalized `def` names/parameters, an
  `as` pattern, a single-branch `match`, a `return` outside tail position, a call of an
  arbitrary expression.
- **ir.py** — the IR nodes, every one carrying the `.eel` line; dataclasses whose node-bearing
  fields are declared with a role (`EXPR`, `BLOCK`, `PATTERN`, `PARAMS`, `QUAL`). Separates the
  backend from the Python AST.
- **visit.py** — the one walker: `fields(node)` → `(name, value, role)`, `children`, `walk`,
  all over the dataclass fields. A field that holds nodes without a role, or a value that is
  neither a node nor plain data, is a `CompilerBug` — a new node cannot be half-seen.
- **analysis.py** — what a construct reads and assigns, pure functions over the walker:
  `reads`, `assigned`, `definitely`, `live_outs`, `pattern_names`, `scope_locals`,
  `fun_arities`. A statement class missing from `ASSIGN_RULES`/`DEFINITE_RULES` raises. This is
  what decides the join after a branch; the generator never walks a tree for a name.
- **checks.py** — semantics that are not syntax: duplicate (name, arity) pairs, the reserved
  names.
- **emit.py** — IR → the Erlang Abstract Format (architecture.md, §Generator): the
  continuation (`Kont`) decides what a block hands on; versions `X`, `X@1`, … are minted in
  emission order and never repeat within a function; `and`/`or`, conditions and filters are a
  `case` over Python's truthiness; guards are real Erlang guards with the truthiness of the
  whole expression; an or-pattern is one clause per alternative sharing the body;
  comprehensions go through `eel_rt:iter`; stdlib methods come from a table; decorators of the
  two kinds (module: `persistent_term` + `-on_load`; local: applied at the definition);
  `match receive():` is a real `receive` with an `after`. The compile attribute is
  `no_auto_import, nowarn_ignored, nowarn_unused_vars, nowarn_unused_function, nowarn_nomatch,
  inline`. `calls_of` builds the call index for the build's cross-module check.
- **forms.py** — the only place that builds form tuples (`atom`, `int_`, `call_`, `case_`,
  `clause`, `match_`, …); `is_var`, `is_pure` read them.
- **term.py** — `Atom` and term printing to text (float/string escapes), for `--dump-forms`
  and tests.
- **etf.py** — the External Term Format encoder: forms → a blob, no dependencies, arbitrary
  precision ints, zlib when it pays off. A term nested deeper than a hundred levels is written
  over an explicit stack, so a long `elif` chain cannot exhaust the Python stack.
- **eel_compile.escript** — the Erlang side of the build, in two modes. As the **compiler
  daemon** it listens on a unix socket, detached, until `{stop}` or the idle timeout (30
  minutes, `EEL_DAEMON_IDLE_MS`); `ping` reports the fingerprint of its own source, so a client
  of another build restarts it. As the **stdin loop** it serves an escript inside the Python
  process (`--no-daemon`, and platforms without unix sockets). Requests: `{compile, EtfPath,
  ErlFlag}`, `{runtime, SrcPath, EbinDir}`, `{ping}`, `{stop}`; replies `OK` / `ERR <base64>`.
  It decodes the ETF, calls `compile:forms` with `[return, debug_info, {source, Path}]`, writes
  `.beam` (and `.erl` with the flag). The linter rejecting the forms is formatted `path:line:
  the generated Erlang was rejected — this is a compiler bug (<description>)`; no dump ever
  reaches the outside.
- **compiler.py** — the project model and the build: the `src/` tree, the module name from
  the file path, the manifest `build.json` with per-module source hash, imports and exports
  (name → arities), incremental rebuild of a module and its transitive dependents, the
  cross-module call check against the export index, `eel_rt` compilation into ebin, `--force`,
  a missing `src/` as an error. Two ways to reach the escript: `DAEMON` (the client of the
  compiler daemon) and `COMPILER` (the in-process one); a build uses the daemon and falls back
  to the process when there is none. The builder's fingerprint (the hash of the sources that
  affect code generation) invalidates the manifest when the compiler changes.
- **__main__.py** — the CLI: `build [DIR] [--erl] [--dump-forms] [--no-daemon] [--force]`,
  `run DIR MODULE FUNCTION [ARG …]`, `shell`, `install-kernel`, `daemon start|stop|status`.
- **session.py** — shell mode: a cell is the body of a function whose assigned names escape to
  the next cells (architecture.md, "REPL and notebook"); `Session.failed()` rolls the names
  back after a cell died at runtime.
- **repl.py + repl.escript** — the REPL: one request per line, live bindings, `print` output
  in an `OUT` frame, the runtime compiled from `eel_rt.erl` at startup; every cell in its own
  process, so an interrupt kills the cell and not the session.
- **kernel.py** — the Jupyter kernel: a thin ipykernel declaring `language_info.name =
  "python"`, with `Runner` holding the session and the REPL, tested without Jupyter.

## Boundaries and limits

- The top level allows `def` and the two import forms. The tree is `src/**` (module `x@y`).
  Out of scope: `import *` and relative imports, generator expressions, classes, sets,
  slices, `is`/`is not`, loops and mutation (forbidden), exceptions, f-strings, a call of an
  arbitrary expression (`f()` is by name).
- There are no types: annotations are documentation, no `-spec` is generated.
- The parser is CPython's; eel never replaces it (see architecture.md — the one rewrite).
