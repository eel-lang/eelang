# HANDOFF — Eel plugin for PyCharm

State of the work in `pycharm-plugin/`, for the session that continues it. Everything below was
verified on this machine unless marked "unverified".

## 1. What is being built

A PyCharm plugin for [eel](https://github.com/eel-lang/eelang) that works on `.eel` files **and** on
Jupyter notebooks run by the eel kernel. It is based on the
[IntelliJ Platform Plugin Template](https://github.com/JetBrains/intellij-platform-plugin-template)
(tag 2.7.0) and on the Python plugin:

- `EelLanguage` is a **dialect of Python** (`Language(PythonLanguage, "Eel")`), so the Python parser,
  highlighting, completion, navigation, formatting all work on `.eel` files unchanged.
- Everything eel adds is **registered for Python** and decides per file with `PsiFile.isEel()` —
  so the same code reaches `.eel` files and notebook cells (a notebook's Python view is a Python
  dialect too).
- A notebook counts as eel when `metadata.kernelspec.name == "eel"` — what
  `python -m eel install-kernel` writes (`examples.ipynb` in the repo root has it).
- Only three things are registered for `Eel` itself: the file type, the parser definition and the
  file class.

Decisions already taken: subfolder `pycharm-plugin/` inside this repo (self-contained, with its own
Gradle wrapper — can be moved to its own repo later); plugin id and Gradle group `eel.ide`;
build against the locally installed PyCharm (no IDE download); depend on `PythonCore` only, so the
plugin installs in PyCharm Community and Professional alike; work on branches of this repo, the
plugin merged with `origin/master` of eel.

## 2. Machine and environment (facts the build depends on)

| Thing | Value |
|---|---|
| PyCharm Professional 2026.3.0.2 | `C:\Users\abetkin\Videos\PyCharm` (build `PY-263.7307.351`) |
| IntelliJ IDEA Ultimate 2026.3.0.1 | `C:\Users\abetkin\Videos\IntelliJ IDEA` — for editing Kotlin / debugging the plugin |
| JDK | **`C:\Users\abetkin\.jdks\jbr-25.0.5.1`** — a full JBR 25.0.5.1 in `~/.jdks` (IDEA's *Download JDK* put it there). It **has `javap`, `jar`, `javac`, `jshell`**. The JBRs inside PyCharm and IDEA do not, and there is no `JAVA_HOME` or `java` on `PATH`: export it per shell, see §3. |
| Gradle | wrapper 9.9.2; IntelliJ Platform Gradle Plugin 2.20.1; Kotlin 2.4.21 |
| User Gradle config | `C:\Users\abetkin\.gradle\gradle.properties` (machine-specific): `pycharmHome=C:/Users/abetkin/Videos/PyCharm`, `systemProp.javax.net.ssl.trustStoreType=WINDOWS-ROOT`, `systemProp.http(s).proxyHost=127.0.0.1`, `systemProp.http(s).proxyPort=9119` |

Why those Gradle properties are needed — do not remove them blindly:

- **Kaspersky** re-signs TLS certificates intermittently; its root is in the Windows store, not in
  Java's `cacerts` → without `WINDOWS-ROOT` the wrapper/Gradle fail randomly with `PKIX path building failed`.
- **Direct connection to JetBrains' artifact CDN is throttled** to ~600 B/s here; the local proxy
  `127.0.0.1:9119` (`gost.exe`, the same one the shell env vars point to) gives ~300–400 KB/s.
  The corporate proxy `gate2.diakont.ru:8080` returns 407 (needs auth) — not used.
- `erl` is not on PATH for tools (Erlang is in `C:\Program Files\Erlang OTP\bin`); the project venv is `.venv/`.

**`javap` (and any JDK tool) is now available.** The argument list of all PyCharm jars is too long
for a command line, so use `CLASSPATH`:

```bash
export CLASSPATH=$(ls "C:/Users/abetkin/Videos/PyCharm/lib/"*.jar \
    "C:/Users/abetkin/Videos/PyCharm/plugins/python-ce/lib/"*.jar \
    "C:/Users/abetkin/Videos/PyCharm/plugins/python-ce/lib/modules/"*.jar | tr '\n' ';')
"C:/Users/abetkin/.jdks/jbr-25.0.5.1/bin/javap" com.jetbrains.python.psi.PyReferenceExpression
```

The `classdump.py` helper this file used to mention is obsolete.

## 3. Commands

```bash
cd pycharm-plugin
export JAVA_HOME='C:\Users\abetkin\.jdks\jbr-25.0.5.1'
./gradlew test --console=plain                        # 44 tests, warm ~16 s
./gradlew compileKotlin --console=plain
./gradlew buildPlugin --console=plain                 # build/distributions/eel-ide-0.0.1.zip
```

- Test results: `build/test-results/test/TEST-*.xml` (`<failure message>` holds the diff of expected
  vs actual highlights), HTML report in `build/reports/tests/test/index.html`. `println` from a test
  does **not** reach the XML report; write to a file instead (that is how the PSI probes worked).
- `./gradlew runIde` starts a sandbox PyCharm with the plugin — **not run**: it needs a GUI session.
- Gradle's build cache serves a test task as `FROM-CACHE` without running it: after deleting a
  file a test writes, run with `--rerun-tasks`.
- `./gradlew verifyPlugin` is **not configured** in `build.gradle.kts` (it needs an IDE download).

## 4. What is on disk

```
pycharm-plugin/
├── README.md            # how to build, the pycharmHome property, what the plugin does
├── CHANGELOG.md         # the Unreleased section lists the features
├── HANDOFF.md           # this file
├── build.gradle.kts, settings.gradle.kts, gradle.properties   # from the template, adapted
├── gradlew, gradlew.bat, gradle/wrapper/*                      # from the template (+ distributionSha256Sum)
├── .gitattributes (gradlew stays LF), .gitignore, .run/*       # from the template
├── src/main/resources/META-INF/plugin.xml
├── src/main/kotlin/eel/ide/
│   ├── EelLanguage.kt, EelFileType.kt, EelFile.kt, EelParserDefinition.kt   # .eel = a dialect of Python
│   ├── EelContext.kt          # PsiFile.isEel(): .eel, or a notebook whose kernelspec is eel
│   ├── EelNames.kt            # atoms, Timeout, receive, builtins, type patterns
│   ├── EelAnnotator.kt        # eel's own errors + atom highlighting
│   ├── EelInspectionExtension.kt   # what the Python inspections must not report in eel
│   └── EelHighlightInfoFilter.kt   # the Python errors eel does not have
└── src/test/kotlin/eel/ide/
    ├── EelFileTypeTest.kt     # 4 tests
    ├── EelHighlightingTest.kt # 33 tests: valid eel stays clean, forbidden eel is an error
    └── EelNotebookTest.kt     # 6 tests: a notebook is eel only with the eel kernel
```

**Current status:** main and test sources compile without warnings; **44 tests, all pass**;
`buildPlugin` produces the zip. Nothing is committed yet on the working branch
(`eel-plugin-annotator`, cut from `origin/master` at `58eac24` and merged with it).

## 5. How the plugin reaches the platform's extension points (verified)

- **The Python extension points live in the `Pythonid` namespace**, not `com.intellij` and not
  `python.`; the attribute is `implementation`, not `implementationClass`:
  ```xml
  <extensions defaultExtensionNs="Pythonid">
      <inspectionExtension implementation="eel.ide.EelInspectionExtension"/>
  </extensions>
  ```
  An unknown namespace is silently ignored: that alone explained 17 failing tests ("Statement seems
  to have no effect", "Local variable … is not used").
- **`daemon.highlightInfoFilter`** is the extension point name (there is no bare
  `highlightInfoFilter`); `HighlightInfoFilter.accept(info, file)`, and the file passed is
  `HighlightInfoHolder.getContextFile()`. It is applied to every reported problem, annotators
  included, which is why it is the tool for switching a Python annotator error off.
- **`PythonVisitorFilter` cannot switch off a visitor of `PySyntaxAnnotator`** — those inner
  visitors run unfiltered. `EelVisitorFilter` is deleted.
- **`PyFileImpl.getFileType()` answers `PythonFileType` for a dialect it does not know**, so `.eel`
  needs its own file class: `class EelFile(viewProvider) : PyFileImpl(viewProvider, EelLanguage)`
  overriding `getFileType()`.

## 6. PSI facts (PyCharm 2026.3) the annotator respects

- **Keywords and operators are not PSI elements** (only AST nodes). Find the token in the
  statement's own subtree (`statement.node` → first leaf of that `IElementType`) and build the
  range from it: `holder.newAnnotation(ERROR, msg).range(TextRange.from(leaf.startOffset, leaf.textLength))`.
  Token types live in `com.jetbrains.python.PyTokenTypes` (`FOR_KEYWORD`, `WHILE_KEYWORD`,
  `CLASS_KEYWORD`, `DEL_KEYWORD`, `TRY_KEYWORD`, `WITH_KEYWORD`, `GLOBAL_KEYWORD`,
  `NONLOCAL_KEYWORD`, `ASSERT_KEYWORD`, `RAISE_KEYWORD`, `YIELD_KEYWORD`, `RETURN_KEYWORD`,
  `MATCH_KEYWORD`, `ASYNC_KEYWORD`, `IF_KEYWORD`). `psiOperator` of binary/prefix expressions *is*
  a PSI element.
- **Top-level statements are direct children of `PyFile`** — there is no `PyStatementList` at file level.
- **`PyTargetExpression` is not a `PyReferenceExpression`** (both are `PyQualifiedExpression`, with
  `isQualified`); `x = 1` has a `PyTargetExpression` target, the target of `a |= b` and names inside
  `[h, *t] = xs` are plain `PyReferenceExpression`s. Test both through `PyQualifiedExpression`.
- Star arguments are `PyStarArgument` (both `*xs` and `**xs`); `PyDoubleStarExpression` is what is
  left of `{**d}`.
- **A dictionary as an assignment target has no PSI target**: `PyAssignmentStatement.getTargets()` is
  *empty* for `{"k": v} = d`. Recognise it by position — the dict ends before the statement's `=`.
- `PyClass` (`visitPyClass`); `PySequencePattern.getElements()` and `PyPatternArgumentList.getPatterns()`
  are Kotlin `List`s; `PyComprehensionForComponent.getIteratorVariable()` must be called as a
  function; `PyCapturePattern.getTarget()` is a Kotlin *function*, not a property (so `getTarget()`,
  not `.target`).
- `PyIfPart`/`PyElifPart`/`PyElsePart` (`PyStatementPart`s) have the `PyIfStatement` as **parent**; a
  `PyCaseClause` is a `PyStatementPart` too and its parent is the `PyMatchStatement` — check
  `PyCaseClause` **first** in a `when`, or the case branch never reaches it.
- **An annotation's range must lie inside the element being annotated**: report a `Timeout` clause's
  guard from `visitPyCaseClause`, over `if <expr>` (`IF_KEYWORD` leaf → guard end).
- **`PyPatternAnnotatorVisitor` reads eel wrongly**: a capitalized bare name is a *capture* to
  Python, so it claims "Pattern makes remaining case clauses unreachable" / "does not bind names".
  `EelHighlightInfoFilter` drops those three messages when the pattern in question holds a
  capitalized capture.
- The message for a dict-as-target is `PyPsiBundle.message("ANN.cant.assign.to.literal")`
  (`messages/PyPsiBundle.properties` inside `intellij.python.psi.impl.jar`).

## 7. Notebooks — how the platform actually sees one (probed, not guessed)

- A notebook is **one document with several PSI files** (`MultiplePsiFilesPerDocumentFileViewProvider`).
  `PsiManager.findViewProvider(vFile).allFiles` gives: `JupyterFile` (language `Jupyter`, the base),
  a `PyFileImpl` whose language is **`JupyterPython`** (the one the Python plugin works on), and
  a `MarkdownFile`. There are **no per-cell PsiFiles**.
- **The document's text is the cell text** (`#%%\ndef f():\n    Ok\n`), not the JSON. The
  kernelspec only exists in the file's bytes (`contentsToByteArray`), which is what `EelContext`
  reads — cached by `VirtualFile.modificationStamp`.
- `language` of the Python view is `JupyterPython`, a dialect, so `file.language == PythonLanguage`
  is false → the `else` branch of `isEel()` decides, and a `.eel`-only test is not enough.
- **The cells are separated by outer-language elements** (`#%%` lines, `JupyterTokenType.OUTER`, an
  `OuterLanguageElement` at the top level of the Python view). A cell is a body, so the last
  statement before one of them is in tail position: that is `PyStatement.isLastOfCell()`, and it is
  how `return` is accepted in every cell of a notebook.
- **Top-level statements have `PyFile` as parent, not a `PyStatementList`** — so a file-level rule
  must be checked *before* `parent as? PyStatementList`, or it is dead code (it was, until a test
  caught it).
- The test IDE already loads the Jupyter plugin (it comes with the local PyCharm), so a test can
  create `nb.ipynb` with `myFixture.tempDirFixture.createFile` and read the Python view.
- Testing annotators without the daemon: `AnnotationSessionImpl.computeWithSession(file, true,
  annotator) { holder -> … }` + `(holder as AnnotationHolderImpl).runAnnotatorWithContext(element,
  annotator)` per element (**`PsiElementVisitor.visitElement` does not recurse**, the platform calls
  the annotator once per element) + `assertAllAnnotationsCreated()`. `runAnnotatorWithContext` is
  deprecated — suppress it in the test.
- `myFixture.configureFromExistingVirtualFile(notebook)` + `doHighlighting()` highlights the
  *Jupyter* file, not the Python view: notebook highlighting-level tests through the fixture do not
  work this way.

## 8. Known gaps / next steps

1. **`./gradlew runIde`** — never run (needs a GUI). Open this repo in the sandbox and look at
   `examples.ipynb` and `tests/differential_programs/*.eel`. Then install `build/distributions/eel-ide-0.0.1.zip`
   into the real PyCharm (*Install Plugin from Disk*).
2. **Guards are not checked**: eel allows in a guard only what Erlang allows (comparisons, `and`,
   `or`, `not`, arithmetic), so calls, `in`, indexing, `%`, `//`, `**` are compile errors. The plugin
   says nothing about them yet.
3. **`case [*a, b]:`** — the plugin flags a star that is not last in a match pattern, and the
   compiler now does too: `_match_pattern` checks it like `_target` does (it used to accept the
   pattern and silently miscompile it through `emit.list_pattern`). Test:
   `tests/test_or_patterns.py::test_a_star_in_a_match_pattern_comes_last`.
4. **Or-patterns**: the "alternatives must bind the same names" rule is left to Python's annotator;
   it is right for lowercase names and is filtered when a capitalized name (an atom) is involved.
   Eel's own message would be `or-pattern alternatives must bind the same names` (from `emit.py`).
5. Unchecked eel rules that have no annotator yet: duplicate definitions per (name, arity)
   (`eel/checks.py`), capture-by-value and rebinding a captured name, a name read after a branch
   that is not bound on every path, a module function value with several arities, `pass` semantics,
   `await`/`async for`.
6. Stage 2 (not started): an `ExternalAnnotator` that runs the real compiler for exact diagnostics
   (needs a `python -m eel check` style command in `eel/`), a `PyImportResolver` for
   `from a.b import f` → `src/a/b.eel`, completion of `receive`/`send`/`self`/`spawn`, arity
   overloads.
7. `verifyPlugin` is not configured; the template's GitHub workflows only run from a repo root, so
   they do nothing here.
8. **The eel suite on Windows**: with `C:\Program Files\Erlang OTP\bin` on `PATH`,
   `python -m pytest` gives **493 passed, 3 failed, 17 skipped**; the three are platform gaps that
   predate this work — `-file("src\\m.eel")` comes out with a backslash (`test_snapshots.py::test_the_module_header`),
   `os.kill` cannot send SIGINT to a console child (`test_kernel.py::test_kernel_sigint_interrupts_a_blocked_cell`),
   and a deep-nesting test hits the recursion limit. Two test-harness slips on Windows were fixed
   on the way: `--no-daemon` was passed to `eel shell` (which takes no such flag) and the SIGINT
   test is now skipped there.

## 9. Open questions for the owner

- Keep the plugin in this repo, or move `pycharm-plugin/` to its own repository?
- Is the plugin id `eel.ide` fine? (It is the Gradle `group` as well.)
- For notebooks: "the notebook's kernelspec says eel" is implemented. Should the kernel selected in
  PyCharm decide instead (it can differ from the file's `kernelspec` until the notebook is saved)?
