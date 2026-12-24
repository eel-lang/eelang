---
title: Eel — simplified Python on the BEAM
description: Eel is simplified Python running with Erlang semantics on BEAM — single-binding names, pattern matching, processes, slices, f-strings, a Jupyter kernel and PyCharm tooling.
brand: Eel
status: Early alpha
github: https://github.com/eel-lang/eelang
footer: Eel · Python-shaped syntax, Erlang behaviour.
---

<!--
  Content source for index.html — regenerate with `python build.py` after editing.

  How the generator reads this file:
  - `_text_` inside an H1 or H2 becomes a grey accent span; `<br>` breaks the line.
  - Exactly three H2 sections are expected, in this order: trait squares, stdlib tiles, Jupyter.
  - In the hero, each `###` tab is followed immediately by an italic caption and a ```python block.
  - In trait cards, `### 01 · Title` is followed by an italic subtitle, a paragraph and optional code.
  - In the stdlib section, each list row is `- `expression` — description`.
  - In the Jupyter section, a ```notebook block splits cells on `---` and marks output with `=>`.
-->

# Simplified Python _on the BEAM_

Use Python's grammar for functions, patterns, comprehensions, slices and f-strings, then let Erlang semantics run the program. Names bind once, `=` matches patterns, capitalized words are atoms, and processes communicate by message.

[Browse the repository](https://github.com/eel-lang/eelang)

### Fib.eel
_Two arities under one name · guarded recursion that returns 55 for input 10_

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

### Mailbox.eel
_A spawned worker answers a message before the timeout · the round trip returns 42_

```python
def worker(parent):
    match receive():
        case (Double, n):
            parent.send((Done, n * 2))
        case Timeout(1000):
            None

def main():
    parent = self()
    pid = spawn(lambda: worker(parent))
    pid.send((Double, 21))
    match receive():
        case (Done, value):
            value
        case Timeout(1000):
            -1
```

### Patterns.eel
_Type patterns, list tails and literal map keys · slices leave the source list untouched_

```python
def describe(value):
    match value:
        case int():
            value * 2
        case [head, *tail]:
            tail[::-1]
        case {"tag": tag}:
            tag
        case _:
            None

def demo():
    (describe([1, 2, 3, 4]), describe({"tag": Ok}))
