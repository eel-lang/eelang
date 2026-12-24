<!-- Keep a Changelog guide -> https://keepachangelog.com -->

# Eel for PyCharm Changelog

## [Unreleased]
### Added

- `.eel` files: their own language, file type and PSI file on top of the Python plugin's parser
- new-era eel rules: no loops, classes, exceptions, mutation (`|=`/`+=`), sets, bytes, starred expressions, walrus, `is`/`is not`, bitwise operators (except the dictionary union `|`) or comparison chains
- flat modules with canonical CapWords names: `from Lists import map`, `Lists.map(...)`; `import`, hierarchical and relative imports are errors, module names and import aliases are validated
- function values only with explicit arity (`f/N`, `Lists.map/N`, `map/N`); module functions overload by arity; decorators on top-level and local `def`s, checked for arity and existence; a decorated local `def` cannot be recursive (recursion would bypass its decorators), a `def` at the top level of a notebook cell included, while a recursive decorated module-level `def` is allowed
- single-binding names and all-paths checking (`unsafe variable`), pattern rules, comprehension target freshness, reserved names, and imported-name collisions
- `match`/`case`: a single branch (plain or guarded) is allowed and behaves like `case`, type and or-patterns are allowed, duplicate pattern names are rejected, `Timeout` only as the last clause of `match receive():`
- guards stay Erlang guards (no calls, `in`, indexing, comprehensions, `%`, `//`, `**`, unary `+`)
- stdlib method whitelist with arity checks; unknown methods are errors
- completion offers only eel's own names; the `repr/1` builtin is completed and its arity is checked like the compiler's; the Python inspections are told what eel means
- Jupyter notebooks run by the eel kernel are eel too; a notebook of another kernel stays Python
- hover and Quick Documentation (`Ctrl+Q`) in eel notebooks show the value of a top-level input, `D(C)` declaration or import alias at the cell's last successful run (input values come from that run's input snapshot), plus `_`, `__` and `_<n>` previous results

### Fixed

- `filter(f, xs)` is now a builtin (like `map`, plus `filter(None, xs)`); the `xs.filter(f)` method is removed
- notebook analysis reports only local errors; cross-cell ownership conflicts are left to the kernel
- `try` cell defs are collected by `collectCellDefs`
- `mergePaths` rebuilds function arities for new common names
- underscore-preserving `snakeCase` matches the compiler
- the execution listener saves only the target notebook document and propagates coroutine cancellation
- notebook highlighting resolves cross-cell names and imports top to bottom in document order (cells above only), like a Python notebook: a name declared only below is reported by eel (`name 'x' is not defined`); Python's `Unresolved reference` inspection is disabled on eel files/notebooks so undefined names are reported once with eel's messages, and stays on for non-eel notebooks and files
