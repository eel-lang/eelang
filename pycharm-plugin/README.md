# Eel for PyCharm

Language support for [eel](https://github.com/eel-lang/eelang) — Python-like syntax with Erlang/BEAM semantics — in PyCharm and in IntelliJ IDEA with the Python plugin.

The normative specification is [`spec.md`](../spec.md). Eel is close to Python in surface syntax, so the plugin uses the Python plugin's parser, highlighting, navigation and formatter and applies eel's language rules on top. The main checks are in `EelAnalysis.kt`:

- `.eel` files have their own `Eel` language and file type; flat modules with canonical `CapWords` names (`Lists.map`, `from Lists import map [as m]`); `import`, hierarchical and relative imports are errors;
- function values only with explicit arity (`f/1`, `Lists.map/2`, `map/1`), arity overloads, decorators on top-level and local `def`s;
- one binding per name (`=` is a pattern match), all-paths (`unsafe variable`) rules, pattern rules (type patterns, or-patterns over fresh names, duplicate captures in `case` rejected, `Timeout` only as the last clause of `match receive():`);
- **single-branch `match` is allowed** with any pattern and optional guard: it behaves like Erlang `case` and raises `case_clause` on mismatch; `case x:` captures a fresh `x`;
- Erlang-style guards: no calls, `in`, indexing or `%`/`//`/`**`; `and`/`or` are boolean/truthiness connectives and are rejected in value positions such as `(a and b) == 1` with `a guard cannot compute`; `not` and arithmetic/comparisons follow the compiler's `value_pos` rules;
- duplicate parameters are reported as `duplicate parameter 'x'` (`_` may repeat); `zip` accepts 0..N arguments; stdlib methods are a closed whitelist with arity checks (`EEL_METHODS`).

## Notebooks in the IDE (`П2=A`)

Cross-cell name and import visibility in IDE highlighting follows document order top to bottom, like a Python notebook: a cell sees `D(C)` and import aliases of code cells above it (plus its own code in statement order), regardless of whether those cells have run. A name declared only in a cell below gets eel's `name 'x' is not defined` (or `name 'f' is not defined (function f/N)`) — the kernel's runtime visibility model (any executed cell, regardless of position) is unchanged. Python's `Unresolved reference` inspection (`PyUnresolvedReferencesInspection`) is disabled on eel files and eel notebooks (`EelInspectionExtension.overrideUnresolvedReferenceInspection`), so undefined names are reported once by `EelAnalysis` with eel's messages. Cross-cell ownership conflicts (two cells declaring the same live `x`) and name-ownership rules (spec.md §15.3 step 4) are checked only by the kernel at execution time — **the absence of an IDE diagnostic in a notebook does not guarantee error-free execution, prior execution of the declaring cell, or ownership in the kernel**. A `def` inside a branch over a name from another cell is an ownership question for the kernel, while a `def` in a branch over a name bound earlier in the *same* cell (or scope) is a local language error and is reported.

Before executing a cell (`EelJupyterExecutionListener`), the plugin saves **only the document of that notebook** (`saveDocument`), leaving other unsaved documents of the user untouched. If saving fails with a non-cancellation exception, `EEL_SAVE_WAIT` in the kernel covers the race; coroutine cancellation (`CancellationException`) is rethrown rather than swallowed. Saving locally narrows, but cannot eliminate, the asynchronous upload race with the Jupyter server — that residual race is covered by the kernel's `EEL_SAVE_WAIT` (default 20 seconds; errors without a notebook path or with ambiguous code fail immediately).

Runtime value hints on hover and Quick Documentation (`Ctrl+Q`) for eel notebooks are specified in `spec.md` §27 (`EelInspectDocumentationProvider` + `EelJupyterSessionTracker` — new classes defined by that spec section). While a cell's code matches its last successful committing run (`same_code`), hovering a top-level input of the snapshot, a `D(C)` declaration or an import alias shows a single HTML-escaped `<pre>` line with that value (`(In [<n>])`); inputs show the value the cell received at that run (from the input snapshot), not the owner's newer reassigned value. References `_`/`__`/`_<n>` in read positions show previous results from `result_history`. The provider returns `null` on EDT, for non-eel files/notebooks, when no tracked session exists, on `found=false` and on timeout; the `0.5` s (`500` ms) reply timeout lives **only** in the plugin (`CountDownLatch` on a background thread) and never touches `FrameClient` or kills the REPL.

`EelJupyterSessionTracker` is a `jupyterRuntimeListener` (`JupyterExecutionListener` in `eel-jupyter.xml`) maintaining `VirtualFile → JupyterNotebookSession` from public `sessionCreated`/`sessionDeleted`/`sessionWillTerminate` callbacks; it never creates sessions or calls Kotlin `internal` methods of `JupyterRuntimeService`. Requests use public Jupyter `inspect_request` APIs (`JupyterMessageType.INSPECT_REQUEST`, `JupyterMessageChannel.SHELL`, `createProtocolSchema()`, `JupyterMessageBuilderBase`, `session.sendMessage`) with `cursor_pos = code.codePointCount(0, offsetInCode)` and `metadata.cellId` of the cell. `EelInspectDocumentationProvider` is registered in `plugin.xml` (`language="Python"`, both `documentationProvider` and `lang.documentationProvider` with `order="first"` — PyCharm's hover and Quick Documentation resolve per-language providers via `LanguageDocumentation` (`com.intellij.lang.documentationProvider`), whose `CompositeDocumentationProvider` takes the first non-null `getDocumentationParts`/`generateDoc`; without `lang.documentationProvider` it only sat in the auxiliary `com.intellij.documentationProvider` list and never won over Python's default doc). It references no `com.intellij.jupyter.*` types in signatures or fields, and touches a lazy bridge class only after checking that `intellij.jupyter` is present — so PyCharm Community without Jupyter cannot fail with `NoClassDefFoundError`. Static `П2=A` diagnostics and local ownership error behavior described above are unchanged.

## Shared conformance and tables

Both the Python test suite and this plugin run `tests/conformance/*.json` (cases with `context` `"module"` or `"cell"`, optional `notebook_cells`) and compare `tests/conformance/tables.json` against their tables (`EelConformanceTest`, `EelTablesTest`, `EelCorpusTest`). `EelCorpusTest` runs the annotator over all `tests/differential_programs/*.eel` files and asserts `emptyList()` diagnostics.

## Build and checks

Requirements:

- **JDK 25** (`JAVA_HOME` must point to a full JDK 25, e.g. Temurin 25 — check `JAVA_HOME/bin/java -version`, not a JBR without compiler tools);
- a local PyCharm build **`263+` (`2026.3.x`, e.g. `2026.3.2` build `263.9005.85`)** containing the `python` (`PythonCore`) and `jupyter-plugin` (`intellij.jupyter`) plugins. Auto-download of the IDE in Gradle is **off**: Gradle resolves only `local(pycharmHome)` offline.

Pass PyCharm via `-PpycharmHome=<path>` on the command line, the `PYCHARM_HOME` environment variable, or `pycharmHome` in `~/.gradle/gradle.properties`. Standard checks (all run with the default Gradle configuration cache enabled — no `-x patchPluginXml`, no `--no-configuration-cache`):

```bash
export JAVA_HOME=<path to JDK 25>
./gradlew test -PpycharmHome=<path to PyCharm> --console=plain
./gradlew buildPlugin -PpycharmHome=<path to PyCharm> --console=plain
./gradlew verifyPluginStructure -PpycharmHome=<path to PyCharm> --console=plain
```

Or all three in one invocation:

```bash
./gradlew test buildPlugin verifyPluginStructure -PpycharmHome=<path to PyCharm> --console=plain
```

Plugin version is `0.5.0` (`gradle.properties` and `plugin.xml`). `patchPluginXml` runs normally as part of `buildPlugin` and fills `<change-notes>` from `CHANGELOG.md` (`## [Unreleased]`). The built distribution is `build/distributions/eel-ide-0.5.0.zip`.

In CI (`plugin-linux`), a step downloads `https://download.jetbrains.com/python/pycharm-2026.3.2.tar.gz` and its `.sha256`, verifies the sha256, unpacks the archive into `$RUNNER_TEMP/pycharm`, finds the unpacked IDE directory and passes it to the same three Gradle tasks above with `-PpycharmHome=...` and `actions/setup-java` Temurin 25.

## Plugin files

| File | What it does |
|---|---|
| `EelAnalysis.kt` | language rules, scopes, guards, patterns and notebook analysis (`EEL_METHODS`) |
| `EelNames.kt` | builtins, reserved names, `ERROR_KINDS`, module-name validation and `snakeCase` (underscores preserved) |
| `EelHighlightInfoFilter.kt` | filters Python highlight messages that eel reinterprets (literal/keyword targets, dict patterns, atom keys) |
| `EelInspectionExtension.kt` | adjusts Python inspections for eel (disables Python's `PyUnresolvedReferencesInspection` on eel files/notebooks; eel's own `EelAnalysis` reports undefined names) |
| `EelJupyterExecutionListener.kt` | saves only the target eel notebook before a cell run, with cancellation-safe error handling |
| `EelContext.kt` | `isEel()`: `.eel` file or the Python view of a notebook with the `eel` kernel |
