# HANDOFF — Eel plugin for PyCharm

> **New-era update (2026-12-15):** the plugin now targets `spec.md`. The analyzer was
> rewritten in `EelAnalysis.kt` (flat CapWords modules, `from Lists import map`, function
> references `f/N`, all-paths `unsafe variable`, comprehension targets, method whitelist,
> top-level and local decorators, the new single-branch `match` rule, and the compiler's
> messages). A
> corpus of 316 programs covering both the old and new rules is compared with the new compiler:
> 316/316 verdicts agree (0 false positives, 0 false negatives). Sections below that describe
> the old language rules (`import a.b`, `|=`, rewriting after a closure, closure-call arity) are
> historical; see `README.md` for the current feature list. Local decorators were added after
> that corpus check and are not in it yet.
>
> **Notebook model update (2026-12-16):** notebook cells are now analysed independently of
> their position. The kernel's source of truth is the executed runtime, which the IDE cannot
> see; `EelAnalysis.kt` approximates it with the union of all cells' definitely-bound
> declarations. A cell's own declarations are removed from that union (they are fresh), and
> duplicate declarations in different cells are execution-time ownership conflicts rather
> than static errors. Per-cell imports drive language collision checks, while the union of
> all imports is used for name/arity resolution. `EelNotebookTest.kt` covers the
> order-independent cases.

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
./gradlew test --console=plain                        # 97 tests, warm ~18 s
./gradlew verifyPluginStructure --console=plain        # plugin.xml and the archive (offline)
./gradlew compileKotlin --console=plain
./gradlew buildPlugin --console=plain                 # build/distributions/eel-ide-0.0.1.zip
```

- Test results: `build/test-results/test/TEST-*.xml` (`<failure message>` holds the diff of expected
  vs actual highlights), HTML report in `build/reports/tests/test/index.html`. `println` from a test
  does **not** reach the XML report; write to a file instead (that is how the PSI probes worked).
- `./gradlew runIde` starts a sandbox PyCharm with the plugin — **not run**: it needs a GUI session.
- Gradle's build cache serves a test task as `FROM-CACHE` without running it: after deleting a
  file a test writes, run with `--rerun-tasks`.
- `./gradlew verifyPlugin` needs the verifier CLI from the JetBrains repositories; it runs against
  the locally installed PyCharm (`pluginVerification.ides.local`), but the download fails while the
  local proxy is down. `verifyPluginStructure` and `verifyPluginProjectConfiguration` need nothing.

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
│   ├── EelHighlightInfoFilter.kt   # the Python errors eel does not have
│   └── EelScope.kt            # what a scope binds: locals, closures and their arities, imports
└── src/test/kotlin/eel/ide/
    ├── AnnotatorMessages.kt   # runs EelAnnotator over a file the way the platform does
    ├── EelFileTypeTest.kt     # 4 tests
    ├── EelHighlightingTest.kt # 42 tests: valid eel stays clean, forbidden eel is an error
    ├── EelNotebookTest.kt     # 7 tests: a notebook is eel only with the eel kernel
    └── EelCorpusTest.kt       # the annotator says nothing about the valid-eel corpus
```

**Current status:** main and test sources compile without warnings; **54 tests, all pass**;
`buildPlugin` produces the zip.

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
  `isQualified`): `x = 1`, the names inside `[h, *t] = xs` and `(a, b) = c` are `PyTargetExpression`s;
  the target of `a |= b` is a `PyReferenceExpression`. Test both through `PyQualifiedExpression`.
- **A dictionary target's values are `PyReferenceExpression`s** (unlike list/tuple targets) and a
  dict target has no PSI target: `PyAssignmentStatement.getTargets()` is empty for `{"k": v} = d`.
  `EelScope.isBoundHere` climbs through `PyDictLiteralExpression` to the `=` position, and the scope
  walker collects dict *values* as bindings (keys and atoms are not bindings).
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
  `EelHighlightInfoFilter` drops "does not bind" and "unreachable alternative" outright (eel states
  the or-pattern rule itself) and drops "unreachable case clause" whenever the pattern is
  irrefutable (`PyPattern.isIrrefutable`) — a wildcard, a capture, or an atom.
