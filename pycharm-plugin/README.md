# Eel for PyCharm

Language support for [eel](https://github.com/eel-lang/eelang) — Python syntax with Erlang
semantics on the BEAM — in PyCharm and in IntelliJ IDEA with the Python plugin.

The plugin targets the eel compiler in this repository (`spec.md`). Eel is a dialect of
Python, so the plugin does not parse anything itself: the Python plugin's parser, highlighter,
navigation and formatter work on eel unchanged. What the plugin adds is what eel reads
differently, and what eel does not have:

- `.eel` files are a language of their own (`Eel`), so a Python project can hold eel modules
  side by side with `.py` files;
- flat modules with canonical CapWords names: `Lists.map(f, xs)` is a direct remote call, and
  `from Lists import map [as m]` imports a function. `import Lists`, hierarchical imports and
  relative imports are errors; module names are checked (`HttpServer` is canonical, `HTTPServer`
  and `lists` are not);
- frozen function references: a function used as a value needs its arity — `f/1`,
  `Lists.map/2`; a bare module/imported/builtin function name is an error. Module
  functions overload by arity (`f/1` and `f/2` can both exist);
- one binding per name and all-paths checking: a name assigned in only some branches is
  `unsafe variable` when read, matched, captured or used in a guard afterwards; a rebind in
  `x = 1; x = 2` is a runtime match, not a compile error;
- imports, function names, parameters, comprehension targets and import aliases are validated,
  including collisions with imported names and the reserved names (`receive`, `Timeout`,
  `eel_rt`, `eel_on_load`, `__eel_match__`, `__eel_key__`);
- slices and simple f-strings are supported: slice bounds and f-string fields go through the
  normal analysis; f-string conversions and format specifiers are errors;
- `try/except/else/finally` with static error-kind selectors (`except Badarith:`,
  `except (Badarith, BadIndex) as e:`, `except Error:` and bare `except:`); branch scoping
  follows the compiler — handlers start at the try entry, `finally` treats names from the
  try/handlers as unsafe, and only names bound on every completion path leave the statement;
- errors for syntax eel forbids: loops, classes, `del`, `with`, `global`, `nonlocal`,
  `assert`, `raise`, `yield`, async functions, sets, template strings, bytes, starred
  expressions, walrus, `is`/`is not`, bitwise operators (except dictionary union `|`), comparison chains, complex and
  ellipsis literals, and augmented assignment (including `|=`);
- pattern rules: a single plain `case` branch is an error (use `=`); type patterns and
  or-patterns are allowed; duplicate names in `case` patterns are errors; `case Timeout(ms):`
  is only the last clause of `match receive():`, with one argument and no guard; no as-pattern,
  no `**rest`, one trailing star only in a list pattern;
- guards stay Erlang guards: calls, `in`, indexing, comprehensions, `a if c else b`, `%`, `//`,
  `**` and unary `+` are errors;
- stdlib methods are a closed whitelist (`list`/`tuple`/`dict`/`str` methods such as `filter`,
  `count`, `keys`, `get`, `split`, `replace`); unknown methods and wrong arities are errors;
  `map` and `reduce` are overridable builtins, not methods;
- decorators on top-level and local `def`s; a decorator is a name (including a local
  variable, parameter or nested `def`), `Module.function` or a call of them, checked for
  arity/existence where it is known; a decorated local `def` cannot be recursive (recursion
  would bypass its decorators), a `def` at the top level of a notebook cell included (its
  message suggests moving the function to a module), while a recursive decorated
  module-level `def` is allowed;
- Jupyter notebooks run by the eel kernel follow [spec.md](../spec.md) (part II, §13–§26):
  the successfully executed cells in the runtime are the source of truth, so a cell sees
  every successfully executed cell regardless of position and unexecuted cells of the
  document do not matter. With a cell id the executed code is used without reading the
  saved `.ipynb`; without one the target is identified by exact code match in the saved
  notebook. Declarations (definitely-bound names, `def`s, import aliases) are owned by one
  executed cell: a new cell cannot redeclare a name held by another executed cell, and
  only the last successfully executed cell can be executed again with its own names:
  re-executing it replaces its names after success. Every earlier cell is frozen until
  the kernel is restarted; trying to amend or remove one of its names reports an error
  that says so. Editing or deleting a cell without executing it does not remove its
  runtime names. A cell cannot read the old value of a name it declares (`x = x + 1` is
  a compile error); a `def` inside a branch cannot replace a binding either. The IDE
  does not see the kernel session, so its notebook analysis approximates the executed
  workspace with the union of all cells' definitely-bound declarations; cell position
  does not matter;
- executing a real cell of an eel notebook first saves the document. PyCharm sends no
  `cellId` and normally saves a notebook only lazily, so the eel kernel could not match an
  edited cell's source against the saved `.ipynb`; the `jupyterRuntimeListener` saves it
  before the execute request is submitted (Run Cell, Run All and Debug Cell included).
  Silent service tasks and notebooks of other kernels are left alone. The kernel's
  `EEL_SAVE_WAIT` grace period (20 seconds by default) covers the rest of the save race;
- completion offers only eel's own names — parameters, locals, module functions, imports, the
  builtins (`print`, `repr`, `zip`, `len`, `send`, `self`, `spawn`, …), `receive`/`Timeout`, and the
  atoms spelled in the file — never Python's builtins and exceptions;
- the Python inspections are told what eel means: a body's last value is the body's value,
  discarded values / unused bindings / rebinding are not warnings, a literal or keyword on the
  left of `=` is a match pattern, `{"key": x} = data` is a pattern rather than an assignment to
  a dictionary literal, and `case {Ok: x}:` is an atom key rather than a Python error.

Not implemented yet: exact diagnostics from the running compiler itself (`ExternalAnnotator`)
and arity-aware completion of overloaded functions.

`EelCorpusTest` runs the annotator over `tests/differential_programs/*.eel` — programs
the eel suite compiles and runs — and asserts it says nothing: a rule stricter than the compiler
fails there first.

## Build

The plugin is built against the PyCharm installed on the machine — no IDE is downloaded. Two
things must be set up once:

1. **Where PyCharm is.** The build reads the `pycharmHome` Gradle property, or the
   `PYCHARM_HOME` environment variable. Put it in the machine-wide
   `~/.gradle/gradle.properties` (Windows: `C:\Users\<you>\.gradle\gradle.properties`):

   ```properties
   pycharmHome=C:/Users/<you>/<where>/PyCharm
   ```

2. **A JDK for Gradle.** PyCharm ships a JBR without `javap`/`jar`, and the Gradle IntelliJ
   Platform plugin needs a real JDK. IDEA's *Download JDK* leaves one in `~/.jdks` — any
   JDK 17+ works:

   ```bash
   export JAVA_HOME='C:\Users\<you>\.jdks\jbr-25.0.5.1'   # or a Temurin JDK
   ```

Behind a TLS-inspecting antivirus or a proxy, the same file takes
`systemProp.javax.net.ssl.trustStoreType=WINDOWS-ROOT` and
`systemProp.http(s).proxyHost` / `proxyPort`.

Then, from this directory:

```bash
export JAVA_HOME='...'
./gradlew test --console=plain        # the test suite (~20 s warm)
./gradlew compileKotlin               # just compile
./gradlew runIde                      # a sandbox PyCharm with the plugin
./gradlew buildPlugin                 # build/distributions/eel-ide-<version>.zip
./gradlew verifyPluginStructure       # plugin.xml and the archive, offline
./gradlew verifyPlugin                # binary compatibility against the local PyCharm
                                      # (downloads the verifier CLI the first time)
```

`runIde` opens a sandbox IDE in which this repository can be opened: `examples.ipynb` (an eel
notebook) and `tests/differential_programs/*.eel` are the files to look at. To use the plugin in
the real PyCharm: **Settings → Plugins → ⚙ → Install Plugin from Disk…** and pick the zip from
`build/distributions`.

Test reports are in `build/reports/tests/test/index.html`; the raw results, including the diff of
expected vs. actual highlighting for a failing test, are in `build/test-results/test/TEST-*.xml`.

## How it works

| File | What it does |
|---|---|
| `EelLanguage.kt` | `Eel` is a `Language` whose base is Python |
| `EelFileType.kt`, `EelFile.kt`, `EelParserDefinition.kt` | `.eel` gets its own file type, PSI file and parser definition; the parser is Python's |
| `EelContext.kt` | `isEel()`: a `.eel` file, or the Python view of a notebook whose kernel is eel |
| `EelAnalysis.kt` | the new-era checks, one cached pass over the file: imports, module shape, scopes, all-paths binding, patterns, guards, calls, methods, decorators |
| `EelAnnotator.kt` | reports the analysis diagnostics and highlights atoms |
| `EelInspectionExtension.kt` | what the Python inspections must not report in eel |
| `EelHighlightInfoFilter.kt` | the Python errors eel reads differently (literal/keyword assignment targets, dict patterns, atom mapping keys, pattern annotations) |
| `EelNames.kt` | builtins, reserved names, module-name validation, atom/snake-case helpers |
| `EelScope.kt` | what a scope binds, for completion |
| `EelImportResolver.kt` | `from Lists import map` → `src/lists.eel`, so navigation reaches the flat module |
| `EelCompletionContributor.kt` | completion offers eel's own names only, and stops the Python contributors |
| `EelJupyterExecutionListener.kt` | before an eel cell is executed, saves the notebook so the kernel's source match sees the current code |

Everything is registered for the Python language and asks `isEel()` first, so one code path
serves `.eel` files and notebook cells. The one thing that must be registered in the Python
plugin's own namespace is the inspection extension: `<extensions defaultExtensionNs="Pythonid">`.
The Jupyter execution listener is optional and lives in its own optional-dependency config
`META-INF/eel-jupyter.xml`, so the plugin still loads in a PyCharm without the Jupyter plugin.
