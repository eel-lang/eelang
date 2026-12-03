# Eel

A language with Python syntax and Erlang semantics for the BEAM (the Erlang VM): immutability,
pattern matching, processes — written like Python. Sources are `.eel` files; the compiler parses
them with CPython's own parser, emits the Erlang Abstract Format and compiles it to `.beam`
files.

## Installation

```
pip install eelang      # the language is eel, but PyPI's "eel" belongs to another library
```

The package needs Python 3.15 and Erlang/OTP with `escript` and `erl` available — in `PATH` or
in the standard install location. After installation both `eel build DIR` and
`python -m eel build DIR` are available.

## Quick start

A project is a directory with a `src/` tree:

```
my_app/
└── src/
    └── hello.eel
```

`hello.eel`:

```python
def hello():
    "hi"
```

Build and run:

```
eel build my_app            # .beam into build/dev/erlang/my_app/ebin
eel build my_app --erl      # also write .erl next to every .beam
eel run my_app hello        # build, then call hello:hello()
# => <<"hi">>
```

Builds are incremental: only changed modules are recompiled (content hash, not mtime), removed
`.eel` files drop their `.beam`; `--force` rebuilds everything.

The only background process is the **compiler daemon** — one Erlang VM on a unix socket,
started by the first build and reused by every later command. Every `eel` command is a fresh
Python process, so a changed compiler is never served stale: the daemon reports which build it
is, and another build restarts it. It is detached from the commands and exits by itself after
30 minutes of idleness. `eel daemon start|stop|status` manage it; `--no-daemon` compiles
inside the process, with nothing in the background.

A module is the path of its file under `src/`: `src/a/b/c.eel` → module `a@b@c`; the import
`from a.b.c import f` becomes a call to `a@b@c:f(...)`.

## The shell and the notebook

`eel shell` is a REPL in a terminal; `eel install-kernel` registers a Jupyter kernel (it needs
`pip install eelang[notebook]`). A cell is the body of a function that the next cells continue:
the names a cell assigns are visible afterwards, and a cell that crashes leaves the session as
it was.

The kernelspec goes into the user's Jupyter data directory (`jupyter --paths`); every Jupyter on
the machine sees it there. `eel install-kernel --prefix ENV` writes it into that environment
instead (`ENV/share/jupyter/kernels/eel`), which is the location a Jupyter server started in that
environment always reads — that is what an IDE's own server looks at, PyCharm's managed Jupyter
server included. The kernel runs on the interpreter that `install-kernel` ran on, with `PYTHONPATH`
set to this checkout, so that environment needs `ipykernel` (and `eelang[notebook]`).

## Language

Python syntax, Erlang semantics:

- **atoms are capitalized names**: `Ok`, `MyError`, `MY_CONST` are the atoms `ok`, `my_error`,
  `my_const` — in expressions and in patterns alike; `'ok'` and `"ok"` are strings;
  `True`/`False`/`None` are the atoms `true`/`false`/`nil`;
- **immutability**: no `for`/`while` loops, no mutation; `x = x + 1` is a rebinding (a new
  Erlang name);
- **`if`/`else` and `match`/`case`** with Python's truthiness (`0`, `""`, `[]`, `None` are
  false); `and`/`or` are lazy and return an operand; a branch last in a body is the body's
  value; a name read after a branch must be assigned in every branch — a compile error
  otherwise, never a stale value;
- **patterns**: names, `_`, literals, atoms, tuples, lists with `*rest`, dicts, type patterns
  (`int()`, `list()`, …), alternatives `case 1 | 2:`, guards `case n if n > 0:`;
- **functions**: `lambda`, nested `def`, decorators, overloading by arity; a module function
  is a value;
- **processes**: `match receive(): case …` (a selective receive), `case Timeout(ms):` for the
  timeout, `send(pid, msg)`, `self()`, `spawn(lambda: …)`;
- **builtins**: `print(x)`, `zip(a, b)`, `enumerate(xs)`, `range(...)` (eager: a list), `len(x)`
  — all ordinary names a user's `def` can shadow;
- **standard-library methods**: `d.keys()/values()/items()/get()`, `s.startswith/endswith/
  lower/upper/strip/lstrip/rstrip/split/join/replace/splitlines`, `xs.count(x)`;
- **operators**: `==` behaves like Python (`1 == 1.0` → true), `// % **` follow Python
  semantics, lists and tuples compare element by element, `|=` merges dicts.

There are no classes, no exceptions, no slices. The full rules — and the documented deviations
from Python — live in `specs/goal-and-requirements.md` and `specs/architecture.md`.

## Development

```
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest
```

The suite needs Erlang/OTP with `erl` and `escript` in `PATH`. It checks the language against
CPython: a differential oracle runs the same program in both worlds, and a grammatical fuzzer
generates random programs of assignments and branches and compares the output (the place where
a silently wrong join of names would hide).
