<!-- Keep a Changelog guide -> https://keepachangelog.com -->

# Eel for PyCharm Changelog

## [Unreleased]
### Added
- `.eel` files: their own language, file type and PSI file on top of the Python plugin's parser
- eel's own errors: no `for`/`while`, `class`, `del`, `try`, `with`, `global`, `nonlocal`,
  `assert`, `raise`, `yield`, sets, f-strings, bytes, slices, generators, assignment expressions,
  keyword and star arguments, `is`/`is not`, `~`, bitwise operators, comparison chains,
  `import *`, relative imports, annotations without a value
- pattern rules: one or more branches for `match`, `case Timeout(ms):` as the last clause of
  `match receive():` only, no as-pattern or `**rest`, one trailing star, a star only for a
  lowercase name
- atoms: capitalized names highlighted as predefined constants, and rejected as function,
  parameter or decorator names
- Jupyter notebooks run by the eel kernel are eel too; a notebook of another kernel stays Python
- guards: a call, `in`, indexing, a comprehension, `a if c else b`, `%`, `//` and `**` are errors
  in a guard — it has to stay an Erlang guard
- or-patterns (`case p1 | p2:`) must bind the same names; a capitalized name is an atom
- names: a duplicate `def` of the same name and arity, a reserved name (`receive`, `Timeout`,
  `eel_rt`, `__eel_match__`, `__eel_key__`), a call of a function arity nobody defines, a module function with
  several arities / an imported function / a builtin used as a value, the fixed arity of a builtin
  (`print`, `zip`, `len`, `send`, `self`, `spawn`, `enumerate`, `range`), and a rebinding of a name a
  closure has already read
- completion offers only eel's own names — parameters, locals, module functions, imports, the
  builtins, `receive`/`Timeout`, and the atoms spelled in the file — never Python's builtins
- a dictionary target (`{"k": v} = d`) binds its values, and a comprehension target is local to the
  comprehension — the name rules see both the way the compiler does
- an atom key of a case mapping (`case {Ok: x}:`) is an atom, not the Python error
  "Key pattern can only be a value pattern or a literal pattern"
- the Python inspections are told what eel means: a body's last value is its value, a discarded
  value / unused binding / rebinding is not a warning, `{"key": x} = data` is a pattern
