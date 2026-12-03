<!-- Keep a Changelog guide -> https://keepachangelog.com -->

# Eel for PyCharm Changelog

## [Unreleased]
### Added
- `.eel` files: their own language, file type and PSI file on top of the Python plugin's parser
- eel's own errors: no `for`/`while`, `class`, `del`, `try`, `with`, `global`, `nonlocal`,
  `assert`, `raise`, `yield`, sets, f-strings, bytes, slices, generators, assignment expressions,
  keyword and star arguments, `is`/`is not`, `~`, bitwise operators, comparison chains,
  `import *`, relative imports, annotations without a value
- pattern rules: two branches for `match`, `case Timeout(ms):` as the last clause of
  `match receive():` only, no as-pattern or `**rest`, one trailing star, a star only for a
  lowercase name
- atoms: capitalized names highlighted as predefined constants, and rejected as function,
  parameter or decorator names
- Jupyter notebooks run by the eel kernel are eel too; a notebook of another kernel stays Python
- the Python inspections are told what eel means: a body's last value is its value, a discarded
  value / unused binding / rebinding is not a warning, `{"key": x} = data` is a pattern
- Initial scaffold created from [IntelliJ Platform Plugin Template](https://github.com/JetBrains/intellij-platform-plugin-template)
