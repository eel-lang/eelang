# Eel for PyCharm

Language support for [eel](https://github.com/eel-lang/eelang) — Python syntax with Erlang
semantics on the BEAM — in PyCharm and in IntelliJ IDEA with the Python plugin.

Eel is a dialect of Python, so the plugin does not parse anything itself: the Python plugin's
parser, highlighter, completion, navigation and formatter work on eel unchanged. What the plugin
adds is what eel reads differently, and what eel does not have:

- `.eel` files are a language of their own (`Eel`), so a Python project can hold eel modules
  side by side with `.py` files;
- in a Jupyter notebook run by the eel kernel (`metadata.kernelspec.name == "eel"`, which
  `python -m eel install-kernel` writes) the cells are eel too — a notebook of another kernel is
  plain Python. PyCharm lists the kernels of the `jupyter lab` server it starts in the project
  interpreter, so if "Eel" does not appear, install it into that environment:
  `python -m eel install-kernel --prefix <venv>`;
- errors for the syntax eel forbids: `for`/`while`, `class`, `del`, `try`, `with`, `global`,
  `nonlocal`, `assert`, `raise`, `yield`, sets, f-strings, bytes, slices, generator and
  assignment expressions, keyword and star arguments, `is`, `is not`, `~` and the bitwise
  operators, comparison chains, `import *` and relative imports, annotation without a value;
- pattern rules: `match` takes one or more branches, `case Timeout(ms):` only as the last clause of
  `match receive():`, no as-pattern, no `**rest`, one star at the end, a star only for a
  lowercase name;
- atoms: a capitalized name is an atom literal, so it is highlighted as a predefined constant
  and takes no arguments, and a function, parameter or decorator name is lowercase;
- completion offers only eel's own names — parameters, locals, module functions, imports, the
  builtins (`print`, `zip`, `len`, `send`, `self`, `spawn`, …), `receive`/`Timeout`, and the
  atoms spelled in the file — never Python's builtins and exceptions;
- the Python inspections are told what eel means: the last value of a body is the body's value,
  and a discarded value, an unused binding or a rebinding is not a warning (the compiler compiles
  with `nowarn_unused_vars`), while `{"key": x} = data` is a pattern rather than an assignment to
  a dictionary literal, and `case {Ok: x}:` is an atom key rather than a Python error.

- the name rules of the compiler: a duplicate `def` of the same name and arity, a reserved name, a
  call of an arity nobody defines, a module function with several arities / an imported function /
  a builtin used as a value, a rebinding of a name a closure has already read.

Not implemented yet: a name read after a branch that is not bound on every path (a dataflow join),
exact diagnostics from the eel compiler itself (`ExternalAnnotator`), and arity-aware completion
of overloaded functions.

`EelCorpusTest` runs the annotator over `tests/differential_programs/*.eel` — programs the eel
suite compiles and runs — and asserts it says nothing: a rule stricter than the compiler fails
there first.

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
| `EelAnnotator.kt` | eel's own errors and atom highlighting, reported for Python files and notebook cells |
| `EelInspectionExtension.kt` | what the Python inspections must not report in eel |
| `EelHighlightInfoFilter.kt` | the errors Python's annotators report that eel does not have |
| `EelNames.kt` | atoms, `Timeout`, `receive`, the builtins, the type patterns |
| `EelScope.kt` | what a scope binds: locals, closures and their arities, imports and their arities |
| `EelImportResolver.kt` | `from a.b import f` → `src/a/b.eel`, so navigation and the arity checks reach across modules |
| `EelCompletionContributor.kt` | completion offers eel's own names only, and stops the Python contributors |

Everything is registered for the Python language and asks `isEel()` first, so one code path
serves `.eel` files and notebook cells. The one thing that must be registered in the Python
plugin's own namespace is the inspection extension: `<extensions defaultExtensionNs="Pythonid">`.

The parser cannot be told about eel's only non-Python syntax — a dictionary as an assignment
target (`{"key": x} = data`) is not valid Python. It parses anyway, as a dictionary literal, and
the plugin reads it as a pattern; only the one Python error about it is dropped.
