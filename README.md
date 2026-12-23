# Eel

Eel is a language with Python-like syntax and Erlang/BEAM semantics — not a subset of Python. It has one binding per name with no variable renaming, `=` is a pattern match rather than assignment, modules are flat `CapWords` names, basic operations run through the small `eel_rt` runtime on BEAM, and notebook cells execute on BEAM under a last-cell ownership model. The normative specification is [`spec.md`](spec.md) (parts I and II).

## Installation and requirements

- Erlang/OTP in `PATH` (`erl` and `escript`): OTP 28+ for compiling and running code; **OTP 29+** for Debug Cell with `edb`.
- Python `>= 3.11`.

**Base install:** `pip install .` (or `pip install eelang` from a package). It installs the compiler, the `eel` CLI, `eel shell`, batch `run-notebook` and the bundled `eel_rt` runtime sources, and does **not** require `ipykernel`. Without any optional extra these commands work: `compile`, `build`, `run`, `run-notebook`, `shell`.

**Jupyter kernel and `install-kernel`:** install the `notebook` extra with `pip install "eelang[notebook]"` (it pulls `ipykernel>=7.4.0` and `jupyter_client`). Under a base install, `eel install-kernel` and launching the kernel print one line

```
eel: Jupyter kernel support is not installed — pip install "eelang[notebook]"
```

and exit with code 1, without a Python traceback.

## CLI commands

```
python -m eel compile FILE (-o OUT.beam | --forms | --erl)
python -m eel build [DIR]
python -m eel run [DIR] MODULE FUNCTION [ARG ...]
python -m eel run-notebook FILE.ipynb
python -m eel shell
python -m eel install-kernel [--prefix ENV]
```

- `eel compile --forms`: stdout carries exactly one ETF term; diagnostics are `eel: path:line: text` on stderr and exit code != 0. Source files are read as UTF-8 (BOM accepted, `utf-8-sig`).
- `eel build [DIR]`: flat build of `src/*.eel` plus `eel_rt` into `build/dev/erlang/<app>/ebin` via a staging directory. Nothing in the target `ebin` changes unless the whole build succeeds.
- `eel run [DIR] MODULE FUNCTION [ARG ...]`: builds the project and calls `MODULE:FUNCTION(ARG...)`. It prints the result via `repr`, **including `None`** (`eel_rt:repr` returns `"None"` for `nil`, and `run` prints `"None"`). In a notebook, by contrast, empty/definition-only cells and results equal to `value == "None"` are hidden by the current `Runner` rule (`value = ""`), so an expression returning `None` is not shown there. On a runtime error `run` prints one `eel: runtime error: ...` line on stderr and exits with code 1, without leaving `erl_crash.dump` in the working directory.
- `eel run-notebook FILE.ipynb`: runs code cells in document order by `id` via `Runner.run(..., cell_id=...)`, so identical code in different cells with different `id`s does not clash. A code cell without a non-empty `id` fails with `executed cell (code cell <k>) has no id` and exit code 1 (not 0). Execution stops at the first error with exit code 1. The `.ipynb` file is never rewritten, and `ipykernel` is not needed for `run-notebook`.
- `eel shell`: interactive REPL over `session.py` without a notebook model. Multiline blocks use a deterministic `tokenize` rule (no `codeop` or `compile()`): unclosed brackets/tokens or a trailing `:` of the last significant token read continuation `... ` lines **until the first blank line**. An ordinary line runs immediately without an extra Enter. Exit with `quit`, `exit`, `:q` or EOF. Ctrl+C prints `interrupted` and keeps the session alive.

## `install-kernel` checks and `repr` format

`install-kernel` runs the target environment's `jupyter kernelspec list` after writing the kernelspec and reports a missing Jupyter there, a broken Jupyter launcher, an `eel` kernelspec shadowed by another location, missing JupyterLab (looked up in that same environment), or an unwritable runtime directory; the check itself creates nothing. The PyCharm advice (the IDE-Managed Server must use the JupyterLab execution mode: IPyKernel mode ignores custom kernelspecs) is printed only inside a JetBrains IDE.

