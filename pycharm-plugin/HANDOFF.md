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
  so the same code reaches `.eel` files and notebook cells (a cell is a Python dialect too).
- A notebook counts as eel when `metadata.kernelspec.name == "eel"` (what
  `python -m eel install-kernel` writes; all three notebooks in the repo root have it).

Decisions already taken: subfolder `pycharm-plugin/` inside this repo (self-contained, with its own
Gradle wrapper — can be moved to its own repo later); plugin id and Gradle group `eel.ide`;
build against the locally installed PyCharm (no IDE download); depend on `PythonCore` only, so the
plugin installs in PyCharm Community and Professional alike.

## 2. Machine and environment (facts the build depends on)

| Thing | Value |
|---|---|
| PyCharm Professional 2026.3.0.2 | `C:\Users\abetkin\Videos\PyCharm` (build `PY-263.7307.351`) |
| IntelliJ IDEA Ultimate 2026.3.0.1 | `C:\Users\abetkin\Videos\IntelliJ IDEA` — for editing Kotlin / debugging the plugin |
| JDK | No `JAVA_HOME`, no `java` on `PATH`. Use a bundled JBR: `C:\Users\abetkin\Videos\PyCharm\jbr` (or IDEA's `jbr`) — both 25.0.4.1. Neither has `javap`, `jshell`, `jar`. |
| Gradle | wrapper 9.9.2; IntelliJ Platform Gradle Plugin 2.20.1; Kotlin 2.4.21 |
| User Gradle config | `C:\Users\abetkin\.gradle\gradle.properties` (created by us, machine-specific): `pycharmHome=C:/Users/abetkin/Videos/PyCharm`, `systemProp.javax.net.ssl.trustStoreType=WINDOWS-ROOT`, `systemProp.http(s).proxyHost=127.0.0.1`, `systemProp.http(s).proxyPort=9119` |

Why those Gradle properties are needed — do not remove them blindly:

- **Kaspersky** re-signs TLS certificates intermittently; its root is in the Windows store, not in
  Java's `cacerts` → without `WINDOWS-ROOT` the wrapper/Gradle fail randomly with `PKIX path building failed`.
- **Direct connection to JetBrains' artifact CDN is throttled** to ~600 B/s here; the local proxy
  `127.0.0.1:9119` (`gost.exe`, the same one the shell env vars point to) gives ~300–400 KB/s.
  The corporate proxy `gate2.diakont.ru:8080` returns 407 (needs auth) — not used.
- The test framework jars for build `263.7307.351` are downloaded from JetBrains' repository.
- `erl` is not on PATH for tools (Erlang is in `C:\Program Files\Erlang OTP\bin`); the project venv is `.venv/`.

## 3. Commands

```bash
cd "C:/Users/abetkin/Saved Games/eelang/pycharm-plugin"
export JAVA_HOME='C:\Users\abetkin\Videos\PyCharm\jbr'
./gradlew test --console=plain                          # all tests (warm: ~25 s)
./gradlew test --tests "eel.ide.DiagnosticsTest"        # prints facts into the XML report
./gradlew compileKotlin compileTestKotlin --console=plain
```

- Test results: `build/test-results/test/TEST-*.xml` (`<failure message>` holds the diff of expected
  vs actual highlights; `<system-out>` holds `DIAG ...` lines of the diagnostics test).
- Not yet run: `./gradlew runIde` (sandbox PyCharm with the plugin), `./gradlew buildPlugin`
  (`build/distributions/*.zip`), `./gradlew verifyPlugin`.
- Helper scripts (disposable, in `C:\Users\abetkin\AppData\Local\Temp\eel-tools\`):
  - `classdump.py` — `javap` replacement, since no JDK here has javap:
    `python -I classdump.py [--strings] [--refs] <jar-or-dir> <ClassSuffix...>`, e.g.
    `python -I classdump.py "C:/Users/abetkin/Videos/PyCharm/plugins/python-ce" psi/PyFileImpl`
  - `testfail.py` — prints each failing test with its message from the XML reports.

## 4. What is on disk

```
pycharm-plugin/
├── build.gradle.kts, settings.gradle.kts, gradle.properties   # from the template, adapted
├── gradlew, gradlew.bat, gradle/wrapper/*                      # from the template (+ distributionSha256Sum)
├── .gitattributes (gradlew stays LF), .gitignore, .run/*       # from the template
├── CHANGELOG.md                                                 # only the template's first line
├── src/main/resources/META-INF/plugin.xml
├── src/main/kotlin/eel/ide/
│   ├── EelLanguage.kt, EelFileType.kt, EelParserDefinition.kt  # .eel = a dialect of Python
│   ├── EelContext.kt          # PsiFile.isEel(); notebook detection is a stub returning false
│   ├── EelNames.kt            # atoms, Timeout, receive, builtins, type patterns
│   ├── EelAnnotator.kt        # eel's own errors + atom highlighting  (KNOWN BUGS, see §6)
│   ├── EelInspectionExtension.kt   # Python inspections: what to ignore in eel
│   └── EelVisitorFilter.kt    # does not work for its purpose — to be deleted
└── src/test/kotlin/eel/ide/
    ├── EelFileTypeTest.kt     # 4 tests
    ├── EelHighlightingTest.kt # 31 tests: valid eel stays clean, forbidden eel is an error
    └── DiagnosticsTest.kt     # not a test: prints how the platform sees things — delete before commit
```

Nothing is committed; `pycharm-plugin/` is untracked (`build/` is already ignored by the parent
`.gitignore`; the folder's own `.gitignore` covers `.gradle`, `.kotlin`, `.intellijPlatform`).

**Current status:** main and test sources compile without warnings. Last full run: **35 tests,
9 pass, 26 fail** — all failures are understood (§5, §6); a full rewrite of `EelAnnotator.kt` that
fixes them was prepared but **not saved** (the file on disk is the old version).

## 5. Root causes of the failures (found with `DiagnosticsTest`)

1. **The Python extension points were never registered.** Their namespace is `Pythonid`, not
   `python.`; the platform silently ignores an unknown prefix. `PyInspectionExtension.EP_NAME.extensions`
   contains no eel class. Fix in `plugin.xml`:
   ```xml
   <extensions defaultExtensionNs="Pythonid">
       <inspectionExtension implementationClass="eel.ide.EelInspectionExtension"/>
   </extensions>
   ```
   Bundled plugins (`python-django`, `python-pyscript`, `jupyter-plugin`) do exactly this.
   This alone explains every leftover "Statement seems to have no effect" and "Local variable … is not used".
2. **`PyFileImpl.getFileType()` answers `PythonFileType` for a dialect it does not know**, so
   `file.fileType != EelFileType` although the virtual file's type is right. Do as Cython does —
   a file class of its own:
   ```kotlin
   class EelFile(viewProvider: FileViewProvider) : PyFileImpl(viewProvider, EelLanguage) {
       override fun getFileType(): FileType = EelFileType
   }   // EelParserDefinition.createFile returns EelFile(viewProvider)
   ```
3. **A visitor filter cannot switch off a single Python annotator.** `PySyntaxAnnotator` runs its
   inner visitors (`PyAssignTargetAnnotatorVisitor`, …) unfiltered, so
   `{"key": x} = d` still gets "Cannot assign to literal" (bundle key `ANN.cant.assign.to.literal`).
   The precise tool is a `HighlightInfoFilter` (`com.intellij.codeInsight.daemon.impl.HighlightInfoFilter`,
   `fun accept(info: HighlightInfo, file: PsiFile?): Boolean`, registered as `<highlightInfoFilter
   implementationClass="eel.ide.EelHighlightInfoFilter"/>`): return `false` when `file.isEel()` and the
   error's message equals `PyPsiBundle.message("ANN.cant.assign.to.literal")` and the element at
   `info.startOffset` is a `PyDictLiteralExpression` that sits in the target of a `PyAssignmentStatement`
   (directly, or nested through tuple / list / parenthesized targets and through the *value* of a
   `PyKeyValueExpression`). Delete `EelVisitorFilter.kt` and its registration.
4. **No SDK in the test project → `PyUnresolvedReferencesInspection` reports nothing at all**, so
   "an atom is not unresolved" cannot be tested this way (a mock SDK is only in PyCharm's own test
   jars, which are not shipped). Test only Python behaviours that need no SDK.

## 6. PSI facts (PyCharm 2026.3) the annotator must respect

Learned by dumping PSI; each one broke a test:

- **Keywords and operators are not PSI elements** (only AST nodes): `statement.firstChild` of a
  `for` is the whole `PyForPart` (it contains the loop body!). To underline a keyword, find the
  leaf by token type and build a `TextRange`:
  `val n = statement.node.findLeaf(PyTokenTypes.FOR_KEYWORD)`;
  `holder.newAnnotation(ERROR, msg).range(TextRange.from(n.startOffset, n.textLength))`.
  Token types: `PyTokenTypes.FOR_KEYWORD, WHILE_KEYWORD, CLASS_KEYWORD, DEL_KEYWORD, TRY_KEYWORD,
  WITH_KEYWORD, GLOBAL_KEYWORD, NONLOCAL_KEYWORD, ASSERT_KEYWORD, RAISE_KEYWORD, YIELD_KEYWORD,
  RETURN_KEYWORD, MATCH_KEYWORD, ASYNC_KEYWORD, DEF_KEYWORD`. `psiOperator` of binary/prefix
  expressions *is* a PSI element (range `&`, `is` worked).
- **Top-level statements are direct children of `PyFile`** — there is no `PyStatementList` at file level.
- `PyTargetExpression` is **not** a `PyReferenceExpression` (both are `PyQualifiedExpression`, with
  `isQualified` and `qualifier`). `x = 1` has a `PyTargetExpression` target; the target of `a |= b`
  and names inside `[h, *t] = xs` are plain `PyReferenceExpression`s. Accept both when unqualified.
- Star arguments are `PyStarArgument` (`com.jetbrains.python.psi`), not `PyStarExpression`; `*xs` and
  `**xs` are both `PyStarArgumentImpl`.
- The class is `PyClass` (`visitPyClass`), not `PyClassDef`. `PySequencePattern.elements` is an
  `Array<out PyExpression>`; `PyComprehensionForComponent.getIteratorVariable()` must be called as a
  getter (no synthetic property).
- `PyIfPart`/`PyElifPart` (`PyConditionalStatementPart`) and `PyElsePart` are `PyStatementPart`s whose
  **parent is the `PyIfStatement`**; a `PyCaseClause`'s parent is the `PyMatchStatement`.
- **An annotation's range must lie inside the element being annotated** (otherwise
  "Range must be inside element being annotated"): report a `Timeout` clause's guard from
  `visitPyCaseClause`, not from the pattern's visit.
- Other verified signatures: `PythonVisitorFilter.isSupported(Class<out PyElementVisitor>, PsiFile)`;
  `HighlightInfoFilter.accept(HighlightInfo, PsiFile)`; `HighlightInfo.getDescription()/getSeverity()`;
  `PyPsiBundle.message(key, args)`; `PyHighlighter.PY_PREDEFINED_DEFINITION` (the highlighter factory
  for `EelLanguage` returns a `PyHighlighter`); inspections live in
  `inspections.PyStatementEffectInspection`, `inspections.unresolvedReference.PyUnresolvedReferencesInspection`,
  `inspections.unusedLocal.PyUnusedLocalVariableInspection`; `PsiErrorElementUtil` is in `com.intellij.util`.

## 7. Next steps, in order

1. Apply §5 fixes (plugin.xml namespace, `EelFile`, `EelHighlightInfoFilter`, delete `EelVisitorFilter`).
2. Fix `EelAnnotator.kt` per §6:
   - keyword ranges through AST leaves (statement errors: for/while/class/del/try/with/global/nonlocal/
     assert/raise/yield/return/match/async; `~` on `psiOperator`);
   - module-level check: `element is PyStatement && element.parent is PyFile`;
   - `checkPattern`: `is PyTargetExpression`/`is PyReferenceExpression` → error only when `isQualified`;
     `|=` target and `*` operand accept an unqualified `PyReferenceExpression` too;
   - star arguments: `argument is PyStarArgument`;
   - attribute-read rule must also skip references inside imports (`PyImportStatementBase`) and
     aug-assign targets, otherwise `import a.b.c as u` is flagged;
   - tail position: `PyStatementPart` → its parent statement; `PyCaseClause` → the match;
   - Timeout guard reported in `visitPyCaseClause`.
3. Adjust test expectations in `EelHighlightingTest.kt`:
   - avoid unused locals or mark them `<weak_warning descr="Local variable 'x' value is not used">`;
   - `[*a, b]` in `match` is reported on the whole `[*a, b]` (a `PySequencePattern` includes brackets),
     in `=` only on `*a`;
   - star arguments: `g(<error descr="star arguments are not supported in eel">*xs</error>)`, same for `**xs`;
   - `test_python_file_keeps_python_rules`: drop the `Ok` expectation (§5.4).
4. Get `./gradlew test` green, then delete `DiagnosticsTest.kt`.
5. Notebooks: `isEelNotebookCell()` in `EelContext.kt` is a stub. The test IDE **already loads the
   Jupyter plugin** (its inspection extensions were in the list), so a probe needs no new dependency:
   create `nb.ipynb` with a kernelspec `eel` and one code cell, take
   `PsiManager.findViewProvider(vFile).allFiles`, and print for each PSI file its class, `language`,
   `virtualFile` (class, name, parent), `context`, `originalFile` — that tells how to get from a
   cell to its notebook. Then implement the kernelspec check (read `metadata.kernelspec.name`; cache
   per notebook file — it runs on every highlighting pass), add `<visitorFilter>`-independent tests for
   a cell, and make sure a notebook with another kernelspec is untouched.
   If the generic way is awkward: optional dependency on `intellij.jupyter` in a separate config file.
6. Write `README.md` (how to build, the `pycharmHome` property, `runIde`, tests), update `CHANGELOG.md`.
7. Try `./gradlew runIde` (open this repo in the sandbox: `playground.ipynb`, `tests/differential_programs/*.eel`)
   and `./gradlew buildPlugin` → install from disk into the real PyCharm.
8. Stage 2 (not started): `ExternalAnnotator` that runs the real compiler for exact diagnostics
   (needs a `python -m eel check` style command in `eel/`), `PyImportResolver` for
   `from a.b import f` → `src/a/b.eel`, completion of `receive`/`send`/`self`/`spawn`, arity overloads.

## 8. Open questions for the owner

- Keep the plugin in this repo, or move `pycharm-plugin/` to its own repository (the template's
  GitHub workflows only run from a repo root)?
- Is the plugin id `eel.ide` fine? (It is the Gradle `group` as well.)
- Comfortable JDK: a real JDK 25 (e.g. Temurin via `winget install EclipseAdoptium.Temurin.25.JDK`)
  would remove the `JAVA_HOME` juggling and give `javap`/`keytool`; nothing requires it.
- For notebooks: is "the notebook's kernelspec says eel" the right rule, or should the kernel
  selected in PyCharm decide?
