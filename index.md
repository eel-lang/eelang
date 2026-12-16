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
  - `###` fills the current section: a trait square, a stdlib tile or a Jupyter card.
  - A fenced ```python block under a hero `###` becomes its code panel.
  - A fenced ```notebook block in the Jupyter section splits on `---` into cells
    and on `=>` into the cell's output.
  - A `#anchor` link points at a section id; footer links come from FOOTER_LABELS.
-->

# A _Python-shaped_ language for the _BEAM_.

Immutable variables, pattern matching, comprehensions and flat modules — written in the Python
syntax you already know, compiled to Erlang abstract forms for the BEAM.

[Explore the standard library →](#stdlib)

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
_familiar syntax, immutable values_

Eel wears Python's syntax and thinks like Erlang. Names are bound once and never reassigned, values
are immutable, and state does not change under your feet; control flows through patterns and
recursion rather than loops and mutation. The result is code that looks approachable and behaves
predictably, even when many processes share the machine.

### 02 · PyCharm native (+Jupyter)
_the IDE speaks Eel_

Editor support is part of the language, not an add-on: Eel extends the Python plugin inside PyCharm,
so highlighting, navigation and completion feel native from the first file. The same understanding
carries into Jupyter notebooks, and even cell-level debugging goes through the editor's own debug
protocol. There is no second toolchain to learn.

### 03 · Great stdlib
_methods without ceremony_

The standard library is small, deliberate and pleasant to reach for: core values gain OOP-style
methods that read naturally and never mutate their receiver. It is a closed, predictable surface,
backed by the BEAM, and it refuses at compile time what it does not support.

### 04 · Optional static typing
_types when you want them_

Types are welcome, never required. The language accepts type annotations today while the compiler
leaves them alone; static checking is a future layer rather than a prerequisite, and code without a
single annotation is a first-class citizen.

## OOP-styled _standard library_

Eel has no classes or user-defined methods. OOP styling is a closed feature of the standard
library: non-mutating methods on strings, lists, tuples and maps, backed by OTP. The examples below
are real Eel; unknown methods and wrong arities are compile errors.

### Strings
- `"  Eel  ".strip().lower()` — trims the padding, then lowercases the result
- `"one,two,three".split(",")` — splits a string into a list
- `"-".join(["Eel", "on", "BEAM"])` — joins the parts with hyphens
- `"hello".startswith("he")` — tests for a prefix; `endswith` checks the other end
- `"mississippi".replace("ss", "SS")` — replaces every occurrence, not only the first
- `"one\ntwo\r\nthree".splitlines()` — turns newline-separated text into a list of lines

### Maps
- `{"a": 1, "b": 2}.get("b")` — returns 2
- `{"a": 1}.get("missing", 0)` — returns the fallback instead of nil
- `{"a": 1, "b": 2}.keys()` — returns the keys as a list
- `{"a": 1, "b": 2}.values()` — returns the values as a list
- `{"a": 1, "b": 2}.items()` — returns key-value pairs, ready for comprehensions
- `{"a": 1, "b": 2}.map(lambda k, v: v * 10)` — builds a new map with every value scaled

### Lists and tuples
- `[1, 2, 3].map(lambda x: x * x)` — returns a new list of squares
- `["eel", "beam"].map(lambda s: s.upper())` — runs a method on every element
- `["a", "bb", "ccc"].map(lambda s: len(s))` — builtins work inside the lambda too
- `[1, 2, 1].count(1)` — returns 2
- `[1, 1.0, 1].count(1)` — also 2: counting compares terms exactly
- `(Ok, Error, Ok).count(Ok)` — returns 2; tuples count but do not map
- `[1, 2].map(lambda x: (x, x + 1))` — turns each item into a tuple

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