- The message for a dict-as-target is `PyPsiBundle.message("ANN.cant.assign.to.literal")`
  (`messages/PyPsiBundle.properties` inside `intellij.python.psi.impl.jar`).

## 7. Notebooks — how the platform actually sees one (probed, not guessed)

- A notebook is **one document with several PSI files** (`MultiplePsiFilesPerDocumentFileViewProvider`).
  `PsiManager.findViewProvider(vFile).allFiles` gives: `JupyterFile` (language `Jupyter`, the base),
  a `PyFileImpl` whose language is **`JupyterPython`** (the one the Python plugin works on), and
  a `MarkdownFile`. There are **no per-cell PsiFiles**.
- **The document's text is the cell text** (`#%%\ndef f():\n    Ok\n`), not the JSON. The
  kernelspec only exists in the file's bytes, which `EelContext` reads by **stream** (a `JsonReader`
  over the file's input stream, skipping the cells) and caches by `VirtualFile.modificationStamp`.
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

## 8. What the plugin checks now, and what is left

The annotator states eel's own rules; each one is a rule the compiler has (the messages are the
compiler's), and each is covered by a test:

- **syntax eel does not have**: loops, `class`, `del`, `with`, `global`, `nonlocal`,
  `assert`, `raise`, `yield`, sets, bytes, generators, assignment expressions,
  keyword and star arguments, `is`/`is not`, `~`, the bitwise operators, comparison chains,
  `import *`, relative imports, annotations without a value, `async def`;
- **try/except/else/finally**: static error-kind selectors, handler order and alias checking,
  the try/handler/else/finally scope splits and all-paths exports;
- **patterns**: one or more branches for `match`, `case Timeout(ms):` only as the last clause of
  `match receive():` and without a guard, no as-pattern or `**rest`, one trailing star in a
  sequence pattern, a star only for a lowercase name, new in this round: **or-patterns must bind
  the same names** (a capitalized name is an atom and binds nothing);
- **guards** (`emit.check_guard`): calls, subscripts, lambdas, comprehensions, `a if c else b`,
  `in`/`not in` → "a guard cannot compute"; `%`, `//`, `**` → "`<op>` is not allowed in a guard";
- **names** (`emit.py`): a duplicate `def` of the same *(name, arity)* in a module; a reserved name
  (`receive`, `Timeout`, `eel_rt`, `__eel_match__`) as a function name; an **arity nobody defines**
  for a module function or a closure ("function f/1 is not defined (have: f/2)"); a bare name that
  is a module function with several arities, an imported function or a builtin, used as a value;
  **the fixed arity of a builtin** (`print/1`, `zip/2`, `len/1`, `send/2`, `self/0`, `spawn/1`,
  `enumerate/1..2`, `range/1..3`, with the compiler's messages); a bare `receive` (an undefined
  name — only `receive()` is the selective receive); and **a rebinding of a name a closure already
  read** ("name 'y' is captured by a closure and cannot be rebound");
- **scoping** is the compiler's over the PSI (`EelScope.kt` mirrors `analysis.assigned`/
  `analysis.fun_arities`): parameters, assignment targets (a dict target's *values* included;
  atoms bind nothing), nested-`def` names, and `case` captures are locals; a comprehension target
  is local to the comprehension only; closures see the outer scopes; the module's own `def`s and
  its import table are read once per file and cached (`CachedValuesManager`).

`await` is left to Python's annotator ("'await' outside async function") — an eel rule of our own
only duplicated it.

**`EelCorpusTest` is the guard against over-firing**: it runs the annotator over every program in
`tests/differential_programs/*.eel` (the corpus the eel suite compiles and runs) and asserts
silence. A rule that is stricter than the compiler shows up there first — add a program there
rather than testing the rule alone.

Still not checked (deliberately, they need dataflow the PSI does not give for free):