```

## Python syntax, _Erlang rules_

Eel borrows Python's notation and lets BEAM decide how code behaves.

### 01 · Great IDE support
_PyCharm, first-class_

The PyCharm plugin brings Eel's rules into `.eel` files and notebooks: diagnostics, completion, arity and method checks, value hints and cell debugging.

### 02 · Great stdlib
_OOP style, batteries included_

Strings, lists, tuples, maps, processes and OTP applications come with convenient methods that return fresh values instead of mutating the receiver.

### 03 · Optional static typing
_never mandatory_

Annotations like `x: int = 1` make code clearer and help tooling, but the compiler drops them — static typing never blocks a run.

### 04 · Python-friendly
_Python + Erlang distribution_

The target platform is a distribution combining Python and Erlang, bringing the CPython and BEAM ecosystems closer — like [Hornbeam](https://hornbeam.dev).

## Stdlib, _OOP style_

Data methods below never change their receiver, and every method name and arity is checked against a fixed whitelist. To transform a collection, use the `map(f, xs)` or `reduce(f, xs, initial)` functions — they take lists, tuples, strings (iterated by Unicode codepoint) and map keys — or write a comprehension. Pid and application handles are the intentional exception to purity: they inspect or act on live runtime entities.

### Strings
- `"  Eel on BEAM  ".strip().lower()` — trims ASCII padding and lowercases the result in one chain
- `"-".join(["Eel", "on", "BEAM"])` — uses the string itself as glue between list items
- `"a,b,c,d".rsplit(",", 1)` — cuts once from the right instead of splitting every comma
- `"hello".rfind("l")` — finds the last occurrence in Unicode codepoints, or returns `-1`
- `"a=b=c".partition("=")` — gives `(before, separator, after)` as a tuple; `rpartition` starts from the end

### Lists
- `map(lambda x: x * x, [1, 2, 3])` — maps a function over a list and returns a plain new list
- `filter(lambda x: x > 1, [3, 1, 2, 1])` — keeps elements whose test is truthy, leaving the source list alone
- `[3, 1, 2, 1].sort_desc()` — returns a descending copy; `sort` sorts ascending and both accept a key function
- `[1, [2, [3]], 4].flatten()` — unpacks nested lists recursively into one flat list
- `[1, 1.0, 2].unique()` — drops strict duplicates in first-seen order, keeping `1` and `1.0` apart

### Tuples
- `(3, 1, 2, 1).count(1)` — counts elements that match the argument strictly
- `(1, 20, 2).index(20)` — returns the first matching position, or fails with a `not_found` error
- `(3, 1, 2).sort()` — returns a sorted tuple rather than turning it into a list
- `(3, 1, 2, 1).reverse()` — builds a reversed tuple; `sort_desc()` also works on tuples
- `map(lambda x: x + 1, (1, 2))` — maps over tuple elements and always produces a list

### Maps
- `{"a": 1, "b": 2}.get("b")` — looks up a key and returns its value, `2` here
- `{"a": 1}.get("missing", 0)` — supplies a fallback for an absent key; one argument gives `None` instead
- `{"a": 1, "b": 2}.keys()` — returns keys in an eager list ordered by BEAM's map, not insertion order
- `{"a": 1, "b": 2}.items()` — produces `(key, value)` tuples ready for patterns and comprehensions
- `{k: v * 10 for k, v in {"a": 1, "b": 2}.items()}` — rebuilds a map with new values through a comprehension

### Processes (pids)
- `self().is_alive()` — checks whether a pid is alive and returns `True` or `False`
- `self().get_status()` — reports the process status as an atom, such as `Running` or `Waiting`
- `self().get_info()` — returns a map with runtime details like `Memory`, `Status` and `MessageQueueLen`
- `self().send(Ok)` — posts a term to the receiver pid's mailbox and returns that term
- `self().send_after(250, Tick)` — schedules delivery after 250 milliseconds and returns a timer reference

### OTP applications
- `app(Kernel).is_running()` — checks whether a named application is currently running
- `app(Kernel).get_version()` — reads the application version string from its `.app` specification
- `app(Kernel).get_key(Vsn)` — fetches one `.app` field by atom key; `get_keys()` returns the whole spec
- `app(Kernel).get_deps()` — lists the dependencies declared in the application's `applications` entry
- `app(Kernel).ensure_started()` — starts the application together with its dependencies when needed

## Jupyter notebooks, _compiled to BEAM_

The kernel compiles cells with the same compiler used for `.eel` projects and evaluates them in one persistent Erlang session. Values come back formatted in Python style — quoted strings, capitalized atom names, parentheses for tuples — even though execution runs entirely on BEAM.

```notebook
def greet(name):
    f"Hello, {name}"

---
greet("Jupyter")
=> 'Hello, Jupyter'

---
f"{greet('nb')}: {[1, 2, 3][::-1]}"
=> 'Hello, nb: [3, 2, 1]'

---
try:
    [1, 2][5]
except BadIndex as e:
    e
=> (BadIndex, 5)

---
_2
=> 'Hello, Jupyter'
```

_Cells that only define names stay quiet; `_2` recalls what the second run produced._

### Getting the kernel running
_install the extra, register the kernelspec_

A base install of `eelang` includes the compiler, project build and run commands, a terminal shell and batch notebook execution without pulling in Jupyter packages. For interactive notebooks, install the extra with `pip install "eelang[notebook]"` and register the kernel with `python -m eel install-kernel`.

- `python -m eel install-kernel --prefix ENV` writes the kernelspec into a specific environment; `eel install-kernel` invokes the same command.
- `eel shell` opens a terminal REPL, while `eel run-notebook FILE.ipynb` runs a saved notebook in cell order without rewriting the file.
- To use Debug Cell from PyCharm, build `edb` with Erlang/OTP 29+ and put it on `PATH` or point `EEL_EDB` at it — the kernel speaks to `edb dap` on PyCharm's behalf.

### How a live session remembers
_the runtime decides what a cell sees_

A cell can read names from every cell that has already completed successfully, regardless of where that cell sits in the document. The runtime session, rather than the saved `.ipynb`, defines what is in scope.

- Each live name belongs to exactly one cell; no other cell can claim that name while its owner holds it.
- An owner can re-run at any time and in any order. Its new values commit only on full success — failed or interrupted runs leave bindings and history untouched.
- Derived values never recalculate by themselves: when an input changes, re-run the cell that computed from it.
- `_` and `__` refer to the last two successful results, and `_<n>` recalls the result of execution number `n`.
