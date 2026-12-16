---
title: Eel — Python's syntax, Erlang's semantics
description: Eel is Python syntax with Erlang semantics on the BEAM — immutable bindings, pattern matching, OTP, a Jupyter kernel and native PyCharm support.
brand: Eel
status: Status: Alpha
github: https://github.com/eel-lang/eelang
footer: Eel · Python syntax, Erlang semantics.
---

<!--
  Source of truth for index.html. Edit the text here and run `python build.py`.

  Markup:
  - `_text_` in a heading (H1/H2) is the grey highlight.
  - `<br>` in a heading forces a line break.
  - `###` fills the current section: a trait square, a syntax tab, a stdlib tile,
    a Jupyter card, or a plus/minus item, depending on the H2 it follows.
  - A fenced ```python block in a syntax tab becomes that tab's code panel.
  - A fenced ```notebook block in the Jupyter section splits on `---` into cells
    and on `=>` into the cell's output.
  - A `#anchor` link points at a section id; footer links come from FOOTER_LABELS.
-->

# A _Python-shaped_ language for the _BEAM_.

Immutable variables, pattern matching, comprehensions and flat modules — written in the Python
syntax you already know, compiled to Erlang abstract forms for the BEAM.

[Read the syntax overview →](#syntax)

### fib.eel
_compiled · one function with a match instead of Erlang's multiple clauses_

```python
def fib(n, current, next):
    match n:
        case 0:
            current

        case _ if n > 0:
            fib(n - 1, next, current + next)

def fib(n):
    fib(n, 0, 1)
```

## Eel's traits

Python is the surface and Erlang is the model. Four traits follow from that pairing.

### 01 · Close to both Python and Erlang
_Python syntax, immutable variables_

You still write Python's `def`, `match` and comprehensions, but variables are immutable, the
Erlang way: one binding per name, no reassignment, no loops and no mutation. `x = 1` binds `x`; a
later `x = 2` is a pattern match and fails with `badmatch` instead of assigning a new value.

### 02 · PyCharm native (+Jupyter)
_Python's IDE support, Eel's rules_

The PyCharm plugin extends PyCharm's Python plugin rather than replacing an IDE: its parser,
highlighting, navigation and completion stay, with Eel's rules added on top. `.eel` files are a
language of their own, notebooks run by the Eel kernel are checked as Eel, and Debug Cell is
bridged through Jupyter's debug protocol to `edb dap`.

### 03 · Great stdlib
_methods without mutation_

Strings, lists, tuples and maps get OOP-style, non-mutating methods that compile down to Erlang.
`s.strip()`, `m.get(key, default)`, `xs.map(f)` and `t.count(x)` belong to a deliberately closed
surface: unknown methods and wrong arities are compile errors, not runtime surprises.

### 04 · Optional static typing
_types when you want them_

Annotations are optional and never required: `x: int = 1` and
`def add(a: int, b: int) -> int` are accepted. The compiler does not type-check them yet, so the
same program builds with or without types; static checking is a future layer, not a prerequisite.

## _Almost_ Python

Every construct below is compiled, not interpreted: the compiler turns this Python into Erlang
abstract forms. Pick a category and read the code.

### Values · values.eel
Numbers, floats, strings, atoms, booleans and `None`. Lists, tuples and dicts keep their Erlang shapes.

```python
def values():
    (42, 1.5, "hi", 'ok', True, False, None)

def collections():
    ([1, 2, 3], (1, 2), {'a': 1}, {"b": 2})
```

### Operators · operators.eel
Python semantics for `//`, `%`, `**` and `==`; `and` and `or` are lazy and return their operand.

```python
def ops():
    (7 // 2, -7 // 2, -7 % 2, 2 ** 10, 1 == 1.0, "a" < "b")
```

### Control flow · control.eel
As the last expression, `match` and `if` return their branch value — no target variable needed.

```python
def branch(n):
    # last expression: the branch value is the result
    match n:
        case 1 | 2:
            'one or two'
        case big if big > 10:
            'big'
        case _:
            'other'

def compare(a, b):
    # assigning works too, and reads the same
    if a < b:
        r = 'yes'
    else:
        r = 'no'
    r
```

### Patterns · patterns.eel
List patterns destructure with one trailing star, and `match` branches on shape.

```python
def head_tail(xs):
    [head, *rest] = xs
    (head, rest)

def uncons(xs):
    match xs:
        case []:
            None
        case [h, *t]:
            (h, t)
```

### Processes · processes.eel
`match receive()` blocks for a message; `send` and recursion make the loop.

```python
def worker():
    match receive():
        case ('ping', reply_to):
            send(reply_to, 'pong')
            worker()
        case 'stop':
            'stopped'
```

### Functions · functions.eel
`def`, `lambda` and closures — and arity is part of a function's identity.

```python
def twice(f, x):
    f(f(x))

def inc(n):
    twice(lambda x: x + 1, n)
```

### Decorators · decorators.eel
Applied once, like Python — a chain wraps from the inside out.

```python
def plus1(fn):
    lambda x: fn(x) + 1

@plus1
@plus1
def z(x):
    x

def run():
    z(3)
```

### Type patterns · types.eel
Runtime type checks in `match`: `int()`, `float()`, `str()`, `list()`, `dict()` and friends, plus or-patterns.

```python
def kind(value):
    match value:
        case int() | float():
            'number'
        case str():
            'string'
        case dict():
            'map'
        case []:
            'empty list'
        case [_, *rest]:
            'non-empty list'
        case _:
            'something else'
```

### Comprehensions · comprehensions.eel
Nested generators, filters, and dict comprehensions through `.items()`.

```python
def grid():
    [x + y for x in [1, 2] for y in [10, 20]]

def positives(xs):
    [x for x in xs if x > 0]

def doubled(m):
    {k: v * 2 for k, v in m.items()}
```

### Modules · modules.eel
Flat modules with canonical CapWords names. Call OTP directly, or import a function at the top level.

```python
from Lists import map

def squares(xs):
    map(lambda x: x * x, xs)

def shifted(xs):
    Lists.map(lambda x: x + 1, xs)
```

## OOP-styled _standard library_

Eel has no classes or user-defined methods. OOP styling is a closed feature of the standard
library: non-mutating methods on strings, lists, tuples and maps, backed by OTP. Unknown methods
and wrong arities are compile errors.

### Strings
- `s.startswith(prefix)` / `s.endswith(suffix)` — prefix and suffix tests
- `s.lower()` / `s.upper()` — change case
- `s.strip()` / `s.lstrip()` / `s.rstrip()` — trim whitespace
- `s.split()` / `s.split(sep)` — split on whitespace or a separator
- `s.splitlines()` — split into lines
- `s.replace(old, new)` — replace every occurrence
- `sep.join(parts)` — join strings into one

### Maps
- `m.get(key)` — value, or nil when the key is missing
- `m.get(key, default)` — value, or the fallback
- `m.keys()` / `m.values()` — keys or values as a list
- `m.items()` — key-value pairs as a list
- `m.map(f)` — new map with `f(key, value)` applied to every value

### Lists and tuples
- `xs.map(f)` — new list with `f` applied to every element
- `xs.count(x)` — number of elements equal to `x`
- `t.count(x)` — the same for tuples

## Jupyter, _first-class._

Eel does not stop at the compiler: it ships a Jupyter kernel that runs cells through the same
compiler and Erlang runtime as a project. Open a notebook, choose the Eel kernel, and write the
same Eel — while the front end keeps seeing Python text.

```notebook
def greet(name):
    "Hello, " + name

---
greet("Jupyter")
=> <<"Hello, Jupyter">>

---
[1, 2, 3].map(lambda x: x * 10)
=> [10,20,30]
```

_Cells are compiled and run on demand; the saved notebook is never the source of truth._

### The kernel
_one command, standard Jupyter protocol_

`python -m eel install-kernel` registers the Eel kernelspec; `--prefix ENV` installs it into a
specific environment. To the front end the kernel advertises Python, so highlighting, completion
and the LSP keep working; execution goes through Eel and results are printed as Erlang terms.

### The executed workspace
_not the saved document_

A cell sees every successfully executed cell, wherever it sits in the notebook. The runtime, not
the saved file, is the source of truth:

- Every name is owned by the cell that successfully declared it; a new cell cannot take a live name from another.
- Re-running the owner replaces its bindings after success; a failed or interrupted run changes nothing.
- Cells are not reactive: values derived from old names stay stale until their cell runs again.

### PyCharm and Debug Cell
_an IDE that knows the language_

The plugin treats `.eel` files and Eel notebook cells as Eel, keeping the Python plugin's parser,
highlighting, navigation and completion while adding Eel's checks. Debug Cell routes PyCharm's
Jupyter debug requests to `edb dap`, so breakpoints and stepping work inside cells when `edb` is
available.

## This is an early alpha.<br>_100% vibe-coded._

It compiles real modules and runs real notebooks today, however it is not something you put in
production yet. Also, the code was written mostly with DeepSeek 4 Flash, in a vibe-coding loop.

### Plus
- **A small codebase you can fork** — the compiler is a handful of Python modules: read it in an
  afternoon, fork it, and bend it to your own project.

### Minus
- **Everything else is a minus.**