- **a name read after a branch must be bound on every path** (`emit`'s "is assigned only in some
  branches and may be unbound after") — a join over branches; the compiler's `analysis.py` has it,
  the IDE does not;
- **a nested `def` overloaded by arity**: the closure-arity check uses "(name) bound only by nested
  defs", which is `analysis.fun_arities`; a name that is also assigned is treated as an unknown
  value, so no false arity errors, but a genuinely overloaded closure goes unflagged;
- a call of a *local value* with a foreign arity: unknowable without the value's type.

## 9. Next steps

1. **`./gradlew runIde`** — still never run (needs a GUI). Open this repo in the sandbox and look at
   `examples.ipynb` and `tests/differential_programs/*.eel`. Then install
   `build/distributions/eel-ide-0.0.1.zip` into the real PyCharm (*Install Plugin from Disk*).
2. **`./gradlew verifyPlugin`** — configured (`pluginVerification.ides.local(pycharmHome)` and the
   `pluginVerifier()` dependency), and `verifyPluginStructure` plus `verifyPluginProjectConfiguration`
   pass; the full run needs to download the verifier CLI, which fails while the local proxy
   (`127.0.0.1:9119`) is down.
3. **Stage 2**: an `ExternalAnnotator` that runs the real compiler for the diagnostics the PSI
   cannot reach (needs a `python -m eel check FILE` command in `eel/`), a `PyImportResolver` for
   `from a.b import f` → `src/a/b.eel`, and arity-aware completion of overloaded functions. With an
   arity-aware import resolver the arity and value checks would also work across modules, which is
   where most real eel code lives. (Basic eel-only completion — names, builtins, `receive`/`Timeout`,
   atoms — landed in `EelCompletionContributor`; it runs first and `stopHere()`s the Python contributors.)
4. The template's GitHub workflows only run from a repo root, so they do nothing here.

## 10. The eel side (changed in this round)

- `_match_pattern` rejects a star that is not last (it used to be silently miscompiled by
  `emit.list_pattern`) — `tests/test_or_patterns.py::test_a_star_in_a_match_pattern_comes_last`;
- guard errors name the operator as it is written: `` `%` ``, `` `//` ``, `` `**` `` instead of the
  internal `mod`/`floordiv`/`pow` (`tests/test_guards.py`);
- the reserved-name error is `name 'x' is reserved by the compiler` everywhere (a `def receive`
  used to say `'receive' is reserved…`);
- a module's path is written `src/a/b.eel` on every platform (`as_posix()`), so `-file(...)` and
  error messages do not depend on the OS (`tests/test_values.py::test_cli_error_exit_code` follows);
- **the suite is green on Windows**: with `C:\Program Files\Erlang OTPin` on `PATH`,
  `python -m pytest` gives **495 passed, 18 skipped**. The two SIGINT tests are skipped on Windows
  (`os.kill` cannot deliver SIGINT to a console child) and the CLI helper no longer passes
  `--no-daemon` to `eel shell`.

## 11. The atom-key rewrite (this round)

`case {Ok: x}:` is a mapping pattern whose key is an atom, but CPython's parser reads a bare
capitalized key as a capture and rejects it with `invalid syntax`. `rewrite_case_atom_keys`
(frontend.py) rewrites the key into `__eel_key__.Ok` before `ast.parse`, and `_mapping_key` reads
it back as the atom `ok`; `__eel_key__` is added to `RESERVED_NAMES`. Literal keys (`'k'`, `1`,
`True`, `-1`) already parse, so they are untouched. Covered by
`tests/test_atoms.py::test_an_atom_key_in_a_case_mapping_pattern` and
`::test_an_atom_key_in_a_case_pattern_matches`.

## 12. Open questions for the owner

- Keep the plugin in this repo, or move `pycharm-plugin/` to its own repository?
- Is the plugin id `eel.ide` fine? (It is the Gradle `group` as well.)
- For notebooks: "the notebook's kernelspec says eel" is implemented. Should the kernel selected in
  PyCharm decide instead (it can differ from the file's `kernelspec` until the notebook is saved)?