Values are displayed with Python-style `repr` across the notebook result, `eel shell` and `eel run`: strings are quoted, atoms use their capitalized Eel spelling (`Ok`, `MyError`), and containers use Python brackets and punctuation (`'hello'`, `(Ok, 1)`, `{'a': 1}`, one-element tuples `(x,)`); a string by itself (`str`/`print`) is shown as it is, as in Python. Dictionary key order follows the Erlang map (`maps:to_list/1`), not Python insertion order, and is not guaranteed.

## Notebook model, `last` and its cost

Cells and the Jupyter kernel are specified in [spec.md](spec.md) (part II, §13–§26):

- the successfully executed cells in the runtime are the source of truth, not unexecuted cells of the document. A cell sees all successfully executed cells regardless of position; declarations `D(C)` contain only names exported on every path (variables, functions, import aliases — only definitely-bound names); a new cell cannot declare a name held by another executed cell, and only the last successfully executed cell (`last`) can be executed again with its own names: re-executing it replaces its names after success. Every earlier cell is frozen until the kernel is restarted, and amending or removing one of its names returns an error that says so. A cell cannot read the old value of a name it declares; cell numbers are Jupyter execution counts, not identities;
- editing a cell without executing it, or deleting it from the notebook, does not remove its runtime names; a failed or interrupted run leaves the runtime unchanged (`values`, `last` and the REPL `Bindings` commit atomically in the cell reply). Only a successful re-execution of the last executed cell (or a kernel restart) changes or removes names;
- cells are not reactive: there is no dependency graph, automatic re-execution or stale marker set. A function or process keeps the values and code version it was created with when another cell runs or changes;
- **previous results:** in expression position (not in patterns or parameters, where `_` stays a wildcard) `_` is the value of the last successfully executed cell, `__` the value of the second-to-last successfully executed run, and `_12` the value produced by execution number 12 (Jupyter `execution_count`, i.e. `In [12]`). Results live in the Erlang REPL bindings and commit atomically with the cell: failed, interrupted and non-committing (`silent` service) runs neither read nor change them, and `_12` for a run that has not succeeded is a compile error (`cannot read '_12' — ...`). `__` and `_<digits>` names cannot be declared in notebook cells; `eel shell` does not provide these references.

**The cost of the `last` model (spec.md §13.1):** any successful execution — even a read-only cell with no declarations (`x`) or an empty cell — becomes the new `last` and freezes the previous last cell. Example: run cell `A: x = 1`, then run a new cell `B: x` (it returns `1` and becomes `last`); `A` is no longer `last`, so editing `A` to `x = 2` and running it again without restarting the kernel now fails (`name 'x' belongs to this cell, which is no longer the last executed cell... restart the kernel`). `x` stays `1` for other cells until kernel restart. Only `last` can be re-executed with its own live names or drop them. There is no stale set and no automatic re-ordering of cells — this is the deliberate price of a simple model.

### Cell identity and `EEL_SAVE_WAIT`

