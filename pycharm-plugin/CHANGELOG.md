<!-- Keep a Changelog guide -> https://keepachangelog.com -->

# Eel for PyCharm Changelog

## [Unreleased]
### Added
- `.eel` files: their own language, file type and PSI file on top of the Python plugin's parser
- new-era eel rules: no loops, classes, mutation (`|=`/`+=`), sets, bytes,
  starred expressions, walrus, `is`/`is not`, bitwise operators (except dictionary union `|`)
  or comparison chains
- `try/except/else/finally` with error-kind selectors, an `as` alias and the compiler's
  all-paths scope rules; `except*` and a non-final bare `except:` stay errors
- slices and f-strings (interpolation only; conversions and format specifiers stay errors)
- flat modules with canonical CapWords names: `from Lists import map`, `Lists.map(...)`; `import`,
  hierarchical and relative imports are errors, module names and import aliases are validated
- function values only with explicit arity (`f/N`, `Lists.map/N`, `map/N`); module functions
  overload by arity; decorators on top-level and local `def`s, checked for arity and existence;
  a decorated local `def` cannot be recursive (recursion would bypass its decorators), a `def`
  at the top level of a notebook cell included (its message suggests moving the function to a
  module), while a recursive decorated module-level `def` is allowed
- single-binding names and all-paths checking (`unsafe variable`), pattern rules, comprehension
  target freshness, reserved names, and imported-name collisions
- `match`/`case`: a single plain branch needs `=`, type and or-patterns are allowed, duplicate
  pattern names are rejected, `Timeout` only as the last clause of `match receive():`
- guards stay Erlang guards (no calls, `in`, indexing, comprehensions, `%`, `//`, `**`, unary `+`)
- stdlib method whitelist with arity checks; unknown methods are errors
- `except` selectors: camel-case aliases of known error kinds are accepted, unknown kinds are
  reported; method whitelist covers `rsplit()`, `rsplit(sep, maxsplit)` and tuple `sort_desc()`
- completion offers only eel's own names; the Python inspections are told what eel means
- the `repr/1` builtin is completed and its arity is checked like the compiler's
- Jupyter notebooks run by the eel kernel are eel too; a notebook of another kernel stays
  Python; cell analysis is position-independent and approximates the executed workspace
  with the union of all cells' definitely-bound declarations; a cell's own declarations
  are fresh, and duplicate declarations in different cells are execution-time ownership
  conflicts rather than static language errors; only the last successfully executed cell
  can be re-executed with its names, while earlier cells are frozen until a kernel
  restart
- executing a cell of an eel notebook saves the document first, so the kernel can identify
  an edited cell by its source without waiting for PyCharm's lazy autosave