- With a frontend `cellId` (`metadata.cellId` of `execute_request`) the target id is taken directly: the code is used as-is and the saved `.ipynb` is not read (unsaved edits execute fine). Without `cellId` the target is an exact unique code match among code cells of the saved notebook that has a non-empty `id`; 0 or more than 1 matches is a deterministic error.
- The notebook path comes from `EEL_NOTEBOOK`, the explicit launcher/`Runner` path, or `JPY_SESSION_NAME` fallback; the kernel never writes the `.ipynb`.
- `EEL_SAVE_WAIT` is a finite number of seconds, default `20` (`0` disables waiting; negative values become `0.0`; `inf`, `nan` or non-numeric text fall back to `20.0` with a log warning). Waiting only applies when no saved cell matches the executed code yet (the grace period for PyCharm's lazy save; the Eel plugin itself saves only the document of the target notebook before submitting a cell).
- **Immediate errors without waiting:** an empty or unset notebook path raises `notebook path is not configured` immediately (under 1 second even with `save_wait=5`); more than one code match raises an ambiguity error immediately without sleeping; a matched cell with no `id` raises `has no id` immediately. After a real wait the timeout text reports the actual seconds, e.g. `after waiting 0.05 s for the notebook to be saved` (never a rounded `"0"`).

### `silent` execution and `user_expressions`

There are three exact `silent=True` modes (§15.2):

- the two helper strings `pass` and `import debugpy\ndebugpy.debug_this_thread()` (after `strip()` and `\r\n`→`\n` normalization) answer instantly with `ok` outside the model and with `user_expressions = {}`, regardless of `cellId` — they do not read `.ipynb`, do not touch `last`/`numbers` or bindings, and emit nothing to IOPub;
- `silent=True` without `cellId` (not a helper string) is **service execution without committing**: it runs through `Runner.run_service` (`Commit=false`, `Removals=[]`), never calls `prepare`/`commit`, never reads `.ipynb` and needs no notebook path, and never changes `values`/`imports`/`numbers`/`last` or REPL `Bindings`. New names in service code have no cross-cell ownership conflicts, though reading a name declared by that code before binding it is a compile error. Nothing (`stream` of stdout or error stderr, nor `execute_result`) is published to IOPub; `user_expressions` are evaluated on success;
- `silent=True` with a non-empty `cellId` (not a helper string) is a normal execution committed under the usual ownership and `last` rules (`save_wait=0`, `numbers[target]` = current `self.execution_count` of the kernel). `self.execution_count` itself never increments on `silent`, and no `stream` or `execute_result` is sent to IOPub.

`user_expressions` are evaluated only when the main cell finishes with `status == "ok"` (on error — and for the two helper strings — `user_expressions` is `{}`). They run sequentially on one snapshot of the already-committed `Bindings` with `Commit=false` and `Removals=()`, so they change neither `Bindings` nor the session model. Values are returned as `{"status": "ok", "data": {"text/plain": <eel_rt:repr>}, "metadata": {}}`, errors as `{"status": "error", "ename": "EelError", "evalue": ..., "traceback": [...]}` without stopping other expressions. `print` inside a `user_expression` is captured by the per-cell collector and discarded.

### Interrupts, module slot pool and runtime death

- `kernel.json` explicitly sets `"interrupt_mode": "signal"`. On Linux `jupyter_client` `km.interrupt_kernel()` sends `SIGINT` → the kernel's `_sigint` → nonblocking `repl.interrupt()` over a self-pipe and an interrupt dispatcher thread (if the node is frozen by `edb`, it first issues `continue` to `edb` and then interrupts the cell). No locks or `stdin` writes happen in the signal handler itself, and `interrupt` replies are matched and dropped by their request ids without shifting other replies. An interrupted cell ends with `eel runtime error: interrupted` and changes neither bindings nor `last`; the kernel stays alive and runs the next cell. On Windows the path is `JPY_INTERRUPT_EVENT` → `ParentPollerWindows` → `interrupt_main` → the same `_sigint` (Windows is a secondary platform).
- **Pool of module slots:** notebook cells run in `K` preallocated module atoms `eel_cell_slot_0` … `eel_cell_slot_<K-1>` (`K = 1024` by default, settable via the `pool_size` constructor argument or `EEL_CELL_SLOT_POOL`, an integer `>= 1`). All `K` atoms are created once at node start — `list_to_atom` is never called during cell runs, so module atoms cannot grow unboundedly. A free slot is chosen via `code:soft_purge` (`false` skips the slot) and `code:load_binary` (`not_purged` tries the next slot); forced `code:purge` is never used, so old processes and function values keep running their own code version and are never killed. If all `K` slots are held by live processes/versions, the cell fails with `code version pool exhausted` (advice: stop old processes or restart the kernel) without changing `Bindings`, the model or `last`.
- **Fatal REPL process death:** one `escript` process lives per kernel and holds `Bindings` in its memory. If it dies or its frame channel breaks, the kernel does **not** silently restart an empty REPL under the old notebook model; it enters a fatal state where the current and all subsequent cells return an error containing `runtime process is no longer running; restart the kernel` until the kernel is restarted.

## Language differences from Python (summary)

Eel has Python-like syntax and Erlang/BEAM semantics. The exhaustive list of behavioural differences of syntactically valid constructs is §11.1 of `spec.md`; highlights:

- single binding per name (`x = x + 1` with an already-bound `x` is a runtime `badmatch`, not reassignment), `=` is pattern match; `True`/`False`/`None` and Capitalized identifiers are atoms (`snake_case` conversion keeps underscores as written); map key order is `maps:to_list`; type patterns only in `match/case`; no `for`/`while`/`class`/`with`/`assert`/`yield`/augmented assignment — comprehensions and recursion are used instead.
- single-branch `match` is allowed with any pattern (`case` semantics: on mismatch or false guard it fails with `case_clause`); `case x:` captures a fresh `x` (and after a successful `match` `x` is bound). `in`/`count`/`index`/`unique` use strict `=:=` comparison (`Ok` and `"ok"` differ, and `1` and `1.0` are distinct under `=:=`, unlike `==`).
- `zip` accepts `0..N` iterables (`zip()` returns `[]`); iterables in comprehensions, `map`, `reduce`, `zip` and `enumerate` are lists (elements), tuples (elements), strings/binaries (Unicode codepoint strings) and maps (keys). Comprehension targets must be fresh names; an element not matching a target pattern is skipped.
- `splitlines()` recognizes all 11 Python line boundaries (`\r\n` is one boundary), whereas `strip`/`split()` strip ASCII whitespace ` \t\n\r\f\v`. String `len`, indexing and slices work in Unicode codepoints. `<` outside guards uses `eel_rt` (`{bad_compare, A, B}` on mixed types); `<` inside guards uses BEAM term order. A `BoolOp` (`and`/`or`) in a guard is a truthiness/boolean connective only — putting it in value position (`(a and b) == 1`) is a compile error `a guard cannot compute`.

## Debug Cell and `edb`

- Source: `https://github.com/WhatsApp/edb`, branch `main`. Build from source on **Erlang/OTP 29+** with `rebar3` (built for OTP ≥ 26): in an `edb` clone run `rebar3 escriptize` (or download the official `rebar3` escript and run `escript ./rebar3 escriptize`). The result is `_build/default/bin/edb`, which the bridge launches as `edb dap` (if the first line of the file contains `escript` it is run through `escript`, otherwise directly with fallback to `escript` on `OSError` except `.cmd`/`.bat`). README `edb` debug options `debug_info`, `beam_debug_info` and `beam_debug_stack` are enabled in the REPL compilation.
- Official prebuilt `edb` releases exist only for Linux and macOS and do not support Windows. On Windows the bridge can still run an `escript`-launched `edb`, but the blocking end-to-end `edb` tests in CI run on Linux with `EEL_EDB` and `EEL_REQUIRE_EDB=1` (skips are forbidden there).
- Locating `edb`: env `EEL_EDB` — if set, the path must exist, otherwise an `EelError` naming `EEL_EDB` is raised with no fallback to `PATH`; otherwise `edb` on `PATH`; if neither exists, a clear `EelError` with the build instructions above is shown (no traceback).
- Every Debug Cell run gets a fresh module version in a pool slot. Breakpoints and stack-frame source paths are mapped between the stable `dumpCell` path (`eel_cell_<n>.eel`) and the slot source path (`eel_cell_slot_<S>.eel`), so repeated executions with edited code keep breakpoints on the path the IDE resolved. `edb` does not support conditions, hit counts or logpoints — such breakpoints are reported as `verified: false`. A duplicate `configurationDone` is not forwarded to `edb`, and `terminateDebuggee` is always `false`.
- `eel.kernel` is the ipykernel subclass (`language_info.name == "python"`), and `eel.debug` bridges PyCharm's Jupyter DAP (`debug_request`) to `edb dap` for Debug Cell.
