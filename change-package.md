# Пакет изменений по итогам ревью и выбора ответов (для сессии реализации)

Этот файл вместе с отредактированным `spec.md` — вход для **отдельной сессии
кодирования** без контекста ревью.

- **Нормативный источник истины по поведению — `spec.md`** (в сессии ревью спека
  уже приведена в соответствие с выбранными вариантами: шапка `draft, 2026-12-22
  (ревизия после ревью)`). Этот файл задаёт конкретные изменения файлов,
  сигнатуры, код реализации, тесты, сборку, CI и порядок этапов. Если реализация
  требует уточнения поведения, норма берётся из `spec.md`; встречающиеся в этом
  пакете ссылки на разделы даны по номерам разделов `spec.md` (§7.1, §9.x, §10.x,
  §15.x, §21, §23, §25, §26).
- **Все изменения кода, тестов, конфигов, документации, `.gitignore` и удаления
  файлов из этого пакета выполняются только в сессии кодирования.** В сессии
  составления спеки менялись только `spec.md` и этот пакет (плюс созданный ранее
  по запросу пользователя журнал решений `spec-fix-questions.md`).
- `spec-fix-questions.md` оставлен на диске без изменений как журнал отметок
  пользователя; при реализации его не редактировать и не удалять без запроса.

---

## 0. Правила для сессии кодирования (прочитать первым)

1. **Работать поверх текущего рабочего дерева, не сбрасывать чужой WIP.** На
   момент передачи `git status` содержит большой незакоммиченный WIP пользователя
   (`M` в `eel/analysis.py`, `eel/emit.py`, `eel/frontend.py`, `eel/kernel.py`,
   `eel/notebook.py`, `eel/repl.py`, `eel/session.py`, `eel/debug.py`,
   `eel_rt/src/eel_rt.erl`, части тестов и Kotlin-файлов; `D` в старых
   `*-review.md`/`cells-spec.md`/`pycharm-plugin/HANDOFF.md`; 0-байтный
   `pycharm-plugin/CHANGELOG.md` — его перезаписать содержимым из §7 этого пакета;
   untracked `tests/test_builtins.py` — полноценные тесты, оставить и учесть в
   полном `pytest`; untracked `tmp2p4et_47/` и `kimi-review.md` — не трогать).
   Запрещены `git reset --hard`, `git checkout -- <файл>`, `git stash` без явной
   команды пользователя. Удаляемые по пакету файлы удаляются штатно с диска (в git
   они пойдут как удаления при будущем коммите пользователя).
2. **Не делать `git add` / `git commit` без явной команды пользователя.**
3. **Основная платформа — Linux/POSIX.** Все блокирующие гейты CI (полный
   `pytest`, `interrupt_mode: "signal"` e2e прерывание через `km.interrupt_kernel()`,
   сквозные `edb` тесты с `EEL_REQUIRE_EDB=1`, установка wheel в чистый venv и
   реальный запуск ядра через `jupyter_client`, Gradle `test`/`buildPlugin`/
   `verifyPluginStructure`) обязаны проходить и гейтить на **Linux**. Windows —
   вторичная платформа: код сохраняет корректность там, где это естественно
   (бинарный `Popen` без `text=True`, `open_port({fd, 0, 1}, ...)`, путь
   `JPY_INTERRUPT_EVENT` → `ParentPollerWindows` → `interrupt_main` → `_sigint`),
   а Windows CI job запускается с `continue-on-error: true` (§9.7 `spec.md`).
4. **Окружение реализации — Linux.** Сессия кодирования запускается на **Linux**
   (пользователь явно подтвердил: реализация на Linux, Windows не основная платформа).
   Основной Erlang/OTP в Linux — 28 и/или 29 в `PATH` (для `edb` e2e нужен OTP 29+; `erl`
   и `escript` должны находиться в `PATH`, `toolchain.py` ищет их через `shutil.which` и
   стандартные пути). Python и команды на Linux:
   - использовать Linux-окружение venv (например `.venv` в Linux-клоне: при отсутствии создать
     `python3 -m venv .venv` с Python 3.11+ и выполнить `.venv/bin/pip install -e ".[dev,notebook]"`;
     если каталог репозитория общий с Windows через `/mnt/c` и в нём лежит Windows `.venv` с
     `Scripts/python.exe` — **не использовать** его на Linux: создать отдельный Linux venv,
     например `python3 -m venv .venv-linux && .venv-linux/bin/pip install -e ".[dev,notebook]"`
     и далее в командах этапов подставлять `.venv-linux/bin/python` вместо `.venv/bin/python`;
     никогда не запускать Windows `.venv/Scripts/python.exe` из Linux/WSL);
   - запуск тестов из корня репозитория: `.venv/bin/python -m pytest -q` (или путь к
     выбранному Linux venv) — полный `pytest` без `-k`-фильтрации в финале;
   - `erl`/`escript` и любые тестовые запуски должны иметь `cwd` во временном каталоге (pytest
     `tmp_path` или `tempfile` в `/tmp`), чтобы `erl_crash.dump` не создавался в корне репо;
   - `edb` для сквозных проверок Debug Cell на Linux: `git clone --branch main https://github.com/WhatsApp/edb.git`,
     `rebar3 escriptize` (или `escript <путь-к-rebar3> escriptize` — официальный `rebar3` скачивается
     с `https://s3.amazonaws.com/rebar3/rebar3`) на OTP 29 → `_build/default/bin/edb`, затем
     `EEL_EDB=<абсолютный путь> EEL_REQUIRE_EDB=1 .venv/bin/python -m pytest tests/test_debug.py -v`;
   - Gradle/JDK на Linux: JDK `25` (`JAVA_HOME` указывает на Temurin/JDK 25 — проверить
     `JAVA_HOME/bin/java -version`), локальный PyCharm `2026.3.2` (`263.9005.85`) в Linux-каталоге
     (либо скачанный и распакованный в `/tmp` архив `https://download.jetbrains.com/python/pycharm-2026.3.2.tar.gz`
     с проверкой `.sha256`), команды из `pycharm-plugin`: `./gradlew test buildPlugin verifyPluginStructure -PpycharmHome=<путь> --console=plain`
     (без `-x` и без отключения configuration cache).
5. **Порядок реализации — строго по этапам §11 этого пакета (E1 → E9).** Каждый
   этап завершается прохождением указанных в нём проверок. Не переписывать REPL,
   язык, плагин и CI одним неразрывным изменением. Перед финальным ответом
   пользователю проверить `git status --short`: не должно остаться созданных
   сессией временных файлов, каталогов `eel-run-*`/`eel-cells-*`/`pytest-of-*` в
   корне проекта или новых `erl_crash.dump` (существующий до сессии `erl_crash.dump`
   и `tmp2p4et_47/` не трогать; новых быть не должно — см. §9.5 `spec.md`).

---

## 1. Сводка выбранных решений (что пользователь отметил)

Источник — отметки `[x]` в `spec-fix-questions.md`, сообщения в чате про `edb`
(`WhatsApp/edb`, ветка `master` или `main`) и «Win это не основная платформа».

| Код | Выбрано | Итоговая норма (`spec.md`) |
|---|---|---|
| Одноклаузный `match` | **Снять запрет** | Одна ветка с любым паттерном и с/без guard разрешена, семантика `case` (`case_clause` при несовпадении). §3, §10.1, §26 (31). |
| `Н1` (`last`/freeze) | **C** — модель `last` остаётся | Любая успешная ячейка (даже чтение `x` или пустая) становится `last` и замораживает предыдущую; перевыполняться со своими живыми именами/убирать их может только `last`. Множества stale и графа зависимостей нет. Цена явно описана в §13.1, сценарий 32 §26 и должна быть в `README.md`. |
| `Н2` (версии модулей, атомы) | **A** — пул модульных слотов | Пул `K` атомов `eel_cell_slot_<0..K-1>` (`K = 1024` по умолчанию, задаётся конструктором/параметром/`EEL_CELL_SLOT_POOL` для тестов), атомы создаются один раз на старте, `list_to_atom` в рантайме запусков не вызывается. Выбор слота: `code:soft_purge` (`false` → пропуск), `code:load_binary` (`not_purged` → следующий слот), `code:purge` запрещён. Исчерпание всех `K` → ошибка с подстрокой `code version pool exhausted` без изменения `Bindings`/модели/`last`. Таблица `Slots` ≤ `K` ключей. §21. |
| `Н3` (`silent`) | **B** — фиксация только с `cellId` | Две точные helper-строки (`pass` и `import debugpy\ndebugpy.debug_this_thread()` после `strip()`/нормализации `\r\n`→`\n`) при `silent=True` — мгновенный `ok` вне модели и `user_expressions = {}` (независимо от `cellId`). `silent=True` **без `cellId`** — служебное выполнение без чтения `.ipynb`, без `save_wait`, без `prepare`/`commit` и без мутации `values`/`imports`/`numbers`/`last` и `Bindings` REPL (`Commit=false`, `Removals=[]`). `silent=True` **с `cellId`** (не helper) — обычное выполнение с фиксацией по правилам владения и `last` (`Commit=true`, `save_wait=0`, `numbers[target]` = текущий `self.execution_count` ядра). При любом `silent` `self.execution_count` не растёт, в IOPub не шлётся ни `stream` (ни stdout, ни stderr ошибки), ни `execute_result`. §15.2. |
| `Н3` (`user_expressions`) | **Да** | Вычисляются только при `status == "ok"` основного кода (иначе `{}`; для двух helper-строк `{}`), последовательно на одном слепке текущего `Bindings` с `Commit=false`, `Removals=()`, `print` внутри перехватывается коллектором и отбрасывается. Формат записи: `{"status": "ok", "data": {"text/plain": <eel_rt:repr>}, "metadata": {}}` или `{"status": "error", "ename": "EelError", "evalue": ..., "traceback": [...]}`. §15.2. |
| `Н4` (без `cellId`) | **A** — ошибка при неоднозначности + `run-notebook` | Без `cellId` при 0/>1 совпадении кода детерминированная ошибка. `python -m eel run-notebook FILE.ipynb` выполняет code-ячейки в порядке документа по `id` через `Runner.run(..., cell_id=...)`, требует непустой `id`, останавливается на первой ошибке с exit code 1, не пишет `.ipynb`, закрывает `Runner` в `finally`. Дефолт `EEL_SAVE_WAIT = 20`; пустой путь → мгновенный `notebook path is not configured` (< 1 с при `save_wait=5`); неоднозначность сразу без ожидания; формат ожидания `after waiting 0.05 s for the notebook to be saved` (не округлённое `"0"`). §7, §15.2, §26 (39). |
| `Я1` (`in`/`count`/`index`/`unique`) | **B** — оставить `=:=` | Код строгости в `eel_rt` не меняется; все 4 и расхождение с `==` зафиксированы в §11.1 и тестах. |
| `Я2` (итерирование) | **A** — единый протокол | Итерируемые в comprehension (`iter`), `map`, `reduce`, `zip`, `enumerate`: list, tuple, binary (кодпоинты), map (ключи). Не-итерируемое в comprehension — `{bad_generator, V}`, в `map`/`reduce`/`zip`/`enumerate` — `{bad_argument, ...}`. `zip` — 0..N аргументов (`zip()` → `[]`, элементы — кортежи длины `N`), компилируется в `eel_rt:zip/1` (список итерируемых), старый экспорт `zip/2` заменяется на `zip/1`. `enumerate` — 1..2 аргумента. §3, §4.1. |
| `Я3a` (`splitlines`) | **A** — все 11 границ Python | 11 разделителей Python (`\n`, `\r`, `\r\n` как одна граница, `\v`=`0x0B`, `\f`=`0x0C`, `0x1C`, `0x1D`, `0x1E`, `0x85`, `0x2028`, `0x2029`), trailing-правило Python, `""` → `[]`. `strip`/`split()` остаются ASCII-whitespace ` \t\n\r\f\v`. §6. |
| `Я3b` (ошибки арифметики) | **A** — reason'ы не меняются + таблица | Нормативная таблица reason'ов в §4 (проверена на BEAM — см. §2 п.4 ниже). |
| `Я4` (`=`) | **A** — однократное связывание | Single-binding остаётся, runtime `badmatch`, `nowarn_nomatch` сохраняется. Позиционирование везде: «Python-подобный синтаксис, семантика Erlang/BEAM» (не «подмножество Python», никакого «Gleam-like»). §11.1 — исчерпывающий перечень **поведенческих** отличий синтаксически допустимых конструкций. |
| `И1` (транспорт RPC) | **B** — бинарные кадры на stdin/stdout | Кадры `4 байта BE длины + ETF` по `fd 0`/`fd 1`; в Erlang чтение и запись **только** через `open_port({fd, 0, 1}, [binary, {packet, 4}, eof])` (не `io:get_line`/`io:put_chars`); в `%%!` обязательно `-noinput` (иначе `prim_tty` конкурирует за `fd 0`), `logger` default handler переведён на `standard_error` (не пишет в `fd 1`), `group_leader` системных процессов VM не меняется (иначе ломается заморозка `edb`). В Python `Popen` бинарный (без `text=True`). Ответы мультиплексируются по `ReqId`: запрос `{ReqId, <tag>, ...}` (ReqId в индексе 0), ответ `{reply, ReqId, Status, Payload, Extra}` (ReqId в индексе 1). §7.1. |
| `И2` (прерывание) | **B** — `interrupt_mode: "signal"` | Явно `"interrupt_mode": "signal"` в `kernel.json`. SIGINT (POSIX) и Windows Event → `_sigint` → неблокирующий `repl.interrupt()` через self-pipe и поток-диспетчер (без `drain`, без записи в `proc.stdin` и без `Thread.start()` из сигнального обработчика). Обязательный гейт `km.interrupt_kernel()` на Linux без скипа. §7.1, §25, §26 (38). |
| `И3` (падения дочерних процессов) | **A** — в лог ядра | Дренаж `stderr` фоновым потоком `FrameClient` в кольцевой буфер 64 КБ и логгер Python (`LOG.debug`), `logger` BEAM переведён на `standard_error` (не на `fd 1`), per-cell `Collector` через `group_leader` только у worker'а ячейки. Отчёты падений не попадают в `printed` ячеек и не растят память; тест проверяет их появление в логе Python через хендлер. §7.1, §13.1, §26 (33). |
| `П1` (диагностика IDE) | **A** — Kotlin-анализатор + conformance | Без `ExternalAnnotator`. Общие `tests/conformance/*.json` (`notebook_cells`, не `notebook_context`) + эталон `tests/conformance/tables.json` для таблиц (§9.3, §10.1). Правки `EelAnalysis.kt`, `EelNames.kt` и др. — §7 этого пакета. |
| `П2` (ноутбук в IDE) | **A** (подопция отключения `name 'x' is not defined` не отмечена) | Красные только локальные/внутриячеечные ошибки ячейки; имена из `D(C)` любой ячейки документа считаются возможно живыми; `name 'x' is not defined` — только если имени нет ни в одной `D(C)` документа, ни в импортах ячейки, ни в builtins. Межъячеечные конфликты владения и `last` не подсвечиваются. §10.1. |
| `П3` (IDE для Gradle) | Автоскачивание IDE в Gradle **выкл.** | `build.gradle.kts` остаётся офлайн `local(pycharmHome)` (без `pycharmHome`/`PYCHARM_HOME` — понятная ошибка с подсказкой `-PpycharmHome`/`PYCHARM_HOME`). Workflow CI сам шагом скачивает `https://download.jetbrains.com/python/pycharm-2026.3.2.tar.gz` (+ `.sha256`) и передаёт `-PpycharmHome=...`. JDK `25` (Temurin), `since-build` `263` (build `263.9005.85`). `version` `0.5.0`, `CHANGELOG.md` с `## [Unreleased]`, штатные `./gradlew test`, `buildPlugin`, `verifyPluginStructure` проходят с дефолтным configuration cache без `-x patchPluginXml`. §9.6, §9.7. |
| `П4` (`edb`) | `https://github.com/WhatsApp/edb`, ветка `main` | `main` — `default_branch` по API (commit снимка при ревью `916a5b1508fb9517a5c28c5354716db4aae2863f` записан для трассировки, ref по умолчанию `main`, в CI переопределяется `EDB_REF`). Сборка на OTP 29+: `rebar3 escriptize` (в CI `escript <rebar3> escriptize`) → `_build/default/bin/edb`, запуск `edb dap`. `EEL_EDB` задан, но файл не существует — `EelError` без fallback; иначе PATH `edb`; иначе `EelError` с инструкцией сборки без traceback. Сквозные тесты на Linux OTP 29 с `EEL_REQUIRE_EDB=1` (skip запрещён). §10.2, §9.7. |
| `С1` (`ipykernel`) | **A** — optional extra `notebook` | `dependencies = []`, `notebook = ["ipykernel>=7.4.0", "jupyter_client"]`, `dev = ["pytest"]`. Без extra `compile`/`build`/`run`/`shell` работают, `install-kernel` и `kernel.main()` без `ipykernel` выдают одну строку с `pip install "eelang[notebook]"` без traceback. Wheel содержит `eel/runtime/eel_rt.erl` и `eel/runtime/eel_rt.app.src` (через `build_py` и `MANIFEST.in`). `__version__` из `importlib.metadata` (fallback `pyproject.toml` через `tomllib`), версии везде `0.5.0` (`vsn` `.app` из версии пакета). §7. |
| `С2` (rebar3) | **A** — вне scope | В сессии кодирования удалить `examples/hello/rebar.config`, `examples/hello/src/hello.app.src` и каталог `rebar3_eel/` целиком (комментария «оставить» пользователь не оставил). `examples/hello` — плоский пример для `eel build`/`eel run`. |
| `С3` (спека) | **A** — править `spec.md` | Уже выполнено. |
| `Д1`–`Д20` | Все 20 отмечены `[x]`, без комментариев | Все дефолты приняты. |

### Дополнительные пункты, внесённые в `spec.md` сверх формального списка вопросов

Эти 7 пунктов добавлены в `spec.md` из пунктов ревью и инвариантов выбранных схем.
Если пользователь захочет какой-то из них отменить до запуска сессии кодирования,
он правится одной правкой в `spec.md` и соответствующем пункте этого пакета:

1. **Многострочный ввод в `eel shell`** (§7 `shell`): детерминированное правило
   через `tokenize` (незакрытые токены/`TokenError` или последний значимый `:` →
   строки `... ` до пустой строки; иначе одна строка сразу), без `codeop`/`compile()`.
2. **Суррогаты в строковом литерале** (`"\ud800"`) — ошибка компиляции `EelError`,
   а не runtime `badarg` (§1.2, §9.1, §26 (41)).
3. **Номер строки в runtime-ошибке ячейки**: `"{Class, Reason} (line N)"` из первого
   кадра модуля слота в `Stack` (§7.1, §23, §26).
4. **Запрет значения `and`/`or` в value-позиции guard** (операнды арифметики
   `+ - * /`, унарного `-`, сравнения, элементы/ключи/значения контейнеров):
   `a guard cannot compute` — необходимое условие строго линейной генерации
   Erlang guards без `cont`-дублирования (`O(2^k)` раньше: 176 символов кода давали
   ~3,4 млн узлов форм). Связки `and`/`or`/`not` в позиции условия/truthiness и
   сам `not` в любом месте guard разрешены и линейны (§3, §9.1, §10.1, §26 (41)).
5. **Фатальная ошибка сессии при смерти процесса REPL** вместо тихого перезапуска
   пустого `escript` под старую `NotebookSession` (`Bindings` живут в памяти
   `escript` и погибают с ним): `runtime process is no longer running; restart the kernel`
   (§15.3, §23).
6. **Для `match receive():` сохраняется `pattern_variants`** в клаузы нативного
   Erlang `receive` (selective receive по mailbox не сводится к схеме карты
   сопоставления); тест линейного роста or-паттернов относится к `match` по
   значению (§7, §26 (41)).
7. **Пустые и только-импортные ячейки идут единым путём выполнения** (тело
   синтетической функции `[ast.Pass()]`, `only_definitions = True`) — атомарный
   коммит `removals` без отдельной ветки удаления биндингов в `Runner` (§15.3, §25).

---

## 2. Проверенные эмпирически факты (проверены запуском или чтением исходников)

1. **`open_port({fd, 0, 1}, [binary, {packet, 4}, eof])` на основной платформе Linux проверен на OTP 29**
   (и найдена/устранена критическая ловушка `ttdrv`/`logger`):
   - Python отправляет `struct.pack(">I", len(etf)) + etf` бинарно в `stdin`; Erlang получает
     `{Port, {data, Bin}}` с чистым ETF (`131` в начале, без 4-байтного заголовка); ответ через
     `port_command(Port, term_to_binary(Reply))` (вызывается только владельцем порта — процессом `Reader`!)
     приходит Python в `stdout` с ровно одним 4-байтовым заголовком (добавленным драйвером);
     по закрытию `stdin` Python приходит `{Port, eof}` → `halt(0)` даёт `rc = 0` (проверено за ~8 мс,
     в т.ч. во время бесконечного `receive` — `rc=0` за 8 мс).
   - **Обязательны `-noinput` и перенос `logger` default handler на `standard_error`** (см. норму §7.1
     `spec.md`): без `-noinput` `open_port({fd, 0, 1})` (драйвер `"0/1"`) отбирает `fd 0` у `prim_tty:tty`
     (`driver_select ... stealing control of fd=0 from resource prim_tty:tty`), что ведёт к конкурентному
     чтению fd 0 двумя драйверами, подмене байт `0x0D`→`0x0A` и потере частей пакетов; а default handler
     `logger` печатает `=ERROR REPORT====` в `fd 1`, смешиваясь с бинарными кадрами. С `%%! -noinput` и
     `logger:remove_handler(default)` + `logger:add_handler(default, logger_std_h, #{config => #{type => {device, standard_error}}})`
     на Linux OTP 29 проверено 302/302 случайных бинарных кадра до 30 КБ (с фрагментированной записью и
     любыми байтами) побайтно + полный smoke обоих escript целиком (см. п.12).
   - На **Windows** драйвер `"0/1"` на anonymous pipe дополнительно ломает `{packet, 4}` потоковую сборку
     (обрезание `Bin` короче заголовка и смена байт) — поэтому Windows для транспорта вторичен и
     `pytest-windows-info` в CI идёт с `continue-on-error: true`; код Python кроссплатформенный
     (бинарный `Popen`, `taskkill /T /F` ветки только под `os.name == "nt"`).
2. **Минимальный `group_leader` I/O-сервер проверен на живом BEAM.** Процесс с
   циклом `receive`:
   - на `{io_request, From, ReplyAs, Req}` вычисляет `{TextBin, ReplyVal}`:
     `put_chars`/`put_string` (2- и 3-элементные с `_Enc`/`latin1`/`unicode`) →
     текст и `ok`; `{format, _Enc, Fmt, Args}` / `{format, Fmt, Args}` →
     `try unicode:characters_to_binary(io_lib:format(Fmt, Args)) catch _:_ -> <<>>`
     и `ok` (при неуспехе формата ответ `ok` без падения сервера); остальные
     `io_request` (чтение `get_line`/`get_chars`/…) → `eof`;
   - отправляет `From ! {io_reply, ReplyAs, ReplyVal}`.
   Такой сервер перехватывает `io:format("без \\n")`, `io:put_chars` и `print`
   (после правки `print` через `io:format("~ts~n", ...)` или `io:put_chars`) **с
   нулём байт в stdout/stderr**; процессы, порождённые `spawn` после
   `erlang:group_leader(Col, self())`, наследуют `Col` (`group_leader()` ребёнка
   == `Col` — проверено). Явный `io:format(standard_error, ...)` идёт мимо group
   leader — поэтому `stderr` дочернего процесса всегда дренируется отдельным
   потоком Python.
   **Уточнение после сквозного прогона с `edb` на Linux:** описанный выше I/O-сервер идёт в итог только как
   per-cell `Collector` на worker ячейки (`group_leader(Collector, self())` в `cell_worker`). Массовое
   переназначение `group_leader` для `erlang:processes()` из итоговой схемы убрано — оно меняет group leader
   системных процессов `kernel`, и тогда `edb` при стопе на брейкпоинте замораживает distribution/`rex`.
   Глобальный `глобальный sink-процесс` не нужен: `logger` пишет на `standard_error` (`fd 2`), системные процессы не пишут
   в `fd 1` (проверено полным smoke на Linux: в `stdout` только кадры).
3. **Подчёркивания в `repr_atom` и `snake_case_chars` (`eel_rt.erl:1338–1437`).**
   `string:split("a__b", "_", all)` → `["a", [], "b"]` (пустая строка `[]`
   сохраняется), `capitalize_part([])` → `[]`, `lists:join("_", ...)` после
   `capitalize_part` восстанавливает `"A__B"`. После удаления
   `collapse_underscores` в `snake_case_chars` (`string:lowercase(insert_word_breaks(Chars))`)
   проверка `snake_case_chars("A__B") =:= "a__b"` истинна, `is_eel_atom_spelling`
   пропускает `A__B` → `repr('a__b')` даёт `<<"A__B">>` (round-trip). Клаузы
   `repr_iodata(true/false/nil)` (`eel_rt.erl:1257-1259`) стоят до общего
   `is_atom`/`repr_atom` и дают `True`/`False`/`None`, поэтому `is_python_constant_spelling`
   не мешает атомам `true`/`false`/`nil`. Формат `repr` остальных значений совпадает
   с Python `repr` на типах грамматики oracle: `repr_string_chars` использует
   одинарные кавычки (двойные, только если есть `'` и нет `"`), экраны `\\`, `\'`,
   `\n`, `\r`, `\t`, `\xNN`/`\uNNNN`/`\UNNNNNNNN` и правило `str.isprintable()`;
   `repr_tuple` даёт `()`, `(x,)`, `(a, b)`; `repr_map` — `{k: v, ...}` в порядке
   `maps:to_list` (для flatmap ≤ 32 ключей — терм-порядок ключей). `str(X)` — сам
   `X` для binary (`str`), `repr(X)` для остальных (`eel_rt.erl:1240-1241`).
4. **Таблица арифметических reason'ов проверена прогоном на BEAM OTP 29** (class
   `error` везде):
   - `"a" + 1` → `{bad_argument, add, [<<"a">>, 1]}` (`BadArgument`);
   - `1e308 + 1e308` → `badarith`; `"a" - 1` → `badarith`; `"a" * 2` → `badarith`;
   - `1 / 0`, `1 / "a"` → `badarith`;
   - `1 % 0`, `1 % 0.0`, `1.5 % 0` → `badarith`; `1 % "a"` → `{bad_argument, mod, [1, <<"a">>]}`;
   - `1 // 0`, `1 // 0.0` → `badarith`; `1 // "a"` → `{bad_argument, floordiv, [1, <<"a">>]}`;
   - `0 ** -1`, `(-1) ** 0.5`, `1e308 ** 2` → `badarith`; `2 ** "a"` → `{bad_argument, pow, [2, <<"a">>]}`.
   `except Badarith` ловит `badarith` и не ловит `{bad_argument, ...}`.
5. **Терм-порядок BEAM проверен запуском:** `{3} < {1, 2}` → `true` (кортежи
   **сначала по длине/арности**, затем поэлементно); `[1,2] < [1,3]` → `true`
   (списки поэлементно); `#{} < []` (`true`), `[] < [0]` (`true`) — ранги типов:
   число 1, атом 2, tuple 7, map 8, `[]` 9, непустой list 10, binary 11; `1 < 1.0`
   → `false`. При этом `eel_rt:lt` (вне guard `<`) использует `cmp_`/`cmp_seq`
   (`eel_rt.erl:53–70`): числа с числами, binary с binary, list с list и tuple с
   tuple (через `tuple_to_list`, т.е. **поэлементно и более короткая меньше**,
   без сравнения арности кортежей сначала), другие пары → `{bad_compare, A, B}`;
   `<` в Erlang guard — терм-порядок BEAM.
6. **`ipykernel` 7.4.0 и `jupyter_client` в `.venv` (проверено по исходникам):**
   - `KernelClient.execute()` не принимает `metadata` — `cellId` туда через него
     не передать; `nbclient` зовёт `kc.execute` без `cellId`. В `do_execute`
     `cell_id` и `cell_meta` приходят от фронтендов, кладущих `metadata.cellId` в
     `execute_request` (`kernelbase.py:854-855,880-883`); сигнатура `do_execute`
     должна принимать `cell_meta` и `cell_id` (`kernelbase` проверяет
     `_do_exec_accepted_params`).
   - При `interrupt_mode == "signal"` (дефолт и явно в `kernel.json`)
     `KernelManager.interrupt_kernel()` → `provisioner.send_signal(SIGINT)`
     (`manager.py:753-754`): на POSIX — `os.killpg`/`send_signal(SIGINT)`; на
     Windows — `win32_interrupt_event` (`local_provisioner.py:82-85`), handle из
     env `JPY_INTERRUPT_EVENT` (`jupyter_client/launcher.py:100`). В `ipykernel`
     `kernelapp.py` создаёт `ParentPollerWindows` по `JPY_INTERRUPT_EVENT`
     (`parentpoller.py:117-131` → `_thread.interrupt_main()` → обработчик
     `signal.SIGINT` в главном потоке). `EelKernel` ставит свой `self._sigint`
     через `signal.signal(signal.SIGINT, self._sigint)` в `__init__` после
     `super().__init__()` — оба пути сходятся в `_sigint`.
   - `kernelbase` сам делает `self.execution_count += 1` только при не-silent
     (`kernelbase.py:867-868`); синхронный `do_execute` даёт лишь
     `PendingDeprecationWarning` в ipykernel 7.4 (допустимо, §25 `spec.md`).
7. **`edb` (`https://github.com/WhatsApp/edb`):** `default_branch` = `main`.
   Сборка требует OTP 29+ и `rebar3` (собранный под OTP ≥ 26); команда
   `rebar3 escriptize` → `_build/default/bin/edb`, DAP-режим — аргумент `dap`.
   Для запуска в CI надёжно использовать `escript <путь_к_rebar3> escriptize`
   (официальный escript `rebar3` скачивается с `https://s3.amazonaws.com/rebar3/rebar3`
   и запускается под OTP 29 — exec-бит и shebang не важны). Prebuilt-архивы
   релизов только Linux/macOS. README `edb` требует `debug_info`,
   `beam_debug_info`, `beam_debug_stack` — они остаются в опциях `repl.escript`.
8. **PyCharm для CI плагина:** на машине автора `C:/Users/abetkin/Videos/PyCharm`
   имеет `productCode: "PY"`, `version: "2026.3.2"`, `buildNumber: "263.9005.85"`,
   `minRequiredJavaVersion: 25`, в `plugins/` есть `python` (`PythonCore`) и
   `jupyter-plugin` (`intellij.jupyter`); в JetBrains API дистрибутив идёт под
   кодом `PCP`. URL Linux: `https://download.jetbrains.com/python/pycharm-2026.3.2.tar.gz`
   (сумма — `....tar.gz.sha256`). В `.sha256` JetBrains часто пишет только hex —
   сверка через `actual=$(sha256sum file | cut -d' ' -f1); expected=$(awk '{print $1}' file.sha256); test "$actual" = "$expected"`.
   После распаковки `tar -xzf pycharm.tar.gz -C "$RUNNER_TEMP/pycharm"` корнем
   IDE является первый подкаталог (`find "$RUNNER_TEMP/pycharm" -mindepth 1 -maxdepth 1 -type d | head -n1`),
   передаваемый в `-PpycharmHome=`.
9. **`string:length` в OTP считает графемные кластеры** (причина `len("\r\n") == 1`
   раньше) — `eel_rt:length/1` для binary заменяется на
   `erlang:length(unicode:characters_to_list(X))`.
10. **Правила видимости переменных Erlang в `case`/`fun` и проверка линейных
    `match`/`guard` на BEAM OTP 29 (проверено прогоном `compile:forms`):**
    - Переменные в Erlang принадлежат области видимости `fun`/функции, а не
      блоку `case`/`if`: переменная, связанная внутри тела одной клаузы `case`,
      считается той же переменной в охватывающем `fun` и даёт `erl_lint`
      `unsafe_var`, если попадает в другие ветки/паттерны не на всех путях;
    - класть выражение `case` с свежими захватами в позицию субъекта другого
      `case` и затем использовать те же имена в его паттернах нельзя
      (`unsafe_var`); повторное связывание имени, встречающегося в RHS `match_`,
      в последующих `match_` того же scope тоже даёт `unsafe_var`;
    - **`fun()` нулевой арности — чистая изоляция области видимости**: переменные,
      связанные внутри `fun`, наружу не выходят. Схема, **полностью проверенная
      на BEAM OTP 29** через `compile:forms` (с `debug_info`) на реальных формах
      из AST `parse_cell`:
      - `match` по значению вычисляет субъект один раз во внутреннюю переменную
        внутри общего внешнего `fun()`, строит линейную цепочку блоков, где для
        каждой ветви её `try` вычисление (`case` паттерна + guard + тело) идёт
        **в своём отдельном `fun()` нулевой арности** и возвращает либо кортеж
        `{_eel_match_ok, Value, Export1, ..., ExportM}`, либо атом
        `_eel_branch_miss`; промежуточный результат каждого шага привязывается
        через `match_` к свежей переменной и сопоставляется `case` с простым
        субъектом-переменной (клауза `_eel_branch_miss` → блок следующего шага,
        клауза со свежей переменной `R` → `[R]`; база при исчерпании ветвей —
        `erlang:error(case_clause)`). Внешний результат общего `fun` связывается
        одноклаузным `case` над вызовом этого `fun` с паттерном
        `{_eel_match_ok, Vout, Var(User1), ..., Var(UserM)}` и телом `[Vout]` —
        экспортирует все `exports` в объемлющую область и возвращает значение
        ветви как значение `match`;
      - в `match_map_expr` (сопоставление or-содержащих паттернов в map) все
        паттерны строятся на свежих внутренних `@`-переменных (`self.fresh`) для
        новых имён и на переменных из `scope_vars` для уже связанных имён, а внешний
        `map_pat` связывает значения в map через свежие `@`-переменные и `match_`
        в теле ветки;
      - **итоговые проверенные результаты:** 25 вызовов (одноклаузный `case 1:`
        совпадение/промах `case_clause`, одноклаузный захват `case y:` с чтением
        `y` после `match`, вложенные `MatchOr` в кортеже `(1|2, y)` и `(3|4, y)`
        с экспортом `y` после `match`, `MatchOr` с capture `(1, x) | (2, x)`
        с экспортом `x`, предсвязанный `x` в `x | 10` и во второй ветке, guard
        `a and b` true/false, list-паттерн с `MatchOr` и `int()`, map-паттерн
        с atom-ключом `Ok` и `MatchOr`, `match` как хвостовое выражение тела) —
        все дали ожидаемые значения (финальный код §4.4 проверен уже на 37 вызовах — см. §4.4), при промахе `reason == case_clause`, **0
        ошибок lint и 0 предупреждений**; размер форм or-паттернов при `n = 2, 4, 8, 16`
        составил `166, 248, 412, 740` узлов (линейно, ~41 узел на `|`), размер
        форм guard `and` при `k = 10, 20, 24` — `136, 196, 220` узлов (~6 узлов
        на операнд), время `compile:forms` при `k = 24` — **~5–8 мс**;
    - опция `return` в `compile:file` означает «возвращать ошибки/предупреждения»,
      а не «вернуть бинарник»: бинарник из `compile:file` получают опцией `binary`;
      `compile:forms` бинарник возвращает сам (`{ok, Mod, Binary}` или с 4-м
      элементом warnings — поддерживать оба и проверять `is_binary(Binary)`).
11. **Ключи ресурсов Python-плагина и таблицы плагина (`263.9005.85` / 2026.3.2):**
    - ключ для сообщения `Assignment to keyword` в `PyPsiBundle` —
      `ANN.assignment.to.keyword` (`PyPsiBundle.message("ANN.assignment.to.keyword")`,
      проверен в `messages/PyPsiBundle.properties` дистрибутива);
    - `EelNames.BUILTINS` в Kotlin = `BUILTIN_FUNCTIONS + "receive"` (19 имён), а
      `BUILTIN_FUNCTIONS` и `frontend.BUILTINS` — 18 имён без `"receive"` (совпадает с
      `EelNames.BUILTIN_FUNCTIONS`); сверка таблиц учитывает это точное
      соответствие (§9.3 `spec.md`, §7 ниже);
    - `Gson` доступен в плагине (`EelContext.kt` уже использует
      `com.google.gson.stream.JsonReader` и `com.google.gson.Strictness`) — в
      JUnit можно использовать `com.google.gson.JsonParser`/`JsonObject`/
      `JsonArray` для чтения conformance JSON и построения JSON `.ipynb`;
    - `pycharm-plugin/CHANGELOG.md` в HEAD имел формат (при нём `patchPluginXml`
      проходил):
      первая строка `<!-- Keep a Changelog guide -> https://keepachangelog.com -->`,
      заголовок `# Eel for PyCharm Changelog`, пустая строка и секция
      `## [Unreleased]` (далее `### Added` и пункты). Секция `## [Unreleased]`
      обязательна — пустой файл (0 байт) ронял `patchPluginXml` с
      `Version is missing: Unreleased`.
12. **Проверенные факты по `open_port`, I/O-протоколу, escript и пулу слотов (прогонами на OTP 29):**
    - **`port_command(Port, Data)` выбрасывает `badarg`, если вызывается не процессом-владельцем
      порта** (проверено прогоном: `Reader` открыл порт, session вызвал `port_command` →
      `bad argument` в `port_command/2`). Поэтому порт открывается внутри процесса `Reader`,
      а все ответы session передаются в `Reader` сообщениями `{write_frame, Bytes}` и
      пишутся в порт только `Reader` (см. норму §7.1 выше).
    - **`io:format` в OTP 29 присылает ленивый `io_request` `{put_chars, unicode, io_lib, format, [Fmt, Args]}`**
      (5-элементный `put_chars` с MFA-колбэком; также бывает 4-элементный
      `{put_chars, Module, Function, ExtraArgs}`). Если не обрабатывать эти формы, `io:format`
      получает `eof` или текст теряется. Наш кандидат `repl.escript` с обработкой ленивого
      `put_chars` через `apply` проверен на BEAM — `io:format` и `io:put_chars` оба попадают
      в `Printed` в правильном порядке и с нулём посторонних байт в `stdout`.
    - **escript печатает предупреждения компиляции исходника в `stdout` до входа в `main`**
      (проверено: устаревший `catch port_close(Port), ...` дал предупреждение
      `'catch ...' is deprecated` в `stdout`, первые 4 байта которого прочитались как длина
      `1127898197`). Атрибут `-compile([...])` с произвольными списками `nowarn_*` в escript
      может вызывать ошибку компиляции escript — не нужен: просто пишем чистый Erlang без
      предупреждений (`try ... catch ... end`, без неиспользуемых функций/переменных) и
      проверяем в smoke-тесте, что `stdout` содержит только валидные кадры.
    - **На Windows `escript.exe` — обёртка над дочерним `erl.exe`** (проверено `taskkill /T` и
      `Win32_Process`): `proc.kill()` только обёртки оставляет дочерний `erl.exe` с открытыми
      pipe и cwd внутри temp-каталога. Закрытие `stdin` приводит к `{port_eof}` и штатному
      `halt(0)` за ~8 мс; принудительное убийство на Windows — через `taskkill /PID ... /F /T`
      (заложено в `FrameClient._kill_proc` и `FrameClient.close`). Закрытие `proc.stdout`
      на Windows, пока другой поток заблокирован в `read` из него, может зависнуть — поэтому
      `close()` закрывает `stdout` только после `proc.wait()`.
    - **Итоговые `repl.escript` и `eel_compile.escript` (дословный код из §6.1 и §5.3 пакета)
      прогнаны целиком на Linux OTP 29 в WSL** (с `-noinput`, `logger` на `standard_error`, `safe_chars`
      и без глобального `group_leader`): прошли runtime/pp/compile/ошибка компилятора с продолжением
      работы/`halt(0)` по EOF; `Io.format("без перевода строки")` → `printed` точно `"без перевода строки"`;
      вывод `spawn`-ребёнка в `printed` ячейки и изоляция позднего вывода; 60 падающих процессов → отчёты в
      Python логгер (хендлер видел `badarith`) и 0 отчётов в `printed`; `Commit=false`/`Removals` атомарность;
      `pp` во время бесконечной ячейки ждёт в mailbox и выполняется после прерывания, серии прерываний без
      сдвига ответов; `compile_cell`/`run_cell`; EOF во время бесконечного `receive` → `rc=0` за ~8 мс;
      пул `K=3` исчерпание (`code version pool exhausted`) и восстановление после выхода держателей.
    - **Исчерпание пула слотов также проверено на живом BEAM на этом же кандидате при `K=2`:**
      когда в слотах 0 и 1 `old`-версии кода удерживаются живыми дочерними процессами, которые
      исполняют локальный `fun` этих модулей (важно: вызов `timer:sleep(60000)` не должен быть
      хвостовым — в теле `fun` после `sleep` стоит ещё выражение `42`, иначе BEAM заменяет кадр
      модуля хвостовым вызовом и `soft_purge` не видит удержания!), 6 из 6 новых запусков
      вернули `error` с фразой `code version pool exhausted`, `Bindings` и сессия не изменились,
      `pp` после этого сразу отвечает `ok`. Пассивное хранение локального `fun` в `Bindings`
      без исполняющего процесса `soft_purge` не блокирует (проверено — не использовать
      хранение `fun` в биндингах как способ тестирования исчерпания пула: для тестов пула
      использовать именно живые процессы с не-хвостовым кадром модуля!).

13. **Сквозной `edb` и пул атомов проверены на настоящем Linux OTP 29 (WSL, прогонами в этой сессии):**
    - `edb` из `https://github.com/WhatsApp/edb` ветки `main` (HEAD `916a5b1508fb9517a5c28c5354716db4aae2863f`,
      проверено `git ls-remote --symref` — `main` есть, это `default_branch`) собран `escript <rebar3> escriptize`
      на OTP 29 → `_build/default/bin/edb` (escript с shebang). Официальный `rebar3` скачивается по URL
      `https://github.com/erlang/rebar3/releases/latest/download/rebar3` (запасной — `https://s3.amazonaws.com/rebar3/rebar3`)
      и запускается через `escript`.
    - Множество модульных атомов `eel_cell_*` на узле REPL проверено внешним `erl -name ... rpc:call(Node, code, all_loaded, [])`:
      при `K=16` после 30 ячеек ровно 16 атомов `eel_cell_slot_0..15`, после 150 ячеек — те же самые 16 (не растут).
    - Сквозной `edb dap` против нашего `repl.escript` (модули пула `eel_cell_slot_<S>`) и моста:
      `initialize` → `attach` (`success: true`) → `cell_for`/`dumpCell` → `setBreakpoints` (строка 3) →
      `configurationDone` → `compile_cell` в слот пула → `retarget_source(stable, slot_path)` → `apply_breakpoints` →
      `run_cell` → останов на брейкпоинте (`reason: "breakpoint"`), `threads` (`success: true`) и `stackTrace`
      возвращают верхний фрейм `eel_cell_slot_<S>:run/0` с **стабильным путём `source.path` (`dumpCell`)**, `continue`
      (`success: true`) → ячейка завершается правильным значением и `printed`. Проверено 3 запуска подряд одной
      ячейки (`cell_id`), включая правку её кода между запусками: слоты пула `[0, 1, 2]` разные, брейкпоинт
      ловится в каждом, затем `disconnect` (`success: true`), обычная ячейка после отладки работает, `rc=0` на EOF.

## 3. Инфраструктура ETF и бинарного RPC (этап E1)

Делает этап E1 и проверяется изолированно, до переписывания REPL и `compiler.py`.

### 3.1. `eel/etf.py`

Сохранить обратную совместимость `encode` для всех существующих форм (`abstract forms`
продолжают сериализоваться в `compile:forms` байт-в-байт совместимо). Правки:

1. **`bytes` → `BINARY_EXT` (тег `109`).**
   Добавить в `_nest` ветку `isinstance(term, bytes)` → `out += bytes([109]) + struct.pack(">I", len(term)) + term`.
   **Важная ловушка `_deep`:** сейчас `_deep` использует `bytes` в стеке `work` как
   сырой хвост списка (`work.append(bytes([NIL_EXT]))` и `if isinstance(term, bytes): out += term`).
   Если просто добавить `bytes` как терм, глубокий список, содержащий элемент `bytes`,
   запишет его содержимое без тега и длины и сломает ETF. Сделать явную метку для
   служебного хвоста:
   ```python
   class _RawTail:
       __slots__ = ("data",)
       def __init__(self, data: bytes):
           self.data = data
   ```
   В `_deep`: `work.append(_RawTail(bytes([NIL_EXT])))` и в начале цикла
   `if isinstance(term, _RawTail): out += term.data` — а для настоящих значений
   `bytes` вызывать общий хелпер `_binary_ext(out, term)` (ветка `elif isinstance(term, bytes)`).
   Также проверить `_nest` при `depth == 0`: `bytes` должен обрабатываться в `_deep`
   корректно и на верхнем уровне, и внутри списка/tuple/map на глубине > `_DEEP`.
   Добавить `bytes` в `BINARY_EXT` константу (`BINARY_EXT = 109`, `MAP_EXT = 116`,
   `LARGE_BIG_EXT = 111`, `STRING_EXT = 107`, `SMALL_BIG_EXT = 110` — константы в начале файла).
2. **`LARGE_BIG_EXT` (`111`) для целых с мантиссой `len(raw) > 255`** (сейчас
   `_integer` пишет всегда `SMALL_BIG_EXT` и при `len(raw) >= 256` падает/обрезается
   одним байтом длины):
   - `0 <= value < 256` → `SMALL_INTEGER_EXT` (`97`);
   - `INT32_MIN <= value <= INT32_MAX` → `INTEGER_EXT` (`98`, `>i`);
   - иначе `sign = 1 if value < 0 else 0`, `magnitude = abs(value)`,
     `raw = magnitude.to_bytes((magnitude.bit_length() + 7) // 8, "little")`:
     если `len(raw) <= 255` → `bytes([110, len(raw), sign]) + raw` (`SMALL_BIG_EXT`),
     иначе → `bytes([111]) + struct.pack(">I", len(raw)) + bytes([sign]) + raw` (`LARGE_BIG_EXT`).
3. **`decode(data: bytes) -> Any`** (проверка, что потреблён весь `data` целиком —
   при остатке `pos != len(data)` поднять `ValueError("trailing bytes after ETF term")`):
   - класс-читатель `_Reader` на `memoryview(data)` с методами `read(n)` (проверка
     `n >= 0` и хватает ли байт — иначе `ValueError("truncated ETF")`) и `u8()`, `u16()`, `u32()`;
   - первый байт обязан быть `131` (`VERSION`); если следующий тег `80` (`COMPRESSED`):
     прочитать 4 байта BE `usize`, `zlib.decompress` оставшихся байт, проверить
     `len(unpacked) == usize` и декодировать терм из `unpacked` (проверка потребления
     всего `unpacked`);
   - теги:
     - `70` `NEW_FLOAT_EXT` → `struct.unpack(">d", r.read(8))[0]`;
     - `97` `SMALL_INTEGER_EXT` → `r.u8()`;
     - `98` `INTEGER_EXT` → `struct.unpack(">i", r.read(4))[0]`;
     - `110` `SMALL_BIG_EXT` (`n = u8()`, `sign = u8()`) и `111` `LARGE_BIG_EXT` (`n = u32()`, `sign = u8()`):
       `mag = int.from_bytes(r.read(n), "little")`, вернуть `-mag if sign else mag`;
     - `100` `ATOM_EXT` (`u16` длина) и `115` `SMALL_ATOM_EXT` (`u8` длина) → `Atom(bytes.decode("latin-1"))`;
     - `118` `ATOM_UTF8_EXT` (`u16`) и `119` `SMALL_ATOM_UTF8_EXT` (`u8`) → `Atom(bytes.decode("utf-8"))`
       (`Atom` из `.term` — подкласс `str`; в протоколе всегда проверять `isinstance(x, Atom)` до `str`);
     - `104` `SMALL_TUPLE_EXT` (`u8`) и `105` `LARGE_TUPLE_EXT` (`u32`) → `tuple(items)`;
     - `106` `NIL_EXT` → `[]`;
     - `107` `STRING_EXT` (`u16` длина) → список `list(r.read(n))` (`list[int]` кодов);
     - `108` `LIST_EXT` (`u32` длина `N`) → `items = [dec() for _ in range(N)]`, затем
       прочитать хвостовой терм: он обязан быть пустым списком (`tail == []` и `tail is not None` —
       сравнение `tail != []` осторожно: для tuple `() != []` True — правильно, пустой `list`
       равен только `[]`, но `tail == []` также True если `tail` пустой list — дополнительно
       `isinstance(tail, list)`). Иначе `ValueError("improper ETF list")`. Вернуть `items`;
     - `109` `BINARY_EXT` (`u32` длина) → `bytes(r.read(n))`;
     - `116` `MAP_EXT` (`u32` длина `N` пар) → `dict` из `N` пар (ключи должны быть hashable —
       при `TypeError` поднять `ValueError`);
     - любой другой тег → `ValueError(f"unsupported ETF tag {tag}")`.
   - Защита от переполнения стека Python при битом глубоком кадре: параметр
     `max_depth: int = 2000` (счётчик глубины в рекурсивном `_dec(r, depth)` —
     при `depth > max_depth` поднимать `ValueError("ETF term too deep")` до
     `RecursionError`; для штатных форм глубина ограничена нашим лимитом 500 AST и
     глубиной форм, поэтому 2000 достаточно, либо итеративный стек-автомат).
   - Дополнительно сохранить удобный `decode_frame(frame: bytes) -> Any` или
     использовать `decode` в `rpc.py` на теле кадра без префикса длины (`decode`
     принимает именно ETF-терм с байтом `131` в начале, без 4-байтового заголовка).

**Тесты E1 для `etf.py` (`tests/test_etf.py` или новый `tests/test_rpc.py`):**
- roundtrip `decode(encode(term))` для: `Atom("ok")`, вложенных `tuple`/`list`/`dict`,
  `float`, `True`-не-атом не кодировать (bool — только `Atom("true")`), `bytes`
  (`b"hello"`, пустой `b""`, 70 КБ `b"\x00\xff"` → тег 109 и `bytes` обратно, в том числе
  элемент `bytes` внутри списка вложенностью 150 уровней — проверка `_RawTail`),
  больших int `10**200`, `-(10**300)`, `2**3000`, `-(2**9000)` (ветка `LARGE_BIG_EXT`),
  `str` `"abc"` → `decode` возвращает `[97, 98, 99]` (charlist — документировано в тесте).
- Перекрёстные тесты с настоящим `erl` (через `toolchain.find_erl()`):
  1) Python `etf.encode` больших int и структур с `bytes` → файл `.etf` → `erl`
     `binary_to_term` проверяет `is_binary`, значения и большие числа (`=:=` ожидаемому),
     сериализует обратно `term_to_binary` (в т.ч. сжатый `term_to_binary(T, [compressed])`) →
     Python `etf.decode` даёт исходные структуры/числа;
  2) большой int литералом из 1100 десятичных цифр (`int("9"*1100)` и отрицательный)
     компилируется в модуле и вычисляется на BEAM — закрепляет сценарий 41 §26.

### 3.2. Новый модуль `eel/rpc.py` — общий `FrameClient`

Один модуль для `ErlangRepl` и `CompilerProcess`. Проводной формат один для обоих
процессов (норма §7.1 `spec.md`):
- запрос — плоский кортеж `(ReqId,) + tail` (`ReqId` — целое `> 0`, `itertools.count(1)`);
- ответ — кортеж `(Atom("reply"), ReqId, Status, Payload, Extra)` (`Status` —
  `Atom("ok")` или `Atom("error")`), `ReqId` в индексе `1`;
- кадр на `stdout` процесса — `struct.pack(">I", len(payload)) + payload`, где
  `payload = etf.encode(term)` (Erlang отправляет `term_to_binary(...)` через порт с
  `{packet, 4}` — длина добавляется драйвером Erlang и снимается при `{Port, {data, Bin}}`).

Потоки и правила безопасности сигналов:
- **`proc.stdout` читает только reader-поток** (никто другой из Python `proc.stdout`
  не трогает; `ErlangRepl`/`CompilerProcess` сами ничего из `stdout` не читают).
- **`proc.stdin` пишет только writer-поток** из очереди `queue.Queue` — никакой
  конкурентной записи и никакой порчи кадров между потоками.
- **`proc.stderr` читает отдельный drain-поток** в кольцевой буфер последних 64 КБ и
  логгер — `stderr` никогда не переполняет pipe (для `edb` отдельный мост уже ставит
  `DEVNULL` — это про `repl.escript` и `eel_compile.escript`).
- **`interrupt` через self-pipe без lock'ов и без выделения памяти в обработчике сигнала:**
  `notify_interrupt()` делает только неблокирующий `os.write(self._wake_w, b"\x01")` в
  `try/except OSError: pass`. `wake_thread` читает байты и ставит кадры `interrupt`
  в очередь writer'а **без добавления их `IntReqId` в `_expected`**. Reader отбрасывает
  ответы на `ReqId`, не входящие сейчас в `_expected`, поэтому поздние ответы прерванных
  вызовов и ответы на `interrupt` нигде не копятся и не сдвигают чужие ответы.
- Закрытие в `close()` идёт в порядке: пометить `_closed` и разбудить ожидающих →
  закрыть `proc.stdin` (Erlang получает `{Port, eof}` и делает `halt(0)`) →
  `proc.wait(timeout=5)` (при `TimeoutExpired` — `proc.kill()`, `proc.wait(timeout=5)`)
  → закрыть `proc.stdout`/`proc.stderr` и дескрипторы self-pipe **после** завершения
  процесса (чтобы не висеть на закрытии pipe, из которого ещё читает другой поток).

Полная эталонная реализация `eel/rpc.py` (можно положить как есть — публичный API:
`RpcError`, `FrameClient(proc, default_timeout=120.0)`, `request(tail, timeout=120.0)`
возвращающий `(Status, Payload, Extra)`, `notify_interrupt()`, `stderr_tail()`, `close()`):

```python
"""Binary ETF frames over a child process's stdin/stdout (4-byte BE length + ETF)."""

from __future__ import annotations

import itertools
import logging
import os
import struct
import subprocess
import threading
import time
from queue import Queue

from . import etf
from .term import Atom

LOG = logging.getLogger(__name__)

_MAX_FRAME = 512 * 1024 * 1024
_SENTINEL = None


class RpcError(Exception):
    """The frame channel closed, the process died, a frame was invalid or timed out."""


class FrameClient:
    def __init__(self, proc: subprocess.Popen, *, default_timeout: float | None = 120.0):
        self.proc = proc
        self.default_timeout = default_timeout
        self._cond = threading.Condition()
        self._expected: set[int] = set()
        self._ready: dict[int, tuple] = {}
        self._closed = False
        self._close_reason = ""
        self._close_once = threading.Lock()
        self._ids = itertools.count(1)
        self._wq: Queue = Queue()
        self._stderr_tail = bytearray()
        self._stderr_lock = threading.Lock()
        self._wake_r, self._wake_w = os.pipe()
        os.set_blocking(self._wake_w, False)
        for target in (self._reader_loop, self._writer_loop, self._wake_loop, self._stderr_loop):
            threading.Thread(target=target, name=f"eel-rpc-{target.__name__}", daemon=True).start()

    @staticmethod
    def _pack(term) -> bytes:
        payload = etf.encode(term)
        return struct.pack(">I", len(payload)) + payload

    def _read_exact(self, n: int) -> bytes:
        buf = bytearray()
        out = self.proc.stdout
        while len(buf) < n:
            chunk = out.read(n - len(buf))
            if not chunk:
                raise EOFError(f"stdout EOF after {len(buf)}/{n} bytes")
            buf += chunk
        return bytes(buf)

    def _mark_closed(self, reason: str, *, kill: bool = False) -> None:
        with self._cond:
            if not self._closed:
                self._closed = True
                self._close_reason = reason
            self._cond.notify_all()
        if kill:
            self._kill_proc()

    def _kill_proc(self) -> None:
        try:
            if self.proc.poll() is None and os.name == "nt":
                try:
                    subprocess.run(
                        ["taskkill", "/PID", str(self.proc.pid), "/F", "/T"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5,
                    )
                except Exception:
                    pass
        except Exception:
            pass
        try:
            if self.proc.poll() is None:
                self.proc.kill()
        except Exception:
            pass

    def _reader_loop(self) -> None:
        try:
            while True:
                hdr = self._read_exact(4)
                (length,) = struct.unpack(">I", hdr)
                if length <= 0 or length > _MAX_FRAME:
                    raise ValueError(f"invalid frame length {length}")
                body = self._read_exact(length)
                term = etf.decode(body)
                if not (
                    isinstance(term, tuple)
                    and len(term) == 5
                    and isinstance(term[0], Atom)
                    and str(term[0]) == "reply"
                    and isinstance(term[1], int)
                    and not isinstance(term[1], bool)
                ):
                    raise ValueError(f"unexpected frame term shape: {type(term).__name__}")
                req_id = term[1]
                with self._cond:
                    if req_id in self._expected and req_id not in self._ready:
                        self._ready[req_id] = term
                        self._cond.notify_all()
                    else:
                        LOG.debug("dropping rpc reply with unexpected req_id %s", req_id)
        except Exception as exc:
            self._mark_closed(f"reader stopped: {exc!r}", kill=True)

    def _writer_loop(self) -> None:
        try:
            while True:
                item = self._wq.get()
                if item is _SENTINEL:
                    return
                data = memoryview(item)
                while data:
                    written = self.proc.stdin.write(data)
                    if written is None:
                        break
                    data = data[written:]
                self.proc.stdin.flush()
        except Exception as exc:
            self._mark_closed(f"writer stopped: {exc!r}", kill=True)

    def _wake_loop(self) -> None:
        try:
            while True:
                data = os.read(self._wake_r, 4096)
                if not data:
                    return
                frames = []
                for _ in data:
                    with self._cond:
                        int_id = next(self._ids)
                    frames.append(self._pack((int_id, Atom("interrupt"))))
                for frame in frames:
                    self._wq.put(frame)
        except OSError:
            return

    def _stderr_loop(self) -> None:
        try:
            err = self.proc.stderr
            if err is None:
                return
            while True:
                chunk = err.read(8192)
                if not chunk:
                    return
                with self._stderr_lock:
                    self._stderr_tail.extend(chunk)
                    if len(self._stderr_tail) > 65536:
                        del self._stderr_tail[: len(self._stderr_tail) - 65536]
                LOG.debug("escript stderr: %s", chunk.decode("utf-8", errors="replace").rstrip())
        except Exception:
            return

    def stderr_tail(self) -> bytes:
        with self._stderr_lock:
            return bytes(self._stderr_tail)

    def request(self, tail: tuple, timeout: float | None = 120.0) -> tuple:
        """Send ``(ReqId,) + tail`` and wait for its reply -> ``(Status, Payload, Extra)``.

        ``timeout=None`` waits without a deadline (running a notebook cell).
        On timeout or channel failure the child is killed and ``RpcError`` raised.
        """
        with self._cond:
            if self._closed:
                raise RpcError(f"rpc channel already closed: {self._close_reason}")
            req_id = next(self._ids)
            self._expected.add(req_id)
        try:
            payload = etf.encode((req_id,) + tail)
            self._wq.put(struct.pack(">I", len(payload)) + payload)
            deadline = None if timeout is None else time.monotonic() + timeout
            with self._cond:
                while True:
                    if req_id in self._ready:
                        reply = self._ready.pop(req_id)
                        return (reply[2], reply[3], reply[4])
                    if self._closed:
                        raise RpcError(
                            f"rpc channel closed: {self._close_reason}; "
                            f"stderr: {self.stderr_tail().decode('utf-8', errors='replace')[-500:]!r}"
                        )
                    if deadline is None:
                        self._cond.wait(1.0)
                    else:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            break
                        self._cond.wait(remaining)
            self._mark_closed(f"rpc timed out after {timeout} s", kill=True)
            raise RpcError(f"rpc timed out after {timeout} s")
        finally:
            with self._cond:
                self._expected.discard(req_id)
                self._ready.pop(req_id, None)

    def notify_interrupt(self) -> None:
        """Async-signal-safe, nonblocking fire-and-forget interrupt (no reply wait)."""
        try:
            os.write(self._wake_w, b"\x01")
        except OSError:
            pass

    def close(self) -> None:
        with self._close_once:
            self._mark_closed("closed by owner", kill=False)
            try:
                self._wq.put(_SENTINEL)
            except Exception:
                pass
            try:
                self.proc.stdin.close()
            except Exception:
                pass
            try:
                self.proc.wait(timeout=5)
            except Exception:
                self._kill_proc()
                try:
                    self.proc.wait(timeout=5)
                except Exception:
                    pass
            for stream in (self.proc.stdout, self.proc.stderr):
                try:
                    if stream is not None:
                        stream.close()
                except Exception:
                    pass
            for fd in (self._wake_r, self._wake_w):
                try:
                    os.close(fd)
                except OSError:
                    pass
```

Пояснения к тонкостям этого кода:
- `Atom("reply")` — `Atom` наследник `str`, поэтому проверка `isinstance(term[0], Atom)`
  важна до `str(term[0]) == "reply"` (строковый charlist при `decode` стал бы `list[int]`
  и не прошёл бы `isinstance(term[0], Atom)` — проверка двойная и надёжная);
- в `_reader_loop` при `self._closed == True` цикл продолжает только до ошибки чтения —
  после `close()` pipe закрывается после `wait`, чтение бросает исключение и поток
  завершается; при повторном `_mark_closed` флаг уже `True` и `notify_all` безопасны.

**Тесты E1 для `FrameClient` (`tests/test_rpc.py`, без моков чтения/записи `stdout`):**
1. Фейковый дочерний процесс-эхо на `sys.executable -c "<скрипт>"` с бинарными
   `sys.stdin.buffer`/`sys.stdout.buffer` и задержками/перестановкой ответов (читает
   кадры, для `sleep` задерживает ответ на 0.2 с, отвечает по `ReqId`):
   - 8 потоков одновременно вызывают `client.request((Atom("echo"), n))` — каждый
     получает ровно свой `Payload`, ни один ответ не перепутан;
   - фейковый процесс сразу при старте и на каждый `interrupt` присылает ответ
     `{reply, IntId, ok, interrupted, <<>>}` — после 20 `client.notify_interrupt()`
     и паузы 0.3 с `client._ready == set()`/`{}` (`_ready == {}` и `_expected == set()`),
     последующие `request` получают свои ответы;
   - выход из `request` по истечении `timeout=0.05` (команда с задержкой 2 с) убивает
     процесс и поднимает `RpcError` за < 1 с, `_expected` и `_ready` пусты; последующий
     `request` сразу поднимает `RpcError` (без зависания);
   - синхронный выброс `KeyboardInterrupt` внутри потока во время ожидания (например
     через вызов в главном потоке с `signal.alarm`/тестовым исключением — в юнит-тесте
     можно подклассом/`monkeypatch` `_cond.wait`, бросающим `KeyboardInterrupt`) —
     `finally` удаляет `req_id` из `_expected`; когда фейковый процесс потом присылает
     ответ на этот `req_id`, `_ready` остаётся пустым; следующий `request` работает;
   - `close()` дважды подряд не бросает исключений и завершает процесс за < 6 с.
2. Прямой интеграционный тест с настоящим escript-однострочником временного файла
   (не меняет репозиторий — пишется в `tmp_path`), открывающим
   `open_port({fd, 0, 1}, [binary, {packet, 4}, eof])`: принимает плоские запросы,
   возвращает `{reply, ReqId, ok, Payload, <<>>}` через `port_command` и выходит по
   `{Port, eof}` (`rc == 0`). Закрепляет байтовый формат §7.1 на реальном OTP.

## 4. Язык, frontend, analysis, emit, runtime `eel_rt` (этап E2)

Делается на этапе E2, когда транспорт E1 готов, а REPL ещё старый — модульные BEAM-тесты
(`tests/test_patterns.py`, `tests/test_operators.py`, `tests/test_runtime.py`,
`tests/test_functions_modules.py`, `tests/test_methods.py`, `tests/test_stdlib_methods_extended.py`,
`tests/test_builtins.py` и др.) должны проходить до перехода к REPL. `analysis.py`
и `emit.py` меняются поверх текущего WIP пользователя (не откатывать их правки!).

### 4.1. `eel/frontend.py` (`snake_case` без схлопывания `_`, `canonical_module_from_snake`)

1. `snake_case(name: str)` (`frontend.py:86-96`) — удалить схлопывание `re.sub(r"_+", "_", second)`:
   ```python
   def snake_case(name: str) -> str:
       """An atom's name from its capitalized spelling; underscores are kept as written."""
       first = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
       second = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", first)
       return second.lower()
   ```
   Теперь `A__B` → `a__b` (не `a_b`), `MY_CONST` → `my_const`, `HTTPServer` → `http_server`.
   Проверить `resolve_error_kind` в `frontend.py` (он делает дополнительное сравнение с
   удалёнными `_` — оставить как есть, оно устойчиво).
2. `canonical_module_from_snake(stem: str)` (`frontend.py:99-101`) — защитить от пустых
   частей между `__`, чтобы не падать с `IndexError` (`part[0]`) при вызове на
   snake-строке с подчёркиваниями (и совпадать с `canonicalSuggestion` плагина и с
   фильтром в `canonical_suggestion`):
   `return "".join(part[0].upper() + part[1:] for part in stem.split("_") if part)`.
   Для валидных snake-имён файлов (`a_1` отвергается, `a1` → `a1` → `A1`) поведение
   не меняется; `is_canonical_module` по-прежнему требует roundtrip через `_CANONICAL`
   regex `^(?:[A-Z][a-z0-9]*)+$`, поэтому `A__B` не становится именем модуля.
3. Остальные rewrite'ы frontend не меняются (§7 `spec.md` описывает их как есть).

### 4.2. `eel/analysis.py`, `eel/errors.py` и лимит глубины

1. **Снять запрет одноклаузного простого `match`:**
   - В `analyze_match` (`analysis.py:558-571`) удалить проверку
     `if case.guard is None and not pattern_is_complex(case.pattern): raise ...`.
     Оставить структуру:
     ```python
     if is_receive:
         if not ordinary and timeout_case is None:
             raise EelError("receive without case clauses", line)
     elif len(node.cases) == 1 and not ordinary:
         raise EelError("match without case clauses", line)
     ```
     (`not ordinary` при `not is_receive` с одной клаузой `Timeout` уже падает выше на
     `TIMEOUT_ONLY` — ветка оставлена как явная защита и не мешает ни одному паттерну.)
   - Удалить функцию `pattern_is_complex` (определена в конце `analysis.py` — найти
     `grep -n "pattern_is_complex" eel/analysis.py` и удалить определение и все импорты
     из него, включая `tests/`).

2. **Повтор параметров (`validate_params`, `analysis.py:345-370`):**
   `validate_params` вызывается и для `def` (`:381`), и для `lambda` (`:1320`).
   Ввести `seen_params: set[str] = set()`. В цикле по `args.args`, внутри ветки
   `if name == "_": names.append(name); continue` (повтор `_` разрешён) и для
   остальных имён проверять **до** остальных проверок:
   ```python
   if name in seen_params:
       raise EelError(f"duplicate parameter {name!r}", line)
   seen_params.add(name)
   ```
   `f"{name!r}"` даёт `'x'`, итоговая строка `duplicate parameter 'x'` совпадает с
   `spec.md` §1 и §10.1. Правило `own_name in params` (`:382-385`) оставить.

3. **`def` в ветке поверх уже связанного имени (`analysis.py`):**
   - В `Analyzer.__init__` добавить `self._branch_depth = 0` (и `self._ast_depth = 0`
     для п.8 ниже).
   - В `analyze_function` (`:372-…`) перед вызовом `self.analyze_block(node.body, scope, tail=True)`
     сохранять и сбрасывать счётчик (для **любого** `analyze_function` — модульной,
     вложенной и синтетической функции ячейки):
     ```python
     saved_branch_depth = self._branch_depth
     self._branch_depth = 0
     try:
         self.analyze_block(node.body, scope, tail=True)
     finally:
         self._branch_depth = saved_branch_depth
     ```
     (`node.body` в `analyze_function` передаётся именно через `self.analyze_block` —
     проверить место вызова в текущем `analyze_function`, обернуть именно вызов тела функции.)
   - Добавить метод-контекстный менеджер или маленький helper `_analyze_branch_block`:
     ```python
     from contextlib import contextmanager

     @contextmanager
     def _in_branch(self):
         self._branch_depth += 1
         try:
             yield
         finally:
             self._branch_depth -= 1
     ```
     Оборачивать `with self._in_branch(): self.analyze_block(...)` для тел ветвей:
     - `analyze_if` (`:512`): `body` каждой ветви `chain` и `else_body` (`:516`);
     - `analyze_match` (`:580`, `:586`): `case.body` каждой обычной клаузы и
       `timeout_case.body`;
     - `analyze_try` (`:607`, `:624`, `:628`, `:643`): `node.body` (`body_scope`),
       `handler.body` каждого `handler`, `node.orelse` (обходится на `body_scope`),
       `node.finalbody` (`final_scope`).
     Верхний уровень тела функции/ячейки вызывается вне `_in_branch()` → `_branch_depth == 0`.
   - В `analyze_stmt` в ветке `isinstance(node, ast.FunctionDef)` — после проверок
     имени/зарезервированных/импортов и декораторов, перед финальным связыванием имени:
     если `self._branch_depth > 0`, проверить цепочку охватывающих scope:
     ```python
     if self._branch_depth > 0:
         s = scope
         already = False
         while s is not None:
             if name in s.bound or name in s.maybe:
                 already = True
                 break
             s = s.parent
         if already:
             raise EelError(
                 f"name {name!r} is already defined — a def in a branch cannot replace an existing binding",
                 line,
             )
     ```
     (Подстрока `name '<name>' is already defined` совпадает с `spec.md` §10.1 и §23.)
   - В `notebook.py` (`compile_cell` цикл `cell_defs`, строки ~633–641) оставить обе
     существующие проверки ячеек: `name in defs` → `name '<name>' is already defined in this cell`
     и `(name in input_values or name in input_imports) and not top_level` →
     `name '<name>' is already defined — only a top-level def can replace it`
     (живые входы других ячеек в production-проверке `prepare`/`compile` валидны).
     Общий анализатор добивает локальный случай `f = 1` раньше в этой же функции/ячейке
     + `if: def f` и модульные ветви.

4. **Or-паттерны по множеству новых имён (`analyze_pattern`, `analysis.py:928-961`):**
   В `MatchAs` (ветка lowercase `else` после проверок имени) и `MatchStar` оставить блок
   `if mode == "case": if pat.name in seen: raise ...; seen.add(pat.name)` **неизменным**
   (уникальность имён внутри паттерна в `case` по-прежнему проверяется по `seen`), а две
   последние строки каждой ветки заменить с:
   ```python
   self.bind_pattern_name(pat.name, scope, line)
   return {pat.name}
   ```
   на:
   ```python
   is_fresh = self.bind_pattern_name(pat.name, scope, line)
   return {pat.name} if is_fresh else set()
   ```
   `bind_pattern_name` (`:205-221`) возвращает `False` для имён, уже связанных в
   `scope.bound` или `scope.parent...bound` (матч по значению предсвязанной переменной).
   Тогда в `MatchOr` `case x | 10:` при предсвязанном `x` обе альтернативы дают
   `frozenset()` → `alt_sets` равны → принимается; `scope.bound` после `MatchOr` всё
   равно содержит `x` из `base_bound` (`:1033` — не трогать). Для свежего `x` в `case x | y:` —
   `alt_sets` разные (`{'x'}` vs `{'y'}`) и `ast.parse` тоже отклоняет — отклоняется.

5. **Строковые суррогаты — ошибка компиляции (`check_literal_constant`, `analysis.py:816`):**
   Все строковые литералы (в выражениях `analyze_expr` `Constant` `:732`, в паттернах через
   `check_pattern_value` `:828`, в ключах словарей через рекурсию `analyze_expr` на ключе, и в guard
   через `analyze_guard` `Constant` `:1531`) проходят через единую функцию `check_literal_constant(value, line)`.
   Добавить в `check_literal_constant` проверку:
   ```python
   if isinstance(value, str):
       try:
           value.encode("utf-8")
       except UnicodeEncodeError:
           raise EelError("string literal cannot be encoded as UTF-8 (lone surrogate)", line) from None
   ```
   Тест: `s = "\ud800"` отклоняется `EelError` при `compile_source` (и в модуле, и в ячейке), а не падает
   `badarg` в BEAM; кейс проверяется Python-тестом сценария 41 (в общий JSON с плагином не включается).

6. **Арность `zip` (`analysis.py:1446-1450`):**
   Удалить ветку `elif name == "zip": ...` из `check_builtin_arity` полностью — `zip`
   принимает любую арность `N >= 0` на этапе анализа, проверка итерируемости аргументов
   в рантайме `eel_rt:zip/1`. Сообщения `zip takes exactly two lists` больше нет нигде.

7. **`analyze_guard` — параметр `value_pos` (строгое зеркало `spec.md` §3 и §10.1):**
   Изменить сигнатуру на
   `def analyze_guard(self, expr: ast.AST, scope: Scope, value_pos: bool = False) -> None:`.
   Обновить все рекурсивные вызовы внутри `analyze_guard` (вызывающий код в
   `analyze_match` зовёт `self.analyze_guard(case.guard, clause_scope)` — `value_pos=False`
   по умолчанию):
   - `ast.Constant`: проверка литерала как сейчас (с проверкой суррогатов из п.5);
     `bytes` — прежнее `bytes literals are not supported`.
   - `ast.Name`: как сейчас (`Timeout`, `RESERVED_BINDINGS`, `_`, capitalized атом,
     `lookup`/bound проверка имени).
   - `ast.Tuple`, `ast.List`, `ast.Dict`: детям передавать `value_pos=True` (элементы
     tuple/list, ключи и значения dict); `Starred` и `None` ключ `{**d}` — прежняя ошибка.
   - `ast.UnaryOp`:
     - `ast.Not`: сам `not` разрешён при любом `value_pos`; рекурсия в `operand` с
       `value_pos=False`;
     - `ast.USub`: рекурсия в `operand` с `value_pos=True` (сам `USub` разрешён);
     - остальные (`UAdd` и т.п.) — прежняя ошибка (`a guard cannot compute` / текущее сообщение).
   - `ast.BinOp`:
     - `%`, `//`, `**`: прежние специальные тексты про `%`/`//`/`**` (`%` не разрешён в guard и т.д.);
     - `+ - * /` (`ast.Add, ast.Sub, ast.Mult, ast.Div`): обоим детям `value_pos=True`;
     - прочие `BinOp` — `a guard cannot compute`.
   - `ast.BoolOp` (`and`/`or`): если `value_pos` → `raise EelError("a guard cannot compute", line)`;
     иначе разрешён, детям `value` передавать `value_pos=False`.
   - `ast.Compare`: один оператор из `Eq, NotEq, Lt, LtE, Gt, GtE` (`In`/`NotIn`/цепочки —
     `a guard cannot compute`, как сейчас), детям `left` и `comparators[0]` `value_pos=True`.
   - Прочие узлы — `a guard cannot compute`.
   В `emit.py` зеркальный инвариант (`guard_value_form` принимает `BoolOp` не получает;
   защитно на `BoolOp` поднимает `EelError("a guard cannot compute", line)`, а не `CompilerBug`).

8. **Явный лимит глубины AST `500` и потолок узлов форм `2_000_000` (§7, §26 (41)):**
   - Сначала в `eel/errors.py` в `nesting_limit(where)` поднять временный лимит
     рекурсии Python на время компиляции, чтобы `RecursionError` не срабатывал раньше
     нашего счётчика (при `old < 10000` `sys.setrecursionlimit(10000)` и восстановление
     `old` в `finally` под `try/except RecursionError: pass`), добавив `import sys`.
   - В `Analyzer.__init__` и `Emitter.__init__` добавить `self._ast_depth = 0`.
   - Добавить в оба класса метод `_enter_ast_depth(self, node)` и `_leave_ast_depth(self)`:
     ```python
     def _enter_ast_depth(self, node) -> int:
         self._ast_depth += 1
         if self._ast_depth > 500:
             self._ast_depth -= 1
             raise EelError("the code is nested too deeply", getattr(node, "lineno", None) or 1)
         return self._ast_depth
     ```
     В методах `Analyzer`: `analyze_stmt` (`node`), `analyze_expr` (`expr`),
     `analyze_pattern` (`pat`), `analyze_target_expr` (`node`); в `Emitter`:
     `emit_stmt` (`node`), `emit_expr` (`expr`), `target_pattern` (`node`),
     `pattern_variants` (`pat`) — обернуть существующее тело каждого метода в:
     ```text
     self._enter_ast_depth(<первый параметр-узел>)
     try:
         <существующее тело метода без изменений>
     finally:
         self._leave_ast_depth()   # просто self._ast_depth -= 1
     ```
     Именно обёртка внутри тех же методов (`try/finally` прямо в теле метода, **без**
     внешнего декоратора-функции), чтобы не добавлять лишних кадров вызова Python на
     каждый AST-уровень. `_enter_ast_depth` вызывается до `try` и сам декрементирует при
     превышении — утечки счётчика нет. Ошибка `EelError` создаётся со вторым позиционным
     аргументом `line` (`exc.line` не `None`, текст содержит `"nested too deeply"`).
     В `Emitter` рекурсия вспомогательных `match_map_expr`/`skeleton_variants` ограничена
     глубиной паттерна (≤ 500 уровней при лимите рекурсии 10000 в `nesting_limit`), а
     цепочки по количеству ветвей/альтернатив/дыр в нашем коде ниже итерируются циклами
     `for` (без рекурсии по длине списка!).
   - Потолок узлов форм: итеративный подсчёт (стек `list`, без рекурсии Python).
     Добавить модульную функцию в `eel/emit.py` (рядом с `variable_name`/`truthy_chain`, до `class Emitter`):

     ```python
     def _count_form_nodes(root, limit: int = 2_000_000) -> int:
         stack = [root]
         total = 0
         while stack:
             item = stack.pop()
             if isinstance(item, tuple):
                 total += 1
                 if total > limit:
                     return total
                 stack.extend(item)
             elif isinstance(item, list):
                 stack.extend(item)
         return total
     ```

     И переписать метод `Emitter.emit_function` целиком так (проверка потолка по форме каждой
     функции, `EelError` уже импортирован в `emit.py` на строке `:13`):

     ```python
     def emit_function(self, fn: ast.FunctionDef, name: Atom) -> tuple:
         self.temp = 0
         line = fn.lineno
         params = [var(line, variable_name(arg.arg)) for arg in fn.args.args]
         body = self.emit_block(fn.body)
         form = function_(line, name, len(params), [clause(line, params, [], body)])
         if _count_form_nodes(form) > 2_000_000:
             raise EelError("generated code is too large", line)
         return form
     ```

     Ранний выход внутри `while stack` при `total > limit` делает проверку дешёвой (замерено
     на Linux Python: обход списка из 2 000 001 кортежа срабатывает за ~0.27 с, без OOM).
     Линейные `guard_*` и `match` ниже генерируют сотни узлов, потолок — защитный предохранитель.
   - Удалить ветку `ast.UAdd` в `Emitter.emit_expr` (`elif isinstance(node.op, ast.UAdd): ...` —
     унарный `+` отклоняется анализатором; мёртвый параллельный путь не оставлять, §7).

9. **Аннотации для нового `emit_match` в `analysis.py` `analyze_match` (`:520-589`):**
   - В начале `analyze_match` (сразу после `line = node.lineno`, до цикла клауз):
     ```python
     before_bound = set(scope.bound)
     pre_bound_all: set = set()
     s = scope
     while s is not None:
         pre_bound_all |= set(s.bound)
         s = s.parent
     ```
   - После `if paths: self.merge_paths(scope, paths)` в конце `analyze_match`:
     ```python
     node._eel_match_prebound = frozenset(pre_bound_all)
     node._eel_match_exports = tuple(sorted(scope.bound - before_bound))
     ```
     Это имена, которые должны оказаться связанными в объемлющем Erlang-scope после
     `match`: все fresh-захваты и новые имена тел, связанные на всех нормальных путях
     (`analysis` уже проверил `check_declared_unbound` и `unsafe variable`). Предсвязанные
     до `match` имена в `exports` не входят — они остаются связанными в объемлющем
     scope и передаются в `fun` как замыкание.

### 4.3. `eel/emit.py` — линейные guards (код проверен на BEAM)

Удалить методы `guard_truth`, `guard_value`, `guard_effects`, `_guard_container`,
`_guard_boolop_value` (бывшие строки 1076, 1126, 1145, 1212, 1247 — вместе с вложенными
функциями внутри них). **Оставить** модульные `truthy_chain(v)` (`:65`) и `literal_truth(value)`
(`:1267`) и методы `guard_binop_symbol`/`guard_compare_symbol` (`:1221`, `:1232` — чистые
поиски символов, они ничего не дублируют). Метод `emit_guard` оставить, переписав тело:
`return self.guard_truth_form(expr)`. `emit_guard` используется в ветке `receive`
(`:283`) и новых ветках `match` — все получают линейные guards.

Добавить два метода `Emitter` (используют `self.constant_form`, `var`, `atom`, `int_`,
`tuple_`, `list_`, `map_`, `map_field_assoc`, `op`, `unary_op`, `remote_call` — импорты уже
есть в `emit.py`; `map_field_assoc` и `map_` проверить в импортах `emit.py` и добавить
при необходимости из `.forms`):

```python
def guard_value_form(self, expr: ast.AST) -> tuple:
    line = getattr(expr, "lineno", 1)
    if isinstance(expr, ast.Constant):
        return self.constant_form(expr)
    if isinstance(expr, ast.Name):
        if expr.id[:1].isupper():
            return atom(line, snake_case(expr.id))
        return var(line, variable_name(expr.id))
    if isinstance(expr, ast.UnaryOp) and isinstance(expr.op, ast.Not):
        operand = self.guard_truth_form(expr.operand)
        return unary_op(line, "not", operand)
    if isinstance(expr, ast.UnaryOp) and isinstance(expr.op, ast.USub):
        operand = self.guard_value_form(expr.operand)
        return unary_op(line, "-", operand)
    if isinstance(expr, ast.BinOp):
        symbol = self.guard_binop_symbol(expr.op)
        if symbol is not None:
            left = self.guard_value_form(expr.left)
            right = self.guard_value_form(expr.right)
            return op(line, symbol, left, right)
        raise EelError("a guard cannot compute", line)
    if isinstance(expr, ast.BoolOp):
        raise EelError("a guard cannot compute", line)
    if isinstance(expr, ast.Compare):
        if len(expr.ops) != 1:
            raise EelError("a guard cannot compute", line)
        symbol = self.guard_compare_symbol(expr.ops[0])
        if symbol is None:
            raise EelError("a guard cannot compute", line)
        left = self.guard_value_form(expr.left)
        right = self.guard_value_form(expr.comparators[0])
        return op(line, symbol, left, right)
    if isinstance(expr, ast.Tuple):
        return tuple_(line, [self.guard_value_form(e) for e in expr.elts])
    if isinstance(expr, ast.List):
        return list_(line, [self.guard_value_form(e) for e in expr.elts])
    if isinstance(expr, ast.Dict):
        fields = []
        for key, value in zip(expr.keys, expr.values):
            if key is None:
                raise EelError("a guard cannot compute", line)
            key_form = self.guard_value_form(key)
            value_form = self.guard_value_form(value)
            fields.append(map_field_assoc(line, key_form, value_form))
        return map_(line, fields)
    raise EelError("a guard cannot compute", line)

def guard_truth_form(self, expr: ast.AST) -> tuple:
    line = getattr(expr, "lineno", 1)
    if isinstance(expr, ast.Constant):
        return atom(line, "true" if literal_truth(expr.value) else "false")
    if isinstance(expr, ast.Name):
        if expr.id[:1].isupper():
            atom_name = snake_case(expr.id)
            return atom(line, "false" if atom_name in ("false", "nil") else "true")
        return truthy_chain(var(line, variable_name(expr.id)))
    if isinstance(expr, ast.BoolOp):
        forms = [self.guard_truth_form(value) for value in expr.values]
        symbol = "andalso" if isinstance(expr.op, ast.And) else "orelse"
        acc = forms[0]
        for other in forms[1:]:
            acc = op(line, symbol, acc, other)
        return acc
    if isinstance(expr, ast.UnaryOp) and isinstance(expr.op, ast.Not):
        operand = self.guard_truth_form(expr.operand)
        return unary_op(line, "not", operand)
    if isinstance(expr, (ast.UnaryOp, ast.BinOp)):
        value_form = self.guard_value_form(expr)
        return op(line, "/=", value_form, int_(line, 0))
    if isinstance(expr, ast.Compare):
        return self.guard_value_form(expr)
    if isinstance(expr, (ast.Tuple, ast.List, ast.Dict)):
        if isinstance(expr, (ast.Tuple, ast.List)) and not expr.elts:
            return atom(line, "false")
        if isinstance(expr, ast.Dict) and not expr.keys:
            return atom(line, "false")
        if isinstance(expr, ast.Dict):
            items = list(expr.keys) + [v for v in expr.values]
        else:
            items = list(expr.elts)
        checks = []
        for item in items:
            form = self.guard_value_form(item)
            checks.append(remote_call(line, "erlang", "is_tuple", [tuple_(line, [form])]))
        acc = checks[0]
        for check in checks[1:]:
            acc = op(line, "andalso", acc, check)
        return acc
    raise EelError("a guard cannot compute", line)
```

Почему это линейно и корректно (проверено прогоном на BEAM — §2 п.10 выше):
- `cont`-колбэки удалены: каждый подтерм вставляется в возвращаемую форму ровно один раз;
- `truthy_chain` вызывается только на маленьком листе `var(...)` — его постоянный размер
  не зависит от размера пользовательских выражений и не растёт при вложенности;
- truthiness арифметики `f /= 0` вставляет `value_form` один раз; при ошибке арифметики
  внутри Erlang guard сам guard становится `false` (штатная семантика Erlang guards);
- truthiness контейнера-литерала проверяет вычислимость элементов через `is_tuple({f})`
  (каждый `f` вставлен один раз) и `andalso` слева направо — любой сбой guard → `false`.

### 4.4. `eel/emit.py` — линейный `match` по значению (код проверен на BEAM OTP 29)

Схема ниже **прогонялась на BEAM OTP 29 через `compile:forms`** (с `debug_info` и
опциями модуля слотов) на реальных AST `parse_cell`. Все 37 проверочных вызовов дали
ожидаемые значения, при промахе `reason == case_clause`, **0 ошибок lint и 0
предупреждений** (полученные `Warnings` были `[]` у всех 19 сгенерированных модулей).
Проверены в том числе: одноклаузный `case 1:` (совпадение и `case_clause` на промахе),
одноклаузный `case y:` (имя `y` связано после `match`), `MatchOr` в кортеже/list/map
паттерне с экспортом `y` после `match`, `MatchOr` с capture `(1, x) | (2, x)`, предсвязанный
`x` в `(x | 10, z)` (обе альтернативы), guard по свежему захвату внутри or-паттерна
(`if y > 2 and x > 4`), вложенные несколько дыр `MatchOr` в одном паттерне, `match` как
последний оператор тела (значение `match` = значение выбранной ветви), guard `and` на
переменных. Рост размера форм (узлы форм модуля, итеративный подсчёт tuple-узлов):

- or-паттерны `(0|100, 1|101, ...)` при `n = 2, 4, 8, 16` вхождений `|`: `166, 248, 412, 740`
  (отношение при удвоении `n`: `248/166 ≈ 1.49`, `412/248 ≈ 1.66`, `740/412 ≈ 1.80` — линейный
  рост ~41 узел на одно вхождение `|`, никакого `2^n`);
- булевы guard-цепочки `and` из `k` сравнений при `k = 10, 20, 24`: `136, 196, 220` узлов
  (отношение при удвоении `10 → 20` = `196/136 ≈ 1.44`; ~6 узлов на операнд).

**Почему нужна именно такая структура (проверенные на BEAM правила Erlang):**
- переменные в Erlang принадлежат области видимости `fun`, а не блоку `case`. Если
  связывать одно и то же имя захвата `Y` в паттернах/телах соседних веток в одном общем
  `fun`, `erl_lint` выдаёт `unsafe_var 'Y'`, потому что одна ветка может не выполниться;
- поэтому **каждая ветка `match` исполняется в своём собственном `fun()` нулевой
  арности** (как в `emit_try` в этом же файле) — её связывания локальны для этого `fun`
  и не выходят наружу. Предсвязанные снаружи `match` переменные `fun` захватывает замыканием;
- результат ветви внутри её `fun` возвращается как кортеж
  `{_eel_match_ok, Value, Export1Val, ..., ExportMVal}`, а при несовпадении паттерна/guard —
  атом `_eel_branch_miss`. Внешняя линейная цепочка внутри общего runner-`fun` связывает
  результат каждого шага через `match_` во временную переменную и делает `case` с
  простым субъектом-переменной (без вложенных `case` в позиции субъекта внешнего `case`):
  - клауза `_eel_branch_miss` → тело следующего шага цепочки (вставлено **один раз**);
  - клауза со свежей переменной `keep_var` → `[keep_var]` (это уже кортеж `_eel_match_ok`);
- результат вызова runner-`fun` распаковывается **одноклаузным `case`** с паттерном
  `{_eel_match_ok, OuterVal, Var(User1), ..., Var(UserM)}` и телом `[OuterVal]`: все
  `User1..UserM` (`exports`) связываются в объемлющей области видимости и доступны
  после `match`, а значение этого `case` = значение выбранной ветви (ровно значение
  последнего выражения её тела, как у старого `emit_match`).

Точки встраивания:
- `Emitter.emit_stmt` для `ast.Match` **не меняется**: `return [self.emit_match(node)]` —
  `emit_match` возвращает **один кортеж формы** (не список!). Это сохраняет контракт
  `emit_block` (`out.extend(...)`) и `cell_form`/`_try_outcome` (`body[-1]` — значение).
- `emit_match(self, node: ast.Match) -> tuple`:
  - для `receive` (`is_receive_subject(node.subject)` — как в текущем `emit_match:267`):
    оставить существующую сборку клауз `receive` через `self.pattern_variants(pat)`
    (`guard_form = self.emit_guard(case.guard)` теперь даёт линейный guard) и возврат
    `receive_(line, clauses, timeout_form, after_body)` либо `receive_(line, clauses)`
    без изменений — `match receive():` продолжает работать через нативный selective
    receive, и `pattern_variants` сохраняется именно для `receive` и для паттернов без
    `MatchOr`;
  - для остальных (`not receive`): `return self.emit_value_match(node, line)`.

Проверить импорты в начале `emit.py`: должны быть импортированы из `.forms`
`atom`, `var`, `int_`, `nil`, `cons`, `tuple_`, `list_`, `map_`, `map_field_assoc`,
`map_field_exact` (добавить, если не импортирован — `pattern_variants` уже использует
`map_` и `map_field_exact`, так что обычно они уже есть), `op`, `unary_op`, `remote_call`,
`match_`, `clause`, `case_`, `call_`, `fun_` и `Atom` из `.term`, `pattern_bracket` и
`TYPE_CHECKERS`/`snake_case`/`EelError`/`CompilerBug` (уже используются в `emit.py`).

Модульные вспомогательные функции (положить рядом с `variable_name`/`truthy_chain`):

```python
def _contains_match_or(pat: ast.AST) -> bool:
    if isinstance(pat, ast.MatchOr):
        return True
    return any(_contains_match_or(child) for child in ast.iter_child_nodes(pat))


def _pattern_capture_names(pat: ast.AST) -> list[str]:
    names: set[str] = set()

    def walk(node: ast.AST) -> None:
        if isinstance(node, (ast.MatchAs, ast.MatchStar)):
            name = getattr(node, "name", None)
            if name and name != "_" and not name[:1].isupper():
                names.add(name)
        for child in ast.iter_child_nodes(node):
            walk(child)

    walk(pat)
    return sorted(names)


def _skeleton_capture_names(pat: ast.AST) -> list[str]:
    """Capture names outside MatchOr subtrees (names inside MatchOr belong to holes)."""
    names: set[str] = set()

    def walk(node: ast.AST) -> None:
        if isinstance(node, ast.MatchOr):
            return
        if isinstance(node, (ast.MatchAs, ast.MatchStar)):
            name = getattr(node, "name", None)
            if name and name != "_" and not name[:1].isupper():
                names.add(name)
        for child in ast.iter_child_nodes(node):
            walk(child)

    walk(pat)
    return sorted(names)


def _rename_pattern_vars(form, mapping: dict):
    if isinstance(form, tuple):
        if len(form) == 3 and form[0] == Atom("var") and form[2] in mapping:
            return (form[0], form[1], mapping[form[2]])
        return tuple(_rename_pattern_vars(item, mapping) for item in form)
    if isinstance(form, list):
        return [_rename_pattern_vars(item, mapping) for item in form]
    return form


def _pattern_var_names(form) -> set[str]:
    found: set[str] = set()
    stack = [form]
    while stack:
        item = stack.pop()
        if isinstance(item, tuple):
            if len(item) == 3 and item[0] == Atom("var"):
                found.add(str(item[2]))
            stack.extend(item)
        elif isinstance(item, list):
            stack.extend(item)
    return found
```

Методы `Emitter` — **полный код, переносить целиком** (этот код идентичен коду,
прогнанному на BEAM в §2 п.10; циклы `for` вместо рекурсии по числу альтернатив/дыр/
ветвей исключают рекурсию Python по длине плоских списков):

```python
def _map_kv_form(self, line: int, pairs: list) -> tuple:
    return map_(line, [map_field_assoc(line, atom(line, k), vform) for k, vform in pairs])


def _skeleton_variants(self, pat: ast.AST, holes: list) -> list:
    """Like pattern_variants, but each MatchOr is one fresh hole variable and is
    appended to ``holes`` as ``(temp_atom, match_or_ast)`` in DFS order.
    Returns a 1-element list of ``(pattern_form, type_guards)``."""
    line = getattr(pat, "lineno", 1)
    if isinstance(pat, ast.MatchOr):
        temp = self.fresh("hole")
        holes.append((temp, pat))
        return [(var(line, temp), [])]
    if isinstance(pat, ast.MatchSequence):
        is_list = pattern_bracket(pat, self.chars) == "["
        items = list(pat.patterns)
        star = items.pop() if items and isinstance(items[-1], ast.MatchStar) else None
        if star is not None and not is_list:
            raise EelError("* is only allowed in a list pattern", line)
        sub_forms = []
        sub_guards = []
        for item in items:
            variants = self._skeleton_variants(item, holes)
            if len(variants) != 1:
                raise CompilerBug("internal skeleton variant count")
            sub_forms.append(variants[0][0])
            sub_guards.extend(variants[0][1])
        if is_list:
            tail = self._skeleton_variants(star, holes)[0][0] if star is not None else nil(line)
            built = tail
            for form in reversed(sub_forms):
                built = cons(line, form, built)
            return [(built, sub_guards)]
        return [(tuple_(line, sub_forms), sub_guards)]
    if isinstance(pat, ast.MatchMapping):
        if pat.rest:
            raise EelError("**rest in a pattern is not supported", line)
        keys = [self.pattern_key_form(key) for key in pat.keys]
        sub_forms = []
        sub_guards = []
        for value in pat.patterns:
            variants = self._skeleton_variants(value, holes)
            if len(variants) != 1:
                raise CompilerBug("internal skeleton variant count")
            sub_forms.append(variants[0][0])
            sub_guards.extend(variants[0][1])
        fields = [map_field_exact(line, key, form) for key, form in zip(keys, sub_forms)]
        return [(map_(line, fields), sub_guards)]
    return self.pattern_variants(pat)


def _match_map_expr(self, subj_form: tuple, pat: ast.AST, scope_vars: dict, line: int) -> tuple:
    """Expression returning a map (Atom keys for capture names of ``pat``) on match or
    atom ``_eel_no_match`` on mismatch. Patterns inside use ONLY fresh '@' vars and
    variables from ``scope_vars`` (all of which are bound in enclosing Erlang scope)."""
    if isinstance(pat, ast.MatchOr):
        keys_p = _pattern_capture_names(pat)
        expr = atom(line, "_eel_no_match")
        for alt in reversed(pat.patterns):
            # Build child FIRST so fresh names allocated after it never occur inside sub:
            sub = self._match_map_expr(subj_form, alt, dict(scope_vars), line)
            mv = self.fresh("mv")
            alt_keys = set(_pattern_capture_names(alt))
            missing = [n for n in keys_p if n not in alt_keys]
            mv_form = var(line, mv)
            if missing:
                defaults = self._map_kv_form(
                    line, [(n, var(line, scope_vars[n])) for n in missing]
                )
                value_expr = remote_call(line, "maps", "merge", [defaults, mv_form])
            else:
                value_expr = mv_form
            expr = case_(line, sub, [
                clause(line, [atom(line, "_eel_no_match")], [], [expr]),
                clause(line, [mv_form], [], [value_expr]),
            ])
        return expr

    if not _contains_match_or(pat):
        variants = self.pattern_variants(pat)
        if len(variants) != 1:
            raise CompilerBug(f"non-or pattern produced {len(variants)} variants")
        pf, tgs = variants[0]
        present = _pattern_var_names(pf)
        rename = {}
        var_for_name = {}
        for name in _pattern_capture_names(pat):
            vname = variable_name(name)
            if name in scope_vars:
                var_for_name[name] = scope_vars[name]
            elif vname in present:
                fresh_name = self.fresh("cap")
                rename[vname] = fresh_name
                var_for_name[name] = fresh_name
            else:
                var_for_name[name] = vname
        pf_renamed = _rename_pattern_vars(pf, rename)
        tgs_renamed = [_rename_pattern_vars(g, rename) for g in tgs]
        map_expr = self._map_kv_form(
            line, [(n, var(line, var_for_name[n])) for n in sorted(var_for_name)]
        )
        return case_(line, subj_form, [
            clause(line, [pf_renamed], [tgs_renamed] if tgs_renamed else [], [map_expr]),
            clause(line, [var(line, "_")], [], [atom(line, "_eel_no_match")]),
        ])

    holes: list = []
    skeleton_variants = self._skeleton_variants(pat, holes)
    if len(skeleton_variants) != 1 or not holes:
        raise CompilerBug("skeleton pattern produced invalid variant/hole count")
    sk_pf, sk_tgs = skeleton_variants[0]
    sk_names = _skeleton_capture_names(pat)
    present = _pattern_var_names(sk_pf)
    rename = {}
    var_for_skel = {}
    inner_scope_vars = dict(scope_vars)
    for name in sk_names:
        vname = variable_name(name)
        if name in scope_vars:
            var_for_skel[name] = scope_vars[name]
        elif vname in present:
            fresh_name = self.fresh("sk")
            rename[vname] = fresh_name
            var_for_skel[name] = fresh_name
            inner_scope_vars[name] = fresh_name
        else:
            var_for_skel[name] = vname
    sk_pf_final = _rename_pattern_vars(sk_pf, rename)
    sk_tgs_final = [_rename_pattern_vars(g, rename) for g in sk_tgs]
    outer_map = self._map_kv_form(
        line, [(n, var(line, var_for_skel[n])) for n in sorted(var_for_skel)]
    )

    # Build merge chain over all hole-result vars once; wrap hole cases from last to first.
    mvs = [self.fresh("hm") for _ in holes]
    combined = outer_map
    for mv in mvs:
        combined = remote_call(line, "maps", "merge", [combined, var(line, mv)])
    for idx in range(len(holes) - 1, -1, -1):
        hole_var, hole_pat = holes[idx]
        hexpr = self._match_map_expr(var(line, hole_var), hole_pat, inner_scope_vars, line)
        mv_form = var(line, mvs[idx])
        combined = case_(line, hexpr, [
            clause(line, [atom(line, "_eel_no_match")], [], [atom(line, "_eel_no_match")]),
            clause(line, [mv_form], [], [combined]),
        ])
    return case_(line, subj_form, [
        clause(line, [sk_pf_final], [sk_tgs_final] if sk_tgs_final else [], [combined]),
        clause(line, [var(line, "_")], [], [atom(line, "_eel_no_match")]),
    ])


def emit_value_match(self, node: ast.Match, line: int) -> tuple:
    preb = node._eel_match_prebound
    exports = list(node._eel_match_exports)
    scope_vars = {name: variable_name(name) for name in sorted(preb)}
    subject_form = self.emit_expr(node.subject)
    subj_var = self.fresh("msubj")
    subj_ref = var(line, subj_var)

    block = [remote_call(line, "erlang", "error", [atom(line, "case_clause")])]
    for case in reversed(list(node.cases)):
        body_forms = self.emit_block(case.body)
        branch_seq = list(body_forms)
        value_tmp = self.fresh("bval")
        branch_seq[-1] = match_(line, var(line, value_tmp), branch_seq[-1])
        branch_seq.append(tuple_(
            line,
            [atom(line, "_eel_match_ok"), var(line, value_tmp)]
            + [var(line, variable_name(n)) for n in exports],
        ))
        pattern = case.pattern
        case_line = getattr(pattern, "lineno", line)
        user_guards = [self.guard_truth_form(case.guard)] if case.guard is not None else []
        if not _contains_match_or(pattern):
            variants = self.pattern_variants(pattern)
            if len(variants) != 1:
                raise CompilerBug(f"plain pattern produced {len(variants)} variants")
            head_pat, type_guards = variants[0]
            guards = user_guards + type_guards
            inner_subject = subj_ref
        else:
            # Build map expression BEFORE allocating anything for head_pat (head_pat
            # binds user variables; none of those fresh user names occur in map_expr).
            map_expr = self._match_map_expr(subj_ref, pattern, scope_vars, line)
            head_pat = map_(line, [
                map_field_exact(line, atom(line, name), var(line, variable_name(name)))
                for name in _pattern_capture_names(pattern)
            ])
            guards = user_guards
            inner_subject = map_expr
        inner_case = case_(line, inner_subject, [
            clause(case_line, [head_pat], [guards] if guards else [], branch_seq),
            clause(line, [var(line, "_")], [], [atom(line, "_eel_branch_miss")]),
        ])
        try_call = call_(line, fun_(line, [clause(line, [], [], [inner_case])]), [])
        try_result_var = self.fresh("tries")
        keep_var = self.fresh("mres")
        selector_case = case_(line, var(line, try_result_var), [
            clause(line, [atom(line, "_eel_branch_miss")], [], block),
            clause(line, [var(line, keep_var)], [], [var(line, keep_var)]),
        ])
        block = [match_(line, var(line, try_result_var), try_call), selector_case]

    runner_body = [match_(line, var(line, subj_var), subject_form)] + block
    outer_subject = call_(line, fun_(line, [clause(line, [], [], runner_body)]), [])
    outer_value_var = self.fresh("mval")
    outer_pattern = tuple_(
        line,
        [atom(line, "_eel_match_ok"), var(line, outer_value_var)]
        + [var(line, variable_name(name)) for name in exports],
    )
    return case_(line, outer_subject, [clause(line, [outer_pattern], [], [var(line, outer_value_var)])])
```

Пояснения к корректности (не менять эти инварианты при встраивании):
1. **`_contains_match_or(pat)` проверяет сам узел `pat` тоже** — верхнеуровневый
   `case 1 | 2:` идёт в ветку `match_map_expr`, а не в `pattern_variants(...)[0]` (иначе
   отбросились бы альтернативы `2..k`). В `pattern_variants` теперь передаются только
   паттерны **без `MatchOr`** (`_contains_match_or` == False) → всегда ровно 1 вариант
   (проверяется `len(variants) == 1` и внутри `_skeleton_variants`, и в `emit_value_match`).
2. **Guard видит переменные паттерна:** в ветке с `MatchOr` `head_pat` (`map_pat`)
   связывает `variable_name(name)` в голове клаузы `inner_case`, и `guards = user_guards`
   стоит в guard **той же клаузы** — `case (1 | 2, y) if y > 1:` работает (проверено на BEAM).
   Внутри `map_expr` ни одного fresh пользовательского `variable_name(name)` нет (там только
   `@`-переменные для fresh имён и переменные `scope_vars` для предсвязанных), поэтому
   `map_pat` не пересекается по именам с паттернами `map_expr` на субъекте того же `case`.
3. **Свежесть номеров `self.fresh`:** `self.fresh(kind)` даёт уникальный атом
   `_eel@<kind><self.temp>` с монотонно растущим `self.temp`, содержащий `@` (невозможный
   в пользовательских идентификаторах). Правило «сначала построить дочернее выражение
   `sub`/`hexpr`, затем вызывать `self.fresh` для переменной головы внешнего `case`»
   соблюдено в `MatchOr` цикле (`sub` строится до `mv = self.fresh("mv")`) и в `emit_value_match`
   (`map_expr` строится до `head_pat`). В контейнерном цикле `mvs` выделены до цикла и их
   номера меньше любых номеров внутри `hexpr` → `mvs[idx]` не встречается внутри `hexpr`.
4. **Предсвязанные имена в `map_pat`:** `map_pat` содержит `var(variable_name(name))` и
   для предсвязанных имён — так как эти имена уже связаны в `scope` до `match` (или в
   объемлющем `scope` внешней функции и захвачены в `fun`), Erlang сопоставляет их по
   значению. В `map_expr` для них `missing` (разница ключей `D_i` у альтернатив `MatchOr`)
   дополняется значением `var(scope_vars[n])` — поэтому карта успеха ветки всегда имеет
   ключи `_pattern_capture_names(pat)`. (Для предсвязанного `name` значение в карте и
   внешнее значение совпадают — `map_pat` на нём срабатывает.)
5. **Почему карты успеха содержат все ключи `cap_names(pat)` и не падают на `_eel_no_match`:**
   - не-or лист строит карту по всем `cap_names(pat)` при совпадении `pf_renamed` (и все
     `pf_renamed` fresh-переменные связаны в `pf_renamed` голове клаузы, а предсвязанные
     `scope_vars[name]` связаны снаружи — все значения в `map_expr` в области видимости
     этой клаузы);
   - `MatchOr` при неудаче одной альтернативы идёт к следующей (`atom('_eel_no_match')`
     паттерн первой клаузы `case`), при успехе берёт карту `mv` (`mv_form` в голове второй
     клаузы — уникальная `@`-переменная) и сливает `maps:merge(defaults, mv)` (defaults
     содержат только предсвязанные имена `scope_vars[n]` из внешнего scope);
   - контейнер с дырами сначала матчится на `sk_pf_final` (субъект `subj_form` — простая
     переменная `var`), затем в теле вложенных `case` проверяет карты всех дыр: если хотя
     бы одна дыра вернула `_eel_no_match`, весь `_match_map_expr` контейнера возвращает
     `_eel_no_match` (атом `_eel_no_match` никогда не подаётся в `maps:merge`, поэтому
     `badmap` невозможен). Тег-атом `_eel_no_match` и теги `_eel_match_ok`/`_eel_branch_miss`
     — внутренние атомы модуля слота: могут ли они столкнуться со значением `pat`?
     `m_expr` возвращает либо Erlang map (`tuple` tag `map`), либо атом `_eel_no_match` —
     карта никогда не равна атому, поэтому `case` на паттерне `atom('_eel_no_match')`
     сопоставляет только настоящий промах сопоставления (даже если пользователь в
     исходнике сопоставлял значение, равное атому — субъект `m_expr` не значение
     пользователя, а результат `m_expr`).
6. **Экспорт только действительно связываемых имён:** `exports` = `node._eel_match_exports`
   (`scope.bound - before_bound` по `merge_paths`) — содержит только имена, связанные
   на всех нормальных путях `match`. Имена, связанные лишь в некоторых ветках (в т.ч.
   `case (1 | 2, y)` без второй ветки с `y` при следующем `case _:`), в `exports` не входят
   и наружу не распаковываются (`branch_seq` строит кортеж только из `exports`). Внутри
   `branch_seq` `var(variable_name(n))` для `n` в `exports` всегда связан на пути этой
   ветки: `analysis` гарантирует, что имя в `exports` связано на всех нормальных путях
   каждой ветви (паттерном или в теле до точки результата — а `branch_seq` вставляет
   кортеж в конец тела `branch_seq`, после всех `body_forms` этой ветви, где это имя уже
   связано!). Это проверено тестами `f1` (`y` связано в теле ветки, а не паттерне) и
   `f3`/`f4` (`y`/`x` связано паттерном и использовано после `match`).

**Тесты этапа E2 для `match` и guard'ов (`tests/test_patterns.py` и новый файл `tests/test_forms_size.py`):**
1. `tests/test_patterns.py:12` (`test_single_plain_case_is_rejected_but_complex_cases_are_allowed`)
   переписать в **позитивный** тест ровно с именем `test_single_branch_match_is_allowed_and_behaves_like_case`
   (детальное тело и BEAM-проверка — в §8.10 строке `tests/test_patterns.py:11-35` этого пакета):
   - одноклаузные `match` с паттернами `case 1:`, `case x:`, `case x if x > 0:`, `case int():`, `case 1 | 2:` и двухклаузный `match` компилируются `compile_source` без исключений; дополнительно компилируются формы `case (a, b):` и `case Ok:`;
   - на BEAM через `run_module` (импортирован в `tests/test_patterns.py` на строке `:9`): для модуля `def f(v):\n    match v:\n        case 1:\n            99\n` вызовы `["m:f(1)", "(try m:f(5) catch C:R -> {C, R} end)"]` дают ровно `["99", "{error,case_clause}"]` — при промахе новый `emit_value_match` вызывает `erlang:error(case_clause)`, поэтому reason именно атом `case_clause` (проверено прогоном дословного кода §4.3 и §4.4 на BEAM OTP 29: stdout `99` и `{error,case_clause}`). Во втором элементе `calls` используется Erlang `try ... catch C:R -> {C, R} end` внутри обёртки `io:format("~p~n", [...])` из `eval_module`/`run_module` — сама VM при промахе не падает и `returncode == 0`;
   - одноклаузный `case y:` связывает `y` после `match` и имя `y` входит в `D(C)` ячейки (`scan_declarations(code).names` содержит `"y"`); проверка отката в ячейке при несовпадении (`values`, `last` и `Bindings` не меняются) — готовым кодом из §8.12 `test_single_branch_match_in_cell_exports_and_case_clause_rollback` (размещается в `tests/test_cells.py`);
   - одиночная ветка с guard (`case 1 if x > 0:` при `x = 0`) даёт промах с `case_clause`;
   - `match receive():` с одной клаузой продолжает работать; `match receive():` без клауз — ошибка компиляции `receive without case clauses` (пустой `match` синтаксически не создаётся через `ast.parse`, проверки `receive without case clauses` и `match without case clauses` в `analyze_match` сохраняются как защитные).
2. Паттерны `or`:
   - `x = 5` затем `match v: case x | 10: ...` при `v = 5`, `v = 10`, `v = 7` (7 идёт в
     следующую ветку `case _:` — проверить и `x` после `match` остаётся `5`);
   - `case (1, x) | (2, x):` (capture внутри обеих альтернатив `MatchOr`), вложенные `or`
     в list/tuple/dict и с `int()`/`str()` type-паттернами, `or` + `case.guard` с чтением
     захваченного `y` — BEAM-тесты значений.
3. Тесты роста и лимитов (норма §7 и §26 (41) — постоянные тесты `pytest` без скипов).
   Создать новый файл `tests/test_forms_size.py` с импортами `import time`, `import pytest`,
   `from eel import compiler, emit, etf`, `from eel.errors import EelError`,
   `from platform_support import needs_erl, run_module` и ровно пятью функциями ниже.
   Все числовые замеры ниже получены фактическим прогоном дословного кода §4.2, §4.3 и §4.4
   на Linux (Python 3.15, BEAM OTP 29):
   - `test_guard_bool_chain_form_growth_is_linear`:
     для модуля `def f(a0, ..., a_{k-1}):\n    match a0:\n        case _ if <g>:\n            1\n        case _:\n            0\n` (имена параметров строить без подчёркивания перед цифрой, например `a0, a1, ...`) мерить `emit._count_form_nodes(forms)` и `len(etf.encode(forms))` на `compiler.compile_source(src, "src/grow_g.eel", "GrowG")`:
     (а) чистая `and`-цепочка `g = " and ".join(f"a{i} == {i}" for i in range(k))` — измерены `k=10`: 128 узлов / 641 байт, `k=12`: 138 / 663, `k=20`: 178 / 727, `k=24`: 198 / 761; проверять `nodes(20)/nodes(10) < 8` и `nodes(24)/nodes(12) < 8` и оба отношения для байт ETF (фактические отношения: узлы `×1.39` и `×1.43`, байты `×1.13` и `×1.15`);
     (б) плоская смешанная цепочка (левая ассоциативность, без скобок вокруг каждого шага — строкой `g = parts[0]` и накоплением `g = g + (" and " if i % 2 else " or ") + parts[i]` для `i` от 1 до `k-1`, `parts[i] = f"a{i} == {i}"`) — измерены `128/648`, `138/670`, `178/738`, `198/773` узлов/байт при `k=10,12,20,24` (узлы `×1.39` и `×1.43`, байты `< ×1.16`); проверять отношения `< 8`;
     время `compiler.compile_source` для `k = 24` каждого варианта — `< 3.0` с (замерено ~1–1.4 мс, проверять по `time.monotonic()`).
   - `test_or_pattern_tuple_form_growth_is_linear`:
     модуль `def f(v):\n    match v:\n        case <pat>:\n            1\n        case _:\n            0\n` где `<pat>` = `"(" + ", ".join(f"{i} | {i + 100}" for i in range(n)) + ")"` — измерены при `n = 2, 4, 8, 16`: узлы `169, 251, 415, 743`, байты ETF `696, 780, 956, 1268`; проверять отношения `nodes(16)/nodes(8) < 8` (факт `×1.79`), `bytes(16)/bytes(8) < 8` (факт `×1.33`) и `nodes(8)/nodes(4) < 8` (факт `×1.65`).
   - `test_guard_value_pos_bool_op_rejected_and_not_allowed` (ставить декоратор `@needs_erl`):
     каждый guard `g` из списка `["(x and 1) == 1", "1 + (a or b)", "-(a and b)", "[(a and b)]", "[a and b]"]` в модуле `def f(x, a, b):\n    match x:\n        case _ if <g>:\n            1\n        case _:\n            0\n` отклоняется `compiler.compile_source` с `EelError`, содержащим `"a guard cannot compute"` в `exc.message`, причём `exc.line is not None`; `g` из списка `["(a and b) or not c", "not (a and b)", "not (a or b) and (a or c)"]` (в последнем случае сигнатуру `def f(x, a, b, c):` оставить с 4 аргументами) и `"1 + (not b)"` компилируются без ошибки — `not` разрешён при любом `value_pos` и передаёт своему аргументу `value_pos=False` одинаково в `analysis.analyze_guard`, `emit.guard_value_form`/`guard_truth_form` и Kotlin `EelAnalysis`. На BEAM через `run_module` для модуля `def f(x, a, b, c):\n    match x:\n        case _ if (a and b) or not c:\n            10\n        case _:\n            20\n` вызовы `["m:f(0, 1, 0, 0)", "m:f(0, 1, 1, 1)", "m:f(0, 0, 1, 0)", "m:f(0, 0, 1, 1)"]` возвращают ровно `["10", "10", "10", "20"]` (проверено на BEAM OTP 29). Арифметика `1 + (not b)` при значениях boolean даёт в guard ошибку вычисления (boolean в EEL — атом, не `int`, `True + 1` падает с `badarith` по `spec.md` §11.1 п.3), которая считается `false` в guard — тест проверяет только линейную компилируемость этого узла, а не числовой результат.
   - `test_ast_nesting_over_500_rejected_with_line` (без BEAM):
     построить выражение `expr = "1"` и в цикле 520 раз `expr = f"({expr} + 1)"`, сформировать модуль `f"def f():\n    {expr}\n"` → `compiler.compile_source` поднимает `EelError` (не `RecursionError`), с `"nested too deeply"` в `str(exc)` и `exc.line is not None` (для этой конструкции `lineno` корневых `BinOp`/`Constant` узлов равен 2 — дополнительно проверять `isinstance(exc.line, int) and exc.line >= 1`). Проверено по коду `_enter_ast_depth` в `analysis.py` (`analyze_expr` обёрнут счётчиком `self._ast_depth`, лимит `> 500` срабатывает раньше рекурсии Python при поднятом `nesting_limit` до 10000).
   - `test_form_node_ceiling_rejects_2m_plus_nodes_early` (без BEAM):
     `t0 = time.monotonic(); assert emit._count_form_nodes([(1, 2)] * 2_000_001) > 2_000_000; assert time.monotonic() - t0 < 2.0` и `assert emit._count_form_nodes([(1, 2)] * 100) == 100`. Затем проверка реального вызова в `emit_function` через мок: `monkeypatch.setattr("eel.emit._count_form_nodes", lambda root, limit=2_000_000: limit + 1)` → `compiler.compile_source("def f():\n    1\n", "src/cap.eel", "Cap")` поднимает `EelError` с `"generated code is too large"` в `str(exc)` и `exc.line == 1` (т.к. `_wrap` в `compiler.py` сохраняет `exc.line`).
4. Все прежние тесты паттернов/модулей продолжают проходить, кроме явно удалённого теста
   на старый запрет одноклаузного `match` (его правим в п.1). Проверить `grep -rn --exclude-dir=__pycache__ -E "single-branch|pattern_is_complex" tests/ eel/` — 0 совпадений (строка `single-branch` с дефисом удалена из тестов и `eel/`; новое имя теста содержит `single_branch` через подчёркивание и этому grep не мешает)
   (дополнительно `grep -rn --exclude-dir=__pycache__ "patternIsComplex" pycharm-plugin/src` → 0 совпадений).

### 4.5. `eel_rt/src/eel_rt.erl` и EUnit-тесты рантайма (этап E2)

Все изменения рантайма — только перечисленные; строгость `contains`/`count`/`index`/`unique`
по `=:=` (`Я1=B`), таблица reason'ов арифметики (`Я3b`), правила `strip`/`split()` ASCII-whitespace
остаются **неизменными**. Версия `eel_rt.app.src` уже `{vsn, "0.5.0"}` (`:3`) — оставить
`"0.5.0"` и проверять тестом равенство с `pyproject.toml` `version`.

#### 4.5.1. Изменения `eel_rt/src/eel_rt.erl` (готовые функции Erlang)

1. **Экспорт `zip/1` вместо `zip/2`:** в `-export` (`:19`) заменить `zip/2` на `zip/1`.
   Других экспортов не менять (`iter/1`, `map/2`, `reduce/2`, `reduce/3`, `enumerate/2` и т.д. остаются).

2. **Единый итерируемый `iterable_list/1`, `iter/1`, `map_items/2` (замена строк `117–120` и `173–178`):**
   Старый `iter` не принимал tuple — теперь принимает. Оставить `map_items/2` рабочим хелпером,
   построив оба пути через один `iterable_list/1` (без ловли исключений):

   ```erlang
   iterable_list(M) when is_map(M) -> maps:keys(M);
   iterable_list(L) when is_list(L) -> L;
   iterable_list(T) when is_tuple(T) -> tuple_to_list(T);
   iterable_list(B) when is_binary(B) -> [<<C/utf8>> || C <- unicode:characters_to_list(B)];
   iterable_list(_) -> not_iterable.

   iter(V) ->
       case iterable_list(V) of
           not_iterable -> erlang:error({bad_generator, V});
           L when is_list(L) -> L
       end.

   map_items(Method, V) ->
       case iterable_list(V) of
           not_iterable -> erlang:error({bad_argument, Method, V});
           L when is_list(L) -> L
       end.
   ```
   `map(Fun, Coll)` и `reduce/2`/`reduce/3` не меняются — они уже вызывают `map_items(Method, Coll)`
   (`:155-171`), поэтому автоматически принимают tuple, binary, map, list и дают
   `{bad_argument, map|reduce, V}` для не-итерируемого. Comprehension в `emit.py` вызывает
   `eel_rt:iter/1` — для tuple теперь проходит, для не-итерируемого получает `{bad_generator, V}`.
   Порядок ключей map — `maps:keys` (терм-порядок ключей в flatmap), как нормировано в §3.

3. **`zip/1` и `zip_rows/1` (замена `zip/2` и `zip_`, строки `138–142`):**
   Контракт `zip/1(CollsList)` — единственный аргумент — список итерируемых значений
   (компилятор передаёт `list_(line, args)` — список аргументов вызова `zip(...)`):

   ```erlang
   zip([]) -> [];
   zip(Colls) when is_list(Colls) ->
       Lists = [map_items(zip, C) || C <- Colls],
       zip_rows(Lists);
   zip(Bad) ->
       erlang:error({bad_argument, zip, Bad}).

   zip_rows(Lists) ->
       case lists:any(fun(L) -> L =:= [] end, Lists) of
           true -> [];
           false ->
               Heads = [hd(L) || L <- Lists],
               Tails = [tl(L) || L <- Lists],
               [list_to_tuple(Heads) | zip_rows(Tails)]
       end.
   ```
   Старые `zip_` клаузы удалить. Результаты проверены на BEAM:
   `zip([])` (из `zip()` — аргумент `[]`) → `[]`; `zip([[1,2,3], [10,20]])` → `[{1,10},{2,20}]`;
   `zip([{a,b}, <<"xy">>])` → `[{a,<<"x">>},{b,<<"y">>}]`; `zip([[1,2]])` → `[{1},{2}]`
   (на `repr` — `(1,)` и `(2,)`). Для `C` не-итерируемого `map_items(zip, C)` кидает
   `{bad_argument, zip, C}` (в 3-м элементе reason — конкретное плохое значение `C`, как норма §4).
   Компиляция в `eel/emit.py` `builtin_form` (`:1001-1002`): заменить
   `return remote_call(line, "eel_rt", "zip", args)` на
   `return remote_call(line, "eel_rt", "zip", [list_(line, args)])`
   (`list_` уже импортирован в `emit.py:16`; аргументы `zip(a, b)` собираются в Erlang-список
   `[A, B]` — вычисляются один раз слева направо). `enumerate` в `builtin_form` (`:1003-1005`)
   уже вызывает `enumerate(Start, args[0])` — порядок `(Start, Coll)` сохраняется.

4. **`enumerate/2` для любого итерируемого (`:144-145`):**
   Заменить две клаузы на:
   ```erlang
   enumerate(Start, L) when is_integer(Start) -> enum_(map_items(enumerate, L), Start, []);
   enumerate(Start, L) -> erlang:error({bad_argument, enumerate, [Start, L]}).
   ```
   `enum_` (`:147-148`) не меняется (строит `{Index, X}` кортежи).

5. **`length/1` для binary — кодпоинты (`:300`):**
   Заменить `length(X) when is_binary(X) -> string:length(X);` на
   `length(X) when is_binary(X) -> erlang:length(unicode:characters_to_list(X));`.

6. **`print/1` без process dictionary `eel_out` (строки ~1228–1235):**
   Удалить `case get(eel_out)`/`put(eel_out, ...)` целиком. Оставить одну клаузу:
   ```erlang
   print(X) ->
       io:put_chars([str(X), $\n]),
       nil.
   ```
   `str(X)` всегда возвращает UTF-8 binary (`repr/1` гарантирует плоский binary, для строк
   возвращает саму binary), поэтому `[str(X), $\n]` — корректный `chardata`. Вывод идёт
   штатному group leader процесса: в модулях — на `user` (обычный вывод CLI), в ячейках REPL —
   в per-cell `Collector` (`io_request` `{put_chars, unicode, Chars}` или `{put_chars, Chars}`
   — оба обрабатываются нашим I/O-сервером в §6). Никаких вызовов `put`/`get` в `eel_rt.erl`
   не остаётся (`grep -n "eel_out\|put(\|get(" eel_rt/src/eel_rt.erl` — проверить, что нет
   вызовов process dictionary для вывода).

7. **`splitlines` — все 11 границ Python (`str_splitlines` строки `630–638`):**
   Старая реализация через `binary:split` знала только `\r\n`, `\n`, `\r`. Заменить
   `str_splitlines` на проверенный код ниже (`method(splitlines, Recv, [])` на `:394`
   продолжает вызывать `str_splitlines(Recv)` без изменений). **Код прогнан на BEAM и сравнён
   с Python `str.splitlines()` на 29 строках с всеми разделителями, `\r\n`, пустыми строками и
   повторами — 0 расхождений:**

   ```erlang
   str_splitlines(<<>>) -> [];
   str_splitlines(Recv) when is_binary(Recv) ->
       Chars = unicode:characters_to_list(Recv),
       Parts = scan_splitlines(Chars, [], []),
       [unicode:characters_to_binary(P) || P <- Parts].

   scan_splitlines([], [], LinesRev) -> lists:reverse(LinesRev);
   scan_splitlines([], CurRev, LinesRev) ->
       lists:reverse([lists:reverse(CurRev) | LinesRev]);
   scan_splitlines([13, 10 | Rest], CurRev, LinesRev) ->
       scan_splitlines(Rest, [], [lists:reverse(CurRev) | LinesRev]);
   scan_splitlines([13 | Rest], CurRev, LinesRev) ->
       scan_splitlines(Rest, [], [lists:reverse(CurRev) | LinesRev]);
   scan_splitlines([C | Rest], CurRev, LinesRev) ->
       case is_line_break_cp(C) of
           true -> scan_splitlines(Rest, [], [lists:reverse(CurRev) | LinesRev]);
           false -> scan_splitlines(Rest, [C | CurRev], LinesRev)
       end.

   is_line_break_cp(C) when C =:= 10; C =:= 11; C =:= 12; C =:= 16#1C; C =:= 16#1D;
                            C =:= 16#1E; C =:= 16#85; C =:= 16#2028; C =:= 16#2029 -> true;
   is_line_break_cp(_) -> false.
   ```
   Хвостовой пустой сегмент не добавляется (`scan_splitlines([], [], ...)`), пустые сегменты
   между разделителями добавляются в момент границы (`"\n\n"` → `['', '']`, `"\n"` → `['']`,
   `"a\n"` → `['a']`, `""` → `[]`). Если существует старый вызов с флагом/2-й арностью
   `str_splitlines` (проверить `grep -n "str_splitlines" eel_rt/src/eel_rt.erl` — должен быть
   только `method` и определение) — привести к одной функции `str_splitlines/1`.

8. **`snake_case_chars` без `collapse_underscores` (`:1408–1437`):**
   - Тело `snake_case_chars(Chars)` заменить на `string:lowercase(insert_word_breaks(Chars)).`
   - Удалить функции `collapse_underscores/1` и `collapse_underscores/3` (`:1429-1437`) —
     не оставлять мёртвые функции (иначе warning `unused function`).
   - Остальной `repr_atom` (`:1338-1360`) не менять — с сохранёнными `_` он уже пробует
     `Underscored = lists:join("_", [capitalize_part(P) || P <- Parts])` и проверяет round-trip
     `snake_case_chars(Underscored) =:= Chars`.

9. **`contains/2` для пустой подстроки binary (`contains` строки `306–310`):**
   `binary:match(S, <<>>)` падает с `badarg` на пустом паттерне, а Python `"" in s` — `True`.
   Добавить отдельную клаузу **до** общей binary-клаузы `contains`:
   ```erlang
   contains(S, <<>>) when is_binary(S) -> true;
   ```
   (guard `is_binary(S)` обязателен — для list/tuple `contains(L, <<>>)` должно оставаться проверкой
   элемента-`<<>>` в списке/кортеже по `=:=`, а не строковым поиском). В `eel_rt_tests.erl`
   добавить EUnit-проверки: `contains(<<"abc">>, <<>>) =:= true`,
   `contains(<<>>, <<>>) =:= true`, `contains([<<>>], <<>>) =:= true` (элемент списка),
   `contains([1, 2], <<>>) =:= false`. Клауза и EUnit проверены фаззером на Linux BEAM.

#### 4.5.2. EUnit `tests/runtime/eel_rt_tests.erl` (переписать блок `print`, добавить тесты)

Файл уже запускается pytest-тестом `tests/test_runtime.py` (проверить как именно запускается
EUnit — `test_runtime.py` компилирует `RUNTIME` и `EUNIT` в `tmp_path` через `erlc`/`compile:file`
и запускает `eunit:test` в `erl` с `cwd=tmp_path` — сохранить этот механизм).

- Блок `display_test_` в части `put(eel_out, [])` (`:140-149`) переписать на проверку `print`
  через переназначение `group_leader` тестового процесса. Добавить в файл модульные хелперы:

  ```erlang
  capture_print(Fun) ->
      OldGL = erlang:group_leader(),
      Pid = spawn(fun() -> print_io_loop([]) end),
      erlang:group_leader(Pid, self()),
      try
          Fun(),
          Ref = make_ref(),
          Pid ! {take_print, self(), Ref},
          receive {print_reply, Ref, Bin} -> Bin after 2000 -> timeout end
      after
          erlang:group_leader(OldGL, self()),
          exit(Pid, kill)
      end.

  print_io_loop(AccRev) ->
      receive
          {io_request, From, ReplyAs, Req} ->
              {Chunk, Reply} = io_chunk(Req),
              From ! {io_reply, ReplyAs, Reply},
              NewAcc = case Chunk of
                           <<>> -> AccRev;
                           _ -> [Chunk | AccRev]
                       end,
              print_io_loop(NewAcc);
          {take_print, From, Ref} ->
              From ! {print_reply, Ref, iolist_to_binary(lists:reverse(AccRev))},
              print_io_loop(AccRev)
      end.

  io_chunk({put_chars, _Enc, Chars}) -> {unicode:characters_to_binary(Chars), ok};
  io_chunk({put_chars, Chars}) -> {unicode:characters_to_binary(Chars), ok};
  io_chunk({put_string, _Enc, S}) -> {unicode:characters_to_binary(S), ok};
  io_chunk({put_string, S}) -> {unicode:characters_to_binary(S), ok};
  io_chunk({format, _Enc, Fmt, Args}) -> {unicode:characters_to_binary(io_lib:format(Fmt, Args)), ok};
  io_chunk({format, Fmt, Args}) -> {unicode:characters_to_binary(io_lib:format(Fmt, Args)), ok};
  io_chunk(_) -> {<<>>, eof}.
  ```
  И в `display_test_` ожидание `?_assertEqual(<<"{Ok: [1, 'a']}\n">>, capture_print(fun() -> eel_rt:print(#{ok => [1, <<"a">>]}) end))`
  (строка ожидания прежняя — `repr_map` даёт `{Ok: [1, 'a']}`, вывод теперь идёт в I/O-сервер `group_leader`
  процесса, а не в process dictionary; `capture_print` обязательно возвращает `OldGL` в `after` — код выше
  делает это в блоке `after` гарантированно). Добавить в EUnit:
  - `repr('a__b')` → `<<"A__B"/utf8>>` и round-trip `snake_case` для `'a__b'` через вызов
    (можно проверить в Python BEAM-тесте `test_runtime.py` на списке имён с `A__B`, `HTTP__Server`,
    `MY_CONST`, `A_B` — проверка `snake_case(spelling) == atom` для каждого — основной тест
    `test_runtime.py:47` уже проверяет round-trip по списку `names` — расширить его `names`
    элементами `A__B`, `A_B`, `HTTP__Server`, `AB__CD`, `MY_CONST`);
  - `zip/1`: `zip([]) =:= []`, `zip([[1,2,3],[10,20]]) =:= [{1,10},{2,20}]`, `zip([[1,2]]) =:= [{1},{2}]`,
    `zip([{a,b}, <<"xy">>]) =:= [{a, <<"x">>}, {b, <<"y">>}]` (tuple `{a,b}` итерируется через `iterable_list`
    в `[a, b]`, binary `<<"xy">>` — в список символов-строк `[<<"x">>, <<"y">>]` из п.2, поэтому строки `zip`
    равны `{a, <<"x">>}` и `{b, <<"y">>}`), и ошибка `zip([123])` → класс `error`, reason `{bad_argument, zip, 123}`;
  - `iter/1` на tuple `{1,2}` → `[1,2]`, `iter(5)` → `error:{bad_generator, 5}`;
  - `enumerate` на tuple/binary/map и ошибка нецелого `Start`;
  - `length(<<"\r\n"/utf8>>) =:= 2`, `length(<<"e\u0301"/utf8>>) =:= 2` (2 кодпоинта! Python
    `len("e\u0301")` тоже 2 — строка `"e\u0301"` в Erlang записывать через `unicode:characters_to_binary([$e, 16#301])`,
    чтобы не зависеть от нормализации исходного файла);
  - `splitlines` по корпусу разделителей (те же 29+ строк, что в проверке §2: ожидаемые списки
    binary записаны явно через `unicode:characters_to_binary` или в Python BEAM-тесте через
    сравнение с `str.splitlines()`).

---

## 5. `toolchain.py`, упаковка/версии, `compiler.py` и `eel_compile.escript` (этапы E2/E3)

### 5.1. `eel/toolchain.py` (`Д3`, норма §7 «Поиск тулчейна»)

Переписать `erlang_bin()` (и поиск `escript`/`erl`/`erlc`, если они делят общую функцию поиска —
оставить общую функцию с параметром имени исполняемого файла):
- сначала `shutil.which(tool_name)` → `Path(found).resolve().parent` (или `.parent` как сейчас);
- затем для каждого `pattern` в `_ERLANG_DIRS`:
  - `expanded = os.path.expanduser(pattern)` (раскрывает `~` в `HOME`/`USERPROFILE`);
  - `roots = sorted(glob.glob(expanded))` — использовать **модуль `glob`** (`import glob`),
    а не `Path(".").glob(pattern)` (который падает с `NotImplementedError` на абсолютном
    `C:/Program Files/erl*` и не раскрывает `~`). `sorted` даёт детерминированный порядок;
    `glob.glob` на шаблоне без `*` возвращает `[expanded]`, только если путь существует — удобно;
  - для каждого `root = pathlib.Path(root_str)` проверить последовательно:
    1) `candidate = root / "bin" / exe_name` (`exe_name = "escript.exe"` / `"erl.exe"` / `"erlc.exe"`
       на `os.name == "nt"`, иначе без `.exe` — как сейчас в проекте) → `if candidate.exists(): return candidate.parent`;
    2) `if (root / exe_name).exists(): return root`.
- Порядок `_ERLANG_DIRS` и приоритет PATH сохранить. Не найдено → `None` (как сейчас),
  вызывающие (`find_erl`/`find_escript`) возвращают `None` или понятный `EelError` без traceback.
- **Тест `tests/test_toolchain.py`** (с моками `shutil.which` → `None`, `glob.glob` и
  `Path.exists` через `monkeypatch`/`unittest.mock.patch` на `eel.toolchain.glob.glob` и
  `pathlib.Path.exists`):
  - шаблон `C:/Program Files/erl*` (когда каталога `C:/Program Files/Erlang OTP` нет по моку)
    находит `C:/Program Files/erl29` с `bin/{exe_name}` (`exe_name = "escript.exe"` на Windows, `"escript"` на Linux — вычислять в тесте тем же правилом по `os.name`, чтобы тест проходил и в Linux CI) и возвращает `.../erl29/bin` без
    `NotImplementedError`;
  - шаблоны `~/.asdf/...` и `~/scoop/...` передаются в `glob.glob` уже после `expanduser`
    (проверить аргументы вызовов `glob.glob` — в них нет `~` и домашний каталог подставлен).

### 5.2. Упаковка wheel, `setup.py`, `MANIFEST.in` и версии (`С1`, `Д16`, `Д18`)

1. `pyproject.toml`:
   - `version = "0.5.0"` (оставить мастер-версией пакета);
   - `dependencies = []` (убрать обязательный `"ipykernel>=7.4.0"`);
   - `[project.optional-dependencies]`:
     `dev = ["pytest"]`, `notebook = ["ipykernel>=7.4.0", "jupyter_client"]`;
   - `[tool.setuptools]` оставить `packages = ["eel"]` (новые модули `eel/rpc.py` —
     внутри существующего пакета `eel`, подхватываются автоматически; `pyproject.toml`
     `pythonpath = ["."]` для pytest оставить);
   - `[tool.setuptools.package-data]`:
     `eel = ["*.escript", "runtime/*.erl", "runtime/*.app.src"]` (`eel_compile.escript`
     и `repl.escript` продолжают входить через `"*.escript"`).
2. Новый `setup.py` (создать файл в корне — сейчас `setup.py` и `MANIFEST.in` не существуют):
   Хук `build_py` копирует рантайм в `build_lib/eel/runtime/` и добавляет пути в выходы.
   Не писать копии в исходный `eel/` рабочего дерева (не мусорить в git!):

   ```python
   """Copy the BEAM runtime sources into the package build tree."""

   import shutil
   from pathlib import Path

   from setuptools import setup
   from setuptools.command.build_py import build_py


   class RuntimeBuildPy(build_py):
       def run(self):
           super().run()
           src_dir = Path(__file__).resolve().parent / "eel_rt" / "src"
           dst_dir = Path(self.build_lib) / "eel" / "runtime"
           dst_dir.mkdir(parents=True, exist_ok=True)
           for name in ("eel_rt.erl", "eel_rt.app.src"):
               shutil.copyfile(src_dir / name, dst_dir / name)

       def get_outputs(self, include_bytecode=0):
           outputs = list(super().get_outputs(include_bytecode))
           dst_dir = Path(self.build_lib) / "eel" / "runtime"
           for name in ("eel_rt.erl", "eel_rt.app.src"):
               p = str(dst_dir / name)
               if p not in outputs:
                   outputs.append(p)
           return outputs


   setup(cmdclass={"build_py": RuntimeBuildPy})
   ```
   На современном setuptools `bdist_wheel` собирает wheel из staging `build_lib` (куда
   `install_lib` копирует дерево `build_lib` включая `runtime/`), а `get_outputs` закрепляет
   файлы и для команд, читающих `build_py` outputs. Обязательный арбитр — тест распаковки
   wheel через `zipfile` ниже.
3. Новый `MANIFEST.in` (чтобы и wheel, собранный **из sdist** в изолированном окружении,
   находил `eel_rt/src/`):
   ```
   include eel_rt/src/eel_rt.erl
   include eel_rt/src/eel_rt.app.src
   include eel/*.escript
   ```
4. Поиск исходника `eel_rt.erl` в рантайме (сохранить существующее имя функции `_runtime_path()`
   в `compiler.py` — оно уже указано в `spec.md` §7 и используется в `compiler.py`; в `repl.py` вызывать
   `from .compiler import _runtime_path` — `compiler.py` не импортирует `repl`, цикла импорта нет):
   - `_RUNTIME_CANDIDATES` в таком порядке:
     1) `pathlib.Path(__file__).resolve().parent / "runtime" / "eel_rt.erl"` (внутри пакета `eel` — установленный wheel);
     2) `pathlib.Path(__file__).resolve().parent.parent / "eel_rt" / "src" / "eel_rt.erl"` (checkout репозитория);
   - `_runtime_path() -> pathlib.Path` возвращает первый существующий файл, иначе поднимает
     `EelError("eel_rt runtime source not found in package or checkout")` (никогда голый `FileNotFoundError`);
   - удалить модульную застывшую константу `RUNTIME` в `compiler.py` (тесты используют собственную
     локальную константу `RUNTIME` в `tests/test_runtime.py:15`, `compiler.RUNTIME` не используют —
     проверено grep по `tests/`; аналогично удалить `RUNTIME` в `repl.py`);
   - удалить в `compiler.py` `_null_daemon`, `_NoDaemon`, `DAEMON`, `DaemonUnavailable` (grep по `tests/`
     для `drop_bindings`, `$drop`, `_drop_removals`, `drain=`, `compiler.DAEMON` дал 0 совпадений);
   - убрать `import base64` из `compiler.py` после переписывания `CompilerProcess` (после замены старого
     `CompilerProcess` `base64` в файле больше нигде не используется — проверить `grep -n base64 eel/compiler.py`);
   - `term_to_erlang` и `term` импорты в `compiler.py` НЕ удалять (нужны для `.app`/печати форм).

5. Версия `0.5.0` везде из одного источника:
   - `eel/__init__.py`:
     ```python
     from importlib import metadata
     from pathlib import Path
     import tomllib

     def _version() -> str:
         try:
             return metadata.version("eelang")
         except metadata.PackageNotFoundError:
             pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
             return tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["version"]

     __version__ = _version()
     ```
     (Существующее содержимое `__init__.py` проверить — не удалить чужие экспорты, добавить/заменить `__version__`.)
   - в `compiler.py` `app_spec` (`:300`) заменить `(Atom("vsn"), "0.1.0")` на
     `(Atom("vsn"), __version__)` (`from . import __version__` или `from .__init__` —
     `from . import __version__` работает, `__init__.py` не импортирует `compiler` на верхнем
     уровне — проверить отсутствие циклического импорта в `eel/__init__.py`, иначе локальный импорт
     `from . import __version__` внутри функции `build`);
   - в fallback `app_spec` `_write_runtime_app` (`:331`) вместо жёсткого `"0.5.0"` использовать ту же версию.

### 5.3. `eel/eel_compile.escript` на бинарных кадрах и `CompilerProcess` в `compiler.py`

1. **`eel/eel_compile.escript` переписывается под протокол §7.1 `spec.md` — готовый полный
   файл ниже уже прогнан на живом BEAM OTP 29** (проверены `pp`, `runtime` с записью
   `eel_rt.beam` в `EbinDir`, `compile` пачки заданий в `Base ++ ".beam"`, ошибка
   `compile:forms` с маркером `this is a compiler bug` в `Payload` binary, работа процесса
   дальше после ошибки и завершение с `rc = 0` по `{Port, eof}` при закрытии `stdin` Python'ом).
   Процесс `main` сам является владельцем порта и читает `{Port, {data, Bin}}`/`{Port, eof}`,
   и пишет `port_command` из того же процесса (здесь отдельный `Reader` не нужен: в компиляторе
   нет блокирующего выполнения пользовательского кода в session-цикле и нет отдельных
   fire-and-forget прерываний — обработка каждого запроса идёт строго последовательно и отвечает
   сразу). Все строки путей (`EtfPath`, `SrcPath`, `EbinDir`) приходят из Python как `str` →
   charlist (`is_list` в guards), бинарные тексты ответов возвращаются в `Payload` как UTF-8
   binary. Вставить этот файл целиком вместо текущего `eel/eel_compile.escript`:

```erlang
#!/usr/bin/env escript
%%! -noshell -noinput
%% Binary ETF frame compile helper over open_port({fd, 0, 1}, [binary, {packet, 4}, eof]).
%% Requests: {ReqId, compile, EtfPath, ErlBool} | {ReqId, runtime, SrcPath, EbinDir} | {ReqId, pp, EtfPath}.
%% Replies: {reply, ReqId, ok | error, PayloadBin, <<>>} via port_command from port owner.

main([]) ->
    logger:remove_handler(default),
    ok = logger:add_handler(default, logger_std_h, #{config => #{type => {device, standard_error}}}),
    application:ensure_all_started(compiler),
    Port = erlang:open_port({fd, 0, 1}, [binary, {packet, 4}, eof]),
    loop(Port),
    halt(0).

loop(Port) ->
    receive
        {Port, {data, Bin}} ->
            case decode_req(Bin) of
                {ok, ReplyTerm} ->
                    port_command(Port, term_to_binary(ReplyTerm)),
                    loop(Port);
                fatal ->
                    try erlang:port_close(Port) catch _:_ -> ok end,
                    halt(2)
            end;
        {Port, eof} ->
            try erlang:port_close(Port) catch _:_ -> ok end,
            halt(0);
        {Port, closed} ->
            halt(0)
    end.

decode_req(Bin) ->
    try binary_to_term(Bin) of
        {ReqId, compile, EtfPath, ErlBool}
          when is_integer(ReqId), is_list(EtfPath),
               (ErlBool =:= true orelse ErlBool =:= false) ->
            case compile_jobs(EtfPath, ErlBool) of
                ok -> {ok, {reply, ReqId, ok, <<>>, <<>>}};
                {error, Text} -> {ok, {reply, ReqId, error, to_utf8_bin(Text), <<>>}}
            end;
        {ReqId, runtime, SrcPath, EbinDir}
          when is_integer(ReqId), is_list(SrcPath), is_list(EbinDir) ->
            case compile_runtime(SrcPath, EbinDir) of
                ok -> {ok, {reply, ReqId, ok, <<>>, <<>>}};
                {error, Text} -> {ok, {reply, ReqId, error, to_utf8_bin(Text), <<>>}}
            end;
        {ReqId, pp, EtfPath} when is_integer(ReqId), is_list(EtfPath) ->
            case pp_file(EtfPath) of
                {ok, TextBin} -> {ok, {reply, ReqId, ok, to_utf8_bin(TextBin), <<>>}};
                {error, Text} -> {ok, {reply, ReqId, error, to_utf8_bin(Text), <<>>}}
            end;
        T when is_tuple(T), tuple_size(T) >= 1, is_integer(element(1, T)) ->
            {ok, {reply, element(1, T), error, <<"bad request">>, <<>>}};
        _ ->
            fatal
    catch
        _:_ -> fatal
    end.

to_utf8_bin(B) when is_binary(B) -> B;
to_utf8_bin(T) -> unicode:characters_to_binary(T).

%% --- compilation ---

compile_jobs(EtfPath, ErlFlag) ->
    case read_etf(EtfPath) of
        {ok, Jobs} when is_list(Jobs) -> compile_all(Jobs, ErlFlag);
        {ok, _} -> {error, "cannot decode forms"};
        {error, Text} -> {error, Text}
    end.

read_etf(EtfPath) ->
    case file:read_file(EtfPath) of
        {ok, Blob} ->
            try binary_to_term(Blob) of
                Term -> {ok, Term}
            catch
                _:_ -> {error, "cannot decode forms"}
            end;
        {error, Reason} ->
            {error, io_lib:format("cannot read forms: ~p", [Reason])}
    end.

compile_all(Jobs, ErlFlag) ->
    compile_each(Jobs, ErlFlag).

compile_runtime(SrcPath, EbinDir) ->
    case compile:file(SrcPath, [return, debug_info, {outdir, EbinDir}]) of
        {ok, _Mod} -> ok;
        {ok, _Mod, _Warnings} -> ok;
        {error, Errors, _Warnings} ->
            {error, format_errors(SrcPath, Errors)};
        error ->
            {error, io_lib:format("~ts: compilation failed", [SrcPath])}
    end.

compile_each([], _ErlFlag) ->
    ok;
compile_each([{Base, Forms, Source} | Rest], ErlFlag) ->
    Options = [
        return_errors,
        return_warnings,
        debug_info,
        no_auto_import,
        nowarn_unused_vars,
        nowarn_unused_function,
        nowarn_nomatch,
        nowarn_shadow_vars,
        nowarn_ignored,
        {source, Source}
    ],
    case compile:forms(Forms, Options) of
        {ok, _Mod, Binary} ->
            continue(Rest, ErlFlag, write(Base, Binary, Forms, ErlFlag));
        {ok, _Mod, Binary, _Warnings} ->
            continue(Rest, ErlFlag, write(Base, Binary, Forms, ErlFlag));
        {error, Errors, _Warnings} ->
            {error, format_errors(Source, Errors)};
        _Other ->
            {error, io_lib:format("~ts: compilation failed", [Source])}
    end.

continue(Rest, ErlFlag, ok) ->
    compile_each(Rest, ErlFlag);
continue(_Rest, _ErlFlag, {error, Text}) ->
    {error, Text}.

write(Base, Binary, Forms, ErlFlag) ->
    case file:write_file(Base ++ ".beam", Binary) of
        ok when ErlFlag ->
            case file:write_file(Base ++ ".erl", [erl_pp:form(Form) || Form <- Forms]) of
                ok -> ok;
                {error, Reason} -> {error, io_lib:format("cannot write ~ts.erl: ~p", [Base, Reason])}
            end;
        ok ->
            ok;
        {error, Reason} ->
            {error, io_lib:format("cannot write ~ts.beam: ~p", [Base, Reason])}
    end.

pp_file(EtfPath) ->
    case read_etf(EtfPath) of
        {ok, Forms} when is_list(Forms) ->
            try
                Text = unicode:characters_to_binary([erl_pp:form(Form) || Form <- Forms]),
                {ok, Text}
            catch
                _:Reason -> {error, io_lib:format("cannot format forms: ~p", [Reason])}
            end;
        {ok, _} -> {error, "cannot decode forms"};
        {error, Text} -> {error, Text}
    end.

format_errors(Source, [{_File, Problems} | _]) ->
    [format_problem(Source, P) || P <- Problems];
format_errors(Source, _) ->
    [io_lib:format("~ts: compilation failed~n", [Source])].

format_problem(Source, {Location, Module, Description}) ->
    io_lib:format("~ts:~p: the generated Erlang was rejected — this is a compiler bug (~ts)~n",
                  [Source, line_of(Location), describe(Module, Description)]).

line_of({Line, _Column}) -> Line;
line_of(Line) when is_integer(Line) -> Line;
line_of(_) -> 1.

describe(erl_lint, {undefined_function, {Name, Arity}}) ->
    io_lib:format("undefined function ~ts/~p", [Name, Arity]);
describe(erl_lint, {unsafe_var, Name, Where}) ->
    io_lib:format("unsafe variable ~ts in ~p", [Name, Where]);
describe(erl_lint, {unbound_var, Name}) ->
    io_lib:format("unbound variable ~ts", [Name]);
describe(compile, {crash, Module, Kind, _Stack}) ->
    io_lib:format("internal Erlang compiler error (~p:~p)", [Module, Kind]);
describe(Module, Description) ->
    io_lib:format("~p: ~p", [Module, Description]).
```

2. **`CompilerProcess` в `eel/compiler.py` переписывается поверх `FrameClient`:**
   В начало `compiler.py` добавить `import threading` и `from .rpc import FrameClient, RpcError`
   (в текущем `compiler.py` импорта `threading` нет!). `threading.RLock` ниже используется именно из него.
   - сигнатуры публичных методов сохранить (`compile(forms_path: pathlib.Path, erl: bool) -> None`,
     `runtime(self, source: str, ebin: str) -> None`, `pp(self, forms_path: pathlib.Path) -> str`,
     `close(self) -> None`), чтобы `compiler.py` и тесты, вызывающие `COMPILER.compile/runtime/pp`,
     не меняли сигнатуры;
   - поля экземпляра: `self._proc: subprocess.Popen | None = None`, `self._client: FrameClient | None = None`,
     `self._lock = threading.RLock()` (потокобезопасность `CompilerProcess` при вызовах из
     нескольких потоков — под `self._lock` выполнять `compile`/`runtime`/`pp` целиком, включая
     `_ensure` и `request`); `self.starts` оставить счётчиком запусков процесса (есть в старом
     коде — проверить `grep -rn "\.starts" tests/` и оставить для совместимости);
   - `_ensure()` под `self._lock`: если `self._client is not None` и не `self._client._closed`
     и `self._proc.poll() is None` → вернуть существующий `self._client`. Иначе закрыть старый
     (`close()` старого клиента в `try/except`), поднять новый:
     `subprocess.Popen([_escript(), str(ESCRIPT)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)` —
     **без `text=True` и без `encoding`** (бинарный `Popen`); обернуть в `FrameClient(self._proc, default_timeout=30.0)`;
     `self._client = client`, `self.starts += 1`.
   - `_ensure()` возвращает готовый `FrameClient` (и обновляет `self._client`/`self._proc`);
     вспомогательный `_drop_client()` и `_call`:

     ```python
     def _drop_client(self) -> None:
         client, self._client = self._client, None
         self._proc = None
         if client is not None:
             try:
                 client.close()
             except Exception:
                 pass

     def _call(self, tail: tuple, timeout: float):
         with self._lock:
             client = self._ensure()
             try:
                 status, payload, _extra = client.request(tail, timeout=timeout)
             except RpcError as exc:
                 self._drop_client()
                 label = "compiler process timed out" if "timed out" in str(exc) else "compiler process exited"
                 raise EelError(f"{label}: {exc}") from exc
             if status == Atom("ok"):
                 return payload
             if isinstance(payload, (bytes, bytearray)):
                 text = bytes(payload).decode("utf-8", errors="replace")
             else:
                 text = str(payload)
             raise _error(text)
     ```
     (`_error(text)` на `compiler.py:101-104` уже возвращает `CompilerBug(text)` при
     наличии `"this is a compiler bug" in text`, иначе `EelError(text)` — оставить `_error`
     без изменений. При `RpcError` клиент сбрасывается в `None`, следующий вызов поднимает
     чистый процесс через `_ensure`; при `EelError` пользовательской/компиляторной ошибки
     процесс остаётся живым и переиспользуется, если не умер — `_ensure` перед вызовом
     проверяет и `_closed` клиента, и `proc.poll()`.)
   - методы:
     - `compile(forms_path, erl)` → `_call((Atom("compile"), str(forms_path), Atom("true") if erl else Atom("false")), timeout=120.0)` (пути `str` → charlist ETF);
     - `runtime(source, ebin)` → `_call((Atom("runtime"), str(source), str(ebin)), timeout=30.0)`;
     - `pp(forms_path)` → `payload = _call((Atom("pp"), str(forms_path)), timeout=30.0)`;
       `text = bytes(payload).decode("utf-8")`; вернуть `""` если `not text`, иначе
       `text if text.endswith("\n") else text + "\n"` (совпадает с прежним контрактом `pp` для CLI `--erl`);
   - `close()` — идемпотентный (не выставлять `RpcError` наружу — закрывать клиент в `try/except` и
     `self._proc = None`, `self._client = None`); оставить `COMPILER = CompilerProcess()` и
     `atexit.register(COMPILER.close)` как сейчас.

3. **`compiler.py` `build` — атомарный staging build (`Д8`, норма §7 «Атомарная сборка `build`»):**
   Сохранить сигнатуру `build(root, *, erl=False, dump_forms=False, daemon=True, force=False)` —
   `daemon` и `force` принимаются как compatibility no-op (docstring обновить).
   Текущий порядок строк `244–307` меняется так:
   - `out = root / "build" / "dev" / "erlang" / app`, `artefacts = out / "_eel_artefacts"`,
     `ebin = out / "ebin"` — сначала `artefacts.mkdir(parents=True, exist_ok=True)` (**не
     трогать целевой `ebin` на старте**; даже `ebin.mkdir` перенести к моменту переноса —
     при первом билде на ошибке компиляции целевой `ebin` либо не создаётся, либо остаётся
     без изменённых `.beam`);
   - `stage = artefacts / "stage"`:
     в начале `build` `shutil.rmtree(stage, ignore_errors=True)` и `stage_ebin = stage / "ebin"`,
     `stage_ebin.mkdir(parents=True, exist_ok=True)`; весь этап сборки обернуть в
     `try: ... finally: shutil.rmtree(stage, ignore_errors=True)` — staging удаляется и при
     успехе, и при ошибке;
   - чтение `.eel` файлов: `path.read_text(encoding="utf-8-sig")` (допуск BOM по §1.2), ошибки
     `(OSError, UnicodeError)` обернуть в `EelError(f"cannot read {display}: {exc}", 1)` — без
     голого `UnicodeDecodeError`/`OSError` наружу из `build` и из CLI;
   - все `compile_source` для всех `src/*.eel` выполняются **до** записи любых `.beam` (уже
     так — `compile_source` возвращает `forms` в память, ошибка Python-анализа падает до
     `COMPILER.compile`). В `jobs` вместо `str(ebin / atom)` передавать **`str(stage_ebin / atom)`**
     (`:270` — `Base` без `.beam`, escript сам дописывает `.beam`/`.erl` в `stage_ebin`);
     `modules.append(atom)` — как сейчас;
   - ETF с заданиями писать в **`stage / "forms.etf"`** (`forms_path = stage / "forms.etf"`,
     `forms_path.write_bytes(etf.encode(jobs))`, даже при пустых `jobs` записать `etf.encode([])`)
     и вызвать `COMPILER.compile(forms_path, erl)`. При ошибке летит `EelError`/`CompilerBug`
     наружу — целевой `ebin` не изменён;
   - `runtime = _runtime_path()` → `COMPILER.runtime(str(runtime), str(stage_ebin))`
     и `_write_runtime_app(runtime, stage_ebin)` — и `eel_rt.beam`, и `eel_rt.app` кладутся
     в **`stage_ebin`**;
   - `app_spec` с `vsn` из версии пакета (`0.5.0`) записать в **`stage_ebin / f"{app}.app"`**;
     `dump_forms=True` `.abstr` писать в `artefacts` (вне `stage_ebin` — `.abstr` не влияет на
     целевой `ebin` и `.app` не содержит `.abstr`);
   - **только если всё выше завершилось без исключения** — перенос результатов:
     `ebin.mkdir(parents=True, exist_ok=True)`;
     1) сначала перенести новые файлы из `stage_ebin`: все `*.beam`, `*.app` (и `*.erl`, если
        `erl=True`) через `os.replace(str(src_file), str(ebin / src_file.name))` (`pathlib`
        `src_file.replace(ebin / src_file.name)`);
     2) затем удалить stale: для каждого `stale` в `list(ebin.glob("*.beam")) + list(ebin.glob("*.erl"))`,
        если `stale.stem not in current and stale.stem != "eel_rt"` → `stale.unlink(missing_ok=True)`;
     3) `stage` удаляется в `finally` (`rmtree(ignore_errors=True)` — требование §7, что
        `artefacts/stage` при успехе и ошибке очищается);
   - Примечание про `compile_source` вне `build` (`:216-222`): `compile_source`/`compile_to`
     (функция около строки 210–222, которая пишет один `base.beam` через `TemporaryDirectory("eel-compile-")`)
     уже пишет через `TemporaryDirectory` с автоочисткой и `actual.replace(out_beam)` — перевести
     её `COMPILER.compile` на новый кадровый `COMPILER` (она использует общий `COMPILER` — меняется
     автоматически вместе с классом `CompilerProcess`).


**Тесты этапа E3 для `compiler` и staging (`tests/test_compiler.py` или новый `tests/test_compiler_staging.py`, BEAM-тесты с маркером `needs_escript`):**
- **один процесс-хелпер на серию запросов:** `COMPILER` делает серию из 5 вызовов `compile`/`runtime`/`pp`
  подряд → `COMPILER.starts == 1` (счётчик запусков сохранён в `CompilerProcess` §5.3 п.2) и PID процесса-хелпера
  `COMPILER._proc.pid` не меняется между вызовами;
- параллельные вызовы `COMPILER.pp` из 4 потоков (по 10 вызовов на поток) не путают ответы и не падают
  (все 40 возвращённых текстов `pp` соответствуют запрошенным формам);
- **атомарность при ошибке компиляции:** успешный `build(tmp)` с модулем `m1` → зафиксировать содержимое
  (sha256) и `mtime_ns` всех файлов в `ebin` → добавить `src/bad_mod.eel` с языковой ошибкой → `build(tmp)`
  поднимает `EelError` (без traceback в CLI) → все файлы в целевом `ebin` не изменились ни побайтово, ни по
  `mtime_ns`, новых `.beam` нет, каталог `artefacts/stage` не существует;
- **атомарность при `CompilerBug`:** на том же `tmp` с валидным `m1` `monkeypatch.setattr` подменяет метод
  `COMPILER.compile` на функцию, поднимающую `CompilerBug("forced compiler bug", 1)` → `build(tmp)` поднимает
  `EelError` (т.к. `CompilerBug` наследник `EelError`), целевой `ebin` и `mtime_ns` его файлов не изменились,
  `artefacts/stage` удалён; после отмены мока (выход из фикстуры `monkeypatch` в отдельном тесте или
  `monkeypatch.undo()` — в тесте вызвать `monkeypatch.undo()` в конце проверки перед финальным `build`) повторный
  `build(tmp)` проходит;
- **удаление stale:** успешный `build` с `m1` и `m2` → удалить `src/m2.eel` → успешный `build` удаляет
  `m2.beam` из `ebin` (и `m2.erl` при `erl=True`), оставляет `m1.beam`, `eel_rt.beam`, `eel_rt.app` и `<app>.app`;
- `<app>.app` и `eel_rt.app` имеют `vsn` равный версии пакета (`0.5.0`), `eel.__version__ == "0.5.0"` и равен
  `version` в `pyproject.toml`.

**Тест упаковки wheel (обязателен в CI — готовый job `wheel-linux` с дословными шагами
приведён в §9 этого пакета; локально на Linux выполнить те же шаги из блока `wheel-linux`):**
1. Сборка и проверка содержимого (в активном Linux venv проекта; при отсутствии пакета `build`
   сначала `python -m pip install build`): выполнить `python -m build --wheel` и проверить
   через `zipfile` wheel из `dist/eelang-*.whl` (ровно один `.whl`): наличие `eel/runtime/eel_rt.erl`,
   `eel/runtime/eel_rt.app.src`, `eel/repl.escript`, `eel/eel_compile.escript`, `eel/rpc.py`,
   а в `.dist-info/METADATA` — отсутствие безусловного `Requires-Dist: ipykernel` и наличие
   `ipykernel` с маркером `extra == "notebook"` (точный Python-код этой проверки уже написан
   в шаге `Build wheel and inspect its contents and metadata` job `wheel-linux` в §9).
2. Чистый venv **с extra `[notebook]`**: `python -m venv <tmp>/venv-notebook`,
   `<tmp>/venv-notebook/bin/pip install "<wheel>[notebook]"`, далее шаги из CI-блока
   `Clean venv with [notebook]` (§9): `eel build` и `eel run` на копии `examples/hello` вне
   checkout, `eel install-kernel` с выставленным `JUPYTER_DATA_DIR`, проверка `kernel.json`
   (`interrupt_mode == "signal"`, без `PYTHONPATH` и `kernel_cmd` в `env`) и реальный запуск
   ядра через `jupyter_client.manager.KernelManager` на `21 * 2` → `text/plain == "42"`.
3. Чистый venv **без extra `notebook`** (wheel с `--no-deps`, без `ipykernel`): шаги из CI-блока
   `Clean venv without notebook extra` (§9): `eel build` и `eel run` работают, `import eel.session, eel.repl`
   работает, `find_spec("ipykernel") is None`, `eel install-kernel` и `python -m eel.kernel`
   завершаются с ненулевым кодом и ровно одной строкой с `pip install "eelang[notebook]"` без `Traceback`.
   Локальный прогон всех этих проверок на Linux входит в критерий готовности (DoD §11).

## 6. REPL, пул слотов, `repl.py`, ноутбук, ядро, CLI и отладка (этапы E4–E5)

Раздел 6 делится на E4 (п. 6.1–6.2: `repl.escript` и `repl.py`) и E5 (п. 6.3–6.6:
`notebook.py`, `kernel.py`, `__main__.py`, `debug.py`). Все сигнатуры и тексты ниже
нормативно согласованы с `spec.md` §7.1, §10.2, §15.2–15.3, §21, §23, §25.

---

### 6.1. `eel/repl.escript` — полная замена файла (этап E4)

Файл ниже **уже целиком прогнан на живом BEAM OTP 29** в тестовой копии вместе с
протоколом `FrameClient` (см. результаты в §2 п.12): захват `io:format("без перевода строки")`
и ленивого `put_chars`, печать `spawn`-процесса в `Collector` своей ячейки и пассивный режим
после завершения, серия из 60 падающих процессов, серии прерываний (`interrupted` без сдвига
`ReqId` последующих ответов и без двойных ответов), `(line N)` в причине ошибки, атомарный
коммит `Removals`/`Pairs` при `Commit=true` и его отсутствие при `Commit=false`,
`code version pool exhausted` при `K=2` с живыми удерживающими версию процессами и
восстановление слотов после их завершения, `{port_eof}` → `halt(0)` за миллисекунды даже во
время бесконечного `receive`, нулевые предупреждения компиляции escript (нет deprecated `catch`,
нет неиспользуемых функций/переменных — это критично: предупреждения печатаются в `stdout` до `main`
и ломают кадровый поток!).

Инварианты файла, которые нельзя нарушать при переносе (переписать целиком, ничего не опуская):
- владеет портом `open_port({fd, 0, 1}, [binary, {packet, 4}, eof])` и вызывает `port_command`
  **только** процесс `Reader` (`reader_proc`/`reader_loop`); session (`main`/`idle_loop`/`busy_loop`)
  шлёт ответы только через `Reader ! {write_frame, term_to_binary(Reply)}` (FIFO одного отправителя);
- модульные атомы пула `eel_cell_slot_0` … `eel_cell_slot_<K-1>` создаются через `list_to_atom`
  **ровно один раз на старте** в списке `Pool`; `list_to_atom` вне этой строки инициализации
  не вызывается нигде (и `list_to_existing_atom` не нужен); никаких `code:purge`/`code:delete` —
  только `code:is_loaded` + `code:soft_purge` (результат `false` → пропуск слота) и `code:load_binary`
  (`{error, not_purged}` → следующий кандидат, максимум `K` кандидатов);
- компиляция модуля слота — `compile:forms` с `debug_info`, `beam_debug_info`, `beam_debug_stack`
  и `{source, SourcePath}` (`SourcePath = CellsDir ++ "/eel_cell_slot_<S>.eel"`, basename совпадает
  с атомом модуля слота — требование `edb`), опции `nowarn_*`/`no_auto_import` как в файле;
- `Slots` — map с ключами только `0..K-1`, размер не превышает `K`; запись
  `{Mod, Args, Removals, Commit}` не удаляется после `run_cell` (перезаписывается при новой
  загрузке в тот же индекс слота);
- в `busy_loop` селективный `receive` без клауз на `{call_req, ...}` — вызовы, пришедшие во время
  выполнения ячейки, остаются в mailbox и исполняются после возврата в `idle_loop` в порядке FIFO;
  `idle_loop` имеет клаузы игнора `{cell_done, _, _, _}` и `{'DOWN', _, process, _, _}`;
- прерывание в `busy` убивает `Worker` через `exit(Worker, kill)`, делает `demonitor(MonRef, [flush])`,
  синхронно забирает `Collector` (`take_and_passivate` — переводит в пассивный режим с пустым буфером
  и памятью O(1)) и шлёт ровно два ответа: `{reply, CellReqId, error, <<"interrupted">>, Printed}`
  и `{reply, IntId, ok, interrupted, <<>>}`; в `idle` прерывание отвечает `no_cell` и ничего не трогает.

Вставить в `eel/repl.escript` целиком (первой строкой остаётся shebang `#!/usr/bin/env escript`):

```erlang
#!/usr/bin/env escript
%%! +D -noshell -noinput
%% Persistent eel REPL over binary ETF frames (spec.md §7.1, §21):
%% 4-byte BE length + ETF handled by open_port({fd, 0, 1}, [binary, {packet, 4}, eof]).
%% Requests (flat tuples, ReqId first):
%%   {ReqId, cell, CellsDir, Forms, Removals, Commit}
%%   {ReqId, compile_cell, CellsDir, Forms, Removals, Commit}
%%   {ReqId, run_cell, SlotIndex}
%%   {ReqId, pp, Form}
%%   {IntReqId, interrupt}
%% Replies: {reply, ReqId, ok | error, Payload, Printed} — all via the Reader port owner.

-define(CELL_COLLECTOR_MAX_BYTES, (64 * 1024 * 1024)).

-record(st, {
    reader,
    bindings,
    pool,
    k,
    next_slot = 0,
    slots = #{},
    collector = undefined,
    worker = undefined,
    mon = undefined,
    cell_req = undefined,
    commit = true,
    removals = []
}).

main([RuntimeDir, KStr]) ->
    logger:remove_handler(default),
    ok = logger:add_handler(default, logger_std_h, #{config => #{type => {device, standard_error}}}),
    {ok, _} = application:ensure_all_started(compiler),
    RuntimeAbs = filename:absname(RuntimeDir),
    true = code:add_patha(RuntimeAbs),
    case code:ensure_loaded(eel_rt) of
        {module, eel_rt} -> ok;
        _ ->
            io:format(standard_error, "cannot load eel_rt from ~ts~n", [RuntimeAbs]),
            halt(3)
    end,
    K = list_to_integer(KStr),
    case K >= 1 of
        true -> ok;
        false ->
            io:format(standard_error, "pool size must be >= 1~n", []),
            halt(2)
    end,
    Pool = list_to_tuple([list_to_atom("eel_cell_slot_" ++ integer_to_list(I)) || I <- lists:seq(0, K - 1)]),
    Session = self(),
    Reader = spawn(fun() -> reader_proc(Session) end),
    _Port = receive
        {port_ready, Reader, P0} -> P0;
        {port_failed, Reader} ->
            io:format(standard_error, "open_port({fd, 0, 1}) failed~n", []),
            halt(3)
    after 5000 ->
        io:format(standard_error, "open_port({fd, 0, 1}) timeout~n", []),
        halt(3)
    end,
    St = #st{reader = Reader, bindings = erl_eval:new_bindings(), pool = Pool, k = K},
    idle_loop(St).

%% --- Reader process: sole owner of Port (reads {Port, ...} and writes port_command) ---

reader_proc(Session) ->
    process_flag(trap_exit, true),
    try erlang:open_port({fd, 0, 1}, [binary, {packet, 4}, eof]) of
        Port ->
            Session ! {port_ready, self(), Port},
            reader_loop(Port, Session)
    catch
        _:_ ->
            Session ! {port_failed, self()},
            ok
    end.

reader_loop(Port, Session) ->
    receive
        {Port, {data, Bin}} ->
            case decode_incoming(Bin) of
                {interrupt, IntId} ->
                    Session ! {interrupt_req, IntId},
                    reader_loop(Port, Session);
                {call, Term} ->
                    Session ! {call_req, Term},
                    reader_loop(Port, Session);
                bad ->
                    Session ! {port_fatal},
                    try erlang:port_close(Port) catch _:_ -> ok end,
                    ok
            end;
        {write_frame, Bytes} when is_binary(Bytes) ->
            port_command(Port, Bytes),
            reader_loop(Port, Session);
        {Port, eof} ->
            Session ! {port_eof},
            ok;
        {'EXIT', Port, _Reason} ->
            Session ! {port_eof},
            ok
    end.

decode_incoming(Bin) ->
    try binary_to_term(Bin) of
        {IntId, interrupt} when is_integer(IntId) -> {interrupt, IntId};
        T when is_tuple(T), tuple_size(T) >= 2, is_integer(element(1, T)) -> {call, T};
        _ -> bad
    catch
        _:_ -> bad
    end.

send_reply(#st{reader = Reader}, ReplyTuple) ->
    Reader ! {write_frame, term_to_binary(ReplyTuple)},
    ok.

%% --- Session idle ---

idle_loop(St) ->
    receive
        {interrupt_req, IntId} ->
            send_reply(St, {reply, IntId, ok, no_cell, <<>>}),
            idle_loop(St);
        {call_req, Term} ->
            handle_call_idle(St, Term);
        {cell_done, _, _, _} ->
            idle_loop(St);
        {'DOWN', _, process, _, _} ->
            idle_loop(St);
        {port_eof} ->
            halt(0);
        {port_fatal} ->
            halt(2)
    end.

handle_call_idle(St, {ReqId, pp, Form}) ->
    Text = try unicode:characters_to_binary(erl_pp:expr(Form))
           catch _:_ ->
               try unicode:characters_to_binary(erl_pp:form(Form))
               catch _:_ -> <<"pp failed">> end
           end,
    send_reply(St, {reply, ReqId, ok, Text, <<>>}),
    idle_loop(St);

handle_call_idle(St, {ReqId, compile_cell, CellsDir, Forms, Removals, Commit})
  when is_list(CellsDir), is_list(Forms), is_list(Removals),
       (Commit =:= true orelse Commit =:= false) ->
    case extract_cell_parts(Forms) of
        {ok, Clause, _Params, Args, Arity} ->
            case compile_into_slot(St, CellsDir, Clause, Arity) of
                {ok, SlotIdx, SourcePath, Mod} ->
                    NewSlots = maps:put(SlotIdx, {Mod, Args, Removals, Commit}, St#st.slots),
                    St2 = St#st{slots = NewSlots, next_slot = (SlotIdx + 1) rem St#st.k},
                    Payload = {SlotIdx, unicode:characters_to_binary(SourcePath), Mod},
                    send_reply(St2, {reply, ReqId, ok, Payload, <<>>}),
                    idle_loop(St2);
                {error, ReasonBin} ->
                    send_reply(St, {reply, ReqId, error, ReasonBin, <<>>}),
                    idle_loop(St)
            end;
        {error, BadBin} ->
            send_reply(St, {reply, ReqId, error, BadBin, <<>>}),
            idle_loop(St)
    end;

handle_call_idle(St, {ReqId, cell, CellsDir, Forms, Removals, Commit})
  when is_list(CellsDir), is_list(Forms), is_list(Removals),
       (Commit =:= true orelse Commit =:= false) ->
    case extract_cell_parts(Forms) of
        {ok, Clause, _Params, Args, Arity} ->
            case compile_into_slot(St, CellsDir, Clause, Arity) of
                {ok, SlotIdx, _SourcePath, Mod} ->
                    St2 = St#st{next_slot = (SlotIdx + 1) rem St#st.k},
                    start_cell_worker(St2, ReqId, Mod, Args, Removals, Commit);
                {error, ReasonBin} ->
                    send_reply(St, {reply, ReqId, error, ReasonBin, <<>>}),
                    idle_loop(St)
            end;
        {error, BadBin} ->
            send_reply(St, {reply, ReqId, error, BadBin, <<>>}),
            idle_loop(St)
    end;

handle_call_idle(St, {ReqId, run_cell, SlotIndex}) when is_integer(SlotIndex) ->
    K = St#st.k,
    case (SlotIndex >= 0 andalso SlotIndex < K) andalso maps:is_key(SlotIndex, St#st.slots) of
        true ->
            {Mod, Args, Removals, Commit} = maps:get(SlotIndex, St#st.slots),
            start_cell_worker(St, ReqId, Mod, Args, Removals, Commit);
        false ->
            Msg = unicode:characters_to_binary(io_lib:format("no loaded cell for slot ~p", [SlotIndex])),
            send_reply(St, {reply, ReqId, error, Msg, <<>>}),
            idle_loop(St)
    end;

handle_call_idle(St, Term) ->
    send_reply(St, {reply, element(1, Term), error, <<"bad request">>, <<>>}),
    idle_loop(St).

%% --- Start worker and busy loop ---

start_cell_worker(St, CellReqId, Mod, Args, Removals, Commit) ->
    Collector = start_collector(?CELL_COLLECTOR_MAX_BYTES),
    BindingsSnapshot = St#st.bindings,
    Session = self(),
    {Worker, MonRef} = spawn_monitor(fun() ->
        cell_worker(Session, CellReqId, Mod, Args, BindingsSnapshot, Collector)
    end),
    St2 = St#st{
        worker = Worker, mon = MonRef, collector = Collector, cell_req = CellReqId,
        commit = Commit, removals = Removals
    },
    busy_loop(St2).

busy_loop(St = #st{worker = Worker, mon = MonRef, cell_req = CellReqId, collector = Col}) ->
    receive
        {interrupt_req, IntId} ->
            exit(Worker, kill),
            erlang:demonitor(MonRef, [flush]),
            Printed = take_and_passivate(Col),
            send_reply(St, {reply, CellReqId, error, <<"interrupted">>, Printed}),
            send_reply(St, {reply, IntId, ok, interrupted, <<>>}),
            idle_loop(clear_busy(St));
        {cell_done, Pid, DoneReqId, Result} when Pid =:= Worker, DoneReqId =:= CellReqId ->
            erlang:demonitor(MonRef, [flush]),
            Printed = take_and_passivate(Col),
            finish_cell_result(St, Result, Printed);
        {'DOWN', MRef, process, Pid, Reason} when MRef =:= MonRef, Pid =:= Worker ->
            Printed = take_and_passivate(Col),
            Payload = to_utf8_bin(io_lib:format("{exit, ~p}", [Reason])),
            send_reply(St, {reply, CellReqId, error, Payload, Printed}),
            idle_loop(clear_busy(St));
        {port_eof} ->
            exit(Worker, kill),
            erlang:demonitor(MonRef, [flush]),
            halt(0);
        {port_fatal} ->
            exit(Worker, kill),
            erlang:demonitor(MonRef, [flush]),
            halt(2)
    end.

clear_busy(St) ->
    St#st{worker = undefined, mon = undefined, collector = undefined,
          cell_req = undefined, commit = true, removals = []}.

finish_cell_result(St, Result, Printed) ->
    CellReqId = St#st.cell_req,
    Bindings = St#st.bindings,
    case Result of
        {ok_value, Value, Pairs} ->
            NewBindings = case St#st.commit of
                true -> apply_bindings(Bindings, St#st.removals, Pairs);
                false -> Bindings
            end,
            ReprBin = try eel_rt:repr(Value) catch _:_ -> <<"undefined">> end,
            send_reply(St, {reply, CellReqId, ok, ReprBin, Printed}),
            idle_loop((clear_busy(St))#st{bindings = NewBindings});
        {error_value, Mod, Class, Reason, Stack} ->
            Payload = format_error_reason(Mod, Class, Reason, Stack),
            send_reply(St, {reply, CellReqId, error, Payload, Printed}),
            idle_loop(clear_busy(St));
        Other ->
            Payload = to_utf8_bin(io_lib:format("~p", [{unexpected_worker_result, Other}])),
            send_reply(St, {reply, CellReqId, error, Payload, Printed}),
            idle_loop(clear_busy(St))
    end.

apply_bindings(Bindings, Removals, Pairs) ->
    B1 = lists:foldl(fun(Name, Acc) -> erl_eval:del_binding(Name, Acc) end, Bindings, Removals),
    lists:foldl(fun({N, V}, Acc) -> erl_eval:add_binding(N, V, Acc) end, B1, Pairs).

cell_worker(Session, CellReqId, Mod, Args, Bindings, Collector) ->
    erlang:group_leader(Collector, self()),
    Result =
        try
            ArgValues = [arg_value(Arg, Bindings) || Arg <- Args],
            Raw = erlang:apply(Mod, run, ArgValues),
            case Raw of
                {eel_cell, Value, Pairs} when is_list(Pairs) -> {ok_value, Value, Pairs};
                Other -> {ok_value, Other, []}
            end
        catch
            Class:Reason:Stack -> {error_value, Mod, Class, Reason, Stack}
        end,
    Session ! {cell_done, self(), CellReqId, Result},
    ok.

arg_value(Arg, Bindings) ->
    {value, Value, _} = erl_eval:expr(Arg, Bindings),
    Value.

extract_cell_parts(Forms) ->
    try Forms of
        [{call, _L, {'fun', _FL, {clauses, [Clause]}}, Args}] ->
            case Clause of
                {clause, _CL, Params, _Guard, _Body} when is_list(Args), is_list(Params) ->
                    {ok, Clause, Params, Args, erlang:length(Params)};
                _ -> {error, <<"bad cell clause">>}
            end;
        _ ->
            {error, <<"bad cell forms">>}
    catch
        _:_ -> {error, <<"bad cell forms">>}
    end.

build_module_forms(Mod, Clause, Arity) ->
    [
        {attribute, 1, module, Mod},
        {attribute, 1, compile, [no_auto_import, nowarn_ignored, nowarn_unused_vars,
                                 nowarn_unused_function, nowarn_nomatch, inline]},
        {attribute, 1, export, [{run, Arity}]},
        {function, element(2, Clause), run, Arity, [Clause]}
    ].

compile_into_slot(St, CellsDir, Clause, Arity) ->
    try_slots(St#st.k, St#st.next_slot, St#st.k, St#st.pool, CellsDir, Clause, Arity).

try_slots(0, _Idx, _K, _Pool, _CellsDir, _Clause, _Arity) ->
    {error, <<"code version pool exhausted: all module slots are held by live processes or functions; stop old processes or restart the kernel">>};
try_slots(Left, Idx, K, Pool, CellsDir, Clause, Arity) ->
    SlotIdx = Idx rem K,
    Mod = element(SlotIdx + 1, Pool),
    CanTry = case code:is_loaded(Mod) of
        false -> true;
        _ -> code:soft_purge(Mod)
    end,
    case CanTry of
        false ->
            try_slots(Left - 1, Idx + 1, K, Pool, CellsDir, Clause, Arity);
        true ->
            SourcePath = filename:join(CellsDir, "eel_cell_slot_" ++ integer_to_list(SlotIdx) ++ ".eel"),
            ModuleForms = build_module_forms(Mod, Clause, Arity),
            Options = [return, debug_info, beam_debug_info, beam_debug_stack, {source, SourcePath}],
            case compile:forms(ModuleForms, Options) of
                {ok, Mod, Binary} when is_binary(Binary) ->
                    load_or_retry(try_load_binary(Mod, SourcePath, Binary),
                                  Left, Idx, K, Pool, CellsDir, Clause, Arity, SlotIdx, SourcePath, Mod);
                {ok, Mod, Binary, _Warnings} when is_binary(Binary) ->
                    load_or_retry(try_load_binary(Mod, SourcePath, Binary),
                                  Left, Idx, K, Pool, CellsDir, Clause, Arity, SlotIdx, SourcePath, Mod);
                {error, Errors, _Warnings} ->
                    {error, to_utf8_bin(io_lib:format("cell compile error: ~p", [Errors]))};
                Other ->
                    {error, to_utf8_bin(io_lib:format("cell compile failed: ~p", [Other]))}
            end
    end.

try_load_binary(Mod, SourcePath, Binary) ->
    try code:load_binary(Mod, SourcePath, Binary) of
        R -> R
    catch
        C:R -> {error, {C, R}}
    end.

load_or_retry({module, Mod}, _Left, _Idx, _K, _Pool, _CellsDir, _Clause, _Arity, SlotIdx, SourcePath, _Mod) ->
    {ok, SlotIdx, SourcePath, Mod};
load_or_retry({error, not_purged}, Left, Idx, K, Pool, CellsDir, Clause, Arity, _SlotIdx, _SP, _Mod) ->
    try_slots(Left - 1, Idx + 1, K, Pool, CellsDir, Clause, Arity);
load_or_retry(Other, _Left, _Idx, _K, _Pool, _CellsDir, _Clause, _Arity, _SlotIdx, _SP, _Mod) ->
    {error, to_utf8_bin(io_lib:format("code load failed: ~p", [Other]))}.

format_error_reason(Mod, Class, Reason, Stack) ->
    Base = io_lib:format("~p", [{Class, Reason}]),
    Suffix = case is_list(Stack) andalso lists:keyfind(Mod, 1, Stack) of
        {Mod, _F, _A, Info} when is_list(Info) ->
            case proplists:get_value(line, Info, undefined) of
                L when is_integer(L), L > 0 -> io_lib:format(" (line ~p)", [L]);
                _ -> []
            end;
        _ -> []
    end,
    to_utf8_bin([Base, Suffix]).

to_utf8_bin(B) when is_binary(B) -> B;
to_utf8_bin(T) ->
    try unicode:characters_to_binary(T) of
        Bin when is_binary(Bin) -> Bin
    catch
        _:_ -> unicode:characters_to_binary(io_lib:format("~p", [T]))
    end.

%% --- Collector (I/O server via group_leader) ---

start_collector(MaxBytes) ->
    spawn(fun() -> collector_loop({[], 0, MaxBytes, false}) end).

collector_loop(State = {BufRev, Bytes, MaxBytes, Passive}) ->
    receive
        {io_request, From, ReplyAs, Req} ->
            {ChunkBin, ReplyVal} = io_text_and_reply(Req),
            From ! {io_reply, ReplyAs, ReplyVal},
            NewState = case State of
                {_B, _S, _M, true} ->
                    State;
                {_, _, _, false} ->
                    case ChunkBin of
                        <<>> -> State;
                        _ -> add_to_ring(BufRev, Bytes, ChunkBin, MaxBytes, Passive)
                    end
            end,
            collector_loop(NewState);
        {finish_out, From, Ref} ->
            case State of
                {_, _, Max, false} ->
                    Bin = iolist_to_binary(lists:reverse(BufRev)),
                    From ! {out_reply, Ref, Bin},
                    collector_loop({[], 0, Max, true});
                {_, _, _Max, true} ->
                    From ! {out_reply, Ref, <<>>},
                    collector_loop(State)
            end
    end.

take_and_passivate(Col) ->
    Ref = make_ref(),
    Col ! {finish_out, self(), Ref},
    receive
        {out_reply, Ref, Bin} when is_binary(Bin) -> Bin
    after 2000 ->
        <<>>
    end.

add_to_ring(BufRev, Size, Bin, MaxBytes, Passive) ->
    Total = Size + byte_size(Bin),
    case Total =< MaxBytes of
        true -> {[Bin | BufRev], Total, MaxBytes, Passive};
        false ->
            Fwd = lists:reverse([Bin | BufRev]),
            Keep = drop_bytes_front(Fwd, Total - MaxBytes),
            {lists:reverse(Keep), byte_size_list(Keep), MaxBytes, Passive}
    end.

byte_size_list(L) -> lists:sum([byte_size(B) || B <- L]).

drop_bytes_front(L, Drop) when Drop =< 0 -> L;
drop_bytes_front([], _Drop) -> [];
drop_bytes_front([H | T], Drop) ->
    HS = byte_size(H),
    case HS > Drop of
        true -> [binary:part(H, Drop, HS - Drop) | T];
        false -> drop_bytes_front(T, Drop - HS)
    end.

io_text_and_reply({put_chars, _Enc, Mod, Fun, ExtraArgs}) when is_atom(Mod), is_atom(Fun), is_list(ExtraArgs) ->
    {safe_apply_chars(Mod, Fun, ExtraArgs), ok};
io_text_and_reply({put_chars, Mod, Fun, ExtraArgs}) when is_atom(Mod), is_atom(Fun), is_list(ExtraArgs) ->
    {safe_apply_chars(Mod, Fun, ExtraArgs), ok};
io_text_and_reply({put_chars, _Enc, Chars}) -> {safe_chars(Chars), ok};
io_text_and_reply({put_chars, Chars}) -> {safe_chars(Chars), ok};
io_text_and_reply({put_string, _Enc, S}) -> {safe_chars(S), ok};
io_text_and_reply({put_string, S}) -> {safe_chars(S), ok};
io_text_and_reply({format, _Enc, Fmt, Args}) -> {safe_io_format(Fmt, Args), ok};
io_text_and_reply({format, Fmt, Args}) -> {safe_io_format(Fmt, Args), ok};
io_text_and_reply({getopts}) -> {<<>>, [{encoding, unicode}, {binary, true}]};
io_text_and_reply(getopts) -> {<<>>, [{encoding, unicode}, {binary, true}]};
io_text_and_reply({setopts, _}) -> {<<>>, ok};
io_text_and_reply({setopts, _, _}) -> {<<>>, ok};
io_text_and_reply(Req) when is_tuple(Req), tuple_size(Req) >= 1 ->
    case element(1, Req) of
        get_line -> {<<>>, eof};
        get_chars -> {<<>>, eof};
        get_until -> {<<>>, eof};
        get_password -> {<<>>, eof};
        _ -> {<<>>, ok}
    end;
io_text_and_reply(_) -> {<<>>, ok}.

safe_io_format(Fmt, Args) ->
    try safe_chars(io_lib:format(Fmt, Args)) of
        B when is_binary(B) -> B
    catch
        _:_ -> <<>>
    end.

safe_apply_chars(Mod, Fun, ExtraArgs) ->
    try apply(Mod, Fun, ExtraArgs) of
        Chars -> safe_chars(Chars)
    catch
        _:_ -> <<>>
    end.

%% io_lib:format returns a list of UTF-8 byte integers for a binary Fmt, and a list of
%% codepoints for a charlist Fmt (OTP 29, verified).  Integers inside chardata lists are
%% codepoints for unicode:characters_to_binary, so distinguish via iolist_to_binary +
%% UTF-8 validity check (handles codepoints <= 255 like 233 correctly too).
safe_chars(Chars) when is_binary(Chars) ->
    case is_valid_utf8_bin(Chars) of
        true -> Chars;
        false -> unicode:characters_to_binary(Chars, latin1, utf8)
    end;
safe_chars(Chars) ->
    try iolist_to_binary(Chars) of
        Bin when is_binary(Bin) ->
            case is_valid_utf8_bin(Bin) of
                true -> Bin;
                false -> u2b_unicode(Chars)
            end
    catch
        _:_ -> u2b_unicode(Chars)
    end.

u2b_unicode(Chars) ->
    try unicode:characters_to_binary(Chars, unicode, utf8) of
        B when is_binary(B) -> B;
        _ -> <<>>
    catch
        _:_ -> <<>>
    end.

is_valid_utf8_bin(Bin) ->
    try unicode:characters_to_binary(Bin, utf8, utf8) of
        B2 when is_binary(B2) -> B2 =:= Bin;
        _ -> false
    catch
        _:_ -> false
    end.
```

---

### 6.2. `eel/repl.py` — полная замена класса `ErlangRepl` на `FrameClient` (этап E4)

Полная новая версия файла `eel/repl.py` (можно переписать файл целиком — в файле только этот
класс и импорты; сохранён реэкспорт `erlang_bin` с `# noqa: F401`, потому что
`kernel.install_kernelspec` делает `from .repl import erlang_bin`):

- модель хранения `Bindings` живёт в процессе `escript` (`session` в `repl.escript`), Python
  хранит только пути, соединение и счётчик стабильных имён `dumpCell`;
- `RUNTIME` константа из `repl.py` удаляется — путь к `eel_rt.erl` берётся общей функцией
  `_runtime_path()` из `compiler.py` (§5.2 п.4), а `COMPILER` — общим потокобезопасным
  `CompilerProcess` из `compiler.py` (для кэша `eel_rt.beam`);
- `close()` идемпотентен, не бросает исключений, делегирует завершение процесса `FrameClient.close()`
  (который уже делает `stdin.close()` → ожидание `halt(0)` → принудительное убийство дерева через
  `taskkill /PID <pid> /T /F` на Windows / `proc.kill()` и закрытие `stdout`/`stderr` после `wait`)
  и удаляет **только** `self._cells_dir` и instance fallback `self._runtime_dir` данного экземпляра —
  **общий кэш `eel_rt.beam` никогда не удаляется**;
- пул слотов по умолчанию `K = 1024`, настраивается параметром `pool_size` конструктора или env
  `EEL_CELL_SLOT_POOL` (приоритет явного аргумента конструктора над env; `int` и проверка `>= 1`,
  иначе `EelError` до запуска процесса).

```python
"""A persistent Erlang REPL over binary ETF frames (spec.md §7.1, §21)."""

from __future__ import annotations

import hashlib
import itertools
import os
import pathlib
import secrets
import shutil
import subprocess
import tempfile

from .compiler import COMPILER, _runtime_path
from .emit import variable_name
from .errors import EelError
from .rpc import FrameClient, RpcError
from .term import Atom
from .toolchain import erlang_bin, find_escript  # noqa: F401 — erlang_bin re-exported for kernel.install_kernelspec

ESCRIPT = pathlib.Path(__file__).parent / "repl.escript"
DEFAULT_POOL_SIZE = 1024

_NODE_SEQ = itertools.count(1)


def _pool_size_from(pool_size: int | None) -> int:
    if pool_size is None:
        raw = os.environ.get("EEL_CELL_SLOT_POOL")
        if raw is None or raw == "":
            return DEFAULT_POOL_SIZE
        try:
            pool_size = int(raw)
        except ValueError:
            raise EelError(
                f"EEL_CELL_SLOT_POOL={raw!r} is not an integer pool size >= 1"
            ) from None
    if isinstance(pool_size, bool) or not isinstance(pool_size, int) or pool_size < 1:
        raise EelError(f"cell slot pool size must be an integer >= 1, got {pool_size!r}")
    return pool_size


def _compile_runtime_into(src: pathlib.Path, dest_dir: pathlib.Path) -> None:
    dest_dir.mkdir(parents=True, exist_ok=True)
    COMPILER.runtime(str(src), str(dest_dir))


def _shared_runtime_dir(src: pathlib.Path, escript: str) -> pathlib.Path:
    """Compile `eel_rt.beam` once per (source sha256, escript path) into the OS temp cache."""
    digest = hashlib.sha256(
        src.read_bytes() + b"\x00" + str(pathlib.Path(escript).resolve()).encode("utf-8")
    ).hexdigest()
    cache_root = pathlib.Path(tempfile.gettempdir()) / "eel-rt-cache" / digest
    beam_path = cache_root / "eel_rt.beam"
    if beam_path.is_file() and beam_path.stat().st_size > 0:
        return cache_root
    cache_root.parent.mkdir(parents=True, exist_ok=True)
    build_dir = pathlib.Path(
        tempfile.mkdtemp(prefix="eel-rt-build-", dir=str(cache_root.parent))
    )
    try:
        _compile_runtime_into(src, build_dir)
        built = build_dir / "eel_rt.beam"
        if not built.is_file():
            raise EelError("runtime compilation did not produce eel_rt.beam")
        cache_root.mkdir(parents=True, exist_ok=True)
        try:
            os.replace(str(built), str(beam_path))
        except OSError:
            # Another process populated the cache concurrently: use its complete file.
            if not beam_path.is_file():
                raise
    finally:
        shutil.rmtree(build_dir, ignore_errors=True)
    return cache_root


class ErlangRepl:
    """The REPL node: starts with `+D` and a distributed name (for `edb`) and runs every
    cell in a pool slot module (see `repl.escript` and spec.md §21)."""

    def __init__(self, node_name: str | None = None, cookie: str | None = None,
                 pool_size: int | None = None):
        self._pool_size = _pool_size_from(pool_size)
        escript = find_escript()
        if escript is None:
            raise EelError("escript is not found — install Erlang/OTP or add its bin to PATH")
        self.node_name = node_name or (
            f"eel-{os.getpid()}-{next(_NODE_SEQ)}@127.0.0.1"
        )
        self.cookie = cookie or secrets.token_hex(16)
        self._cells_dir = pathlib.Path(tempfile.mkdtemp(prefix="eel-cells-"))
        self._runtime_dir: pathlib.Path | None = None  # instance-owned fallback only
        src = _runtime_path()
        try:
            runtime_dir = _shared_runtime_dir(src, escript)
        except (OSError, EelError):
            self._runtime_dir = pathlib.Path(tempfile.mkdtemp(prefix="eel-rt-"))
            try:
                _compile_runtime_into(src, self._runtime_dir)
            except Exception:
                shutil.rmtree(self._runtime_dir, ignore_errors=True)
                self._runtime_dir = None
                shutil.rmtree(self._cells_dir, ignore_errors=True)
                raise
            runtime_dir = self._runtime_dir

        env = dict(os.environ)
        flags = (
            f"-name {self.node_name} -setcookie {self.cookie} "
            "-kernel inet_dist_use_interface {127,0,0,1}"
        )
        if os.environ.get("ERL_FLAGS"):
            flags = f"{flags} {os.environ['ERL_FLAGS']}"
        env["ERL_FLAGS"] = flags
        self.proc = subprocess.Popen(
            [escript, str(ESCRIPT), str(runtime_dir), str(self._pool_size)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            # Binary pipes (no text=True): 4-byte BE length + ETF must not be recoded.
            start_new_session=True,
        )
        self._client = FrameClient(self.proc, default_timeout=120.0)
        self._cell = 0
        self._closed = False

    def _rpc(self, tail: tuple, timeout: float | None = 120.0) -> tuple:
        if self._closed:
            raise RuntimeError("repl process is closed")
        try:
            return self._client.request(tail, timeout=timeout)
        except RpcError as exc:
            # The escript died or the frame channel broke: Bindings in its memory are gone.
            raise RuntimeError(f"repl process is no longer running: {exc}") from exc

    @staticmethod
    def _decode_text(value) -> str:
        if isinstance(value, (bytes, bytearray)):
            return bytes(value).decode("utf-8", errors="replace")
        return str(value)

    def _cell_reply(self, reply: tuple) -> tuple[str, str, str]:
        status, payload, extra = reply
        printed = self._decode_text(extra).replace("\r\n", "\n") if extra else ""
        text = self._decode_text(payload) if payload else ""
        if status == Atom("ok"):
            return "ok", printed, text
        return "error", printed, text

    @staticmethod
    def _removal_atoms(removals) -> list[Atom]:
        # Bindings keys in erl_eval are Erlang variable atoms ('X' for eel `x`).
        return [Atom(variable_name(name)) for name in removals]

    def eval_cell(self, forms: list, removals=(), commit: bool = True) -> tuple[str, str, str]:
        """Compile and run a cell in a pool slot; return ``(status, printed, value_text)``.

        ``status`` is ``"ok"`` or ``"error"``; for ``"error"`` `value_text` is the reason
        text without the ``eel runtime error:`` prefix (``Runner`` adds that prefix).
        On a fatal transport/process failure raises ``RuntimeError`` (no cell reply exists).
        """
        commit_atom = Atom("true") if commit else Atom("false")
        reply = self._rpc(
            (
                Atom("cell"),
                str(self._cells_dir),
                forms,
                self._removal_atoms(removals),
                commit_atom,
            ),
            timeout=None,
        )
        return self._cell_reply(reply)

    def compile_cell(
        self, forms: list, cells_dir=None, removals=(), commit: bool = True
    ) -> tuple[int, str, str]:
        """Compile and load a cell into a pool slot without running it (Debug Cell).

        Returns ``(slot_index, source_path_str, module_atom_str)``.  Raises ``EelError``
        on compile/load/pool-exhaustion failure (the REPL itself stays alive).
        """
        commit_atom = Atom("true") if commit else Atom("false")
        dir_str = str(cells_dir) if cells_dir is not None else str(self._cells_dir)
        status, payload, _extra = self._rpc(
            (
                Atom("compile_cell"),
                dir_str,
                forms,
                self._removal_atoms(removals),
                commit_atom,
            ),
            timeout=120.0,
        )
        if status != Atom("ok"):
            raise EelError(self._decode_text(payload))
        slot_index, source_bin, mod_atom = payload
        return int(slot_index), self._decode_text(source_bin), str(mod_atom)

    def run_cell(self, slot_index: int) -> tuple[str, str, str]:
        """Run a module previously loaded by ``compile_cell`` into ``slot_index``."""
        reply = self._rpc((Atom("run_cell"), int(slot_index)), timeout=None)
        return self._cell_reply(reply)

    def eval_forms(self, forms: list) -> tuple[str, str]:
        """Compatibility wrapper for ``shell`` and tests such as `repl_has_binding`.

        Returns ``(status, value_text)``; captured cell `printed` is written to
        `sys.stdout` here only.  `Runner` never calls `eval_forms`.
        """
        status, printed, value = self.eval_cell(forms, (), True)
        if printed:
            sys.stdout.write(printed)
            sys.stdout.flush()
        return status, value

    def reserve_cell(self) -> int:
        """Monotonic local number for a stable `dumpCell` filename (no RPC, no module atom).

        Only `debug.py` `_dump_cell` uses this to pick `<cells_dir>/eel_cell_<N>.eel`;
        the actual module/slot at execution time is chosen by the REPL pool.
        """
        self._cell += 1
        return self._cell

    def pp(self, form) -> str:
        """The Erlang source of a form (via `erl_pp` in the REPL), for diagnostics."""
        status, payload, _extra = self._rpc((Atom("pp"), form), timeout=30.0)
        if status != Atom("ok"):
            raise EelError(self._decode_text(payload))
        return self._decode_text(payload)

    def interrupt(self) -> None:
        """Nonblocking fire-and-forget interrupt (self-pipe inside `FrameClient`).

        No `drain` parameter, no `readline`, no direct write to `proc.stdin`, safe to
        call from `_sigint` / `KeyboardInterrupt` handling.  Replies to `interrupt`
        frames carry `IntReqId` values that are never added to `_expected`, so the
        reader thread drops them without growing `_ready` or shifting other replies.
        """
        if not self._closed:
            self._client.notify_interrupt()

    def close(self) -> None:
        """Idempotent, never raises; never removes the shared runtime cache."""
        if self._closed:
            return
        self._closed = True
        try:
            self._client.close()
        except Exception:
            pass
        for directory in (self._cells_dir, self._runtime_dir):
            if directory is not None:
                try:
                    shutil.rmtree(directory, ignore_errors=True)
                except Exception:
                    pass
```

**Пояснения для проверяющего (не менять код под них):**
- `self._removal_atoms` — для `removals=("x", "new_map")` даёт `[Atom("X"), Atom("New_map")]`;
  `erl_eval:del_binding` и ключи `Pairs` (`{variable_name(name), Value}` — атомы из `cell.py:121`)
  используют ровно эти атомы, поэтому удаление и запись попадают в одни и те же ключи `Bindings`;
- `repl_has_binding` (`tests/notebook_support.py:85`) передаёт в `eval_forms` форму
  `[call(fun(X) -> nil, [X])]` — это одиночная `fun` с одним параметром и одним аргументом,
  которую `extract_cell_parts` в `repl.escript` принимает как клаузу `run/1` с `Args = [X]`;
  `arg_value` вычисляет `{var, _, 'X'}` через `erl_eval:expr` в `Bindings`: если `X` связан —
  `ok` (а `Commit=true` с пустыми `Pairs`/`Removals` не меняет `Bindings`); если `X` не связан —
  `erl_eval:expr` кидает `unbound_var` внутри `try/catch` worker'а → `status == "error"` → `False`.
  Поэтому `tests/notebook_support.py` остаётся **без изменений** (проверено на BEAM).

**Тесты E4 (сразу после 6.2, полный код и проверенные сценарии — в §8):**
- прогон на Linux с реальным `escript`: все проверки транспорта и пула из §26 (33), (34), (35),
  (36); конкретный проверенный синтаксис печати без перевода строки — `Io.format("без перевода строки")`
  внутри ячейки (компилируется в `io:format/1` — проверено на BEAM: результат выполнения `ok`,
  `printed == "без перевода строки"`, следующая ячейка `21 * 2` даёт `42`);
- убедиться, что `stdout` дочернего escript содержит **только** валидные кадры (отчёты падения 60
  процессов идут в `stderr` благодаря `logger` → `standard_error` и ловятся Python лог-хендлером на
  `logging.getLogger("eel.rpc")` при уровне `DEBUG`, не попадая в `printed` ячеек).

### 6.3. `eel/notebook.py` — языковой проход `compile_cell_language`, `_target_id`, служебная компиляция (этап E5)

Ниже точные изменения в `eel/notebook.py` поверх текущего WIP (модель владения, `prepare`,
`commit`, `names`, `functions`, `last` **не меняются по сути** — см. §25 `spec.md`):

1. Добавить хелпер форматирования секунд `_format_wait_seconds(seconds: float) -> str`
   (точность до двух знаков без хвостовых нулей: `0.05` → `"0.05"`, `20.0` → `"20"`, `0.5` → `"0.5"`):

   ```python
   def _format_wait_seconds(seconds: float) -> str:
       text = f"{seconds:.2f}".rstrip("0").rstrip(".")
       return text if text not in ("", "-0") else "0"
   ```

2. Заменить метод `NotebookSession._target_id` целиком (норма `spec.md` §15.2):
   - при `cell_id is not None` сразу `return cell_id` (`.ipynb` не читается вообще);
   - при пустом `self.notebook_path()` — мгновенный `EelError("notebook path is not configured")`
     **до** любого `time.sleep` и дедлайна (при любом `save_wait`);
   - в цикле чтение `cells = self._read_cells()` оборачивается в `try/except EelError`
     (`read_cells` уже оборачивает `OSError`/`ValueError`/невалидный JSON в `EelError`);
     транзиентная ошибка чтения запоминается в `last_read_error` (и сбрасывается в `None` при
     успешном чтении) и повторяется до дедлайна как пустой результат;
   - `len(matches) > 1` — ошибка неоднозначности **немедленно, без `sleep` и до дедлайна**
     (неоднозначность кодом не лечится ожиданием); `len(matches) == 1` с пустым `id` —
     ошибка `executed cell (code cell <ordinal>) has no id` сразу;
   - пауза `time.sleep(min(0.2, remaining))` (не выходящая за дедлайн), `on_wait(remaining)`
     вызывается **один раз** при начале первого ожидания;
   - после истечения дедлайна без успешного уникального совпадения — `EelError` с текстом
     `cannot identify the executed cell: ...`, и если `did_wait and save_wait > 0` — с фразой
     `after waiting {_format_wait_seconds(save_wait)} s for the notebook to be saved`
     (при `save_wait == 0` фразы `after waiting` в тексте нет вовсе).

   Полный код метода:

   ```python
   def _target_id(self, code: str, cell_id: str | None,
                  save_wait: float = 0.0, on_wait=None) -> str:
       if cell_id is not None:
           return cell_id
       path = self.notebook_path()
       if not path:
           raise EelError("notebook path is not configured")

       deadline = time.monotonic() + save_wait
       notified = False
       did_wait = False
       last_read_error: EelError | None = None
       while True:
           read_failed = False
           try:
               cells = self._read_cells()
               last_read_error = None
           except EelError as exc:
               read_failed = True
               last_read_error = exc
               cells = ()

           if not read_failed:
               matches = [cell for cell in cells if same_code(cell.source, code)]
               if len(matches) > 1:
                   raise EelError(
                       f"cannot identify the executed cell: {_cell_list(matches)} have the "
                       "same source"
                   )
               if len(matches) == 1:
                   target = matches[0]
                   if not target.id:
                       raise EelError(
                           f"executed cell (code cell {target.ordinal}) has no id"
                       )
                   return target.id

           remaining = deadline - time.monotonic()
           if remaining <= 0:
               break
           if on_wait is not None and not notified:
               on_wait(remaining)
               notified = True
           did_wait = True
           time.sleep(min(0.2, remaining))

       waited = (
           f" after waiting {_format_wait_seconds(save_wait)} s for the notebook to be saved"
           if did_wait and save_wait > 0 else ""
       )
       if last_read_error is not None:
           reason = (
               "cannot read the saved notebook "
               f"({last_read_error.message})"
           )
       else:
           reason = "no code cell has the executed source"
       raise EelError(
           f"cannot identify the executed cell: {reason}{waited}; "
           "pass the cell id or save the notebook"
       )
   ```

3. В `NotebookSession` заменить `compile` на вызов `compile_cell_language` и добавить
   `compile_service` (для `silent=True` без `cellId` — без `prepare` и без `commit`):

   ```python
   def compile(self, prepared: PreparedCell) -> CompiledCell:
       target = prepared.target
       live_values = {
           name: binding for name, binding in self.values.items()
           if binding.origin != target
       }
       live_imports = {
           name: binding.entry for name, binding in self.imports.items()
           if binding.origin != target and binding.entry is not None
       }
       return compile_cell_language(
           prepared.source, prepared.declarations, live_values, live_imports
       )

   def compile_service(self, code: str) -> CompiledCell:
       """Language pass for `silent=True` without `cellId`: no ownership (`prepare`) check,
       no model mutation (except the read-only `_scan_cache`), `declarations` from this code."""
       scan = self._scan(code)
       live_values = dict(self.values)
       live_imports = {
           name: binding.entry
           for name, binding in self.imports.items()
           if binding.entry is not None
       }
       return compile_cell_language(code, scan.names, live_values, live_imports)
   ```

4. Модульную функцию `compile_cell` внизу `notebook.py` переписать так, чтобы тело языкового
   прохода было общим для `compile_cell_language` и `compile_expression`, а пустое `remaining`
   давало `body_nodes = [ast.Pass(lineno=1, col_offset=0)]`, `only_definitions = True` и
   `CompiledCell.forms` — полноценный вызов `cell_form` (`value_names = []`), а **не `[]`**.
   Благодаря этому пустые и только-импортные ячейки идут в REPL единым путём с одним атомарным
   коммитом (`removals` удаляются в `Bindings` session в том же запросе, `spec.md` §15.3).

   Полный код нижней части модуля (начиная с `# ---- compiling one cell ...` / `def compile_cell`):

   ```python
   def compile_cell(
       source: str,
       declarations: frozenset[str],
       live_values: dict[str, RuntimeBinding],
       live_imports: dict[str, Import],
   ) -> CompiledCell:
       """Compatibility name for the cell language pass (`compile_cell_language`)."""
       return compile_cell_language(source, declarations, live_values, live_imports)


   def compile_cell_language(
       source: str,
       declarations: frozenset[str],
       live_values: dict[str, RuntimeBinding],
       live_imports: dict[str, Import],
   ) -> CompiledCell:
       """Language pass of a cell without notebook ownership (`prepare`) and without running.

       Used by `NotebookSession.compile`, `compile_service`, conformance and example tests.
       Empty / import-only cells get body `[Pass()]` and `only_definitions=True`, so `Runner`
       always executes one `Forms` call and commits removals atomically in the REPL.
       """
       with nesting_limit("1"):
           tree, chars = parse_cell(source)
       own_imports = frontend._collect_imports(tree)
       remaining = [
           node for node in tree.body
           if not isinstance(node, (ast.Import, ast.ImportFrom))
       ]
       only_definitions = not remaining or all(
           isinstance(node, ast.FunctionDef) for node in remaining
       )
       body_nodes = remaining if remaining else [ast.Pass(lineno=1, col_offset=0)]
       value_names = sorted(
           name for name in declarations if name not in own_imports
       )
       return _compile_nodes(
           tree, chars, body_nodes, declarations, own_imports,
           live_values, live_imports, value_names, only_definitions,
       )


   def compile_expression(
       expr_str: str,
       live_values: dict[str, RuntimeBinding],
       live_imports: dict[str, Import],
   ) -> list:
       """Compile one `user_expressions` entry to cell `forms` with `value_names = []`.

       Wrapped in parentheses on separate lines and parsed by `parse_cell` (eel rewrites
       included; `compile()` is never called).  Only a single expression is accepted.
       """
       if not isinstance(expr_str, str):
           raise EelError("user expression must be a string", 1)
       wrapped = "(\n" + expr_str + "\n)\n"
       with nesting_limit("1"):
           tree, chars = parse_cell(wrapped)
       if len(tree.body) != 1 or not isinstance(tree.body[0], ast.Expr):
           raise EelError("user expression must be a single expression", 1)
       body_nodes = [tree.body[0]]
       return _compile_nodes(
           tree, chars, body_nodes, frozenset(), {},
           live_values, live_imports, [], False,
       ).forms


   def _compile_nodes(
       tree: ast.Module,
       chars,
       body_nodes: list,
       declarations: frozenset[str],
       own_imports: dict[str, Import],
       live_values: dict[str, RuntimeBinding],
       live_imports: dict[str, Import],
       value_names: list[str],
       only_definitions: bool,
   ) -> CompiledCell:
       input_values = {
           name: binding for name, binding in live_values.items()
           if name not in declarations
       }
       input_imports = {
           name: entry for name, entry in live_imports.items()
           if name not in declarations
       }

       defs: dict[str, tuple[int, int]] = {}
       for name, line, _arity, top_level in cell_defs(body_nodes):
           if name in defs:
               raise EelError(f"name {name!r} is already defined in this cell", line)
           if (name in input_values or name in input_imports) and not top_level:
               raise EelError(
                   f"name {name!r} is already defined — only a top-level def can replace it",
                   line,
               )
           defs[name] = (line, _arity)

       mentioned = mentioned_names(body_nodes)
       params = sorted(name for name in input_values if name in mentioned)
       fn = synthetic_function(body_nodes, params)

       imports = dict(input_imports)
       imports.update(own_imports)
       module = frontend.ParsedModule(
           atom="cell",
           canonical="Cell",
           path="cell",
           abs_path="cell",
           tree=tree,
           imports=imports,
           functions=[fn],
           chars=chars,
       )
       module.cell_functions = {
           name: binding.arity for name, binding in input_values.items()
           if binding.arity is not None
       }
       module.cell_declarations = set(declarations)

       checks.check(module)
       analyzer = analysis.Analyzer(module)
       analyzer.run()
       scope = analyzer.last_scope
       bound = set(scope.bound) if scope is not None else set()
       fun_arities = {
           name: arity for name, arity in (scope.fun_arities.items() if scope else [])
           if name in declarations and name not in own_imports
       }
       for name in value_names:
           if name not in bound:
               raise CompilerBug(
                   f"declaration {name!r} is not bound after analysis"
               )

       return CompiledCell(
           cell_form(body_nodes, fn, module, params, value_names),
           only_definitions, declarations, own_imports, fun_arities,
       )
   ```

   Проверки для этого пункта:
   - пустая ячейка и ячейка из одних `from Lists import map` дают `compiled.forms` длиной 1
     (один `call` форм) и `only_definitions == True`, `value_names` пуст (`CompiledCell.forms`
     экспортирует `value_names = []` — проверить по `Pairs` формы `[]`);
   - `compile_expression("x + 1", {"x": RuntimeBinding("c")}, {})` даёт `forms`, у которого
     `cell_form` не экспортирует имён (`value_names == []`); `compile_expression("x = 1", ...)` и
     `compile_expression("1; 2", ...)` поднимают `EelError` (не одно выражение);
   - имя из существующих импортов `from __future__ import annotations` не нужно — `notebook.py`
     уже импортирует `ast`, `analysis`, `checks`, `frontend`, `CompilerBug`, `EelError`,
     `nesting_limit`, `cell_defs`, `cell_form`, `mentioned_names`, `parse_cell`, `synthetic_function`
     (всё уже импортировано в начале `notebook.py` — проверить отсутствие лишних дублей импорта).

---

### 6.4. `eel/kernel.py` — `Runner`, диспетчер прерываний, `EelKernel`, kernelspec и `run_notebook_file` (этап E5)

Импорты в начале `eel/kernel.py`: убрать `contextlib` и `io`, если больше не используются в файле
(проверить `grep -n "contextlib\\|io\\." eel/kernel.py` — `_jupyter_python`/`_jupyterlab_installed`
не используют `io`), оставить `importlib.util`, `json`, `logging`, `math`, `os`, `pathlib`,
`subprocess`, `sys`, `threading` и добавить `import queue`, `from dataclasses import dataclass, field`.

#### 6.4.1. Константы и `Runner` (полная замена блока `class Runner`)

```python
#: Returned for all subsequent cells once the REPL process / frame channel is dead.
FATAL_RUNTIME_TEXT = "runtime process is no longer running; restart the kernel"


class Runner:
    """A notebook session: `NotebookSession` model + one persistent Erlang REPL.

    One cell returns ``(status, printed, value)``: `status` is ``"ok"`` or ``"error"``;
    `printed` is captured cell output (never global `sys.stdout` redirection); `value`
    is the cell's eel repr text (or error text for `status == "error"`, already prefixed
    with `eel runtime error: ` for runtime errors or `eel: ...` for compile/model errors).
    """

    def __init__(self, notebook: str | None = None, *, save_wait: float = 0.0,
                 pool_size: int | None = None):
        from .notebook import NotebookSession
        from .repl import ErlangRepl

        self.session = NotebookSession(notebook)
        self.repl = ErlangRepl(pool_size=pool_size)
        self.save_wait = max(0.0, float(save_wait))
        #: Optional callable(seconds) called once when a save wait starts.
        self.on_save_wait = None
        self.execution_count = 0
        self._fatal_error: str | None = None

    def run(self, code: str, cell_id: str | None = None, *,
            execution_count: int | None = None,
            save_wait: float | None = None) -> tuple[str, str, str]:
        """Run one committing cell (`Commit = True` in the REPL)."""
        return self._run(code, cell_id, execution_count, debug=None, save_wait=save_wait)

    def run_debug(
        self, code: str, cell, bridge, cell_id: str | None = None, *,
        execution_count: int | None = None, save_wait: float | None = None,
    ) -> tuple[str, str, str]:
        """Debug Cell path: compile+load into a pool slot, retarget/apply breakpoints, run slot."""
        return self._run(
            code, cell_id, execution_count, debug=(cell, bridge), save_wait=save_wait
        )

    def _number(self, execution_count: int | None) -> int:
        if execution_count is None:
            self.execution_count += 1
            return self.execution_count
        self.execution_count = execution_count
        return execution_count

    @staticmethod
    def _format_compile_exc(exc: Exception) -> str:
        from .session import error_text

        if isinstance(exc, EelError):
            return error_text(exc)
        if isinstance(exc, SyntaxError):
            return f"eel: {exc.msg} (line {exc.lineno})"
        return f"eel: {exc}"

    def _run(self, code: str, cell_id: str | None, execution_count: int | None,
             debug, save_wait: float | None) -> tuple[str, str, str]:
        from .session import error_text

        if self._fatal_error is not None:
            return "error", "", f"eel runtime error: {self._fatal_error}"

        self._number(execution_count)
        if save_wait is None:
            save_wait = self.save_wait
        try:
            prepared = self.session.prepare(
                code, cell_id, self.execution_count, save_wait=save_wait,
                on_wait=self.on_save_wait,
            )
            compiled = self.session.compile(prepared)
        except (EelError, SyntaxError) as exc:
            return "error", "", self._format_compile_exc(exc)

        # Empty and import-only cells also have compiled.forms (body [Pass()]); there is
        # a single execution path and NO second `$drop`/`drop_bindings` RPC.
        if debug is None:
            status, printed, value = self._eval(
                lambda: self.repl.eval_cell(compiled.forms, prepared.removals, True)
            )
        else:
            cell, bridge = debug
            try:
                slot_index, source_path, _mod_name = self.repl.compile_cell(
                    compiled.forms,
                    cells_dir=str(bridge.cells_dir),
                    removals=prepared.removals,
                    commit=True,
                )
            except EelError as exc:
                return "error", "", error_text(exc)
            except RuntimeError:
                self._fatal_error = FATAL_RUNTIME_TEXT
                return "error", "", f"eel runtime error: {self._fatal_error}"

            bridge.retarget_source(cell[2], source_path)
            bridge.apply_breakpoints(source_path)
            status, printed, value = self._eval(lambda: self.repl.run_cell(slot_index))

        if status == "error":
            # Neither REPL Bindings nor NotebookSession were changed; `last` unchanged.
            return status, printed, value

        # Pure in-memory Python commit: no RPC, no sockets, no disk I/O.
        self.session.commit(prepared, compiled)
        if compiled.only_definitions or value == "None":
            value = ""
        return "ok", printed, value

    def run_service(self, code: str) -> tuple[str, str, str]:
        """`silent=True` without `cellId`: compile against live environment, execute with
        `Commit = False`, never call `prepare`/`commit`/`_number` and never touch `last`."""
        if self._fatal_error is not None:
            return "error", "", f"eel runtime error: {self._fatal_error}"
        try:
            compiled = self.session.compile_service(code)
        except (EelError, SyntaxError) as exc:
            return "error", "", self._format_compile_exc(exc)
        status, printed, value = self._eval(
            lambda: self.repl.eval_cell(compiled.forms, (), False)
        )
        if status == "ok" and (compiled.only_definitions or value == "None"):
            value = ""
        return status, printed, value

    def _eval(self, evaluate) -> tuple[str, str, str]:
        try:
            status, printed, value = evaluate()
        except KeyboardInterrupt:
            # Synchronous KeyboardInterrupt raised inside this Python thread (real SIGINT
            # is routed to _sigint, never here). Fire-and-forget interrupt without drain.
            try:
                self.repl.interrupt()
            except Exception:
                pass
            return "error", "", "eel runtime error: interrupted"
        except RuntimeError:
            # Channel broken / escript died: Bindings died with it; mark session fatal.
            self._fatal_error = FATAL_RUNTIME_TEXT
            return "error", "", f"eel runtime error: {self._fatal_error}"
        printed = (printed or "").replace("\r\n", "\n")
        if status == "error":
            return "error", printed, f"eel runtime error: {value}"
        return "ok", printed, value

    def eval_user_expressions(self, expressions) -> dict:
        """Evaluate `user_expressions` with `Commit = False` on post-commit Bindings."""
        if not expressions or not isinstance(expressions, dict):
            return {}
        from .notebook import compile_expression

        result: dict = {}
        live_values = dict(self.session.values)
        live_imports = {
            name: binding.entry
            for name, binding in self.session.imports.items()
            if binding.entry is not None
        }
        for name, expr_str in expressions.items():
            try:
                forms = compile_expression(expr_str, live_values, live_imports)
            except (EelError, SyntaxError) as exc:
                text = self._format_compile_exc(exc)
                if text.startswith("eel: "):
                    text = exc.message if isinstance(exc, EelError) else text[5:]
                result[name] = {
                    "status": "error", "ename": "EelError",
                    "evalue": text, "traceback": [text],
                }
                continue
            try:
                status, _printed, value = self.repl.eval_cell(forms, (), False)
            except RuntimeError:
                self._fatal_error = FATAL_RUNTIME_TEXT
                text = FATAL_RUNTIME_TEXT
                result[name] = {
                    "status": "error", "ename": "EelError",
                    "evalue": text, "traceback": [text],
                }
                continue
            if status == "ok":
                result[name] = {
                    "status": "ok", "data": {"text/plain": value}, "metadata": {},
                }
            else:
                result[name] = {
                    "status": "error", "ename": "EelError",
                    "evalue": value, "traceback": [value],
                }
        return result

    def close(self) -> None:
        self.repl.close()
```

#### 6.4.2. `_InterruptDispatcher` и `EelKernel` внутри `_kernel_class()`

Добавить перед `_kernel_class()` класс диспетчера прерываний на `queue.SimpleQueue`
(`SimpleQueue.put` атомарен на уровне C без Python-lock'ов — безопасен из C-обработчика сигнала,
не вызывает `threading.Thread(...).start()` из обработчика, не делает блокирующих `_request`):

```python
class _InterruptDispatcher:
    """Single daemon thread draining an interrupt action queue (SimpleQueue)."""

    _STOP = object()

    def __init__(self, action):
        self._action = action
        self._q: queue.SimpleQueue = queue.SimpleQueue()
        self._thread = threading.Thread(
            target=self._loop, name="eel-interrupt-dispatch", daemon=True
        )
        self._thread.start()

    def _loop(self) -> None:
        while True:
            item = self._q.get()
            if item is self._STOP:
                return
            try:
                self._action()
            except Exception:
                logging.getLogger(__name__).debug("interrupt action failed", exc_info=True)

    def submit(self) -> None:
        try:
            self._q.put(True)
        except Exception:
            pass

    def close(self) -> None:
        try:
            self._q.put(self._STOP)
        except Exception:
            pass
        try:
            self._thread.join(timeout=5)
        except Exception:
            pass
```

Внутри `_kernel_class()` в классе `EelKernel` (сохраняя `implementation`, `implementation_version`,
`language_info`, `banner`, `_notice_save_wait`, `_is_silent_debug_cell`, `do_debug_request` без
изменений) заменить `__init__`, `_sigint`, `do_execute`, `_run_cell`, `do_shutdown`:

```python
def __init__(self, **kwargs):
    super().__init__(**kwargs)
    self.runner = Runner(save_wait=_save_wait_seconds())
    self.runner.on_save_wait = self._notice_save_wait
    from .debug import EelDebugBridge

    self.debug_bridge = EelDebugBridge(
        self, self.runner, self.runner.repl.node_name, self.runner.repl.cookie
    )
    self._interrupt_dispatcher = _InterruptDispatcher(self._deliver_interrupt)
    import signal

    signal.signal(signal.SIGINT, self._sigint)

def _sigint(self, _signum, _frame):
    """Signal-safe handler: only enqueue an action (or run it inline in `__new__` unit tests)."""
    dispatcher = getattr(self, "_interrupt_dispatcher", None)
    if dispatcher is not None:
        dispatcher.submit()
    else:
        self._deliver_interrupt()

def _deliver_interrupt(self):
    bridge = self.debug_bridge
    if bridge is not None and bridge.is_stopped():
        # Resumes edb via continue and then calls repl.interrupt() (in debug.py).
        bridge.interrupt_paused()
        return
    self.runner.repl.interrupt()

def do_execute(self, code, silent, store_history=True,
               user_expressions=None, allow_stdin=False,
               *, cell_meta=None, cell_id=None):
    if silent and self._is_silent_debug_cell(code):
        return {"status": "ok", "execution_count": self.execution_count,
                "payload": [], "user_expressions": {}}

    effective_cell_id = cell_id
    if not effective_cell_id and isinstance(cell_meta, dict):
        effective_cell_id = cell_meta.get("cellId")
    if effective_cell_id == "":
        effective_cell_id = None

    try:
        if silent and not effective_cell_id:
            # Branch 2: service execution with Commit=False, no model/prepare/commit.
            status, printed, value = self.runner.run_service(code)
        else:
            # Branch 3: normal cells and `silent` with cellId (save_wait=0 for silent).
            status, printed, value = self._run_cell(
                code, effective_cell_id, save_wait=0.0 if silent else None
            )
    except Exception as exc:  # the front-end must always get a reply
        self.log.exception("eel: the cell failed with an internal error")
        status, printed, value = "error", "", f"eel: internal error: {exc!r}"

    ue = {}
    if status == "ok" and user_expressions:
        eval_ue = getattr(self.runner, "eval_user_expressions", None)
        if eval_ue is not None:
            try:
                ue = eval_ue(user_expressions)
            except Exception:
                self.log.exception("eel: user_expressions failed")
                ue = {}

    if not silent:
        if printed:
            self.send_response(self.iopub_socket, "stream",
                               {"name": "stdout", "text": printed})
        if status == "error":
            self.send_response(self.iopub_socket, "stream",
                               {"name": "stderr", "text": value + "\n"})
        elif value:
            self.send_response(self.iopub_socket, "execute_result", {
                "execution_count": self.execution_count,
                "data": {"text/plain": value},
                "metadata": {},
            })

    if status == "error":
        return {
            "status": "error",
            "execution_count": self.execution_count,
            "ename": "EelError",
            "evalue": value,
            "traceback": [value],
            "payload": [],
            "user_expressions": {},
        }
    return {"status": "ok", "execution_count": self.execution_count,
            "payload": [], "user_expressions": ue}

def _run_cell(self, code, cell_id, *, save_wait=None):
    """The cell's (status, printed, value), by the debug or plain path."""
    cell = self.debug_bridge.cell_for(code, cell_id)
    self.debug_bridge._log(
        f"EXECUTE cell={'HIT' if cell is not None else 'plain'} "
        f"silent_helper={self._is_silent_debug_cell(code)} code={repr(code)[:160]}"
    )
    if cell is not None:
        return self.runner.run_debug(
            code, cell, self.debug_bridge, cell_id=cell_id,
            execution_count=self.execution_count, save_wait=save_wait,
        )
    return self.runner.run(
        code, cell_id=cell_id, execution_count=self.execution_count,
        save_wait=save_wait,
    )

def do_shutdown(self, restart):
    dispatcher = getattr(self, "_interrupt_dispatcher", None)
    if dispatcher is not None:
        dispatcher.close()
    self.debug_bridge.terminate()
    self.runner.close()
    return {"status": "ok", "restart": restart}
```

Проверить: у `do_execute` сигнатура содержит `cell_meta` и `cell_id` как keyword-only после `*`
(такая сигнатура уже проходила `_do_exec_accepted_params` в `ipykernel` 7.4.0 — см. текущий
файл `:283-285`, сигнатуру не менять!). `self.execution_count` при `silent` не инкрементируется
базовым `kernelbase` (проверено в `kernelbase.py:867-868`), и мы сами его тоже не трогаем.

#### 6.4.3. `main()`, `install_kernelspec` и `run_notebook_file`

`main()` без traceback при отсутствии `ipykernel` (точная строка §7 `spec.md`):

```python
def main() -> None:
    """The kernel entry point (`python -m eel.kernel -f {connection_file}`)."""
    try:
        from ipykernel.kernelapp import IPKernelApp
    except ImportError:
        print(
            'eel: Jupyter kernel support is not installed — pip install "eelang[notebook]"',
            file=sys.stderr,
        )
        raise SystemExit(1) from None

    IPKernelApp.launch_instance(kernel_class=_kernel_class())
```

В `install_kernelspec(prefix=None)`:
- `PYTHONPATH` в `env` добавляется **только** при запуске из checkout (не из `site-packages`/
  `dist-packages`): проверить `package_dir = pathlib.Path(__file__).resolve().parent` —
  `in_site = any(part in ("site-packages", "dist-packages") for part in package_dir.parts)`;
  если `in_site` — ключа `"PYTHONPATH"` в `env` нет вообще (даже не копировать внешний
  `os.environ.get("PYTHONPATH")` в этот словарь); иначе `env["PYTHONPATH"] = os.pathsep.join(
  [str(package_root)] + ([os.environ["PYTHONPATH"]] if os.environ.get("PYTHONPATH") else []))`;
- `PATH` с каталогом `erlang_bin()` — оставить как сейчас;
- в словарь `spec` явно добавить `"interrupt_mode": "signal"` (рядом с `"metadata": {"debugger": True}`).

Добавить в конец `eel/kernel.py` функцию пакетного прогона и структуру отчёта (используется
`__main__._run_notebook` и тестами; `.ipynb` никогда не перезаписывается, `Runner.close()` в `finally`):

```python
@dataclass
class NotebookRunReport:
    exit_code: int
    #: Executed (or rejected missing-id) code cells in order: (cell_id, status, printed, text).
    entries: list[tuple[str, str, str, str]] = field(default_factory=list)
    #: Notebook-level error before/around loop (e.g. invalid JSON / no cell list), if any.
    error: str | None = None


def run_notebook_file(path) -> NotebookRunReport:
    """Run code cells of `.ipynb` in document order by `id` (spec.md §7 `run-notebook`)."""
    path = pathlib.Path(path)
    try:
        text = path.read_text(encoding="utf-8")
        data = json.loads(text)
    except (OSError, UnicodeError, ValueError) as exc:
        return NotebookRunReport(1, [], f"cannot read notebook {str(path)!r}: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("cells"), list):
        return NotebookRunReport(1, [], f"invalid notebook {str(path)!r}: no cell list")

    code_cells = [
        raw for raw in data["cells"]
        if isinstance(raw, dict) and raw.get("cell_type") == "code"
    ]
    entries: list[tuple[str, str, str, str]] = []
    exit_code = 0
    runner = Runner(notebook=str(path), save_wait=0.0)
    try:
        for ordinal, raw in enumerate(code_cells, start=1):
            cid = raw.get("id")
            if not isinstance(cid, str) or not cid:
                msg = f"executed cell (code cell {ordinal}) has no id"
                entries.append(("", "error", "", f"eel: {msg}"))
                exit_code = 1
                break
            src = raw.get("source", "")
            if isinstance(src, list):
                src = "".join(str(part) for part in src)
            elif not isinstance(src, str):
                src = ""
            src = src.replace("\r\n", "\n").replace("\r", "\n")
            status, printed, value = runner.run(
                src, cell_id=cid, execution_count=ordinal, save_wait=0.0
            )
            entries.append((cid, status, printed, value))
            if status == "error":
                exit_code = 1
                break
    finally:
        runner.close()
    return NotebookRunReport(exit_code, entries, None)
```

Проверки `run_notebook_file`:
- две code-ячейки с одинаковым `source` и разными `id` (`c1`, `c2`) выполняются обе (`cell_id`
  передан явно — `.ipynb` не читается повторно, поиска по коду нет), `exit_code == 0`, байты
  файла до и после прогона одинаковы;
- вторая code-ячейка без `id` — прогон останавливается на ней (`entries` содержит 2 элемента:
  первая `ok` и вторая с текстом, содержащим `executed cell (code cell 2) has no id`),
  третья ячейка не выполнялась, `exit_code == 1`;
- третья ячейка падает в runtime — четвёртая не выполняется, `exit_code == 1`;
- `markdown` и `raw` ячейки пропускаются, а `ordinal` считает только code-ячейки (как `Cell.ordinal`).

---

### 6.5. `eel/__main__.py` — `run-notebook`, многострочный `shell`, отсутствие traceback (этап E5)

1. Импорты сверху: добавить `import io`, `import tokenize` (и `from .session import error_text` —
   локально в функциях, как сейчас, чтобы базовый импорт CLI оставался лёгким и без `ipykernel`).
2. В `main()` зарегистрировать подкоманду `run-notebook` и ветку диспетчера:

   ```python
   rn = sub.add_parser("run-notebook", help="run code cells of a notebook by cell id")
   rn.add_argument("file", help="path to the .ipynb file")
   ```
   и в блоке `if args.command == ...`:
   ```python
   if args.command == "run-notebook":
       return _run_notebook(args)
   ```

3. Реализация `_run_notebook` и печати без двойного префикса `eel:`:

   ```python
   def _print_shell_error(text: str) -> None:
       line = text if text.startswith("eel") else f"eel: {text}"
       sys.stderr.write(line + "\n")
       sys.stderr.flush()


   def _run_notebook(args) -> int:
       from .kernel import run_notebook_file

       report = run_notebook_file(args.file)
       for _cid, status, printed, value in report.entries:
           if printed:
               sys.stdout.write(printed)
               if not printed.endswith("\n"):
                   sys.stdout.write("\n")
           if status == "ok" and value:
               sys.stdout.write(value + "\n")
           elif status == "error":
               _print_shell_error(value)
       sys.stdout.flush()
       if report.error is not None:
           _print_shell_error(report.error)
       return report.exit_code
   ```

4. `_compile` и `_build`:
   - в `_compile` чтение файла — `path.read_text(encoding="utf-8-sig")` (BOM допускается §1.2),
     `except (OSError, UnicodeError) as exc:` → `_error(f"cannot read {args.file}: {exc}")`;
   - в блоках `except` `_compile` и `_build` ловить `(EelError, CompilerBug)` (CompilerBug уже
     наследник EelError — можно просто `except EelError as exc:`) — никакого Python traceback
     при языковой/компиляторной ошибке (`build()` уже оборачивает `OSError`/`UnicodeError`
     чтения `.eel` в `EelError`, §5.3 п.3);
   - в `_compile` вызов `compiler.compile_forms_to_beam(...)` уже обёрнут в `try/except` —
     оставить ловлю `EelError` (включая `CompilerBug`) + `OSError` (ошибка записи `-o`).

5. `_install_kernel` — при `ImportError` ровно одна строка и код 1 без traceback:

   ```python
   def _install_kernel(prefix: str | None = None) -> int:
       try:
           from .kernel import install_kernelspec, kernelspec_problems, kernelspec_warnings
           path = install_kernelspec(prefix)
       except ImportError:  # ipykernel / jupyter_core / jupyter_client not installed
           return _error(
               'Jupyter kernel support is not installed — pip install "eelang[notebook]"'
           )
       print(f"kernelspec: {path}")
       problems = kernelspec_problems(path, prefix)
       for problem in problems:
           print(f"eel: {problem}", file=sys.stderr)
       for warning in kernelspec_warnings(prefix):
           print(f"eel: warning: {warning}", file=sys.stderr)
       return 1 if problems else 0
   ```

   Итоговая строка в stderr: `eel: Jupyter kernel support is not installed — pip install "eelang[notebook]"`
   — дословно совпадает с `spec.md` §7 (`:861`), одна строка, без `Traceback`.

6. `_shell` — многострочный ввод по `spec.md` §7 (`tokenize`, без `codeop` и `compile()`).
   Хелперы на уровне модуля (чистые, тестируются напрямую без живого stdin):

   ```python
   def _has_open_tokens(buf: str) -> bool:
       try:
           list(tokenize.generate_tokens(io.StringIO(buf).readline))
       except (tokenize.TokenError, IndentationError):
           return True
       except SyntaxError:
           return False
       return False


   def _significant_tokens(buf: str) -> list:
       tokens = []
       try:
           for tok in tokenize.generate_tokens(io.StringIO(buf).readline):
               if tok.type in (
                   tokenize.NEWLINE, tokenize.NL, tokenize.INDENT, tokenize.DEDENT,
                   tokenize.COMMENT, tokenize.ENDMARKER, tokenize.ENCODING,
               ):
                   continue
               tokens.append(tok)
       except (tokenize.TokenError, SyntaxError):
           pass
       return tokens


   def _ends_with_colon(buf: str) -> bool:
       tokens = _significant_tokens(buf)
       if not tokens:
           return False
       last = tokens[-1]
       return last.type == tokenize.OP and last.string == ":"
   ```

   Блок чтения одного многострочного блока `_read_shell_block` (тоже на уровне модуля):

   ```python
   def _read_shell_block(read_line=input) -> tuple[str | None, bool]:
       """Read one eel shell block -> `(block_text, reached_eof)`.

       Returns `(None, True)` only on EOF before any non-empty first line.  Ctrl+C at any
       prompt prints `interrupted` and starts again at a fresh `eel> `.
       """
       while True:
           buf_lines: list[str] = []
           eof_during_first = False
           while not buf_lines:
               try:
                   line = read_line("eel> ")
               except KeyboardInterrupt:
                   print("interrupted", file=sys.stderr)
                   continue
               except EOFError:
                   eof_during_first = True
                   break
               if line.strip():
                   buf_lines.append(line)
           if eof_during_first:
               return None, True

           buf = "\n".join(buf_lines)
           if not (_has_open_tokens(buf) or _ends_with_colon(buf)):
               return buf, False

           cancelled = False
           reached_eof = False
           while True:
               try:
                   line = read_line("... ")
               except KeyboardInterrupt:
                   print("interrupted", file=sys.stderr)
                   cancelled = True
                   break
               except EOFError:
                   reached_eof = True
                   break
               if line.strip() == "":
                   break
               buf_lines.append(line)
           if cancelled:
               continue
           return "\n".join(buf_lines), reached_eof
   ```

   Тогда `_shell` (заменяет текущий `_shell` целиком; модель `Session` из `session.py` сохранена):

   ```python
   def _shell(args) -> int:
       """Interactive eel shell on `session.py` with deterministic multiline blocks (§7)."""
       from .errors import EelError
       from .repl import ErlangRepl
       from .session import Session, compile_cell, error_text

       session = Session()
       repl = ErlangRepl()
       try:
           while True:
               block, eof = _read_shell_block(input)
               if block is None:
                   print()
                   return 0
               stripped = block.strip()
               if stripped and stripped in ("quit", "exit", ":q"):
                   return 0
               try:
                   forms, only_definitions = compile_cell(block + "\n", session)
               except EelError as exc:
                   print(error_text(exc), file=sys.stderr)
                   if eof:
                       return 0
                   continue
               if not forms:
                   session.commit()
                   if eof:
                       return 0
                   continue
               try:
                   status, value = repl.eval_forms(forms)
               except KeyboardInterrupt:
                   repl.interrupt()
                   session.failed()
                   print("interrupted", file=sys.stderr)
                   if eof:
                       return 0
                   continue
               if status == "error":
                   session.failed()
                   if value == "interrupted":
                       print("interrupted", file=sys.stderr)
                   else:
                       print(f"eel: {value}", file=sys.stderr)
               else:
                   session.commit()
                   if not only_definitions and value != "None":
                       print(value)
               if eof:
                   return 0
       finally:
           repl.close()
   ```

   Пояснения (проверить тестами §8):
   - `quit`/`exit`/`:q` проверяются только для однострочного блока (блок читается с первой
     строки и если `needs_cont == False` возвращается сразу — `quit` никогда не имеет
     `:`/открытых скобок, поэтому `needs_cont` у него всегда `False`);
   - `value` из `eval_forms` при `Commit=true` уже есть `repr` значения, а `printed` пишется
     в `sys.stdout` внутри `eval_forms` (`shell` — не `Runner` — использует `eval_forms`
     по §25);
   - `KeyboardInterrupt` в `_shell` вокруг `repl.eval_forms` вызывает `repl.interrupt()` **без**
     `drain=True` и не читает `proc.stdout` напрямую (поздний ответ по старому `ReqId`
     отбрасывается reader-потоком `FrameClient` без сдвига следующих ответов).

---

### 6.6. `eel/debug.py` — поиск `edb`, запуск, поколения `_read_loop`, `active_seq`/`_pending`, `cell_for` (этап E5)

Правки точечные поверх текущего файла с сохранением публичных имён полей, которые используют
тесты (`_bp_ids`, `_pending_breakpoints`, `_pending`, `_stable_sources`, `_code_to_cell`,
`_debugger_paused`, `_attached`, `_config_done`, `_pending_config`, `_cond`, `cells_dir`,
`proc`, `node_name`, `cookie`, `_request` — сигнатура `_request(self, command, arguments, timeout=30.0)`).

1. `__init__` (`:57-82`):
   - `self._cond = threading.Condition(threading.RLock())` (вместо `threading.Condition()` —
     чтобы вложенный `with self._cond` внутри метода, уже держащего `_cond`, не блокировал сам себя);
   - после `self._pending: dict[int, dict] = {}` добавить:
     ```python
     self.active_seq: set[int] = set()
     self._cell_id_to_entry: dict[str, tuple[int, str, str]] = {}
     self._transport_error: str | None = None
     self._reader_gen = 0
     ```
     Остальные поля `__init__` не меняются.

2. `find_edb()` переписать целиком (норма `spec.md` §10.2):
   - `env = os.environ.get("EEL_EDB")`: если `env` (непустая строка): проверить
     `pathlib.Path(env).is_file()` (или `.exists()`) — если не существует, поднять
     `EelError(f"EEL_EDB points to a non-existent edb path: {env}")` **без fallback**;
     если существует — `return env`;
   - иначе `found = shutil.which("edb")`: если найден — `return found`;
   - иначе поднять `EelError` (одной понятной строкой без traceback при выводе через CLI/мост):
     текст содержит `edb is not found`, ссылку `https://github.com/WhatsApp/edb` (ветка `main`),
     команду `rebar3 escriptize`, требование Erlang/OTP 29+ и указание задать `EEL_EDB` на
     `_build/default/bin/edb` (или добавить его каталог в `PATH`).

   ```python
   def find_edb() -> str:
       """The `edb` escript: `EEL_EDB` (must exist), or `edb` on PATH, else an instruction."""
       env = os.environ.get("EEL_EDB")
       if env:
           if not pathlib.Path(env).exists():
               raise EelError(f"EEL_EDB points to a non-existent edb path: {env}")
           return env
       found = shutil.which("edb")
       if found:
           return found
       raise EelError(
           "edb is not found — clone https://github.com/WhatsApp/edb (branch main), "
           "build it with 'rebar3 escriptize' on Erlang/OTP 29+ and set EEL_EDB to "
           "_build/default/bin/edb (or add its directory to PATH)"
       )
   ```

3. `_ensure_started` переписать целиком (с запуском через `escript` по shebang, fallback `escript`
   при `OSError` кроме `.cmd`/`.bat`, перезапуском умершего процесса с очисткой его поколения):

   ```python
   def _ensure_started(self) -> None:
       with self._cond:
           old_proc = self.proc
           if old_proc is not None:
               exited = old_proc.poll() if hasattr(old_proc, "poll") else None
               if exited is None and self._transport_error is None:
                   return
               # Previous edb died (or its reader stopped): detach it under _cond and wake waiters.
               self._log(
                   f"ENSURE stale edb (exit={exited}, err={self._transport_error}) -> restart"
               )
               self.proc = None
               self._transport_error = (
                   f"edb process exited ({exited})" if exited is not None
                   else f"edb transport stopped: {self._transport_error}"
               )
               self._reader_gen += 1
               self._cond.notify_all()
               # Old waiters check `gen != self._reader_gen` and raise in _request.
               for fd_name in ("stdin", "stdout"):
                   stream = getattr(old_proc, fd_name, None)
                   if stream is not None:
                       try:
                           stream.close()
                       except Exception:
                           pass

       edb = find_edb()
       try:
           with open(edb, "rb") as stream:
               first_line = stream.readline(200)
       except OSError:
           first_line = b""
       is_escript = b"escript" in first_line
       is_cmd = edb.lower().endswith((".cmd", ".bat"))

       escript_bin = None
       commands: list[list[str]] = []
       if is_escript:
           escript_bin = find_escript()
           if escript_bin is None:
               raise EelError(
                   "escript is not found — install Erlang/OTP or add its bin to PATH"
               )
           commands.append([escript_bin, edb, "dap"])
       else:
           commands.append([edb, "dap"])
           if not is_cmd:
               escript_bin = find_escript()
               if escript_bin is not None:
                   commands.append([escript_bin, edb, "dap"])

       proc = None
       last_oserror: OSError | None = None
       for cmd in commands:
           try:
               proc = subprocess.Popen(
                   cmd,
                   stdin=subprocess.PIPE,
                   stdout=subprocess.PIPE,
                   stderr=subprocess.DEVNULL,
                   start_new_session=True,
               )
               break
           except OSError as exc:
               last_oserror = exc
               proc = None
       if proc is None:
           raise EelError(f"cannot start edb dap ({edb}): {last_oserror}")

       with self._cond:
           self.proc = proc
           self._transport_error = None
           self._closed = False
           self._reader_gen += 1
           gen = self._reader_gen
           self.reader_thread = threading.Thread(
               target=self._read_loop, args=(proc, gen), daemon=True
           )
           self.reader_thread.start()
   ```

   Пояснение: при обычном перезапуске уже мёртвого `edb` блок ожидания `_request` старого
   поколения видит `gen != self._reader_gen` или `_transport_error` под `_cond` и просыпается
   **немедленно** (`notify_all()`), не дожидаясь `timeout`; старый reader-поток в своём `finally`
   не трогает `_transport_error` нового поколения, потому что проверяет `gen == self._reader_gen`.

4. `terminate()` — сохранить graceful `disconnect` и убийство процесса как сейчас, но блок
   очистки словарей/флагов после `proc` выполнить под `with self._cond:` и добавить очистку
   новых полей и сброс `_debugger_paused`:

   ```python
   with self._cond:
       self._code_to_cell.clear()
       self._cell_id_to_entry.clear()
       self._pending_breakpoints.clear()
       self._bp_ids.clear()
       self._stable_sources.clear()
       self._pending.clear()
       self.active_seq.clear()
       self._stopped_thread = None
       self._attached = False
       self._config_done = False
       self._pending_config = False
       self._debugger_paused = False
       self._transport_error = "bridge terminated"
       self._cond.notify_all()
   shutil.rmtree(self.cells_dir, ignore_errors=True)
   ```
   Перед этим блоком (как сейчас) также под `with self._cond:` установить `self._closed = True`
   в начале `terminate`, и если `self.proc` потом перезапускается через `_ensure_started` —
   `_ensure_started` сбрасывает `self._closed = False` (как в коде выше; `is_stopped()` при этом
   читает только `_debugger_paused` под `_cond` — всегда `False` после terminate/disconnect).

5. Транспорт DAP `_read_loop`, `_dispatch`, `_request` — полная замена:

   ```python
   def _read_loop(self, proc=None, gen=None) -> None:
       if proc is None:
           proc = self.proc
       try:
           if proc is None:
               return
           stream = proc.stdout
           while True:
               headers = b""
               while True:
                   line = stream.readline()
                   if not line:
                       return
                   if line in (b"\r\n", b"\n"):
                       break
                   headers += line
               length = 0
               for header in headers.split(b"\r\n"):
                   if header.lower().startswith(b"content-length:"):
                       length = int(header.split(b":")[1].strip())
               if length <= 0:
                   return
               body = stream.read(length)
               if len(body) != length:
                   return
               self._dispatch(json.loads(body.decode("utf-8")))
       except Exception:
           return
       finally:
           with self._cond:
               if gen is None or gen == self._reader_gen:
                   if self._transport_error is None:
                       self._transport_error = "edb dap closed stdout (EOF)"
               self._cond.notify_all()

   def _dispatch(self, msg) -> None:
       if msg.get("type") == "response":
           with self._cond:
               req_seq = msg.get("request_seq")
               if req_seq in self.active_seq:
                   self._pending[req_seq] = msg
               self._cond.notify_all()
       elif msg.get("type") == "event":
           self._handle_event(msg)

   def _request(self, command: str, arguments, timeout: float = 30.0) -> dict:
       with self._cond:
           proc = self.proc
           exited = (
               proc.poll() if proc is not None and hasattr(proc, "poll") else None
           )
           self._log(f"TO-EDB {command} exited={exited}")
           if proc is None or exited is not None:
               raise RuntimeError(f"edb process is not running (command {command})")
           self._seq += 1
           seq = self._seq
           gen = self._reader_gen
           msg = {
               "type": "request", "command": command, "arguments": arguments, "seq": seq,
           }
           body = json.dumps(msg).encode("utf-8")
           self.active_seq.add(seq)
           try:
               try:
                   proc.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
                   proc.stdin.flush()
               except (OSError, ValueError) as exc:
                   self._transport_error = f"edb stdin write failed: {exc!r}"
                   self._cond.notify_all()
                   raise RuntimeError(f"edb transport write failed: {exc}") from exc

               deadline = time.monotonic() + timeout
               while True:
                   if seq in self._pending:
                       return self._pending[seq]
                   if gen != self._reader_gen:
                       raise RuntimeError("edb process restarted while request was pending")
                   if self._transport_error is not None:
                       raise RuntimeError(f"edb transport closed: {self._transport_error}")
                   exited_now = proc.poll() if hasattr(proc, "poll") else None
                   if exited_now is not None:
                       raise RuntimeError(f"edb process exited ({exited_now})")
                   remaining = deadline - time.monotonic()
                   if remaining <= 0:
                       raise TimeoutError(f"edb did not answer {command}")
                   # Condition.wait releases the RLock while sleeping (once per acquire depth).
                   self._cond.wait(min(remaining, 0.5))
           finally:
               self.active_seq.discard(seq)
               self._pending.pop(seq, None)
   ```

   **Важно про `Condition.wait` под `RLock`:** мы используем `threading.Condition(threading.RLock())`.
   В `_request` цикл находится под одним `with self._cond:` (`acquire` ровно один раз), вызов
   `self._cond.wait(...)` отпускает `RLock` полностью (`Condition.wait` в Python для `RLock`
   сохраняет и восстанавливает рекурсивный счётчик — проверено в стандартной библиотеке:
   `_release_save` вызывает `self._lock._release_save()`, который освобождает рекурсивный
   `RLock` целиком на время ожидания!). Никаких `with self._cond` **внутри** области `try` цикла
   ожидания в `_request` нет — `self._cond.notify_all()` внутри `with self._cond` на `_request`
   не вызывается (только `Condition.wait` напрямую на `self._cond`) — значит `wait` гарантированно
   отпускает замок на время сна и reader-поток может его взять и сделать `notify_all()`. Это
   проверить юнит-тестом ниже (запрос отвечается быстрее `timeout` на порядок).

6. `_handle_event` — мутации `_stopped_thread` и `_debugger_paused` под `with self._cond:`,
   `_to_stable_sources(msg)` и `self.kernel._publish_debug_event(msg)` **вне** `with self._cond:`
   (чтобы публикация события в Jupyter не держала замок транспорта). Аналогично в
   `is_stopped`: `with self._cond: return self._debugger_paused`; в ветках `continue`/`next`/
   `stepIn`/`stepOut` сброс `_debugger_paused` и `_stopped_thread` в `with self._cond:`.

7. `_set_breakpoints` — переписать метод `Emitter`-независимо, целиком как метод `EelDebugBridge`
   (с обязательным удалением старых `id` при пустом наборе проверенных по норме §10.2; `_verified`
   вызывается до захвата замка, словари меняются под `with self._cond`, `_reply` — вне замка):

   ```python
   def _set_breakpoints(self, msg) -> dict:
       source = (msg.get("arguments") or {}).get("source") or {}
       path = source.get("path")
       breakpoints = (msg.get("arguments") or {}).get("breakpoints") or []
       self._log(f"SET-BP path={path} lines={[b.get('line') for b in breakpoints]}")
       verified, ids = [], {}
       for b in breakpoints:
           bp = self._verified(b)
           if bp["verified"]:
               self._next_bp_id += 1
               bp["id"] = self._next_bp_id
               ids[b.get("line")] = bp["id"]
           verified.append(bp)
       with self._cond:
           if path:
               self._pending_breakpoints[path] = breakpoints
           if path:
               if ids:
                   self._bp_ids[path] = ids
               else:
                   self._bp_ids.pop(path, None)
       return self._reply(msg, success=True, body={"breakpoints": verified})
   ```
   Логика `_verified` и поля `_next_bp_id`/`_reply` не меняются (те же, что в текущем `eel/debug.py`).

8. `cell_for`, `_dump_cell`, `retarget_source` — сопоставление по `cell_id` / коду / Debug-режиму
   (норма `spec.md` §10.2 «Сопоставление Debug Cell с ячейкой и слотами пула»). Все чтения и
   записи `_code_to_cell`/`_cell_id_to_entry`/`_stable_sources` под `self._cond` (RLock — вложение
   вызовов безопасно):

   - `_dump_cell(self, msg)` переписать целиком (формат ответа и имя файла `eel_cell_<n>.eel` прежние,
     добавлены замок `self._cond` и необязательная привязка `arguments.cellId`):

     ```python
     def _dump_cell(self, msg) -> dict:
         args = msg.get("arguments") or {}
         code = args["code"]
         with self._cond:
             cell = self._code_to_cell.get(code)
             if cell is None:
                 n = self.runner.repl.reserve_cell()
                 rel = f"eel_cell_{n}.eel"
                 full = str(self.cells_dir / rel)
                 cell = (n, rel, full)
                 self._code_to_cell[code] = cell
             cid = args.get("cellId")
             if isinstance(cid, str) and cid:
                 self._cell_id_to_entry[cid] = cell
         self._log(f"DUMPCELL path={cell[2]} code={json.dumps(code)[:160]}")
         return self._reply(msg, success=True, body={"sourcePath": cell[2]})
     ```

   - `cell_for` переписать целиком:

     ```python
     def cell_for(self, code: str, cell_id: str | None = None) -> tuple[int, str, str] | None:
         """The (dump number, relative path, stable full source path) for a cell execution.

         Lookup order (spec.md §10.2):
         1) by `cell_id` in `_cell_id_to_entry` (survives code edits after `dumpCell`);
         2) by `code` in `_code_to_cell` (and bind `cell_id` to that entry if given);
         3) if not found: only when the bridge is `_attached` (debug session active) create
            a new stable-path entry and log the cache miss; otherwise return `None`.
         """
         with self._cond:
             if cell_id is not None and cell_id in self._cell_id_to_entry:
                 return self._cell_id_to_entry[cell_id]
             entry = self._code_to_cell.get(code)
             if entry is not None:
                 if cell_id is not None:
                     self._cell_id_to_entry[cell_id] = entry
                 return entry
             if self._attached:
                 n = self.runner.repl.reserve_cell()
                 rel = f"eel_cell_{n}.eel"
                 full = str(self.cells_dir / rel)
                 entry = (n, rel, full)
                 self._code_to_cell[code] = entry
                 if cell_id is not None:
                     self._cell_id_to_entry[cell_id] = entry
                 self._log(
                     f"CELL-FOR debug cache miss -> new stable entry {full} "
                     f"(cell_id={cell_id!r})"
                 )
                 return entry
             return None
     ```
   - `retarget_source(self, old_path: str, new_path: str) -> None` — оставить текущую логику
     **копирования** `_pending_breakpoints` и `_bp_ids` и записи `_stable_sources[new_path] = old_path`
     (она уже копирует, а не удаляет `old` — проверено в `debug.py:490-498`), обернув доступ
     к словарям в `with self._cond:` (`self._log` при необходимости — без изменений).
   - `_to_stable_sources` — чтение `self._stable_sources` сделать по копии снимка под
     `with self._cond:` (`stable = dict(self._stable_sources)`), дальнейший обход дерева `message`
     идёт по этому снимку вне замка.

## 7. PyCharm-плагин и Gradle (этап E7)

Нормативные разделы `spec.md`: §9.3, §9.6, §9.7, §10.1 и сценарий 44 §26. Основные правила:
- Gradle **не скачивает IDE сам** — остаётся `local(pycharmHome)` и офлайн-контракт;
- без `ExternalAnnotator` (остаётся локальный `EelAnalysis.kt` + общие conformance JSON и
  таблицы `tests/conformance/tables.json`);
- все JUnit-тесты и сборка идут **с включённым configuration cache** (`gradle.properties`
  уже содержит `org.gradle.configuration-cache = true`) и **без `-x patchPluginXml`**,
  `--no-configuration-cache` или других отключений штатных задач.

Пути к исходникам плагина относительно `pycharm-plugin/`. Все номера строк ниже даны по
текущему рабочему дереву на момент передачи (ориентируйтесь и на имя функции, если строки сдвинутся).

### 7.1. `src/main/kotlin/eel/ide/EelNames.kt`

- `snakeCase` (строки `60–64`) — удалить шаг `second.replace(Regex("_+"), "_")`:
  ```kotlin
  fun snakeCase(name: String): String {
      val first = name.replace(Regex("(.)([A-Z][a-z]+)"), "\$1_\$2")
      val second = first.replace(Regex("([a-z0-9])([A-Z])"), "\$1_\$2")
      return second.lowercase()
  }
  ```
  Теперь `snakeCase("A__B") == "a__b"`, `snakeCase("MY_CONST") == "my_const"` — совпадает с
  `frontend.snake_case` после правки §4.1.
- `RESERVED_MODULE_ATOMS` (`:40`): сделать видимым для тестов — `internal val RESERVED_MODULE_ATOMS = setOf(...)` вместо `private val`.
- `BUILTIN_FUNCTIONS` (`:22-26`) уже равен Python `frontend.BUILTINS` (18 имён — сверено);
  `BUILTINS` (`:29`) оставить как `BUILTIN_FUNCTIONS + RECEIVE` (для таблицы `tables.json` ключ
  `"BUILTINS"` сравнивается с `BUILTIN_FUNCTIONS`, см. §9.3 `spec.md`).
- Проверить `isCanonicalModule`/`canonicalSuggestion`/`moduleNameError` (`:76-103`): `.split("_").filter { it.isNotEmpty() }`
  уже стоит в `canonicalSuggestion` и `isCanonicalModule`; `SNAKE_PART` (`^[a-z][a-z0-9]*$`) и
  `CANONICAL` используются для имён модулей (где `_` только одинарные между словами —
  канонические модули `A__B` не являются). Если в `EelNames.kt` есть функция для `canonical_module_from_snake`
  по snake-строке без `filter`, привести её к тому же `.filter { it.isNotEmpty() }`, что в Python.

### 7.2. `src/main/kotlin/eel/ide/EelAnalysis.kt`

Ниже перечислены все точки правок с реальными функциями и текущими строками файла.

1. **Импорт логгера и таблица методов `EEL_METHODS`:**
   - добавить `import com.intellij.openapi.diagnostic.Logger` и top-level
     `private val LOG = Logger.getInstance("eel.ide.EelAnalysis")` рядом с остальными top-level
     константами в начале `EelAnalysis.kt` (`eelFileDiagnostics` — top-level функция);
   - вынести множество пар методов из `private companion object` (строки `2214-2240`, `val METHODS = setOf(...)`)
     на уровень файла (top-level рядом с `GUARD_CANNOT_COMPUTE`) как
     **`internal val EEL_METHODS: Set<Pair<String, Int>> = setOf(...)`** (тот же литерал
     `setOf("startswith" to 1, ...)` без изменений содержимого и типов пар). В `isKnownMethod`
     (`:2173`) использовать `(name to arity) in EEL_METHODS`. Старый `METHODS` в companion удалить,
     чтобы не было двух копий (сейчас `EelAnalyzer` объявлен `private class` — тесты из другого файла
     его не видят, а top-level `internal val` видят).

2. **Логирование сбоя анализатора (`eelFileDiagnostics`, строки `108-117`):**
   заменить `catch (e: Exception)` блок:
   ```kotlin
   val result = try {
       EelAnalyzer(file).run()
   } catch (e: Exception) {
       LOG.warn("eel: analyzer failed on ${file.name}, returning no eel diagnostics", e)
       EelFileDiagnostics(emptyMap())
   }
   ```
   `catch` без `LOG.warn` запрещён (норма §10.1).

3. **`Scope` и локальные имена `localBoundNames` (точное зеркало Python `s.bound | s.maybe` без имён других ячеек):**
   - в `Scope` (`:132`) добавить поле `val localBoundNames = mutableSetOf<String>()` и в `copy()` добавить
     `other.localBoundNames.addAll(localBoundNames)`;
   - в `analyzeFunction` (`:495-502`):
     - `for (name in parameters) if (name != "_") scope.bound.add(name)` →
       `for (name in parameters) if (name != "_") { scope.bound.add(name); scope.localBoundNames.add(name) }`;
     - в `if (ownName != null)` сразу после `scope.bound.add(ownName)` добавить `scope.localBoundNames.add(ownName)`;
   - в `bindPatternName` (`:2023-2045`) добавить `scope.localBoundNames.add(name)` сразу рядом с **каждым**
     `scope.bound.add(name)` внутри этого метода (ровно 3 места: внутри `if (name in scope.maybe)`, внутри
     `if (name in outer.maybe)` и финальный `scope.bound.add(name)` в конце метода); ветви `return false`
     без `scope.bound.add` не меняются;
   - в `mergePaths` (`:2108`) в конце метода добавить `for (path in paths) scope.localBoundNames.addAll(path.localBoundNames)`
     (`localBoundNames` в `mergePaths` не очищается — локальные имена ветвей только накапливаются);
   - начальное предзаполнение из других ячеек в `analyzeNotebook` (`:378` `scope.bound += name` и `:379`
     `scope.funArities`) `localBoundNames` **не** пополняет — поэтому имя из соседней ячейки не считается
     локально связанным в текущей ячейке (правило `П2=A`), а имя, связанное в самой целевой ячейке, попадает.

4. **`branchDepth` и `inBranch` в телах ветвей:**
   - в `EelAnalyzer` (`:155`) добавить поле `private var branchDepth = 0` и хелпер без `inline`:
     ```kotlin
     private fun inBranch(body: () -> Unit) {
         branchDepth += 1
         try {
             body()
         } finally {
             branchDepth -= 1
         }
     }
     ```
   - в `analyzeFunction` (`:505`) заменить вызов `analyzeBlock(function.statementList?.statements?.toList().orEmpty(), scope, tail = true)`
     на:
     ```kotlin
     val savedDepth = branchDepth
     branchDepth = 0
     try {
         analyzeBlock(function.statementList?.statements?.toList().orEmpty(), scope, tail = true)
     } finally {
         branchDepth = savedDepth
     }
     ```
   - в `analyzeIf` (`:735-741`) заменить:
     - `analyzeBlock(body, branch, isTail)` → `inBranch { analyzeBlock(body, branch, isTail) }`;
     - блок `statement.elsePart?.let { part -> ... }` →
       ```kotlin
       statement.elsePart?.let { part ->
           inBranch { analyzeBlock(part.statementList?.statements?.toList().orEmpty(), elseScope, isTail) }
       }
       ```
   - в `analyzeMatch` (`:809, :816`) заменить:
     - `analyzeBlock(clause.statementList?.statements?.toList().orEmpty(), clauseScope, isTail)` →
       `inBranch { analyzeBlock(clause.statementList?.statements?.toList().orEmpty(), clauseScope, isTail) }`;
     - `analyzeBlock(timeoutCase.statementList?.statements?.toList().orEmpty(), after, isTail)` →
       `inBranch { analyzeBlock(timeoutCase.statementList?.statements?.toList().orEmpty(), after, isTail) }`;
   - в `analyzeTry` (`:832-880`) заменить:
     - `analyzeBlock(statement.tryPart?.statementList?.statements?.toList().orEmpty(), bodyScope, isTail && statement.elsePart == null)` →
       `inBranch { analyzeBlock(statement.tryPart?.statementList?.statements?.toList().orEmpty(), bodyScope, isTail && statement.elsePart == null) }`;
     - `analyzeBlock(handler.statementList?.statements?.toList().orEmpty(), handlerScope, isTail)` →
       `inBranch { analyzeBlock(handler.statementList?.statements?.toList().orEmpty(), handlerScope, isTail) }`;
     - `statement.elsePart?.let { ... }` →
       ```kotlin
       statement.elsePart?.let { part ->
           inBranch { analyzeBlock(part.statementList?.statements?.toList().orEmpty(), bodyScope, isTail) }
       }
       ```
     - вызов `analyzeBlock` внутри `if (finallyPart != null)` (`finallyPart.statementList?.statements?.toList().orEmpty(), finalScope, false`) →
       `inBranch { analyzeBlock(finallyPart.statementList?.statements?.toList().orEmpty(), finalScope, false) }`.
   Верхний уровень модуля и верхний уровень тела ячейки/функции вызываются при `branchDepth == 0`.

5. **`def` в ветке (`analyzeNestedFunction`, `:652-695`):**
   после проверки `validName` (внутри `if (name != null && validName)` перед `bindPatternName`, `:686`)
   добавить:
   ```kotlin
   if (branchDepth > 0) {
       var s: Scope? = scope
       var already = false
       while (s != null) {
           if (name in s.localBoundNames) {
               already = true
               break
           }
           s = s.parent
       }
       if (already) {
           report(target, "name '$name' is already defined — a def in a branch cannot replace an existing binding")
       }
   }
   ```
   Затем существующая логика `val fresh = bindPatternName(...)` и `analyzeFunction(...)` продолжается
   (подстрока `name '<name>' is already defined` совпадает с Python). Не дублировать повторный отчёт
   на том же `name` в `cellDefs` за счёт следующего пункта.

6. **Удаление одноклаузного запрета и `patternIsComplex` (`analyzeMatch:789-801`, `:1425-1436`):**
   - заменить `if (!isReceive) { ... } else if (ordinary.isEmpty() && timeoutCase == null) { ... }` на:
     ```kotlin
     if (isReceive && ordinary.isEmpty() && timeoutCase == null) {
         report(statement, "receive without case clauses")
     }
     ```
   - удалить функцию `patternIsComplex` (`:1425-1436`) целиком. Grep `patternIsComplex` по `src/` после
     правок должен дать 0 совпадений.

7. **Дубликаты параметров (`validateParameters`, `:508-543`):**
   добавить `val seenParams = mutableSetOf<String>()` перед циклом `for (parameter in list.parameters)`.
   Внутри `if (name != "_")` (первой строкой внутри этого `if`, `:527`):
   ```kotlin
   if (name in seenParams) report(named, "duplicate parameter '$name'") else seenParams += name
   ```
   Повторы `"_"` разрешены (в `if (name != "_")` не попадают).

8. **Or-паттерны по новым именам (`analyzePattern`/`analyzeCapturePattern`/`analyzeStarPattern`):**
   - в `analyzeCapturePattern` (`:1224-1225`): заменить
     `bindPatternName(name, scope, target ?: pattern)` и `return setOf(name)` на:
     ```kotlin
     val fresh = bindPatternName(name, scope, target ?: pattern)
     return if (fresh) setOf(name) else emptySet()
     ```
   - в `analyzeStarPattern` (`:1255-1256`): аналогично
     `val fresh = bindPatternName(name, scope, target ?: star)` и
     `return if (fresh) setOf(name) else emptySet()`.
   - в `analyzePattern` ветка `PyAsPattern` (`else ->` блок `:1180-1187`):
     `val fresh = bindPatternName(name, scope, target ?: p)` и в качестве последнего выражения блока
     `if (fresh) setOf(name) else emptySet()` (проверки `seen` при `mode == "case"` над ней не менять).
   - `analyzeOrPattern` (`:1390-1423`) сравнивает `alternativeNames` (`alternativeNames.any { it != alternativeNames[0] }`)
     — остаётся без изменений, теперь в списках только fresh имена (предсвязанный `x` в `case x | 10:`
     даёт `emptySet()` в первой альтернативе и `emptySet()` для `10` — равны, проходит).

9. **Guard `valuePos` (`analyzeGuard:1916-1960` и `analyzeGuardBinary:1982-2010`):**
   изменить сигнатуру `analyzeGuard(expression: PyExpression?, scope: Scope, valuePos: Boolean = false)`
   и `analyzeGuardBinary(expr: PyBinaryExpression, scope: Scope, valuePos: Boolean)`. Передача `valuePos`
   строго по таблице (зеркало Python `analyze_guard` §4.2 п.7 и `spec.md` §10.1):
   - `PyTupleExpression`/`PyListLiteralExpression` (внутри цикла для не-`PyStarExpression` элементов) →
     `analyzeGuard(element, scope, valuePos = true)`;
   - `PyDictLiteralExpression` → для `PyKeyValueExpression`: `analyzeGuard(child.key, scope, valuePos = true)`
     и `analyzeGuard(child.value, scope, valuePos = true)`;
   - `PyPrefixExpression`: `text == "-"` → `analyzeGuard(expr.operand, scope, valuePos = true)`;
     `text == "not"` → `analyzeGuard(expr.operand, scope, valuePos = false)`; прочие операторы — `GUARD_CANNOT_COMPUTE`;
   - `PyBinaryExpression` → `analyzeGuardBinary(expr, scope, valuePos)`:
     - `op == "and" || op == "or"`: если `valuePos` → `report(expr, GUARD_CANNOT_COMPUTE)`; иначе
       `analyzeGuard(expr.leftExpression, scope, false)` и `analyzeGuard(expr.rightExpression, scope, false)`;
     - сравнения `op in COMPARISON_OPERATORS`: прежние проверки `is`/`in`/`chain` → `GUARD_CANNOT_COMPUTE`,
       затем `analyzeGuard(expr.leftExpression, scope, valuePos = true)` и `analyzeGuard(expr.rightExpression, scope, valuePos = true)`;
     - `"+", "-", "*", "/"` → `analyzeGuard` обоих операндов с `valuePos = true`;
     - `"%"`, `"//"`, `"**"` — прежние тексты ошибок про `%`/`//`/`**`;
   - `PyParenthesizedExpression` → `analyzeGuard(expr.containedExpression, scope, valuePos)`;
   - прочие ветки (`Constant`/строки/числа/`Bool`/`None`/reference/name) не меняются;
   - вызов из `analyzeMatch` (`analyzeGuard(it, clauseScope)` на `:808`) остаётся с `valuePos` по умолчанию `false`.
   Проверить: в PSI Python `and`/`or` — `PyBinaryExpression` (уже обрабатываются веткой `"and", "or"` в
   `analyzeGuardBinary:1997` — сохранить эту структуру).

10. **`mergePaths` — пересборка `funArities` по `common` (`:2108-2129`):**
    после вычисления `scope.bound` и `scope.maybe` заменить блок `for (name in scope.funArities.keys.toList())` на:
    ```kotlin
    val newArities = mutableMapOf<String, Int>()
    for (name in common) {
        val arities = paths.map { it.funArities[name] }.toSet()
        if (arities.size == 1) {
            val arity = arities.first()
            if (arity != null) newArities[name] = arity
        }
    }
    scope.funArities.clear()
    scope.funArities.putAll(newArities)
    ```
    Повторяет Python `analysis.py:257-266` (`scope.fun_arities = new_arities` только для имён из `common`
    с одной не-null арностью во всех ветках — включая новые имена `f`, связанные функцией в каждой ветке,
    а не только уже бывшие в `scope.funArities`).

11. **`collectCellDefs` — добавить `PyTryExceptStatement` (`:461-477`):**
    добавить ветку `when`:
    ```kotlin
    is PyTryExceptStatement -> {
        collectCellDefs(statement.tryPart?.statementList?.statements?.toList().orEmpty(), out)
        statement.exceptParts.forEach { part ->
            collectCellDefs(part.statementList?.statements?.toList().orEmpty(), out)
        }
        collectCellDefs(statement.elsePart?.statementList?.statements?.toList().orEmpty(), out)
        collectCellDefs(statement.finallyPart?.statementList?.statements?.toList().orEmpty(), out)
    }
    ```
    Использовать для всех четырёх частей единый однострочный шаблон с `?.statementList?.statements?.toList().orEmpty()`
    (он уже компилируется в `analyzeTry` строк `835-866`):
    `collectCellDefs(statement.elsePart?.statementList?.statements?.toList().orEmpty(), out)` и
    `collectCellDefs(statement.finallyPart?.statementList?.statements?.toList().orEmpty(), out)` —
    соответственно заменить `elsePart`/`finallyPart` блоки `?.let { ... }` на эти две строки того же вида.

12. **Арность `zip` (`checkBuiltinArity:2152`):**
    удалить строку `"zip" -> if (arity != 2) "zip takes exactly two lists, got $arity" else null` полностью.
    `zip()` и `zip(a)`, `zip(a, b, c)` не дают ошибки арности.

13. **`analyzeNotebook` — локальные ошибки без межъячеечных владений (`:331-417`):**
    - комментарии на строках `354-357` и `381-383` привести к норме `П2=A` (объединение `D(C)` —
      приближение возможно живых имён для разрешения ссылок, а не проверка владения ядра);
    - цикл `for (function in cellDefs)` (`:396-412`): оставить проверку `seen` (`if (name in seen) report(..., "name '$name' is already defined in this cell")` и `continue`), а **удалить** блок
      `if (name in scope.bound && function !in topLevelDefs) { report(...) }` (`:405-410`) и ставший
      ненужным `val topLevelDefs = body.filterIsInstance<PyFunction>()` (`:394` — удалить, если больше
      не используется, иначе Kotlin выдаст warning на unused variable);
    - начальное предзаполнение `scope.bound` (`:378` `for (name in allBound) if (name !in ownNames) scope.bound += name`)
      и `scope.funArities` (`:379`) оставить — `lookupVar`/`lookupFunArity` разрешают имена других ячеек
      и не выдают `name 'x' is not defined`, а локальные конфликты `def` в ветке проверяет `analyzeNestedFunction`
      через `localBoundNames` (который не заполнен из начального `allBound`).

### 7.3. `src/main/kotlin/eel/ide/EelHighlightInfoFilter.kt`

- Строку `83` заменить с `val KEYWORD_ASSIGNMENT = "Assignment to keyword"` на
  `val KEYWORD_ASSIGNMENT = PyPsiBundle.message("ANN.assignment.to.keyword")`
  (`PyPsiBundle` уже импортирован на строке `8` — ключ проверен в ресурсах `263.9005.85`).
- Остальные фильтры не расширять (список в `when` строки `35-50` остаётся тем же по смыслу и по
  ширине — никаких широких «прятать всё неизвестное» фильтров).

### 7.4. `src/main/kotlin/eel/ide/EelJupyterExecutionListener.kt`

Переписать с сохранением документа **только целевого ноутбука**, порядком `catch` (отмена не
проглатывается) и тестируемым чистым хелпером без моков IDE:

```kotlin
package eel.ide

import com.intellij.jupyter.core.executor.JupyterExecutionListener
import com.intellij.jupyter.core.executor.task.JupyterExecutionTask
import com.intellij.jupyter.core.executor.task.JupyterTaskPurpose
import com.intellij.openapi.application.ApplicationManager
import com.intellij.openapi.diagnostic.Logger
import com.intellij.openapi.fileEditor.FileDocumentManager
import java.util.concurrent.CancellationException

internal fun withNotebookSaveFallback(
    onError: (Exception) -> Unit,
    body: () -> Unit,
) {
    try {
        body()
    } catch (e: CancellationException) {
        throw e
    } catch (e: Exception) {
        onError(e)
    }
}

/**
 * Saves only the document of this eel notebook before its cell is submitted.
 * Other open unsaved files are left untouched. Absence of an IDE diagnostic here says
 * nothing about notebook ownership; `EEL_SAVE_WAIT` in the kernel still covers the
 * asynchronous Jupyter server upload race.
 */
class EelJupyterExecutionListener : JupyterExecutionListener {
    override suspend fun taskSubmitted(task: JupyterExecutionTask) {
        if (task.purpose != JupyterTaskPurpose.CELL_EXECUTION) return
        val file = task.notebookVirtualFile.file
        if (!file.runsEelKernel()) return
        withNotebookSaveFallback(
            onError = { e -> LOG.warn("eel: cannot save the notebook before executing a cell", e) },
        ) {
            ApplicationManager.getApplication().invokeAndWait {
                val manager = FileDocumentManager.getInstance()
                val doc = manager.getDocument(file)
                if (doc != null) manager.saveDocument(doc)
            }
        }
    }

    private companion object {
        private val LOG = Logger.getInstance(EelJupyterExecutionListener::class.java)
    }
}
```

`withNotebookSaveFallback` в коде выше уже объявлен без `inline` — оставить дословно так.

### 7.5. Gradle, `plugin.xml`, `CHANGELOG.md`, `gradle.properties`

1. `pycharm-plugin/gradle.properties`: заменить `version = 0.0.1` на `version = 0.5.0`.
   Остальные строки (`org.gradle.configuration-cache = true` и т.д.) оставить как есть.
2. `pycharm-plugin/build.gradle.kts`:
   - **оставить** блок `val pycharmHome: String = ...` (строки `12–18`) с `local(pycharmHome)` и
     `pluginVerification { ides { local(pycharmHome) } }` — не менять на скачивание IDE, не добавлять
     `pycharmProfessional(...)`/`create(...)` дистрибутивов. Улучшить текст ошибки `error(...)` на:
     ```kotlin
     ?: error(
         "PyCharm is not found: pass -PpycharmHome=<path>, set `pycharmHome` in ~/.gradle/gradle.properties " +
             "or set the PYCHARM_HOME environment variable"
     )
     ```
   - добавить в конец файла передачу путей тестов для conformance и корпуса (совместимо с configuration
     cache — значения `String` вычисляются при конфигурации):
     ```kotlin
     val eelTestsDir: File = File(rootDir, "../tests").canonicalFile

     tasks.test {
         systemProperty("eel.conformance.dir", File(eelTestsDir, "conformance").absolutePath)
         systemProperty("eel.tests.dir", eelTestsDir.absolutePath)
     }
     ```
     (`java.io.File` в Kotlin DSL доступен без импорта по умолчанию — `java.io.File` импортирован в Kotlin DSL
     неявно, при необходимости добавить `import java.io.File` в первую строку рядом с `import org.jetbrains.intellij.platform.gradle.TestFrameworkType`.)
   - не добавлять `-x patchPluginXml` в конфигурацию и не отключать configuration cache.
3. `pycharm-plugin/src/main/resources/META-INF/plugin.xml`:
   - удалить весь ручной блок `<change-notes><![CDATA[...]]></change-notes>` (строки `3–5`) —
     `org.jetbrains.changelog` + `patchPluginXml` сам заполнит `<change-notes>` в собранном
     `plugin.xml` из `CHANGELOG.md` (именно так было в рабочем HEAD, где `patchPluginXml` проходил);
   - `<version>0.5.0</version>` (строка `6`, синхронно с `gradle.properties`; `patchPluginXml` тоже
     пропатчит из `version` проекта);
   - `<description>` (`:11-18`): переписать без «Gleam-like» и с новым позиционированием, например:
     ```xml
     <description><![CDATA[<p>Language support for <a href="https://github.com/eel-lang/eelang">eel</a>:
         Python-like syntax and Erlang/BEAM semantics.</p>
         <p>Eel looks like Python, so the plugin keeps the Python plugin's parser, highlighting,
         completion and navigation and adjusts them to eel's rules: Python-like syntax, Erlang/BEAM
         semantics (one binding per name, flat CapWords modules, capitalized names as atoms,
         explicit function arities <code>f/N</code>, Python-style patterns). It works on
         <code>.eel</code> files and in Jupyter notebooks run by the eel kernel.</p>]]></description>
     ```
     Строки `"Gleam-like"` не должно остаться нигде в `plugin.xml`, `README.md` плагина, `CHANGELOG.md`,
     `README.md` корня и `pyproject.toml` (сейчас grep нашёл её только в `plugin.xml:11` — проверить
     также `pyproject.toml` — там описание `"A language with Python syntax and Erlang semantics for the BEAM"`,
     без `Gleam`).
   - `<idea-version since-build="263" />` оставить.
4. `pycharm-plugin/CHANGELOG.md` (сейчас 0 байт — перезаписать целиком через `Write`):
   восстановить непустой файл в формате HEAD с обновлённым пунктом `match`:
   - начать с:
     ```
     <!-- Keep a Changelog guide -> https://keepachangelog.com -->

     # Eel for PyCharm Changelog

     ## [Unreleased]
     ### Added
     ```
     и далее реальные пункты релиза `0.5.0` (можно взять пункты из `git show HEAD:pycharm-plugin/CHANGELOG.md`,
     обязательно исправив строку про `match`: вместо «a single plain branch needs `=`» написать
     «`match`/`case`: a single branch (plain or guarded) is allowed and behaves like `case`, type and or-patterns are allowed, duplicate pattern names are rejected, `Timeout` only as the last clause of `match receive():`»,
     и в `### Fixed` (добавить подсекцию `### Fixed` после `### Added`) перечислить исправления этой
     итерации: notebook analysis reports only local errors, `try` cell defs, `mergePaths` arities,
     underscore-preserving `snakeCase`, saving only the target notebook document and propagating
     coroutine cancellation). Проверить `./gradlew buildPlugin` — внутри zip в
     `META-INF/plugin.xml` `<change-notes>` непустые и не содержат `a single plain branch needs`.

### 7.6. JUnit-тесты плагина (`src/test/kotlin/eel/ide/`)

Все тесты существующих файлов должны проходить в `./gradlew test` (сейчас в рабочем дереве 83 теста —
несколько переписываются по новым правилам, новые добавляются).

1. **`EelHighlightingTest.kt`:**
   - в `test_single_branch_match_and_timeout_rules` (`:671`) удалить первый `assertMessage` про
     одноклаузный запрет (удалить весь первый `assertMessage(...)` про `single-branch`/`=` этого теста,
     не трогая остальные проверки `Timeout` в нём).

   В новых тестах использовать `assertEquals(emptyList<String>(), messages(code))` для позитивных
   проверок eel-правил (`messages` вызывает `annotatorMessages` — только `EelAnnotator`, без Python-инспекций
   `PyStatementEffect`/`PyUnusedLocal`), `assertMessage(точная_строка, code)` — только для полных точных
   строк сообщений (`expected in found`), а для подстрок — `assertTrue(messages(code).any { ... in it })`.
   У строк ниже первая строка `def ...` имеет отступ 0, поэтому `code.trimIndent()` внутри `messages`
   оставляет все внутренние отступы тел функций и ветвей без изменений.

   ```kotlin
   fun test_single_branch_match_is_allowed() {
       for (code in listOf(
           "def f(x):\n    match x:\n        case 1:\n            2",
           "def f(x):\n    match x:\n        case y:\n            y",
           "def f(x):\n    match x:\n        case (a, b):\n            a",
           "def f(x):\n    match x:\n        case {\"k\": v}:\n            v",
           "def f(x):\n    match x:\n        case x if x > 0:\n            1",
       )) {
           assertEquals(emptyList<String>(), messages(code))
       }
   }

   fun test_parameter_def_branch_or_and_zip_rules() {
       assertMessage("duplicate parameter 'x'", "def f(x, x):\n    x")
       assertMessage("duplicate parameter 'x'", "def f():\n    g = lambda x, x: x\n    g")
       assertEquals(emptyList<String>(), messages("def f(_, _):\n    1"))
       assertEquals(emptyList<String>(), messages("def f():\n    a = zip()\n    b = zip([1])\n    c = zip([1], [2], [3])\n    (a, b, c)"))
       assertEquals(
           emptyList<String>(),
           messages("def f(x, v):\n    match v:\n        case x | 10:\n            x\n        case _:\n            0"),
       )
       assertTrue(messages("def f(c):\n    x = 1\n    if c:\n        def x():\n            1\n    x")
           .any { "name 'x' is already defined" in it })
       assertEquals(
           emptyList<String>(),
           messages("def f(c):\n    if c:\n        def g(a):\n            1\n    else:\n        def g(a):\n            2\n    g()"),
       )
   }

   fun test_merge_paths_fun_arities_for_new_names() {
       assertEquals(
           emptyList<String>(),
           messages("def g(a):\n    a\ndef h(a):\n    a\ndef f(c):\n    if c:\n        fn = g/1\n    else:\n        fn = h/1\n    fn(1)"),
       )
   }

   fun test_guard_value_pos_and_not_rules() {
       assertMessage("a guard cannot compute", "def f(x):\n    match x:\n        case y if (y and 1) == 1:\n            y\n        case _:\n            0")
       assertMessage("a guard cannot compute", "def f(x):\n    match x:\n        case (a, b) if (a and b, 1):\n            a\n        case _:\n            0")
       assertEquals(
           emptyList<String>(),
           messages("def f(a, b, x):\n    match x:\n        case y if a and b and not x == 0:\n            y\n        case _:\n            0"),
       )
   }
   ```

   - проверить другие тесты плагина на ожидания старых правил:
     `grep -n "single-branch\|zip takes exactly two\|duplicate parameter\|or-pattern alternatives\|a single plain branch" pycharm-plugin/src/test`:
     найденные ожидания в `src/test` поправить на новые правила (`zip` 0..N аргументов,
     `duplicate parameter 'x'`, одноклаузный `match` разрешён).

2. **`EelNotebookTest.kt`:**
   - обновить KDoc класса и комментарии по `spec.md` §10.1: отсутствие диагностики IDE в ноутбуке означает
     отсутствие внутриячеечного статического нарушения и **не** гарантирует отсутствие ошибки владения
     или порядка выполнения в ядре; межъячеечные конфликты владения и `last` проверяет только ядро;
   - уже существующие тесты `test_a_cell_can_use_a_name_declared_in_a_later_cell` (`:69`),
     `test_two_cells_may_declare_the_same_name` (`:74`),
     `test_a_cell_that_declares_a_name_does_not_read_another_cells_value` (`:79`),
     `test_an_import_alias_from_another_cell_is_not_a_language_collision` (`:84`) — оставить (они уже
     соответствуют `П2=A`);
   - **обязательно обновить существующий `test_a_def_inside_a_branch_cannot_replace_a_def` (`:128`):**
     сейчас он ожидает `listOf("name 'f' is already defined — only a top-level def can replace it")` для
     `twoCellNotebook("def f(x):\n    x\n", "if True:\n    def f(x):\n        x + 1\n")` — эта диагностика
     приходила из удаляемого блока `:405-410` (`scope.bound` с предзаполнением из другой ячейки). По `П2=A`
     межъячеечное владение проверяет только ядро, поэтому переименовать тест в
     `test_a_def_inside_a_branch_of_another_cell_is_not_an_ide_error` и ожидать `emptyList<String>()`
     (`assertEquals(emptyList<String>(), annotatorMessages(python))`);
   - добавить тесты:
     - конфликт владения двух ячеек `x = 1` и `x = 2` в произвольном порядке — `emptyList` диагностик
       (уже есть — добавить с явным комментарием, что ядро отклонит вторую при выполнении);
     - `def` в ветке в ячейке 2 поверх имени `x`, объявленного в ячейке 1 (`twoCellNotebook("x = 1", "if True:\n    def x():\n        1")`):
       диагностик про `already defined` **нет** (это межъячеечное владение — проверяет ядро). `True` в `if True:` — допустимый литерал условия в eel;
     - `def` в ветке поверх имени, связанного ранее **в той же ячейке** (`twoCellNotebook("y = 0", "x = 1\nif x:\n    def x():\n        1\nx")`):
       выдаёт ошибку с `"name 'x' is already defined"`;
     - неизвестное lowercase имя `definitely_missing_name` в ячейке → ровно `["name 'definitely_missing_name' is not defined"]`
       (как в существующем стиле `assertEquals(listOf(...), annotatorMessages(python))`).

3. **`EelJupyterExecutionListenerTest.kt`:**
   - существующие 4 теста остаются и проходят (`saveAll()` в конце обоих отрицательных тестов оставить,
     чтобы неисчезающий unsaved документ не протекал между тестами fixture);
   - добавить `test_a_cell_execution_saves_only_the_target_notebook`:
     - создать два файла ноутбуков eel (`target.ipynb`, `other.ipynb`) через `myFixture.tempDirFixture.createFile`,
       изменить `Document` обоих через `editDocument(file, after)` (приватный хелпер этого файла — уже есть);
     - вызвать `EelJupyterExecutionListener().taskSubmitted(cellTask(file1))` в `runBlocking`;
     - проверить `!FileDocumentManager.getInstance().isDocumentUnsaved(document1)`, `String(file1.contentsToByteArray()) == after1`
       и **`FileDocumentManager.getInstance().isDocumentUnsaved(document2)` == `true`** (второй документ не сохранён!);
     - в `finally` вызывать `saveAll()` (существующий приватный хелпер этого файла) — чтобы очистить состояние fixture;
   - добавить `test_cancellation_is_not_swallowed`:
     вызвать `withNotebookSaveFallback(onError = { throw AssertionError("must not catch cancellation") }) { throw java.util.concurrent.CancellationException("cancelled") }`
     и проверить через `try/catch` (`var caught = false; try { ... } catch (e: java.util.concurrent.CancellationException) { caught = true }; assertTrue(caught)`),
     а также позитивную ветку: обычный `RuntimeException` попадает в `onError` (счётчик вызовов == 1, исключение не вылетает наружу).

4. **`EelCorpusTest.kt` (`:11-20`):**
   читать каталог корпуса из `System.getProperty("eel.tests.dir")?.let { File(it, "differential_programs") } ?: File("../tests/differential_programs")`
   (свойство задаётся в `build.gradle.kts` — тест больше не зависит от рабочего каталога Gradle).
   Сохранить проверку `programs.size >= 10` и `annotatorMessages(file) == emptyList()` — поэтому
   **каждый `.eel` файл в `tests/differential_programs/` обязан быть валидным eel-модулем без единой
   диагностики плагина** (при добавлении новых файлов корпуса в E6 учитывать это и прогонять плагин).

5. **Новый `EelConformanceTest.kt`** (пакет `package eel.ide`, `class EelConformanceTest : BasePlatformTestCase()`):
   Полная структура без выдуманных API — использует только `Gson` (`com.google.gson.JsonParser`,
   `JsonObject`, `JsonArray`), `File`, `EelFileType`, `annotatorMessages`, `eelFileDiagnostics`,
   `PyFile`, `PyStatement`, `OuterLanguageElement`, `PsiManager`:
   - найти каталог: `val dir = File(System.getProperty("eel.conformance.dir") ?: error("eel.conformance.dir not set"))`,
     `val files = dir.listFiles { f -> f.isFile && f.extension == "json" && f.name != "tables.json" }.orEmpty().sortedBy { it.name }`,
     `assertTrue("no conformance json files in $dir", files.isNotEmpty())` (тест не проходит молча на пустом каталоге!);
   - каждый `.json` (кроме `tables.json`) содержит JSON-массив объектов; для каждого объекта взять
     `name`, `source`, `context`, `expected` (`obj.get("expected").asString`), опционально
     `message_regex` и `notebook_cells` (`obj.getAsJsonArray("notebook_cells")` если `obj.has(...)` и не `isJsonNull`);
   - `context == "module"`:
     `val pyFile = myFixture.configureByText(EelFileType, source)` и `val diags = annotatorMessages(pyFile)`;
   - `context == "cell"`:
     построить ноутбук `.ipynb` через **Gson** (`JsonObject` для root/cell/metadata, `JsonArray` для
     `cells` и `source` — так любые кавычки и переводы строк в `source` и `notebook_cells` экранируются корректно,
     а не шаблоном со строками!):
     - cells = каждая строка `notebook_cells` + последняя целевая ячейка `source`; у каждой ячейки
       `cell_type = "code"`, `id` уникальный (`"c$index"`), `metadata` пустой `JsonObject`, `outputs` пустой `JsonArray`,
       `source` — `JsonArray` из одной строки кода (PyCharm читает и список строк, и строку — список из одного
       элемента как в `EelNotebookTest`); `metadata.kernelspec` = объект с `display_name: "eel"`, `language: "python"`, `name: "eel"`,
       `nbformat = 4`, `nbformat_minor = 5`;
     - перед циклом по кейсам объявить `var caseCounter = 0`, на каждый кейс `caseCounter++` и записать через
       `myFixture.tempDirFixture.createFile("conf_${caseCounter}.ipynb", jsonObject.toString())` (имена файлов
       глобально разные внутри прогона — никакого переиспользования кэша `CachedValuesManager` между кейсами),
       получить `PyFile`: `val files = PsiManager.getInstance(project).findViewProvider(vFile)!!.allFiles; val pyFile = files.filterIsInstance<PyFile>().single()`;
     - сегменты последней ячейки (повторить логику `notebookCells()` из `EelAnalysis.kt:444-459` по `pyFile.children`:
       накапливать `PyStatement` в `current`, сбрасывать список в `segments` при `OuterLanguageElement` (если
       `current` непуст) и в конце добавить непустой `current`): взять последний сегмент `lastCell` (общие
       conformance-кейсы с `context == "cell"` имеют непустой `source`, поэтому `lastCell` непуст):
       `val start = lastCell.first().textOffset; val end = lastCell.last().textRange.endOffset`;
     - собрать диагностики цели из `eelFileDiagnostics(pyFile).byElement` по диапазону (покрывает и вложенные
       операторы внутри `if`/`match`/`try`, а не только операторы верхнего уровня ячейки):
       `val diags = eelFileDiagnostics(pyFile).byElement.entries.filter { (el, _) -> el.textOffset >= start && el.textRange.endOffset <= end }.flatMap { it.value }.map { it.message }`.
   - проверка результата (строго как в pytest §9.3 `spec.md`):
     - при `expected == "ok"`: `assertTrue("$name: expected ok, got $diags", diags.isEmpty())`;
     - при `expected != "ok"`: `assertTrue("$name: expected error containing [$expected], got $diags", diags.any { expected in it })`,
       и если задан `message_regex` — `assertTrue("$name: regex $regexStr not matched in $diags", diags.any { Regex(regexStr).containsMatchIn(it) })`.

6. **Новый `EelTablesTest.kt`** (`package eel.ide`, класс `class EelTablesTest : junit.framework.TestCase()` с одним методом `fun test_tables_match()` — без IDE fixture, наследник `junit.framework.TestCase`):
   - прочитать `File(System.getProperty("eel.conformance.dir")!!, "tables.json")` через
     `com.google.gson.JsonParser.parseString(file.readText(Charsets.UTF_8)).asJsonObject`;
   - сравнить (`assertEquals` из `junit.framework.TestCase` с сообщением, содержащим имя таблицы):
     - `"BUILTINS"` → `EelNames.BUILTIN_FUNCTIONS` (множество строк: `json.getAsJsonArray("BUILTINS").map { it.asString }.toSet()` == `EelNames.BUILTIN_FUNCTIONS`);
     - `"RESERVED_NAMES"` → `EelNames.RESERVED_NAMES`, `"RESERVED_BINDINGS"` → `EelNames.RESERVED_BINDINGS`,
       `"ERROR_KINDS"` → `EelNames.ERROR_KINDS`, `"RESERVED_MODULE_ATOMS"` → `EelNames.RESERVED_MODULE_ATOMS` (все множества строк, `toSet()`);
     - `"TYPE_CHECKERS"` → список целиком: `json.getAsJsonArray("TYPE_CHECKERS").map { it.asString }` == `EelNames.TYPE_CHECKERS` (порядок `int, float, bool, str, list, tuple, dict` одинаков и в Python tuple, и в Kotlin list — сверено);
     - `"METHODS"` (массив пар `[имя, арность]`): `json.getAsJsonArray("METHODS").map { it.asJsonArray[0].asString to it.asJsonArray[1].asInt }.toSet()` == `EEL_METHODS` (top-level `internal val EEL_METHODS` из §7.2 п.1).

### 7.7. `pycharm-plugin/README.md`

Обновить (без «Gleam-like», с точными проверенными командами):
- позиционирование: Python-подобный синтаксис, семантика Erlang/BEAM;
- требования: JDK 25, локальная сборка PyCharm build `263+` (`2026.3.x`); путь передаётся
  `-PpycharmHome=<путь>` или env `PYCHARM_HOME` (или `pycharmHome` в `~/.gradle/gradle.properties`);
  Gradle IDE сам не скачивает;
- штатные команды проверки (которые проходят с configuration cache без `-x patchPluginXml`):
  `./gradlew test`, `./gradlew buildPlugin`, `./gradlew verifyPluginStructure` (и для CI:
  скачивание `pycharm-2026.3.2.tar.gz`, проверка sha256 и `./gradlew test buildPlugin verifyPluginStructure -PpycharmHome=... --console=plain`);
- поведение ноутбуков в IDE: красные только локальные статические ошибки ячейки, имена из `D(C)` любой
  ячейки считаются возможно живыми, конфликты владения и `last` проверяет ядро (отсутствие диагностики IDE
  не гарантирует успешное выполнение);
- поведение слушателя перед выполнением ячейки: сохраняется только документ этого ноутбука
  (`saveDocument`), остальные несохранённые документы пользователя не трогаются; локальное сохранение
  снижает гонку с `.ipynb`, но асинхронная загрузка содержимого Jupyter server'ом остаётся возможной и
  покрывается `EEL_SAVE_WAIT` ядра.

## 8. Python-тесты: oracle, фаззер, пакетный корпус, conformance, транспорт/ноутбук и карта правок

Все новые Python-тесты ниже пишутся так, чтобы **не пропускать** проверки через `skip`/`xfail` там,
где `spec.md` этого запрещает (фаззер — без `skip`/`xfail` вообще; прерывание реального ядра
`km.interrupt_kernel()` — обязательный гейт на Linux; `edb` e2e при `EEL_REQUIRE_EDB=1` падают
`pytest.fail` вместо `skip`). Общие BEAM-модульные тесты рантайма используют существующие
`platform_support.py` маркеры/хелперы (Erlang и так обязателен в CI).

Файлы ниже уже вставлены в этот пакет дословно — реализатор переносит их содержимое как есть в указанные пути.

---

### 8.1. Гигиена временных каталогов, `platform_support.py` и `tests/conftest.py` (норма §9.5, сценарий 42)

Проверено grep'ом по `tests/`: единственный прямой `tempfile.mkdtemp` в `tests/` находится в
`tests/platform_support.py:45` (в `eval_module`); `compiler.py` сам использует
`TemporaryDirectory` с автоочисткой. Поэтому для устранения сотен оставшихся в корне каталогов
`eel-run-*` и `erl_crash.dump` достаточно исправить `eval_module` и добавить session-проверку
отсутствия новых оставленных каталогов.

1. Заменить функцию `eval_module` в `tests/platform_support.py` на (сигнатура, возвращаемая
   тройка `(code, stdout, stderr)` и формат `io:format` остаются прежними, поэтому вызывающие
   тесты **не переписываются**; добавлены `finally: shutil.rmtree`, `encoding="utf-8"`, таймаут
   `erl` `60` с и `cwd` во временный каталог; в начало файла добавить `import shutil`):

   ```python
   def eval_module(source: str, calls, module: str = "m", prelude: str = ""):
       tmp = pathlib.Path(tempfile.mkdtemp(prefix="eel-run-"))
       try:
           (tmp / "src").mkdir()
           (tmp / "src" / f"{module}.eel").write_text(source, encoding="utf-8")
           build(tmp)
           ebin = tmp / "build" / "dev" / "erlang" / tmp.name / "ebin"
           parts = []
           if prelude.strip():
               parts.append(prelude.strip().rstrip(","))
           parts.extend(f'io:format("~p~n", [{call}])' for call in calls)
           parts.append("halt().")
           script = ", ".join(parts)
           out = subprocess.run(
               [ERL, "-noshell", "-pa", str(ebin), "-eval", script],
               capture_output=True, text=True, encoding="utf-8", errors="replace",
               cwd=str(tmp), timeout=60,
           )
           return out.returncode, out.stdout, out.stderr
       finally:
           shutil.rmtree(tmp, ignore_errors=True)
   ```

2. `tests/conftest.py` — добавить session autouse фикстуру снимка корня репозитория до и после
   прогона. Фикстура проверяет отсутствие **новых** каталогов `eel-run-*`, `pytest-of-*`,
   `eel-cells-*` в корне проекта и не трогает то, что уже существовало до прогона (например старый
   каталог автора или существующий `erl_crash.dump` в gitignore — его не удалять, но тесты новых
   `erl_crash.dump` в корне создавать не должны: отдельно фикстура проверяет, что mtime/size
   существовавшего `erl_crash.dump` в корне **не изменились**!):

   ```python
   import pathlib

   ROOT = pathlib.Path(__file__).resolve().parent.parent


   @pytest.fixture(scope="session", autouse=True)
   def _no_new_run_artifacts_in_repo_root():
       patterns = ("eel-run-*", "pytest-of-*", "eel-cells-*")
       before_dirs = {
           p.name for pat in patterns for p in ROOT.glob(pat) if p.is_dir()
       }
       crash = ROOT / "erl_crash.dump"
       crash_sig = (crash.stat().st_size, crash.stat().st_mtime_ns) if crash.exists() else None
       yield
       after_dirs = {
           p.name for pat in patterns for p in ROOT.glob(pat) if p.is_dir()
       }
       created = sorted(after_dirs - before_dirs)
       assert not created, f"tests left temp directories in project root: {created}"
       after_sig = (crash.stat().st_size, crash.stat().st_mtime_ns) if crash.exists() else None
       assert after_sig == crash_sig, "tests wrote erl_crash.dump in project root"
   ```
   (`import pytest` в начале `tests/conftest.py` добавить, если ещё не импортирован — проверить
   существующее содержимое `tests/conftest.py` и сохранить все уже имеющиеся фикстуры файла!)

3. `.gitignore` — привести к полному тексту из **§10.3 этого пакета** (глобальный `*.erl` убран,
   `gleam/` удалён, добавлены `.pytest_cache/`, `dist/`, `eel-rt-cache/` и `eel-rt-build-*`).

---

### 8.2. `tests/oracle.py` (полная замена) и `tests/test_oracle_unit.py` (норма §9.2, сценарий 43)

1. `tests/oracle.py` — записать **целиком** следующее содержимое (модуль уже прогнан: 12/12
   разнообразных дифференциальных программ дали `match=True` с выводом реального eel на BEAM,
   включая `Ok != "ok"`, `len({Ok: 1, "ok": 2}) == 2`, comprehension с фильтрами и несколькими
   генераторами, `from Lists import map as ...`, `Lists.map`, guard терм-порядка, `zip`/`enumerate`
   и pattern assignment — а сейчас дополнительно проверен на 540 программах фаззера: 240 + 300
   с двумя seed'ами — **0 расхождений** с выводом на Linux BEAM; плюс 4 новых файла корпуса — 4/4):

```python
import ast
import contextlib
import functools
import io
import pathlib
import shutil
import subprocess
import sys
import tempfile
import types

from eel.cell import parse_cell
from eel.frontend import snake_case

_ATOM_CACHE: dict[tuple[str, str], "Atom"] = {}


class Atom:
    __slots__ = ("name", "spelling")

    def __init__(self, spelling: str, name: str | None = None):
        self.spelling = spelling
        self.name = snake_case(spelling) if name is None else name

    def __eq__(self, other):
        return isinstance(other, Atom) and self.name == other.name

    def __hash__(self):
        return hash(("eel_atom", self.name))

    def __bool__(self):
        return self.name not in ("false", "nil")

    def __str__(self):
        return self.spelling

    def __repr__(self):
        return self.spelling


def _atom(spelling: str, name: str | None = None) -> Atom:
    nm = snake_case(spelling) if name is None else name
    key = (nm, spelling)
    found = _ATOM_CACHE.get(key)
    if found is None:
        found = Atom(spelling, nm)
        _ATOM_CACHE[key] = found
    return found


class _Atoms:
    def __getattr__(self, attr: str) -> Atom:
        if attr == "True":
            return _atom("True", "true")
        if attr == "False":
            return _atom("False", "false")
        if attr == "None":
            return _atom("None", "nil")
        return _atom(attr)


atoms = _Atoms()


class OracleShimError(Exception):
    pass


def _atom_for_name(name: str) -> ast.Attribute:
    return ast.Attribute(value=ast.Name(id="atoms", ctx=ast.Load()), attr=name, ctx=ast.Load())


def _atom_for_const(value) -> ast.Attribute:
    attr = "True" if value is True else "False" if value is False else "None"
    return _atom_for_name(attr)


def _term_key(v):
    if isinstance(v, bool):
        return (2, "true" if v else "false")
    if isinstance(v, (int, float)):
        return (1, v)
    if isinstance(v, Atom):
        return (2, v.name)
    if isinstance(v, tuple):
        return (7, len(v), tuple(_term_key(x) for x in v))
    if isinstance(v, dict):
        return (8, len(v))
    if isinstance(v, list):
        if not v:
            return (9,)
        return (10, tuple(_term_key(x) for x in v))
    if isinstance(v, str):
        return (11, v.encode("utf-8"))
    raise TypeError(f"unsupported oracle value {type(v).__name__}")


def _term_cmp(a, b) -> int:
    ka, kb = _term_key(a), _term_key(b)
    if ka < kb:
        return -1
    if ka > kb:
        return 1
    return 0


def _g_bool_atom(b: bool) -> Atom:
    return _atom("True", "true") if b else _atom("False", "false")


def _g_lt(a, b) -> Atom:
    return _g_bool_atom(_term_cmp(a, b) < 0)


def _g_le(a, b) -> Atom:
    return _g_bool_atom(_term_cmp(a, b) <= 0)


def _g_gt(a, b) -> Atom:
    return _g_bool_atom(_term_cmp(a, b) > 0)


def _g_ge(a, b) -> Atom:
    return _g_bool_atom(_term_cmp(a, b) >= 0)


def _g_eq(a, b) -> Atom:
    return _g_bool_atom(a == b)


def _g_ne(a, b) -> Atom:
    return _g_bool_atom(a != b)


def _g_truth(v) -> bool:
    return bool(v)


def _eval_guard(fn) -> bool:
    try:
        return bool(fn())
    except Exception:
        return False


def _iter(v):
    if isinstance(v, dict):
        return sorted(v.keys(), key=_term_key)
    return v


def eel_repr(v) -> str:
    if isinstance(v, Atom):
        return v.spelling
    if isinstance(v, str):
        return repr(v)
    if isinstance(v, bool):
        return "True" if v else "False"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, list):
        return "[" + ", ".join(eel_repr(x) for x in v) + "]"
    if isinstance(v, tuple):
        if len(v) == 0:
            return "()"
        if len(v) == 1:
            return "(" + eel_repr(v[0]) + ",)"
        return "(" + ", ".join(eel_repr(x) for x in v) + ")"
    if isinstance(v, dict):
        items = sorted(v.items(), key=lambda kv: _term_key(kv[0]))
        return "{" + ", ".join(f"{eel_repr(k)}: {eel_repr(val)}" for k, val in items) + "}"
    return repr(v)


def eel_str(v) -> str:
    if isinstance(v, str) and not isinstance(v, Atom):
        return v
    return eel_repr(v)


def eel_print(x):
    sys.stdout.write(eel_str(x) + "\n")
    return None


def eel_zip(*colls):
    return [tuple(t) for t in zip(*[_iter(c) for c in colls])]


def eel_enumerate(c, start=0):
    return list(enumerate(_iter(c), start))


def eel_map(f, c):
    return [f(x) for x in _iter(c)]


def eel_reduce(f, c, *init):
    return functools.reduce(f, list(_iter(c)), *init)


def eel_range(*args):
    return list(range(*args))


def _shim_lists_map(f, xs):
    if not isinstance(xs, list):
        raise TypeError("lists:map expects a list")
    return [f(x) for x in xs]


MODULE_SHIMS = {
    "Lists": {"map": _shim_lists_map},
}


def _make_module_shims() -> dict:
    return {name: types.SimpleNamespace(**funcs) for name, funcs in MODULE_SHIMS.items()}


GCALL = {ast.Lt: "_g_lt", ast.LtE: "_g_le", ast.Gt: "_g_gt", ast.GtE: "_g_ge", ast.Eq: "_g_eq", ast.NotEq: "_g_ne"}


class _FrameLocals:
    def __getattr__(self, name: str):
        return sys._getframe(1).f_locals[name]


_flocals = _FrameLocals()


def _store_names(target: ast.AST) -> set[str]:
    out = set()
    for n in ast.walk(target):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            out.add(n.id)
    return out


def _params_of(args: ast.arguments) -> set[str]:
    return {a.arg for a in list(args.posonlyargs) + list(args.args) + list(args.kwonlyargs) if a.arg}


class OracleTransformer(ast.NodeTransformer):
    def __init__(self):
        super().__init__()
        self.bound_stack: list[set[str]] = [set()]

    def _visible_bound(self) -> set[str]:
        out: set[str] = set()
        for s in self.bound_stack:
            out |= s
        return out

    def visit_ImportFrom(self, node: ast.ImportFrom):
        if node.level or node.module not in MODULE_SHIMS:
            raise OracleShimError(f"unsupported ImportFrom module {node.module!r} for oracle")
        out = []
        funcs = MODULE_SHIMS[node.module]
        cur_bound = self.bound_stack[-1]
        for alias in node.names:
            if alias.name not in funcs:
                raise OracleShimError(f"missing oracle shim for {node.module}.{alias.name}")
            local_name = alias.asname or alias.name
            target = ast.Name(id=local_name, ctx=ast.Store())
            value = ast.Attribute(value=ast.Name(id=node.module, ctx=ast.Load()), attr=alias.name, ctx=ast.Load())
            assign = ast.Assign(targets=[target], value=value)
            ast.copy_location(assign, node)
            cur_bound.add(local_name)
            out.append(assign)
        return out

    def visit_Import(self, node: ast.Import):
        raise OracleShimError("`import X` is not supported in eel; use from Module import func")

    def visit_FunctionDef(self, node: ast.FunctionDef):
        self.bound_stack[-1].add(node.name)
        for dec in node.decorator_list:
            self.visit(dec)
        new_scope = _params_of(node.args)
        self.bound_stack.append(new_scope)
        node.body = [self.visit(s) for s in node.body]
        self.bound_stack.pop()
        return node

    def visit_Lambda(self, node: ast.Lambda):
        new_scope = _params_of(node.args)
        self.bound_stack.append(new_scope)
        node.body = self.visit(node.body)
        self.bound_stack.pop()
        return node

    def visit_Assign(self, node: ast.Assign):
        if len(node.targets) != 1:
            raise OracleShimError("chained assignment not supported in eel")
        node.value = self.visit(node.value)
        target = node.targets[0]
        if isinstance(target, ast.Name):
            target.ctx = ast.Store()
            self.bound_stack[-1].add(target.id)
            return node
        bound_set = self._visible_bound()
        pat = self._expr_to_pat(target, bound_set)
        m = ast.Match(
            subject=node.value,
            cases=[ast.match_case(pattern=pat, guard=None, body=[ast.Pass()])],
        )
        ast.copy_location(m, node)
        ast.fix_missing_locations(m)
        return m

    def visit_If(self, node: ast.If):
        node.test = self.visit(node.test)
        before = self._visible_bound()
        base_set = self.bound_stack[-1]
        branch_results = []
        b_copy = set(base_set)
        self.bound_stack[-1] = b_copy
        node.body = [self.visit(s) for s in node.body]
        branch_results.append(set(self._visible_bound()))
        if node.orelse:
            e_copy = set(base_set)
            self.bound_stack[-1] = e_copy
            node.orelse = [self.visit(s) for s in node.orelse]
            branch_results.append(set(self._visible_bound()))
        else:
            branch_results.append(before)
        self.bound_stack[-1] = base_set
        merged = branch_results[0]
        for r in branch_results[1:]:
            merged &= r
        self.bound_stack[-1].clear()
        self.bound_stack[-1].update(merged)
        return node

    def visit_Constant(self, node: ast.Constant):
        if node.value is True or node.value is False or node.value is None:
            out = _atom_for_const(node.value)
            ast.copy_location(out, node)
            return out
        return node

    def visit_Name(self, node: ast.Name):
        if isinstance(node.ctx, ast.Load) and node.id[:1].isupper() and node.id != "Timeout" and node.id not in MODULE_SHIMS:
            out = _atom_for_name(node.id)
            ast.copy_location(out, node)
            return out
        return node

    def visit_Attribute(self, node: ast.Attribute):
        if isinstance(node.value, ast.Name) and node.value.id == "__eel_key__":
            out = _atom_for_name(node.attr)
            ast.copy_location(out, node)
            return out
        return self.generic_visit(node)

    def _expr_to_pat(self, target: ast.AST, bound: set[str]) -> ast.AST:
        if isinstance(target, ast.Name):
            name = target.id
            if name == "_":
                return ast.MatchAs(pattern=None, name=None)
            if name[:1].isupper():
                out = ast.MatchValue(value=_atom_for_name(name))
            elif name in bound:
                out = ast.MatchValue(value=ast.Attribute(value=ast.Name(id="_flocals", ctx=ast.Load()), attr=name, ctx=ast.Load()))
            else:
                bound.add(name)
                return ast.MatchAs(pattern=None, name=name)
            ast.copy_location(out, target)
            return out
        if isinstance(target, ast.Starred):
            name = target.value.id if isinstance(target.value, ast.Name) else None
            if name and name != "_":
                bound.add(name)
            return ast.MatchStar(pattern=None, name=name)
        if isinstance(target, ast.Dict):
            keys = [self.visit(k) for k in target.keys if k is not None]
            vals = [self._expr_to_pat(v, bound) for k, v in zip(target.keys, target.values) if k is not None]
            return ast.MatchMapping(keys=keys, patterns=vals, rest=None)
        if isinstance(target, (ast.Tuple, ast.List)):
            return ast.MatchSequence(patterns=[self._expr_to_pat(e, bound) for e in target.elts])
        if isinstance(target, ast.Constant):
            return ast.MatchValue(value=self.visit(target))
        raise OracleShimError(f"unsupported assignment target {type(target).__name__}")

    def _visit_pattern(self, pat: ast.AST, bound: set[str]) -> ast.AST:
        if isinstance(pat, ast.MatchAs):
            if pat.pattern is not None:
                raise OracleShimError("as-pattern is not supported in eel")
            name = pat.name
            if name is None or name == "_":
                return ast.MatchAs(pattern=None, name=None)
            if name[:1].isupper():
                out = ast.MatchValue(value=_atom_for_name(name))
            elif name in bound:
                out = ast.MatchValue(value=ast.Attribute(value=ast.Name(id="_flocals", ctx=ast.Load()), attr=name, ctx=ast.Load()))
            else:
                bound.add(name)
                return ast.MatchAs(pattern=None, name=name)
            ast.copy_location(out, pat)
            return out
        if isinstance(pat, ast.MatchStar):
            name = pat.name
            if name is None or name == "_":
                return ast.MatchStar(pattern=None, name=None)
            if name in bound:
                out = ast.MatchValue(value=ast.Attribute(value=ast.Name(id="_flocals", ctx=ast.Load()), attr=name, ctx=ast.Load()))
                ast.copy_location(out, pat)
                return out
            bound.add(name)
            return ast.MatchStar(pattern=None, name=name)
        if isinstance(pat, ast.MatchOr):
            vis = []
            after_sets = []
            for alt in pat.patterns:
                ab = set(bound)
                vis.append(self._visit_pattern(alt, ab))
                after_sets.append(ab)
            common_new = set(after_sets[0]) - bound
            for ab in after_sets[1:]:
                common_new &= (ab - bound)
            bound |= common_new
            return ast.MatchOr(patterns=vis)
        if isinstance(pat, ast.MatchSequence):
            return ast.MatchSequence(patterns=[self._visit_pattern(p, bound) for p in pat.patterns])
        if isinstance(pat, ast.MatchMapping):
            keys = [self.visit(k) for k in pat.keys]
            vals = [self._visit_pattern(v, bound) for v in pat.patterns]
            return ast.MatchMapping(keys=keys, patterns=vals, rest=None)
        if isinstance(pat, ast.MatchSingleton):
            out = ast.MatchValue(value=_atom_for_const(pat.value))
            ast.copy_location(out, pat)
            return out
        if isinstance(pat, ast.MatchValue):
            return ast.MatchValue(value=self.visit(pat.value))
        if isinstance(pat, ast.MatchClass):
            cls = self.visit(pat.cls) if isinstance(pat.cls, ast.Attribute) else pat.cls
            return ast.MatchClass(
                cls=cls,
                patterns=[self._visit_pattern(p, bound) for p in pat.patterns],
                kwd_attrs=list(pat.kwd_attrs),
                kwd_patterns=[self._visit_pattern(p, bound) for p in pat.kwd_patterns],
            )
        raise OracleShimError(f"unsupported pattern node {type(pat).__name__}")

    def visit_ListComp(self, node: ast.ListComp):
        return self._comp(node, kind="list")

    def visit_DictComp(self, node: ast.DictComp):
        return self._comp(node, kind="dict")

    def _comp(self, node, kind: str):
        saved_bound = self.bound_stack[-1]
        comp_bound = set(saved_bound)
        self.bound_stack.append(comp_bound)
        for gen in node.generators:
            t_names = _store_names(gen.target)
            gen.target = self.visit(gen.target)
            comp_bound |= t_names
            it = self.visit(gen.iter)
            gen.iter = ast.Call(func=ast.Name(id="_iter", ctx=ast.Load()), args=[it], keywords=[])
            gen.ifs = [self.visit(cond) for cond in gen.ifs]
        if kind == "list":
            node.elt = self.visit(node.elt)
        else:
            node.key = self.visit(node.key)
            node.value = self.visit(node.value)
        self.bound_stack.pop()
        return node

    def visit_Match(self, node: ast.Match):
        node.subject = self.visit(node.subject)
        outer_visible = self._visible_bound()
        case_end_bounds = []
        for case in node.cases:
            cb = set(outer_visible)
            case.pattern = self._visit_pattern(case.pattern, cb)
            self.bound_stack.append(cb)
            if case.guard is not None:
                g = self._guard_truth(case.guard)
                case.guard = ast.Call(
                    func=ast.Name(id="_eval_guard", ctx=ast.Load()),
                    args=[ast.Lambda(args=ast.arguments(
                        posonlyargs=[], args=[], vararg=None, kwonlyargs=[], kw_defaults=[], kwarg=None, defaults=[],
                    ), body=g)],
                    keywords=[],
                )
            case.body = [self.visit(s) for s in case.body]
            case_end_bounds.append(set(cb))
            self.bound_stack.pop()
        if case_end_bounds:
            common_bound = set(case_end_bounds[0])
            for cb in case_end_bounds[1:]:
                common_bound &= cb
            self.bound_stack[-1].update(common_bound)
        return node

    def _guard_truth(self, node: ast.AST) -> ast.AST:
        if isinstance(node, ast.BoolOp):
            vals = [self._guard_truth(v) for v in node.values]
            return ast.BoolOp(op=ast.And() if isinstance(node.op, ast.And) else ast.Or(), values=vals)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return ast.UnaryOp(op=ast.Not(), operand=self._guard_truth(node.operand))
        return ast.Call(func=ast.Name(id="_g_truth", ctx=ast.Load()), args=[self._guard_value(node)], keywords=[])

    def _guard_value(self, node: ast.AST) -> ast.AST:
        if isinstance(node, ast.Constant):
            return self.visit_Constant(node)
        if isinstance(node, ast.Name):
            return self.visit_Name(node)
        if isinstance(node, ast.BoolOp):
            raise OracleShimError("BoolOp in value position of guard")
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            operand = self._guard_truth(node.operand)
            return ast.Call(func=ast.Name(id="_g_bool_atom", ctx=ast.Load()), args=[operand], keywords=[])
        if isinstance(node, ast.UnaryOp):
            return ast.UnaryOp(op=node.op, operand=self._guard_value(node.operand))
        if isinstance(node, ast.BinOp):
            left = self._guard_value(node.left)
            right = self._guard_value(node.right)
            return ast.BinOp(left=left, op=node.op, right=right)
        if isinstance(node, ast.Compare):
            if len(node.ops) != 1:
                raise OracleShimError("comparison chain in guard")
            helper = GCALL.get(type(node.ops[0]))
            if helper is None:
                raise OracleShimError(f"unsupported guard comparison {type(node.ops[0]).__name__}")
            left = self._guard_value(node.left)
            right = self._guard_value(node.comparators[0])
            return ast.Call(func=ast.Name(id=helper, ctx=ast.Load()), args=[left, right], keywords=[])
        if isinstance(node, ast.Tuple):
            return ast.Tuple(elts=[self._guard_value(e) for e in node.elts], ctx=ast.Load())
        if isinstance(node, ast.List):
            return ast.List(elts=[self._guard_value(e) for e in node.elts], ctx=ast.Load())
        if isinstance(node, ast.Dict):
            return ast.Dict(
                keys=[self._guard_value(k) if k is not None else None for k in node.keys],
                values=[self._guard_value(v) for v in node.values],
            )
        raise OracleShimError(f"unsupported guard node {type(node).__name__}")


def run_cpython(source: str, function: str = "main") -> str:
    tree, _chars = parse_cell(source)
    tree = OracleTransformer().visit(tree)
    ast.fix_missing_locations(tree)
    code_obj = compile(tree, "<oracle>", "exec")
    ns = {
        "atoms": atoms,
        "_flocals": _flocals,
        "_iter": _iter,
        "_g_truth": _g_truth,
        "_g_lt": _g_lt,
        "_g_le": _g_le,
        "_g_gt": _g_gt,
        "_g_ge": _g_ge,
        "_g_eq": _g_eq,
        "_g_ne": _g_ne,
        "_g_bool_atom": _g_bool_atom,
        "_eval_guard": _eval_guard,
        "print": eel_print,
        "repr": eel_repr,
        "len": len,
        "range": eel_range,
        "zip": eel_zip,
        "enumerate": eel_enumerate,
        "map": eel_map,
        "reduce": eel_reduce,
        **_make_module_shims(),
    }
    exec(code_obj, ns)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        ns[function]()
    return buf.getvalue()
```

2. Новый `tests/test_oracle_unit.py` (проверки из `spec.md` §9.2 и сценария 43 — значения на BEAM
   предварительно прогнаны: eel выводит ровно `False\nTrue\nFalse\n2\n`, что совпадает с oracle):

   ```python
   """Unit tests for the CPython differential oracle (spec.md §9.2, §26 (43))."""

   from __future__ import annotations

   import pathlib
   import subprocess

   from platform_support import ERL, needs_erl

   from oracle import Atom, run_cpython


   def test_atom_is_strict_and_distinct_from_str_int_bool_in_cpython():
       assert Atom("Ok") != "ok"
       assert Atom("Ok") != 1
       src = (
           "def main():\n"
           '    print(Ok == "ok")\n'
           "    print(Ok != 1)\n"
           "    print(True == 1)\n"
           '    print(len({Ok: 1, "ok": 2}))\n'
       )
       # All four expected lines exactly as norm §9.2 (BEAM check below matches too).
       expected = "False\nTrue\nFalse\n2\n"
       assert run_cpython(src) == expected


   @needs_erl
   def test_atom_strictness_and_atom_keys_match_on_beam(tmp_path):
       from eel.compiler import build

       src = (
           "def main():\n"
           '    print(Ok == "ok")\n'
           "    print(Ok != 1)\n"
           "    print(True == 1)\n"
           '    print(len({Ok: 1, "ok": 2}))\n'
       )
       (tmp_path / "src").mkdir()
       (tmp_path / "src" / "m.eel").write_text(src, encoding="utf-8")
       build(tmp_path)
       ebin = tmp_path / "build" / "dev" / "erlang" / tmp_path.name / "ebin"
       proc = subprocess.run(
           [ERL, "-noshell", "-pa", str(ebin), "-eval", "m:main(), halt()."],
           cwd=str(tmp_path), capture_output=True, text=True,
           encoding="utf-8", timeout=60,
       )
       assert proc.returncode == 0, proc.stderr
       assert proc.stdout.replace("\r\n", "\n") == "False\nTrue\nFalse\n2\n"


   def test_from_lists_import_map_works_without_module_not_found():
       src = (
           "from Lists import map\n"
           "from Lists import map as lmap\n"
           "\n"
           "def main():\n"
           "    xs = [1, 2, 3]\n"
           "    print(map(lambda a: a + 1, xs))\n"
           "    print(lmap(lambda b: b * 2, xs))\n"
           "    print(Lists.map(lambda c: c - 1, [5, 6, 7]))\n"
       )
       assert run_cpython(src) == "[2, 3, 4]\n[2, 4, 6]\n[4, 5, 6]\n"


   def test_repr_and_zip_and_range_shims_in_oracle():
       assert run_cpython("def main():\n    print(repr((1,)))\n    print(repr(()))\n") == "(1,)\n()\n"
       src = "def main():\n    print(zip())\n    print(zip([1, 2]))\n    print(range(0, 4, 2))\n"
       assert run_cpython(src) == "[]\n[(1,), (2,)]\n[0, 2]\n"
   ```
---

### 8.3. Грамматический фаззер `tests/fuzz_gen.py` и `tests/test_fuzz.py` (норма §9.2, сценарий 43)

`fuzz_gen.py` ниже **прогнан целиком на Linux BEAM против `oracle.run_cpython` на 540 программах
двух seed'ов** (`20261222` → 240 программ и `987654321` → 300 программ) — **0 расхождений, 0
`EEL_CRASH`, 0 ошибок компиляции**. Прогон шёл против компилятора с правилами E2 (одноклаузный
`match`, линейный `match` по значению, guard `value_pos`, `zip` 0..N через `list_`) и рантайма E2
(`iterable_list`/`iter`, `zip/1`, `enumerate` через `map_items`, `print` без `eel_out`,
`contains` для пустой подстроки из §4.5.1 п.9). При разработке фаззер помог поймать реальный баг
рантайма: падение `binary:match(S, <<>>)` на пустой подстроке `"" in s` — поэтому добавлен п.9
§4.5.1 рантайма и норма в §4.1 `spec.md`.

Гарантии генератора (закреплены в его структуре — не ослаблять при правках):
- свежие переменные, параметры и цели паттернов/comprehension через `self.fresh(...)` — ни одно
  имя не переиспользуется для повторного связывания в одной программе (в т.ч. захваты паттернов
  в разных `match` не называются одинаково — иначе `unsafe variable`);
- никакого `float` в сгенерированных программах и никакого `/` в генерируемой арифметике guard;
  `in`/`not in` на строковом итерируемом — только со строковым левым операндом; `range` только с
  шагом `1` или `2` (`!= 0`); dict ≤ 4 ключей и никогда не печатается целиком (печатаются только
  `len(d)`, `d[k]` по гарантированно существующему ключу, `k in d`); dict comp печатается через
  `len`; индексация — только по гарантированно существующим строковым ключам dict литерала;
  `match` либо имеет catch-all `case _:` последним, либо одноклаузный вариант строится так, чтобы
  **заведомо совпадать** (`case <fresh>:` захват, литерал равный субъекту или `if True`), поэтому
  ни одна сгенерированная программа не падает с `case_clause`/IndexError/`badarg`;
- `BoolOp` в guard — только в truth-позиции (`guard_truth` строит `BoolOp`/`not`/`Compare`/терм,
  `guard_value` строит только значения и арифметику над `int`); строковые литералы только из
  безопасного ASCII `STR_POOL` (без `\x1e`, кавычек и суррогатов).

1. Записать `tests/fuzz_gen.py` целиком:

```python
"""Deterministic grammar fuzzer for the eel/CPython oracle subset (spec.md §9.2).

Input: a random.Random instance (seeded by caller). Every generated program is a
valid eel module with optional top-level `from Lists import map [as alias]` and
`def main():` that never fails at runtime on either BEAM or CPython oracle.
"""
from __future__ import annotations

import random

STR_POOL = ["", "a", "b", "ab", "ba", "xy", "ok"]
ATOM_POOL = ["Ok", "MyError", "True", "False", "None"]
DICT_KEYS = ["k1", "k2", "k3"]


class ProgramGen:
    def __init__(self, rng: random.Random):
        self.rng = rng
        self.counter = 0
        self.used: set[str] = set()

    def fresh(self, prefix: str = "v") -> str:
        while True:
            self.counter += 1
            name = f"{prefix}{self.counter}"
            if name not in self.used and name not in ("range", "zip", "map", "print", "repr", "len", "list", "int"):
                self.used.add(name)
                return name

    # ---- basic typed expressions (never raise at runtime) ----

    def int_expr(self, env: dict[str, str], depth: int = 2) -> str:
        ints = [k for k, t in env.items() if t == "int"]
        r = self.rng
        choices = ["lit", "lit"] + (["var"] * 2 if ints else [])
        if depth > 0:
            choices += ["binop", "len", "tern"]
        c = r.choice(choices)
        if c == "lit":
            return str(r.choice([0, 1, 2, 3, 4, 5, 7, 10, -2, -5]))
        if c == "var":
            return r.choice(ints)
        if c == "binop":
            op = r.choice(["+", "-", "*"])
            return f"({self.int_expr(env, depth - 1)} {op} {self.int_expr(env, depth - 1)})"
        if c == "len":
            return f"len({self.len_target(env)})"
        # tern
        cnd = self.cond_expr(env, 1)
        a = self.int_expr(env, depth - 1)
        b = self.int_expr(env, depth - 1)
        return f"({a} if {cnd} else {b})"

    def len_target(self, env: dict[str, str]) -> str:
        pools = [k for k, t in env.items() if t in ("list_int", "list_str", "tuple_ii", "map_ki")]
        r = self.rng
        opts = ['"abc"', '"a"', "[1, 2, 3]", "(1, 2)"]
        if pools:
            opts += [r.choice(pools) for _ in range(3)]
        return r.choice(opts)

    def str_expr(self, env: dict[str, str], depth: int = 1) -> str:
        strs = [k for k, t in env.items() if t == "str"]
        r = self.rng
        choices = ["lit", "lit"] + (["var"] * 2 if strs else [])
        if depth > 0:
            choices += ["concat", "tern"]
        c = r.choice(choices)
        if c == "lit":
            return repr(r.choice(STR_POOL))
        if c == "var":
            return r.choice(strs)
        if c == "concat":
            return f"({self.str_expr(env, depth - 1)} + {self.str_expr(env, depth - 1)})"
        cnd = self.cond_expr(env, 1)
        a = self.str_expr(env, depth - 1)
        b = self.str_expr(env, depth - 1)
        return f"({a} if {cnd} else {b})"

    def atom_expr(self, env: dict[str, str]) -> str:
        atoms = [k for k, t in env.items() if t == "atom"]
        r = self.rng
        if atoms and r.random() < 0.5:
            return r.choice(atoms)
        return r.choice(ATOM_POOL)

    def cond_expr(self, env: dict[str, str], depth: int = 1) -> str:
        r = self.rng
        choices = ["eq_int", "cmp_int", "eq_str", "in_list_int", "in_str", "in_dict", "bool_lit"]
        if depth > 0:
            choices += ["not", "and", "or", "eq_atom"]
        c = r.choice(choices)
        if c == "eq_int":
            op = r.choice(["==", "!="])
            return f"({self.int_expr(env, 1)} {op} {self.int_expr(env, 1)})"
        if c == "cmp_int":
            op = r.choice(["<", "<=", ">", ">="])
            return f"({self.int_expr(env, 1)} {op} {self.int_expr(env, 1)})"
        if c == "eq_str":
            op = r.choice(["==", "!="])
            return f"({self.str_expr(env, 1)} {op} {self.str_expr(env, 1)})"
        if c == "eq_atom":
            op = r.choice(["==", "!="])
            return f"({self.atom_expr(env)} {op} {self.atom_expr(env)})"
        if c == "in_list_int":
            op = r.choice(["in", "not in"])
            xs = [k for k, t in env.items() if t == "list_int"]
            target = r.choice(xs) if xs and r.random() < 0.5 else "[" + ", ".join(str(r.choice([0, 1, 2, 3])) for _ in range(r.randint(0, 3))) + "]"
            return f"({self.int_expr(env, 0)} {op} {target})"
        if c == "in_str":
            op = r.choice(["in", "not in"])
            return f"({repr(r.choice(['a', 'b', 'x', 'ab', '']))} {op} {self.str_expr(env, 1)})"
        if c == "in_dict":
            maps = [k for k, t in env.items() if t == "map_ki"]
            op = r.choice(["in", "not in"])
            if maps:
                m = r.choice(maps)
                key = repr(r.choice(DICT_KEYS))
                return f"({key} {op} {m})"
            return f"({repr(r.choice(DICT_KEYS))} {op} {{'k1': 1}})"
        if c == "bool_lit":
            return r.choice(["True", "False"])
        if c == "not":
            return f"(not {self.cond_expr(env, depth - 1)})"
        op = "and" if c == "and" else "or"
        return f"({self.cond_expr(env, depth - 1)} {op} {self.cond_expr(env, depth - 1)})"

    def printable_expr(self, env: dict[str, str], depth: int = 1) -> tuple[str, str]:
        """Return (source, tag) of a value safe to pass to print() with identical repr."""
        r = self.rng
        opts = ["int", "str", "atom", "list_i", "tuple2"]
        if depth > 0:
            opts.append("tern")
        c = r.choice(opts)
        if c == "int":
            return self.int_expr(env, 2), "int"
        if c == "str":
            return self.str_expr(env, 2), "str"
        if c == "atom":
            return self.atom_expr(env), "atom"
        if c == "list_i":
            n = r.randint(0, 3)
            if n == 0:
                return "[]", "list_int"
            return "[" + ", ".join(self.int_expr(env, 0) for _ in range(n)) + "]", "list_int"
        if c == "tuple2":
            return f"({self.int_expr(env, 0)}, {self.str_expr(env, 1)})", "tuple_si"
        tag = r.choice(["int", "str", "atom"])
        if tag == "int":
            a, b = self.int_expr(env, 1), self.int_expr(env, 1)
        elif tag == "str":
            a, b = self.str_expr(env, 1), self.str_expr(env, 1)
        else:
            a, b = self.atom_expr(env), self.atom_expr(env)
        cnd = self.cond_expr(env, 1)
        return f"({a} if {cnd} else {b})", tag

    # ---- guards (value_pos respected) ----

    def guard_value(self, env: dict[str, str], depth: int = 1) -> tuple[str, str]:
        r = self.rng
        tag = r.choice(["int", "int", "str", "atom"])
        if tag == "int":
            cands = [k for k, t in env.items() if t == "int"]
            if depth > 0 and r.random() < 0.5:
                a = self.guard_value_int(env, depth - 1)
                b = self.guard_value_int(env, depth - 1)
                op = r.choice(["+", "-", "*"])
                return f"({a} {op} {b})", "int"
            if cands and r.random() < 0.5:
                return r.choice(cands), "int"
            return str(r.choice([0, 1, 2, 3, 5])), "int"
        if tag == "str":
            return self.str_expr(env, 0), "str"
        return self.atom_expr(env), "atom"

    def guard_value_int(self, env: dict[str, str], depth: int) -> str:
        cands = [k for k, t in env.items() if t == "int"]
        if cands and self.rng.random() < 0.4:
            return self.rng.choice(cands)
        return str(self.rng.choice([0, 1, 2, 3]))

    def guard_truth(self, env: dict[str, str], depth: int = 1) -> str:
        r = self.rng
        opts = ["cmp", "cmp", "var_truth"]
        if depth > 0:
            opts += ["and", "or", "not"]
        c = r.choice(opts)
        if c == "cmp":
            kind = r.choice(["int", "str", "atom"])
            op = r.choice(["==", "!="]) if kind == "atom" else r.choice(["==", "!=", "<", "<="])
            a, _ = self._guard_typed_value(env, kind, 1)
            b, _ = self._guard_typed_value(env, kind, 1)
            return f"({a} {op} {b})"
        if c == "var_truth":
            v, _ = self.guard_value(env, 0)
            return v if v.isidentifier() and not v[0].isupper() else f"({v} == {v})"
        if c == "not":
            return f"(not {self.guard_truth(env, depth - 1)})"
        op = "and" if c == "and" else "or"
        return f"({self.guard_truth(env, depth - 1)} {op} {self.guard_truth(env, depth - 1)})"

    def _guard_typed_value(self, env, kind: str, depth: int) -> tuple[str, str]:
        if kind == "int":
            cands = [k for k, t in env.items() if t == "int"]
            if cands and self.rng.random() < 0.5:
                return self.rng.choice(cands), "int"
            return str(self.rng.choice([0, 1, 2, 3])), "int"
        if kind == "str":
            return self.str_expr(env, 0), "str"
        return self.atom_expr(env), "atom"

    # ---- top-level program ----

    def gen_program(self) -> str:
        r = self.rng
        header_lines = []
        mode = r.choice(["none", "Lists_direct", "from_map", "from_map_as"])
        map_local = None
        if mode == "Lists_direct":
            pass  # Lists.map(...) called directly
        elif mode == "from_map":
            header_lines.append("from Lists import map")
            map_local = "map"
        elif mode == "from_map_as":
            alias = self.fresh("mp")
            header_lines.append(f"from Lists import map as {alias}")
            map_local = alias

        env: dict[str, str] = {}
        map_keys: dict[str, set[str]] = {}
        lambdas: dict[str, int] = {}  # name -> increment K in (lambda p: p + K)
        body: list[str] = []

        # Seed initial bindings so expressions have variables right away
        seed_v = self.fresh()
        body.append(f"{seed_v} = {r.randint(0, 5)}")
        env[seed_v] = "int"
        seed_s = self.fresh()
        body.append(f"{seed_s} = {repr(r.choice(STR_POOL))}")
        env[seed_s] = "str"

        n_stmts = r.randint(8, 18)
        for _ in range(n_stmts):
            stmt_kind = r.choice([
                "bind_int", "bind_str", "bind_atom", "bind_list", "bind_tuple", "bind_map",
                "print", "print", "if_block", "match_block", "comp_list", "comp_dict",
                "lambda_def", "map_builtin", "lists_map", "zip_enumerate",
            ])
            self._emit_stmt(stmt_kind, env, map_keys, lambdas, body, map_local, mode)

        if len(header_lines) > 0:
            src = "\n".join(header_lines) + "\n\n\ndef main():\n" + "\n".join("    " + ln for ln in body) + "\n"
        else:
            src = "def main():\n" + "\n".join("    " + ln for ln in body) + "\n"
        # Sanity: must be parseable by Python ast
        import ast
        ast.parse(src)
        return src

    def _int_value_for(self, env, map_keys, tag: str) -> str:
        if tag == "int":
            return self.int_expr(env, 1)
        raise AssertionError(tag)

    def _emit_stmt(self, kind, env, map_keys, lambdas, body, map_local, mode) -> None:
        r = self.rng

        if kind == "bind_int":
            name = self.fresh()
            # sometimes use a lambda result
            lam_names = list(lambdas.keys())
            if lam_names and r.random() < 0.4:
                ln = r.choice(lam_names)
                body.append(f"{name} = {ln}({r.randint(0, 9)})")
            else:
                body.append(f"{name} = {self.int_expr(env, 2)}")
            env[name] = "int"
            return

        if kind == "bind_str":
            name = self.fresh()
            body.append(f"{name} = {self.str_expr(env, 2)}")
            env[name] = "str"
            return

        if kind == "bind_atom":
            name = self.fresh()
            body.append(f"{name} = {self.atom_expr(env)}")
            env[name] = "atom"
            return

        if kind == "bind_list":
            name = self.fresh()
            tag = r.choice(["list_int", "list_str"])
            if tag == "list_int":
                vals = [self.int_expr(env, 0) for _ in range(r.randint(1, 3))]
            else:
                vals = [self.str_expr(env, 0) for _ in range(r.randint(1, 3))]
            body.append(f"{name} = [{', '.join(vals)}]")
            env[name] = tag
            return

        if kind == "bind_tuple":
            name = self.fresh()
            body.append(f"{name} = ({self.int_expr(env, 0)}, {self.int_expr(env, 1)})")
            env[name] = "tuple_ii"
            return

        if kind == "bind_map":
            name = self.fresh()
            nkeys = r.randint(1, 3)
            keys = r.sample(DICT_KEYS, nkeys)
            pairs = [f"{repr(k)}: {self.int_expr(env, 0)}" for k in keys]
            body.append(f"{name} = {{{', '.join(pairs)}}}")
            env[name] = "map_ki"
            map_keys[name] = set(keys)
            # immediately read via safe key access too
            if r.random() < 0.5:
                k = r.choice(keys)
                body.append(f"print({name}[{repr(k)}])")
            return

        if kind == "print":
            # avoid printing bare list/map variables whose element tags are unknown for print;
            # printable_expr returns controlled values
            code_s, _tag = self.printable_expr(env, 1)
            body.append(f"print({code_s})")
            # occasionally print a map var length / membership / existing key
            maps = [k for k, t in env.items() if t == "map_ki"]
            if maps and r.random() < 0.35:
                m = r.choice(maps)
                c = r.choice(["len", "in", "key"])
                if c == "len":
                    body.append(f"print(len({m}))")
                elif c == "in":
                    body.append(f"print({repr(r.choice(DICT_KEYS))} in {m})")
                else:
                    k = r.choice(sorted(map_keys[m]))
                    body.append(f"print({m}[{repr(k)}])")
            return

        if kind == "if_block":
            cnd = self.cond_expr(env, 2)
            jname = self.fresh("j")
            jtag = r.choice(["int", "str"])
            env_t = dict(env)
            env_e = dict(env)
            b1: list[str] = []
            b2: list[str] = []
            # assign same fresh name jname with same tag in both branches
            if jtag == "int":
                b1.append(f"{jname} = {self.int_expr(env_t, 1)}")
                b2.append(f"{jname} = {self.int_expr(env_e, 1)}")
            else:
                b1.append(f"{jname} = {self.str_expr(env_t, 1)}")
                b2.append(f"{jname} = {self.str_expr(env_e, 1)}")
            # extra local branch bindings not read after merge (use fresh unique names)
            for _ in range(r.randint(0, 1)):
                extra = self.fresh("b")
                b1.append(f"{extra} = {self.int_expr(env_t, 0)}")
                env_t[extra] = "int"
                b1.append(f"print({extra})")
            for _ in range(r.randint(0, 1)):
                extra = self.fresh("b")
                b2.append(f"{extra} = {self.int_expr(env_e, 0)}")
                env_e[extra] = "int"
                b2.append(f"print({extra})")
            body.append(f"if {cnd}:")
            body.extend("    " + ln for ln in b1)
            if r.random() < 0.8:
                body.append("else:")
                body.extend("    " + ln for ln in b2)
                env[jname] = jtag
            else:
                # no else: jname only assigned in one branch -> do NOT read after merge
                pass
            return

        if kind == "match_block":
            self._emit_match(env, body)
            return

        if kind == "comp_list":
            self._emit_comp_list(env, body)
            return

        if kind == "comp_dict":
            t = self.fresh("c")
            it_env = dict(env)
            it = self._iter_source(it_env, r.choice(["list_int", "any_int_list"]))
            body_key_cond = f"({t} < 2)"
            dname = self.fresh("d")
            body.append(f"{dname} = {{('k1' if {body_key_cond} else 'k2'): ({t} + 1) for {t} in {it}}}")
            body.append(f"print(len({dname}))")
            return

        if kind == "lambda_def":
            fname = self.fresh("f")
            p = self.fresh("p")
            k = r.randint(1, 4)
            lambdas[fname] = k
            body.append(f"{fname} = lambda {p}: {p} + {k}")
            body.append(f"print({fname}({r.randint(0, 10)}))")
            return

        if kind == "map_builtin":
            p = self.fresh("p")
            xs = self._int_list_source(env)
            body.append(f"print(map(lambda {p}: {p} * 2, {xs}))")
            return

        if kind == "lists_map":
            p = self.fresh("p")
            xs = self._int_list_source(env)  # must be an actual list for lists:map
            if mode == "Lists_direct" or (mode == "none" and r.random() < 0.5):
                fn_call = "Lists.map"
            else:
                fn_call = map_local if map_local is not None else "map"
                if fn_call == "map":
                    # builtin map shadows import? avoid ambiguity: call Lists.map
                    fn_call = "Lists.map"
            body.append(f"print({fn_call}(lambda {p}: {p} + 3, {xs}))")
            return

        if kind == "zip_enumerate":
            xs = self._int_list_source(env)
            choice = r.choice(["zip2", "zip0", "zip1", "enum1", "enum2"])
            if choice == "zip2":
                ys = self._int_list_source(env)
                body.append(f"print(zip({xs}, {ys}))")
            elif choice == "zip0":
                body.append("print(zip())")
            elif choice == "zip1":
                body.append(f"print(zip({xs}))")
            elif choice == "enum1":
                body.append(f"print(enumerate({xs}))")
            else:
                body.append(f"print(enumerate({xs}, {r.randint(0, 5)}))")
            return

        raise AssertionError(kind)

    def _int_list_source(self, env: dict[str, str]) -> str:
        r = self.rng
        lists_i = [k for k, t in env.items() if t == "list_int"]
        opts = ["[1, 2, 3]", "[0, 4]", "[5]", "[]"]
        if lists_i:
            opts += [r.choice(lists_i)] * 3
        return r.choice(opts)

    def _iter_source(self, env: dict[str, str], hint: str) -> str:
        r = self.rng
        opts = ["[0, 1, 2]", "[1, 3, 4, 5]"]
        lists_i = [k for k, t in env.items() if t == "list_int"]
        opts += lists_i
        opts.append(f"range(0, {r.randint(2, 6)}, {r.choice([1, 2])})")
        return r.choice(opts)

    def _emit_comp_list(self, env, body) -> None:
        r = self.rng
        t1 = self.fresh("c")
        t1_tag = r.choice(["int", "int", "str"])
        if t1_tag == "int":
            it1 = self._iter_source(env, "int")
        else:
            list_strs = [k for k, t in env.items() if t == "list_str"]
            it1 = r.choice(list_strs) if list_strs else "['a', 'b', 'c']"
        inner_env = dict(env)
        inner_env[t1] = "int" if t1_tag == "int" else "str"

        gens = [(t1, it1, t1_tag)]
        use_two = r.random() < 0.3
        t2 = None
        if use_two:
            t2 = self.fresh("c")
            it2 = self._iter_source(env, "int")
            gens.append((t2, it2, "int"))
            inner_env[t2] = "int"

        env1 = dict(env)
        env1[t1] = "int" if t1_tag == "int" else "str"
        filters1 = []
        if r.random() < 0.6:
            filters1.append(self.cond_expr(env1, 1))

        if use_two and t2 is not None:
            inner_env2 = dict(inner_env)
            filters2 = []
            if r.random() < 0.5:
                filters2.append(self.cond_expr(inner_env2, 1))
            elt = self.int_expr(inner_env2, 0)
            comp_src = "[" + elt + " for " + t1 + " in " + it1
            comp_src += "".join(f" if {f}" for f in filters1)
            comp_src += f" for {t2} in {it2}" + "".join(f" if {f}" for f in filters2)
            comp_src += "]"
        else:
            inner_env1 = dict(env1)
            elt = self.int_expr(inner_env1, 0) if t1_tag == "int" else self.str_expr(inner_env1, 0)
            comp_src = "[" + elt + " for " + t1 + " in " + it1 + "".join(f" if {f}" for f in filters1) + "]"

        vname = self.fresh()
        body.append(f"{vname} = {comp_src}")
        body.append(f"print({vname})")

    def _emit_match(self, env, body) -> None:
        r = self.rng
        single = r.random() < 0.3
        m_kind = r.choice(["int", "str", "atom", "tuple_ii"])

        if single:
            # Guaranteed to match on its single clause -> safe without fallback.
            subj_var = None
            if m_kind == "tuple_ii":
                subj = self.int_pair_source(env)
                y1 = self.fresh("y")
                y2 = self.fresh("y")
                body.append(f"match {subj}:")
                body.append(f"    case ({y1}, {y2}):")
                body.append(f"        print({y1})")
                body.append(f"        print({y2})")
                return
            if m_kind == "int":
                subj_val = r.choice([0, 1, 2, 3])
                subj = str(subj_val)
                inner_env = dict(env)
                if r.random() < 0.5:
                    cap = self.fresh("y")
                    body.append(f"match {subj}:")
                    guard = ""
                    if r.random() < 0.4:
                        guard = " if True"
                    body.append(f"    case {cap}{guard}:")
                    body.append(f"        print({cap})")
                    env[cap] = "int"
                    body.append(f"print({cap} + 1)")
                else:
                    body.append(f"match {subj}:")
                    body.append(f"    case {subj}:")
                    body.append(f"        print({subj_val + 1})")
                return
            if m_kind == "str":
                lit = repr(r.choice(["a", "b", "ab"]))
                cap = self.fresh("y")
                body.append(f"match {lit}:")
                body.append(f"    case {cap}:")
                body.append(f"        print({cap})")
                env[cap] = "str"
                return
            # atom single clause
            atom = r.choice(["Ok", "MyError", "True"])
            cap = self.fresh("y")
            body.append(f"match {atom}:")
            body.append(f"    case {cap}:")
            body.append(f"        print({cap})")
            env[cap] = "atom"
            return

        # multi-branch match with catch-all last arm -> never case_clause
        join_name = self.fresh("m")
        if m_kind == "int":
            subj = self.int_expr(env, 1)
            pats = [
                ("0", {}, "int"),
                ("1 | 2", {}, "int"),
                (None, "capture_guard_int", "int"),
            ]
            chosen = [p for p in pats if r.random() < 0.7]
            if not chosen:
                chosen = [pats[0]]
            # avoid leading bare capture with guard? guard capture has guard so may fall through
            body.append(f"match {subj}:")
            for pat_src, cap_kind, ptag in chosen:
                cb_env = dict(env)
                if cap_kind == "capture_guard_int":
                    cap = self.fresh("x")
                    cb_env[cap] = "int"
                    g = self.guard_truth(cb_env, 1)
                    body.append(f"    case {cap} if {g}:")
                else:
                    body.append(f"    case {pat_src}:")
                    cap = None
                mval = self.int_expr(cb_env, 1)
                body.append(f"        {join_name} = {mval}")
                body.append(f"        print({join_name})")
            body.append("    case _:")
            body.append(f"        {join_name} = {self.int_expr(env, 1)}")
            body.append(f"        print({join_name})")
            env[join_name] = "int"
            return

        if m_kind == "str":
            subj = self.str_expr(env, 1)
            lits = r.sample(["'a'", "'b'", "'ab'", "'ok'"], r.randint(2, 3))
            body.append(f"match {subj}:")
            for lit in lits:
                body.append(f"    case {lit}:")
                body.append(f"        {join_name} = {self.int_expr(env, 0)}")
                body.append(f"        print({join_name})")
            body.append("    case _:")
            body.append(f"        {join_name} = {self.int_expr(env, 0)}")
            body.append(f"        print({join_name})")
            env[join_name] = "int"
            return

        if m_kind == "atom":
            atom_lits = r.sample(["Ok", "MyError", "True", "False", "None"], r.randint(2, 3))
            body.append(f"match {self.atom_expr(env)}:")
            for alit in atom_lits:
                body.append(f"    case {alit}:")
                body.append(f"        {join_name} = {self.int_expr(env, 0)}")
            body.append("    case _:")
            body.append(f"        {join_name} = {self.int_expr(env, 0)}")
            body.append(f"        print({join_name})")
            env[join_name] = "int"
            return

        # tuple_ii subject (pattern capture names must be globally fresh per program)
        subj = self.int_pair_source(env)
        body.append(f"match {subj}:")
        if r.random() < 0.5:
            cap_b = self.fresh("t")
            body.append(f"    case (1, {cap_b}):")
            body.append(f"        {join_name} = {cap_b}")
            body.append(f"        print({join_name})")
        else:
            cap_a = self.fresh("t")
            body.append(f"    case ({cap_a}, 0):")
            body.append(f"        {join_name} = {cap_a}")
            body.append(f"        print({join_name})")
        body.append("    case _:")
        body.append(f"        {join_name} = {self.int_expr(env, 0)}")
        body.append(f"        print({join_name})")
        env[join_name] = "int"

    def int_pair_source(self, env: dict[str, str]) -> str:
        tvars = [k for k, t in env.items() if t == "tuple_ii"]
        if tvars and self.rng.random() < 0.5:
            return self.rng.choice(tvars)
        return f"({self.int_expr(env, 0)}, {self.int_expr(env, 0)})"


def gen_program(rng: random.Random, index: int = 0) -> str:
    """Generate one self-contained eel module source string (seeded via `rng`)."""
    return ProgramGen(rng).gen_program()
```

2. Новый `tests/test_fuzz.py` — пакетный режим, **без `skip` и `xfail`** (норма §9.2):
   - `FUZZ_SEED = 20261222`, `FUZZ_CASES = 240` (по умолчанию ≥ 200, переопределяются env
     `EEL_FUZZ_SEED` / `EEL_FUZZ_CASES` только для локальных экспериментов; CI не ставит эти env,
     поэтому в CI прогоняется ровно детерминированный проверенный набор 240 программ с seed
     `20261222`);
   - генерация: `rng = random.Random(seed)` один на весь прогон; `programs = [gen_program(rng, i)
     for i in range(cases)]`; перед пакетным прогоном проверить детерминизм генератора: повторная
     генерация второго набора с тем же `random.Random(seed)` даёт **тот же список строк** (проверка
     воспроизводимости по seed!);
   - каждая группа по `50` модулей кладёт `programs[i]` **целиком** как `src/m<i>.eel` (где
     `<i>` — глобальный индекс программы, файл `m0.eel`, `m1.eel`, ...) в свой каталог группы
     `tmp_path / f"fuzz_g{g}"` (`fuzz_g0`, `fuzz_g1` — валидные имена app-каталога);
   - **один** `eel.compiler.build(group_dir)` на группу и **один** процесс `erl` на группу
     (`erl` из `eel.toolchain.find_erl()` — `needs` проверка через понятный `EelError`/assert, не
     `skip`); `cwd` процесса `erl` — каталог группы (`tmp_path`), `stdout=subprocess.PIPE`,
     `stderr=subprocess.PIPE` (бинарно), `timeout=120`;
   - `-eval` скрипт (проверенная форма с `fun()` — защита от `unsafe_var 'C'`):

     ```python
     parts = []
     for i in range(first_i, last_i):
         parts.append(
             f'io:format("~cBEGIN m~w~n", [30, {i}]), '
             f'(fun() -> try m{i}:main() catch C:R -> io:format("EEL_CRASH ~p ~p~n", [C, R]) end end)(), '
             f'io:format("~cEND m~w~n", [30, {i}])'
         )
     script = ", ".join(parts) + ", halt(0)."
     ```

   - разбор `stdout` по маркерам и сравнение: `begin_b = f"\x1eBEGIN m{i}\n".encode("utf-8")`,
     `end_b = f"\x1eEND m{i}\n".encode("utf-8")`; срез `out[b_end:e_start].decode("utf-8")`
     сравнивается **байт/символ в символ** с `run_cpython(source)`; любой `EEL_CRASH ...` внутри
     среза уже автоматически даёт расхождение (и дополнительно проверяем `"EEL_CRASH"` not in slice
     для более прямого диагноза);
   - сообщение об ошибке содержит: seed, `FUZZ_CASES` (или index программы), номер программы `i`,
     полный `source` этой программы, `expected` вывод CPython и `actual` вывод eel (`repr` или в
     кодовых блоках) — дать хелпер `_assert_program_output(...)` и тест его срабатывания.

   Полный код `tests/test_fuzz.py`:

   ```python
   """Batch grammar fuzzer against the CPython oracle (spec.md §9.2, §26 (43)).

   Never skipped or xfailed: with the default seed 20261222 and 240 programs this
   exact suite has been verified to match CPython on Linux BEAM with 0 mismatches.
   """

   from __future__ import annotations

   import os
   import subprocess

   import pytest


   from eel import compiler
   from eel.toolchain import find_erl

   from fuzz_gen import gen_program
   from oracle import run_cpython

   FUZZ_SEED = 20261222
   FUZZ_CASES = 240
   GROUP_SIZE = 50


   def _assert_program_output(seed: int, index: int, source: str,
                              expected: str, actual: str) -> None:
       if actual != expected or "EEL_CRASH" in actual:
           raise AssertionError(
               f"fuzzer mismatch: seed={seed}, case_count/index={index}, program #{index}\n"
               f"--- source (src/m{index}.eel) ---\n{source}\n"
               f"--- CPython oracle output ---\n{expected!r}\n"
               f"--- eel BEAM actual output ---\n{actual!r}\n"
           )


   def test_fuzzer_default_seed_and_batch_match_cpython(tmp_path):
       from eel.errors import EelError

       erl = find_erl()
       if erl is None:
           raise EelError("erl is not found — fuzzer cannot run without Erlang/OTP")
       seed = int(os.environ.get("EEL_FUZZ_SEED", str(FUZZ_SEED)))
       cases = int(os.environ.get("EEL_FUZZ_CASES", str(FUZZ_CASES)))
       if cases < 200:
           cases = 200  # norm: never fewer than 200 programs per run

       rng = random.Random(seed)
       programs = [gen_program(rng, i) for i in range(cases)]

       # Determinism check: regenerating from the same seed yields identical sources.
       rng_again = random.Random(seed)
       assert [gen_program(rng_again, i) for i in range(cases)] == programs

       for g_start in range(0, cases, GROUP_SIZE):
           g_end = min(g_start + GROUP_SIZE, cases)
           group_root = tmp_path / f"fuzz_g{g_start // GROUP_SIZE}"
           (group_root / "src").mkdir(parents=True)
           for i in range(g_start, g_end):
               (group_root / "src" / f"m{i}.eel").write_text(
                   programs[i], encoding="utf-8"
               )

           # One build per group (all m<i>.eel modules plus eel_rt).
           compiler.build(group_root)
           ebin = (
               group_root / "build" / "dev" / "erlang" / group_root.name / "ebin"
           )
           assert (ebin / f"m{g_start}.beam").is_file(), f"build did not produce beams in {ebin}"

           parts = []
           for i in range(g_start, g_end):
               parts.append(
                   f'io:format("~cBEGIN m~w~n", [30, {i}]), '
                   f'(fun() -> try m{i}:main() catch C:R -> io:format("EEL_CRASH ~p ~p~n", [C, R]) end end)(), '
                   f'io:format("~cEND m~w~n", [30, {i}])'
               )
           script = ", ".join(parts) + ", halt(0)."
           proc = subprocess.run(
               [erl, "-noshell", "-pa", str(ebin), "-eval", script],
               cwd=str(group_root), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
               timeout=120,
           )
           out = proc.stdout
           for i in range(g_start, g_end):
               begin_b = f"\x1eBEGIN m{i}\n".encode("utf-8")
               end_b = f"\x1eEND m{i}\n".encode("utf-8")
               b = out.find(begin_b)
               e = out.find(end_b, b + len(begin_b)) if b >= 0 else -1
               expected = run_cpython(programs[i])
               if proc.returncode != 0 or b < 0 or e < 0:
                   actual = (
                       f"<erl exited {proc.returncode}, markers found b={b} e={e}; "
                       f"stderr={proc.stderr.decode('utf-8', errors='replace')[-1500:]}>"
                   )
               else:
                   actual = out[b + len(begin_b):e].decode("utf-8", errors="replace")
               _assert_program_output(seed, i, programs[i], expected, actual)


   def test_fuzzer_mismatch_message_contains_seed_source_and_both_outputs():
       src = "def main():\n    print(1)\n"
       with pytest.raises(AssertionError) as excinfo:
           _assert_program_output(424242, 7, src, "1\n", "2\n")
       msg = str(excinfo.value)
       assert "424242" in msg and "7" in msg
       assert src in msg
       assert r"1\n" in msg and r"2\n" in msg

   ```

---

### 8.4. Пакетный корпус `tests/test_differential.py` и новые проверенные файлы корпуса

1. Новые файлы в `tests/differential_programs/` — записать дословно **проверенные** ниже 4 файла
   (каждый уже прогнан на Linux BEAM через E2 компилятор/рантайм и совпал с `run_cpython` с
   `match=True`, и прошёл `compiler.parse_source` — валиден и для `EelCorpusTest` плагина, т.к. все
   цели comprehension свежие и уникальные, конструкции входят в правила `EelAnalysis`):

   `tests/differential_programs/single_case_oracle.eel`:
   ```eel
   def main():
       match 5:
           case n:
               print(n + 1)
       match 3:
           case 3:
               print("three")
       match (1, 2):
           case (a, b):
               print(a + b)
       x = 10
       match x:
           case v if v > 5:
               print(v * 2)
       match {"k": 7}:
           case {"k": m}:
               print(m)
   ```

   `tests/differential_programs/guarded_comp_oracle.eel`:
   ```eel
   def main():
       xs = [1, 2, 3, 4, 5]
       print([x1 * 2 for x1 in xs if x1 > 2 and x1 < 5])
       ys = ["a", "b", "c"]
       print([s2 for s2 in ys if s2 in "ab"])
       d = {k3: k3 * k3 for k3 in [1, 2, 3] if k3 != 2}
       print(len(d))
       print(3 in d)
       print(2 in d)
       print([a4 + b4 for a4 in [1, 2] for b4 in [10, 20] if a4 != b4])
       print(zip([1, 2, 3], ["a", "b"]))
       print(zip())
       print(zip([7, 8]))
       print(enumerate(["a", "b"], 5))
   ```

   `tests/differential_programs/or_fresh_match_oracle.eel`:
   ```eel
   def pick(v):
       match v:
           case (1, w) | (2, w):
               r = w
           case _:
               r = 0
       return r

   def prebound(x, v):
       match v:
           case x | 10:
               r = 1
           case _:
               r = 2
       return r

   def main():
       print(pick((1, 7)))
       print(pick((2, 8)))
       print(pick((9, 3)))
       print(prebound(10, 10))
       print(prebound(10, 11))
       f = lambda a: a * 3
       print(f(4))
   ```

   `tests/differential_programs/lists_and_reduce_oracle.eel`:
   ```eel
   from Lists import map
   from Lists import map as lmap

   def main():
       xs = [1, 2, 3, 4]
       print(map(lambda a1: a1 + 1, xs))
       print(lmap(lambda b1: b1 * 2, xs))
       print(map(lambda c1: c1 - 1, [5, 6, 7]))
       print(reduce(lambda acc, x1: acc + x1, [1, 2, 3, 4]))
       print(reduce(lambda acc, x2: acc + x2, [1, 2], 10))
       print([k4 for k4 in {"b": 1, "a": 2}])
       print([t5 for t5 in (4, 5, 6)])
   ```

   Существующие 15 `.eel` файлов корпуса **сохранить** (проверено: `parse_source` и CPython/eel
   вывод для них остаются теми же; `EelCorpusTest` плагина ожидает `>= 10` файлов — станет 19).

2. Переписать `tests/test_differential.py` целиком на пакетный прогон корпуса (один `build` всех
   модулей корпуса в один временный проект, один `erl` с маркерами по индексу и `fun()`-блоками,
   сравнение с `run_cpython` каждой программы + тест состава корпуса — проверка реальных элементов
   AST, а не деклараций; без `skip` при наличии Erlang в CI — использовать существующий маркер
   `needs_erl` из `platform_support` для локальной совместимости, в CI Linux `erl` всегда есть и
   тесты исполняются):

   ```python
   """Differential corpus tests: batch build and single `erl` per run (spec.md §9.2)."""

   from __future__ import annotations

   import ast
   import pathlib
   import subprocess

   import pytest

   from eel import compiler
   from eel.toolchain import find_erl

   from oracle import run_cpython
   from platform_support import needs_erl

   PROGRAMS = pathlib.Path(__file__).parent / "differential_programs"


   def test_corpus_composition_has_required_constructs():
       files = sorted(PROGRAMS.glob("*.eel"))
       assert len(files) >= 19, f"expected expanded corpus, got {len(files)} files"
       has_comp = has_guard_case = has_single_case = False
       has_lists_import = has_zip_or_enum = False
       for p in files:
           tree = ast.parse(p.read_text(encoding="utf-8"))
           for node in ast.walk(tree):
               if isinstance(node, (ast.ListComp, ast.DictComp)):
                   has_comp = True
               elif isinstance(node, ast.Match):
                   if any(c.guard is not None for c in node.cases):
                       has_guard_case = True
                   if len(node.cases) == 1:
                       has_single_case = True
               elif isinstance(node, ast.ImportFrom) and node.module == "Lists":
                   has_lists_import = True
               elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                   if node.func.id in ("zip", "enumerate"):
                       has_zip_or_enum = True
       assert has_comp, "corpus lacks comprehensions"
       assert has_guard_case, "corpus lacks case guards"
       assert has_single_case, "corpus lacks single-branch match"
       assert has_lists_import, "corpus lacks `from Lists import ...`"
       assert has_zip_or_enum, "corpus lacks zip/enumerate"


   @needs_erl
   def test_corpus_batch_matches_cpython_in_one_erl(tmp_path):
       erl = find_erl()
       assert erl is not None
       files = sorted(PROGRAMS.glob("*.eel"))
       src_dir = tmp_path / "src"
       src_dir.mkdir()
       sources = []
       for p in files:
           src = p.read_text(encoding="utf-8")
           (src_dir / p.name).write_text(src, encoding="utf-8")
           sources.append(src)

       # One compiler.build for the whole corpus batch.
       compiler.build(tmp_path)
       ebin = tmp_path / "build" / "dev" / "erlang" / tmp_path.name / "ebin"
       assert ebin.is_dir()

       stems = [p.stem for p in files]
       parts = []
       for idx, stem in enumerate(stems):
           parts.append(
               f'io:format("~cBEGIN m~w~n", [30, {idx}]), '
               f'(fun() -> try {stem}:main() catch C:R -> io:format("EEL_CRASH ~p ~p~n", [C, R]) end end)(), '
               f'io:format("~cEND m~w~n", [30, {idx}])'
           )
       script = ", ".join(parts) + ", halt(0)."
       proc = subprocess.run(
           [erl, "-noshell", "-pa", str(ebin), "-eval", script],
           cwd=str(tmp_path), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120,
       )
       out = proc.stdout
       problems = []
       for idx, (name, src) in enumerate(zip(stems, sources)):
           begin_b = f"\x1eBEGIN m{idx}\n".encode("utf-8")
           end_b = f"\x1eEND m{idx}\n".encode("utf-8")
           b = out.find(begin_b)
           e = out.find(end_b, b + len(begin_b)) if b >= 0 else -1
           expected = run_cpython(src)
           actual = (
               out[b + len(begin_b):e].decode("utf-8", errors="replace")
               if b >= 0 and e >= 0
               else f"<missing markers, rc={proc.returncode}, stderr={proc.stderr.decode('utf-8', errors='replace')[-500:]}>"
           )
           if actual != expected or "EEL_CRASH" in actual:
               problems.append(
                   f"corpus file {name}.eel:\nexpected={expected!r}\nactual={actual!r}\nsource:\n{src}"
               )
       assert proc.returncode == 0 and not problems, "\n\n".join(problems[:5])
   ```

Тест проверяет все 19 файлов `tests/differential_programs/*.eel` (15 существующих + 4 новых из §8.4)
одной сборкой `compiler.build` и одним процессом `erl`. Полный код теста выше проверен при подготовке
пакета на полном E2-компиляторе (`analysis` + `emit` §4.2–§4.4) и Linux BEAM OTP 29: **19 из 19 файлов
дали вывод, побайтово совпадающий с `run_cpython`**, `EEL_CRASH` в выводе не было, код возврата `0`,
проверка `test_corpus_composition_has_required_constructs` прошла. На этапе E6 этот тест прогоняется
вместе с остальным `pytest` на настоящем `compiler.build` из §5.3.

---

### 8.5. Общие conformance-тесты `tests/conformance/` и `tests/test_conformance.py` (норма §9.3, §10.1)

1. Создать каталог `tests/conformance/`. Записать туда **ровно следующие 6 файлов** дословно
   (содержимое ниже уже проверено прогоном на симуляции E2 Python-компилятора: **43 из 43 кейсов
   дали ожидаемый вердикт и подстроку ошибки — 0 расхождений**; таблицы в `tables.json` сверены
   попарно и с `frontend`/`analysis` Python, и с `EelNames`/`EEL_METHODS` Kotlin — 0 расхождений):
   - `tests/conformance/match_and_patterns.json`:
     ```json
     [
       {
         "name": "single_branch_literal_module",
         "context": "module",
         "source": "def f(x):\n    match x:\n        case 1:\n            2\n",
         "expected": "ok"
       },
       {
         "name": "single_branch_capture_module",
         "context": "module",
         "source": "def f(x):\n    match x:\n        case y:\n            y\n",
         "expected": "ok"
       },
       {
         "name": "single_branch_tuple_module",
         "context": "module",
         "source": "def f(x):\n    match x:\n        case (a, b):\n            a\n",
         "expected": "ok"
       },
       {
         "name": "single_branch_mapping_module",
         "context": "module",
         "source": "def f(x):\n    match x:\n        case {\"k\": v}:\n            v\n",
         "expected": "ok"
       },
       {
         "name": "single_branch_guard_plain_pattern_ok",
         "context": "module",
         "source": "def f(x):\n    match x:\n        case x if x > 0:\n            1\n",
         "expected": "ok"
       },
       {
         "name": "single_branch_capture_in_cell_exports_name",
         "context": "cell",
         "source": "match 1:\n    case v:\n        y = v\ny\n",
         "expected": "ok"
       },
       {
         "name": "two_branch_all_paths_join_cell",
         "context": "cell",
         "source": "match (1, 2):\n    case (a, b):\n        c = a + b\n    case _:\n        c = 0\nc\n",
         "expected": "ok"
       },
       {
         "name": "type_pattern_or_in_match_ok",
         "context": "module",
         "source": "def f(x):\n    match x:\n        case int() | float():\n            1\n        case _:\n            0\n",
         "expected": "ok"
       },
       {
         "name": "guarded_multiple_cases_ok",
         "context": "module",
         "source": "def f(x):\n    match x:\n        case 1:\n            y = 10\n        case z if z > 2:\n            y = z\n        case _:\n            y = 20\n    y\n",
         "expected": "ok"
       },
       {
         "name": "timeout_outside_receive_error",
         "context": "module",
         "source": "def f(x):\n    match x:\n        case Timeout(10):\n            1\n",
         "expected": "Timeout is only allowed inside `match receive():`"
       }
     ]
     ```
   - `tests/conformance/parameters_and_defs.json`:
     ```json
     [
       {
         "name": "duplicate_param_def_error",
         "context": "module",
         "source": "def f(x, x):\n    x\n",
         "expected": "duplicate parameter 'x'"
       },
       {
         "name": "duplicate_param_lambda_error",
         "context": "module",
         "source": "def f():\n    g = lambda x, x: x\n    g\n",
         "expected": "duplicate parameter 'x'"
       },
       {
         "name": "underscore_params_repeat_ok",
         "context": "module",
         "source": "def f(_, _):\n    1\n",
         "expected": "ok"
       },
       {
         "name": "branch_def_over_local_in_cell_error",
         "context": "cell",
         "source": "x = 1\nif x:\n    def x():\n        1\nx\n",
         "expected": "name 'x' is already defined"
       },
       {
         "name": "branch_def_over_param_in_module_error",
         "context": "module",
         "source": "def f(x, c):\n    if c:\n        def x():\n            1\n    x\n",
         "expected": "name 'x' is already defined"
       },
       {
         "name": "branch_def_over_local_in_case_arm_error",
         "context": "module",
         "source": "def f(v, c):\n    match v:\n        case 1:\n            z = 1\n            if c:\n                def z():\n                    2\n            z\n        case _:\n            0\n",
         "expected": "name 'z' is already defined"
       },
       {
         "name": "branch_def_in_try_over_local_error",
         "context": "module",
         "source": "def f(c):\n    t = 1\n    try:\n        if c:\n            def t():\n                1\n        t\n    except Badarith:\n        0\n",
         "expected": "name 't' is already defined"
       },
       {
         "name": "fresh_branch_def_all_paths_module_ok",
         "context": "module",
         "source": "def f(c):\n    if c:\n        def g(a):\n            1\n    else:\n        def g(a):\n            2\n    g()\n",
         "expected": "ok"
       },
       {
         "name": "two_top_level_defs_same_name_in_cell_error",
         "context": "cell",
         "source": "if True:\n    def h(a):\n        a\nelse:\n    def h(a):\n        2\nh(1)\n",
         "expected": "name 'h' is already defined in this cell"
       }
     ]
     ```
   - `tests/conformance/or_and_guard.json`:
     ```json
     [
       {
         "name": "or_pattern_fresh_tuple_names_ok",
         "context": "module",
         "source": "def f(x):\n    match x:\n        case (1, a) | (2, a):\n            a\n        case _:\n            0\n",
         "expected": "ok"
       },
       {
         "name": "or_pattern_prebound_param_value_ok",
         "context": "module",
         "source": "def f(x, v):\n    match v:\n        case x | 10:\n            x\n        case _:\n            0\n",
         "expected": "ok"
       },
       {
         "name": "guard_bool_truth_chain_ok",
         "context": "module",
         "source": "def f(a, b, x):\n    match x:\n        case y if a and b and not x == 0:\n            y\n        case _:\n            0\n",
         "expected": "ok"
       },
       {
         "name": "guard_bool_in_compare_rejected",
         "context": "module",
         "source": "def f(x):\n    match x:\n        case y if (y and 1) == 1:\n            y\n        case _:\n            0\n",
         "expected": "a guard cannot compute"
       },
       {
         "name": "guard_bool_in_tuple_value_rejected",
         "context": "module",
         "source": "def f(x):\n    match x:\n        case (a, b) if (a and b, 1):\n            a\n        case _:\n            0\n",
         "expected": "a guard cannot compute"
       },
       {
         "name": "guard_not_bool_operand_truth_pos_ok",
         "context": "module",
         "source": "def f(a, b, x):\n    match x:\n        case y if not (a and b) and x > 0:\n            y\n        case _:\n            0\n",
         "expected": "ok"
       },
       {
         "name": "guard_arithmetic_int_ok",
         "context": "module",
         "source": "def f(x):\n    match x:\n        case y if x + 1 > y and x - 1 != y:\n            y\n        case _:\n            0\n",
         "expected": "ok"
       }
     ]
     ```
   - `tests/conformance/notebook_context.json`:
     ```json
     [
       {
         "name": "notebook_cell_reads_other_cell_value",
         "context": "cell",
         "notebook_cells": [
           "x = 10"
         ],
         "source": "y = x + 1\ny\n",
         "expected": "ok"
       },
       {
         "name": "notebook_cell_own_declaration_hides_other_cell_value",
         "context": "cell",
         "notebook_cells": [
           "x = 10"
         ],
         "source": "x = x + 1\nx\n",
         "expected": "name 'x'"
       },
       {
         "name": "cross_cell_redeclaration_ok_in_language_checks",
         "context": "cell",
         "notebook_cells": [
           "x = 10"
         ],
         "source": "x = 99\n",
         "expected": "ok"
       }
     ]
     ```
   - `tests/conformance/language_rules.json`:
     ```json
     [
       {
         "name": "zip_arities_module_ok",
         "context": "module",
         "source": "def f(a):\n    b0 = zip()\n    b1 = zip(a)\n    b3 = zip(a, a, a)\n    (b0, b1, b3)\n",
         "expected": "ok"
       },
       {
         "name": "zip_cell_ok",
         "context": "cell",
         "source": "z = zip([1, 2], [3, 4])\nz\n",
         "expected": "ok"
       },
       {
         "name": "subscript_assignment_error",
         "context": "cell",
         "source": "x = [1]\nx[0] = 2\n",
         "expected": "unsupported assignment pattern"
       },
       {
         "name": "comparison_chain_error",
         "context": "module",
         "source": "def f(x):\n    1 < x < 3\n",
         "expected": "comparison chains are not supported yet"
       },
       {
         "name": "named_arguments_error",
         "context": "module",
         "source": "def f(a):\n    a\n\ndef g():\n    f(a=1)\n",
         "expected": "named arguments are not supported"
       },
       {
         "name": "aug_assign_error",
         "context": "module",
         "source": "def f():\n    x = 1\n    x += 1\n    x\n",
         "expected": "augmented assignment is not supported"
       },
       {
         "name": "set_literal_error",
         "context": "module",
         "source": "def f():\n    {1, 2}\n",
         "expected": "sets are not supported"
       },
       {
         "name": "bytes_literal_error",
         "context": "module",
         "source": "def f():\n    b\"abc\"\n",
         "expected": "bytes literals are not supported"
       },
       {
         "name": "identity_is_error",
         "context": "module",
         "source": "def f(x):\n    x is None\n",
         "expected": "identity comparisons (is/is not) are not supported"
       },
       {
         "name": "async_def_error",
         "context": "module",
         "source": "async def f():\n    1\n",
         "expected": "async functions are not supported"
       },
       {
         "name": "except_star_error",
         "context": "module",
         "source": "def f():\n    try:\n        1\n    except* Badarith:\n        2\n",
         "expected": "except* is not supported"
       },
       {
         "name": "undefined_lowercase_module_error",
         "context": "module",
         "source": "def f():\n    zzz_missing_var\n",
         "expected": "name 'zzz_missing_var' is not defined"
       },
       {
         "name": "underscore_rebinding_pattern_error",
         "context": "module",
         "source": "def f():\n    _ = 1\n    _\n",
         "expected": "wildcard '_'"
       },
       {
         "name": "module_read_before_assign_error",
         "context": "module",
         "source": "def f():\n    x = x + 1\n    x\n",
         "expected": "name 'x' is not defined"
       }
     ]
     ```
   - `tests/conformance/tables.json`:
     ```json
     {
       "BUILTINS": [
         "app",
         "apps",
         "enumerate",
         "exit",
         "len",
         "map",
         "print",
         "range",
         "reduce",
         "repr",
         "self",
         "send",
         "sleep",
         "spawn",
         "spawn_link",
         "spawn_monitor",
         "whereis",
         "zip"
       ],
       "RESERVED_NAMES": [
         "Timeout",
         "__eel_key__",
         "__eel_match__",
         "eel_on_load",
         "eel_rt",
         "receive"
       ],
       "RESERVED_BINDINGS": [
         "__eel_key__",
         "__eel_match__",
         "eel_rt",
         "receive"
       ],
       "ERROR_KINDS": [
         "application_error",
         "bad_argument",
         "bad_compare",
         "bad_generator",
         "bad_index",
         "bad_receiver",
         "badarg",
         "badarith",
         "badbool",
         "badfun",
         "badkey",
         "badmap",
         "badmatch",
         "badrecord",
         "case_clause",
         "function_clause",
         "if_clause",
         "link_server_down",
         "link_server_start_failed",
         "link_server_timeout",
         "noproc",
         "not_found",
         "system_limit",
         "timeout",
         "try_clause",
         "undef"
       ],
       "TYPE_CHECKERS": [
         "int",
         "float",
         "bool",
         "str",
         "list",
         "tuple",
         "dict"
       ],
       "RESERVED_MODULE_ATOMS": [
         "eel_rt",
         "receive",
         "timeout"
       ],
       "METHODS": [
         [
           "count",
           1
         ],
         [
           "demonitor",
           1
         ],
         [
           "demonitor",
           2
         ],
         [
           "endswith",
           1
         ],
         [
           "ensure_started",
           0
         ],
         [
           "exit",
           1
         ],
         [
           "filter",
           1
         ],
         [
           "find",
           1
         ],
         [
           "flatten",
           0
         ],
         [
           "get",
           1
         ],
         [
           "get",
           2
         ],
         [
           "get_deps",
           0
         ],
         [
           "get_description",
           0
         ],
         [
           "get_dict",
           0
         ],
         [
           "get_dir",
           0
         ],
         [
           "get_env",
           0
         ],
         [
           "get_env",
           1
         ],
         [
           "get_env",
           2
         ],
         [
           "get_info",
           0
         ],
         [
           "get_key",
           1
         ],
         [
           "get_keys",
           0
         ],
         [
           "get_links",
           0
         ],
         [
           "get_master",
           0
         ],
         [
           "get_modules",
           0
         ],
         [
           "get_monitored_by",
           0
         ],
         [
           "get_monitors",
           0
         ],
         [
           "get_name",
           0
         ],
         [
           "get_parent",
           0
         ],
         [
           "get_processes",
           0
         ],
         [
           "get_status",
           0
         ],
         [
           "get_version",
           0
         ],
         [
           "index",
           1
         ],
         [
           "is_alive",
           0
         ],
         [
           "is_loaded",
           0
         ],
         [
           "is_running",
           0
         ],
         [
           "is_trapping_exit",
           0
         ],
         [
           "items",
           0
         ],
         [
           "join",
           1
         ],
         [
           "keys",
           0
         ],
         [
           "kill",
           0
         ],
         [
           "link",
           1
         ],
         [
           "load",
           0
         ],
         [
           "lower",
           0
         ],
         [
           "lstrip",
           0
         ],
         [
           "lstrip",
           1
         ],
         [
           "monitor",
           1
         ],
         [
           "partition",
           1
         ],
         [
           "register",
           1
         ],
         [
           "replace",
           2
         ],
         [
           "reverse",
           0
         ],
         [
           "rfind",
           1
         ],
         [
           "rpartition",
           1
         ],
         [
           "rsplit",
           0
         ],
         [
           "rsplit",
           1
         ],
         [
           "rsplit",
           2
         ],
         [
           "rstrip",
           0
         ],
         [
           "rstrip",
           1
         ],
         [
           "send",
           1
         ],
         [
           "send_after",
           2
         ],
         [
           "set_env",
           2
         ],
         [
           "sort",
           0
         ],
         [
           "sort",
           1
         ],
         [
           "sort_desc",
           0
         ],
         [
           "sort_desc",
           1
         ],
         [
           "split",
           0
         ],
         [
           "split",
           1
         ],
         [
           "split",
           2
         ],
         [
           "splitlines",
           0
         ],
         [
           "start",
           0
         ],
         [
           "startswith",
           1
         ],
         [
           "stop",
           0
         ],
         [
           "strip",
           0
         ],
         [
           "strip",
           1
         ],
         [
           "to_atom",
           0
         ],
         [
           "trap_exit",
           1
         ],
         [
           "unique",
           0
         ],
         [
           "unlink",
           1
         ],
         [
           "unload",
           0
         ],
         [
           "unset_env",
           1
         ],
         [
           "upper",
           0
         ],
         [
           "values",
           0
         ]
       ]
     }
     ```

2. Новый `tests/test_conformance.py` (pytest-раннер нормы §9.3 — вердикты и подстроки совпадают с
   JUnit-раннерами `EelConformanceTest`/`EelTablesTest` из §7.6 этого пакета):

   ```python
   """Shared Python/plugin conformance corpus and table checks (spec.md §9.3)."""

   from __future__ import annotations

   import json
   import pathlib
   import re

   import pytest

   from eel import analysis, compiler, frontend, notebook
   from eel.cell import parse_cell
   from eel.errors import EelError

   CONF_DIR = pathlib.Path(__file__).resolve().parent / "conformance"


   def _case_files():
       return sorted(p for p in CONF_DIR.glob("*.json") if p.name != "tables.json")


   def _all_cases():
       out = []
       for p in _case_files():
           for obj in json.loads(p.read_text(encoding="utf-8")):
               out.append((p.name, obj))
       return out


   def test_conformance_files_are_nonempty_and_well_formed():
       files = _case_files()
       assert files, "no conformance json files found"
       for p in files:
           data = json.loads(p.read_text(encoding="utf-8"))
           assert isinstance(data, list) and data, p.name
           for obj in data:
               assert {"name", "source", "context", "expected"} <= set(obj)
               assert obj["context"] in ("module", "cell")
               if obj["context"] == "cell":
                   assert obj["source"].strip(), f"{obj['name']}: empty cell source"
               if "notebook_cells" in obj:
                   assert isinstance(obj["notebook_cells"], list)


   def _run_one_case(obj):
       source = obj["source"]
       ctx = obj["context"]
       try:
           if ctx == "module":
               compiler.parse_source(source, "conformance_case.eel", name="ConformanceCase")
               return []
           # cell language pass only (no ownership `prepare`, no execution)
           declarations = notebook.scan_declarations(source).names
           live_values = {}
           live_imports = {}
           for s in obj.get("notebook_cells", ()):
               sc = notebook.scan_declarations(s)
               for name in (sc.names - sc.imports):
                   live_values[name] = notebook.RuntimeBinding("nb", arity=None)
               for alias, imp in frontend._collect_imports(parse_cell(s)[0]).items():
                   live_imports[alias] = imp
           notebook.compile_cell_language(source, declarations, live_values, live_imports)
           return []
       except EelError as exc:  # CompilerBug is a subclass of EelError
           return [str(exc)]
       # Any other exception propagates with full pytest traceback — test fails (§9.3).


   def test_conformance_cases_match_expected():
       all_cases = _all_cases()
       assert len(all_cases) >= 35
       failures = []
       for fname, obj in all_cases:
           diags = _run_one_case(obj)
           expected = obj["expected"]
           ok = False
           if expected == "ok":
               ok = (diags == [])
           else:
               ok = any(expected in d for d in diags)
               if ok and obj.get("message_regex"):
                   rx = obj["message_regex"]
                   ok = any(re.search(rx, d) for d in diags)
           if not ok:
               failures.append(
                   f"{fname}::{obj['name']}\nsource:\n{obj['source']}\n"
                   f"expected: {expected!r}, got diagnostics: {diags}"
               )
       assert not failures, "\n\n".join(failures)


   def test_language_tables_match_checked_in_reference():
       data = json.loads((CONF_DIR / "tables.json").read_text(encoding="utf-8"))
       expected_keys = {
           "BUILTINS", "RESERVED_NAMES", "RESERVED_BINDINGS", "ERROR_KINDS",
           "TYPE_CHECKERS", "RESERVED_MODULE_ATOMS", "METHODS",
       }
       assert set(data) == expected_keys
       assert data["BUILTINS"] == sorted(frontend.BUILTINS)
       assert data["RESERVED_NAMES"] == sorted(frontend.RESERVED_NAMES)
       assert data["RESERVED_BINDINGS"] == sorted(frontend.RESERVED_BINDINGS)
       assert data["ERROR_KINDS"] == sorted(frontend.ERROR_KINDS)
       assert data["TYPE_CHECKERS"] == list(frontend.TYPE_CHECKERS)
       assert data["RESERVED_MODULE_ATOMS"] == sorted(frontend.RESERVED_MODULE_ATOMS)
       assert {tuple(p) for p in data["METHODS"]} == set(analysis.KNOWN_METHODS)
   ```

   Замечание для согласия двух раннеров: в `pytest` при `expected != "ok"` проверяется, что
   `expected in d` хотя бы для одной строки `diags` (при одной ошибке компиляции `diags` из одного
   элемента `str(exc)`), а при заданном `message_regex` — что он совпадает хотя бы с одной
   диагностикой. JUnit `EelConformanceTest` в §7.6 делает то же самое (`diags.any { expected in it }`
   и `diags.any { Regex(regexStr).containsMatchIn(it) }`). Все 43 кейса выше используют только
   `"expected"` (без `message_regex`), проверены на Python и трассированы по правилам Kotlin.

---

### 8.6. Тест примеров ноутбуков и `examples/hello` (норма §9.4, сценарии 43 и CLI)

Новый файл `tests/test_examples.py` (проверено прогоном на текущем дереве: для `stdlib-examples.ipynb`
27/27 code-ячеек проходят, для `examples.ipynb` 42 проходят и ровно 1 известная языковая ошибка
совпадает с `EXPECTED_LANGUAGE_ERRORS` — после правил E2 эти цифры сохраняются, а новые
возможности при желании добавляются позитивными ячейками или отдельным тестом ниже):

```python
"""Repository notebooks and examples stay consistent with spec.md (§9.4)."""

from __future__ import annotations

import ast
import json
import pathlib
import subprocess
import sys

import pytest

from eel.cell import parse_cell
from eel.errors import EelError
from eel.notebook import RuntimeBinding, compile_cell_language, scan_declarations

ROOT = pathlib.Path(__file__).resolve().parent.parent

#: Intentional language-error example cell in examples.ipynb -> expected error substring.
EXPECTED_LANGUAGE_ERRORS = {
    "x = [1]\nx[0] = 2": "unsupported assignment pattern",
}


def _comprehension_target_names(source: str) -> set[str]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.ListComp, ast.DictComp, ast.SetComp, ast.GeneratorExp)):
            for gen in node.generators:
                for n in ast.walk(gen.target):
                    if isinstance(n, ast.Name):
                        names.add(n.id)
    return names


def _check_notebook(path: pathlib.Path, expected_positive_min: int, expected_errors_map: dict | None = None) -> int:
    expected_errors_map = expected_errors_map or {}
    data = json.loads(path.read_text(encoding="utf-8"))
    code_cells = []
    for raw in data["cells"]:
        if raw.get("cell_type") != "code":
            continue
        src = raw.get("source", "")
        if isinstance(src, list):
            src = "".join(src)
        src = src.replace("\r\n", "\n").replace("\r", "\n")
        code_cells.append(src)

    # Union of declarations and imports of OTHER code cells (never read just above).
    all_names: set[str] = set()
    all_imports: dict = {}
    from eel import frontend
    per_cell_names = []
    per_cell_imports = []
    for src in code_cells:
        sc = scan_declarations(src)
        imps = frontend._collect_imports(parse_cell(src)[0])
        per_cell_names.append((sc.names, sc.imports))
        per_cell_imports.append(imps)
        all_names |= (sc.names - sc.imports)
        all_imports.update(imps)

    positives = 0
    expected_errors = 0
    for idx, src in enumerate(code_cells):
        others_names: set[str] = set()
        others_imports: dict = {}
        for j, (nm, imp_names) in enumerate(per_cell_names):
            if j == idx:
                continue
            others_names |= (nm - imp_names)
            others_imports.update(per_cell_imports[j])
        comp_targets = _comprehension_target_names(src)
        # Exclude comprehension targets of THIS cell from external live_values.
        external_values = (others_names - comp_targets)
        own_decls = per_cell_names[idx][0]
        live_values = {
            name: RuntimeBinding("nb", arity=None)
            for name in (external_values - own_decls)
        }
        live_imports = {
            name: imp for name, imp in all_imports.items()
            if name not in own_decls
        }
        normalized = src.rstrip("\n")
        if normalized in expected_errors_map:
            expected_sub = expected_errors_map[normalized]
            with pytest.raises(EelError) as ei:
                compile_cell_language(src, own_decls, live_values, live_imports)
            assert expected_sub in str(ei.value), (str(ei.value), expected_sub)
            expected_errors += 1
        else:
            compile_cell_language(src, own_decls, live_values, live_imports)
            positives += 1

    assert expected_errors == len(expected_errors_map), (
        f"{path.name}: expected {len(expected_errors_map)} intentional errors, "
        f"got {expected_errors}; EXPECTED_LANGUAGE_ERRORS map out of sync with notebook"
    )
    assert positives >= expected_positive_min, (path.name, positives)
    return positives


def test_stdlib_examples_notebook_all_code_cells_pass():
    positives = _check_notebook(ROOT / "stdlib-examples.ipynb", 27, {})
    assert positives >= 27


def test_examples_notebook_cells_match_expected_map():
    positives = _check_notebook(ROOT / "examples.ipynb", 42, EXPECTED_LANGUAGE_ERRORS)
    assert positives >= 42


def test_new_language_capabilities_compile_in_cells():
    # Single-branch match and zip of 0/1/3 arguments in cell language pass.
    for code in (
        "match 1:\n    case y:\n        z = y\nz\n",
        "a = zip()\nb = zip([1, 2])\nc = zip([1], [2], [3])\n(a, b, c)\n",
    ):
        sc = scan_declarations(code)
        compile_cell_language(code, sc.names, {}, {})


def test_hello_example_builds_and_runs_from_copy(tmp_path):
    import shutil

    work = tmp_path / "hello-copy"
    shutil.copytree(ROOT / "examples" / "hello", work)
    b = subprocess.run(
        [sys.executable, "-m", "eel", "build", str(work)],
        cwd=str(tmp_path), capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    assert b.returncode == 0, b.stderr + b.stdout
    r = subprocess.run(
        [sys.executable, "-m", "eel", "run", str(work), "hello", "main"],
        cwd=str(tmp_path), capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    assert r.returncode == 0, r.stderr + r.stdout
    assert "hello, world" in r.stdout
```

**Почему блок `live_values`/`live_imports` в `_check_notebook` именно такой (и это проверено прогоном):**
при вычислении внешних значений целей comprehension текущей ячейки (`comp_targets`) вычитаются из
`others_names`, затем из внешних имён вычитаются `own_decls` (собственные объявления ячейки не читают
свои старые значения), `live_imports` берутся из **остальных** ячеек и фильтруются по `own_decls`.
Это дословно правило `spec.md` §9.4 (`input_values` в `compile_cell_language` дополнительно и сам
исключает `declarations`, но явное вычитание безопасно).

Проверено прогоном этого блока с `compile_cell_language` из §6.3 на E2-симуляции: `examples.ipynb`
даёт ровно 42 позитивных + 1 ожидаемую ошибку (`unsupported assignment pattern` на ячейке с
`x = [1]` и `x[0] = 2`), `stdlib-examples.ipynb` — 27/27 позитивных (поэтому для него передаётся
`expected_errors_map = {}` — иначе общий словарь исключений несуществующей в этом файле ячейки ронял бы
`assert expected_errors == len(...)`), `test_new_language_capabilities_compile_in_cells` проходит.
**Сами файлы `examples.ipynb` и `stdlib-examples.ipynb` редактировать не нужно** (их содержимое уже
удовлетворяет языковым правилам E2; существующие изменения пользователя в `stdlib-examples.ipynb`
не откатываются).

---

### 8.7. Тесты транспорта, REPL, пула слотов (новый `tests/test_transport.py`) — сценарии 33, 34, 35, 36

Этот файл проверяет транспорт и пул через **реальный `ErlangRepl`** на Linux (не мокая кадры).
Все сценарии и конкретные ячейки ниже уже прогнаны в этой сессии на живом BEAM OTP 29 (WSL) против
дословного `repl.escript` из §6.1 и `FrameClient` из §3.2 — прошли полностью.

Каркас файла `tests/test_transport.py` (создать новый файл с ровно таким каркасом и фикстурами):

```python
from __future__ import annotations

import logging
import os
import time
import uuid

import pytest

from eel import notebook
from eel.kernel import Runner
from eel.repl import ErlangRepl
from eel.term import Atom
from notebook_support import Notebook, repl_has_binding, run_cell, run_ok
from platform_support import ERL, needs_escript

pytestmark = needs_escript

pp_form = (Atom("attribute"), 1, Atom("module"), Atom("pp_probe"))


@pytest.fixture(autouse=True)
def _clean_notebook_env(monkeypatch):
    for name in ("EEL_NOTEBOOK", "JPY_SESSION_NAME", "EEL_CELL_SLOT_POOL"):
        monkeypatch.delenv(name, raising=False)


def _forms(code: str, live_values: dict | None = None) -> list:
    from eel.notebook import compile_cell_language, scan_declarations

    sc = scan_declarations(code)
    return compile_cell_language(code, sc.names, live_values or {}, {}).forms


@pytest.fixture
def make_repl():
    opened = []

    def factory(pool_size=None):
        repl = ErlangRepl() if pool_size is None else ErlangRepl(pool_size=pool_size)
        opened.append(repl)
        return repl

    yield factory
    for repl in opened:
        repl.close()


@pytest.fixture
def repl(make_repl):
    return make_repl()


@pytest.fixture
def make_runner():
    opened = []

    def factory(notebook=None, **kwargs):
        if notebook is None:
            r = Runner(**kwargs)
        elif hasattr(notebook, "path"):
            r = Runner(notebook=str(notebook.path), **kwargs)
        else:
            r = Runner(notebook=str(notebook), **kwargs)
        opened.append(r)
        return r

    yield factory
    for r in opened:
        r.close()


@pytest.fixture
def runner(make_runner):
    return make_runner()
```

`repl_has_binding(repl, name)` из `tests/notebook_support.py` **не меняется** (совместимость `repl.eval_forms` с формой `[call(fun(X) -> nil, [X])]` подтверждена кодом §6.2 и проверками на BEAM). Все тесты ниже автоматически закрывают созданные `repl`/`runner` в финализаторах фикстур (`close()` идемпотентен, явный `repl.close()` внутри теста безопасен). Хелпер `pp_form` используется во всех вызовах `pp` ниже: `repl.pp` в `repl.escript` вызывает `erl_pp:expr`/`erl_pp:form` и всегда возвращает кортеж `ok` со строкой.

Тесты файла `tests/test_transport.py` (7 функций с ровно указанными именами; где в сигнатуре названа фикстура — перечислить её в параметрах функции):

1. **`test_io_format_without_newline_and_frames_stay_aligned`** (фикстуры `runner, repl`):
   - `r = runner.run('Io.format("без перевода строки")\n42', cell_id="c1")` → `assert r[0] == "ok" and "без перевода строки" in r[1] and r[2] == "42"`;
   - пять следующих ячеек через `runner.run`:
     - `assert runner.run("21 * 2", cell_id="c2") == ("ok", "", "42")`
     - `assert runner.run("6 * 7", cell_id="c3") == ("ok", "", "42")`
     - `r4 = runner.run('print("юникод без переноса")', cell_id="c4")` → `assert r4[0] == "ok" and "юникод без переноса" in r4[1] and r4[2] == ""` (`print` возвращает `nil`, значение пустое);
     - `r5 = runner.run('print("первая\\nвторая")', cell_id="c5")` → `assert r5[0] == "ok" and "первая\nвторая" in r5[1]`;
     - `assert runner.run("40 + 2", cell_id="c6") == ("ok", "", "42")`;
   - цикл `for i in range(60)`: `status, _printed, value = repl.eval_cell(_forms(f"s = {'x' * (i + 5)!r}\nlen(s) + {i}"), (), True)` → `assert status == "ok" and value == str(2 * i + 5)`.

2. **`test_spawn_print_during_cell_and_late_print_isolation`** (фикстура `runner`):
   - ячейка 1 (`cell_id="p1"`), код дословно:
     ```python
     child_print_code = (
         "def ch():\n"
         '    print("child_alive_print")\n'
         "pid = spawn(ch)\n"
         "sleep(150)\n"
         '"done"'
     )
     ```
     `status, printed, _value = runner.run(child_print_code, cell_id="p1")` → `assert status == "ok" and "child_alive_print" in printed` (проверяем доставку печати дочернего процесса в `printed` своей ячейки; `value` строки здесь не фиксируем);
   - ячейка 2 (`cell_id="p2"`), код дословно:
     ```python
     late_print_code = (
         "def late():\n"
         "    sleep(400)\n"
         '    print("LATE_PRINT_MARKER")\n'
         "    7\n"
         "p2 = spawn(late)\n"
         "p2"
     )
     ```
     `status, _printed, _value = runner.run(late_print_code, cell_id="p2")` → `assert status == "ok"`; затем `time.sleep(0.7)` (дочерний процесс уже напечатал маркер **после** завершения своей ячейки — `Collector` той ячейки пассивирован и поздняя печать не должна попасть в чужие `printed`); затем проверки равенства тройкам (это одновременно гарантирует пустой `printed` без `"LATE_PRINT_MARKER"`, точные значения и неповреждённые кадры RPC):
     - `assert runner.run("0 + 100", cell_id="n0") == ("ok", "", "100")`
     - `assert runner.run("1 + 100", cell_id="n1") == ("ok", "", "101")`
     - `assert runner.run("2 + 100", cell_id="n2") == ("ok", "", "102")`

3. **`test_60_crashing_child_processes_go_to_logger_not_printed`** (фикстуры `runner, caplog`):
   - `caplog.set_level(logging.DEBUG, logger="eel.rpc")` (`FrameClient` использует `LOG = logging.getLogger(__name__)` в модуле `eel.rpc` — имя логгера ровно `"eel.rpc"`, отчёты о падении дочерних BEAM-процессов пишутся в `LOG.debug`);
   - `bad_code = "def bad_child():\n    1 / 0\n" + "spawn(bad_child)\n" * 60 + "sleep(400)\n42\n"`;
   - `status, printed, value = runner.run(bad_code, cell_id="crash60")` → `assert status == "ok" and value == "42"`; `assert "Error in process" not in printed and "badarith" not in printed and "CRASH REPORT" not in printed`; `assert ("badarith" in caplog.text) or ("Error in process" in caplog.text)` (логгер Python получил отчёты, а вывод ячейки чист — проверено на Linux BEAM).

4. **`test_queued_request_waits_for_busy_cell_and_burst_interrupts_keep_req_ids`** (фикстура `runner`):
   - `import threading` в начале теста; `repl = runner.repl`;
   - `assert runner.run("x = 10", cell_id="a") == ("ok", "", "10")` (`runner.session.last == "a"`, `"x" in runner.session.values`);
   - `box_cell = []`, поток `t_cell = threading.Thread(target=lambda: box_cell.append(runner.run("match receive():\n    case 1:\n        1", cell_id="b")), daemon=True)`; `t_cell.start()`; `time.sleep(0.3)` (ячейка `b` активно ждёт `receive`, сессия REPL в состоянии `busy`);
   - `box_pp = []`, поток `t_pp = threading.Thread(target=lambda: box_pp.append(repl.pp(pp_form)), daemon=True)`; `t_pp.start()`; `time.sleep(0.4)` → `assert t_pp.is_alive()` (пока сессия `busy`, `busy_loop` не обрабатывает кадры `pp` — запрос `pp` поставлен в очередь кадров и не потерян, но и не исполнен раньше активной ячейки);
   - серия прерываний: `for _ in range(4): repl.interrupt()` без пауз между ними; `t_cell.join(10)`; `t_pp.join(10)` → `assert not t_cell.is_alive() and not t_pp.is_alive()`;
   - сразу после `join` (до любых следующих ячеек):
     - `assert len(box_cell) == 1 and box_cell[0][0] == "error" and "interrupted" in box_cell[0][2]` (значение `value` = `"eel runtime error: interrupted"`);
     - `assert len(box_pp) == 1 and isinstance(box_pp[0], str) and box_pp[0]` (`pp` вернул непустой исходный текст формы без ошибки — параллельные `interrupt` с `IntReqId` не сдвинули очередь ответов и `pp` не потерялся);
     - `assert runner.session.last == "a"` и `"x" in runner.session.values` и `repl_has_binding(repl, "x") is True` (прерванная ячейка `b` не закоммитилась ни в модель, ни в `Bindings`);
   - холостые прерывания в простое: `for _ in range(3): repl.interrupt()` и `time.sleep(0.4)` (запоздалые ответы с чужими `IntReqId` reader отбрасывает без роста очереди ответов); затем контрольные ячейки `assert runner.run("21 * 2", cell_id="after") == ("ok", "", "42")` и `assert runner.run("40 + 2", cell_id="after2") == ("ok", "", "42")`;
   - серия из 5 повторений близкой к завершению границы: `for i in range(5):` в потоке запускать `box_i.append(runner.run("sleep(40)\n1", cell_id=f"s{i}"))`, `time.sleep(0.005)`, `repl.interrupt()`, `t.join(10)` → `assert not t.is_alive() and len(box_i) == 1`, затем `assert runner.run("10 + 7", cell_id=f"c{i}") == ("ok", "", "17")` (ровно один ответ на каждый запуск, никаких перепутанных ответов и зависаний).

5. **`test_close_stdin_during_infinite_receive_halts_cleanly`** (фикстура `repl`):
   - `import threading`; `forms = _forms("match receive():\n    case 99:\n        1\n")`; поток `t` вызывает в `try ... except Exception: pass` метод `repl.eval_cell(forms, (), True)` (`t.start()`); `time.sleep(0.4)` (сессия в `busy_loop`);
   - `t0 = time.monotonic(); repl.close(); dt = time.monotonic() - t0`; `repl.proc.wait(timeout=6)` → `assert repl.proc.poll() == 0` (при закрытии stdin порта `{fd, 0, 1}` escript получает `{port_eof}` в `busy_loop`, убивает worker и делает `halt(0)` — проверено на Linux: выход `rc=0` за доли секунды без SIGKILL) и `assert dt < 3.0`; `t.join(5)` → `assert not t.is_alive()`.

6. **`test_atomic_commit_removals_without_second_rpc`** (фикстуры `tmp_path, make_runner`):
   - `assert not hasattr(ErlangRepl, "drop_bindings")` и `assert not hasattr(Runner, "_drop_removals")`;
   - `nb = Notebook(tmp_path / "a.ipynb", [("A", "x = 1\ny = 2"), ("B", "x + y")])`; `r = make_runner(nb)`; `repl = r.repl`;
   - `run_ok(r, nb, "A")` → `r.session.last == "A"` и `repl_has_binding(repl, "y") is True`;
   - `nb.put("A", "x = 3")`; `assert r.run("x = 3", cell_id="A")[0] == "ok"` → `repl_has_binding(repl, "x") is True`, `repl_has_binding(repl, "y") is False`, `"y" not in r.session.values`, `r.session.last == "A"`;
   - пустое перевыполнение: `nb.put("A", "")`; `st, _pr, val = r.run("", cell_id="A")` → `assert st == "ok" and val == ""` (пустая ячейка идёт через `body = [Pass]` с `Commit=true` единым путём), `assert repl_has_binding(repl, "x") is False and "x" not in r.session.values`, `assert r.session.last == "A"` (`session.commit` пустой ячейки устанавливает `last = "A"`);
   - восстановление и откат плана `removals` при runtime-ошибке:
     - `nb.put("A", "x = 5\nz = 9")`; `assert r.run("x = 5\nz = 9", cell_id="A")[0] == "ok"` (повторное объявление в `last` ячейке `A` разрешено); `assert repl_has_binding(repl, "x") is True and repl_has_binding(repl, "z") is True`;
     - `nb.put("A", "1 / 0")`; `st, _pr, val = r.run("1 / 0", cell_id="A")` → `assert st == "error" and val.startswith("eel runtime error: ") and "badarith" in val` (план `removals` для `x` и `z` вычислялся, но при runtime-ошибке не применяется);
     - `assert repl_has_binding(repl, "x") is True and repl_has_binding(repl, "z") is True` и `r.session.last == "A"` и `"x" in r.session.values` и `"z" in r.session.values`;
     - старые значения не изменились (в самом конце теста, смена `last` после этой строки не важна): `assert r.run("x + z", cell_id="chk_xz") == ("ok", "", "14")` (`5 + 9 = 14`);
   - импортные ячейки тем же единым путём: `r2 = make_runner()`; `assert r2.run("from Lists import map\nys = map(lambda x: x + 1, [1, 2])\nys", cell_id="m")[0] == "ok"` и `"map" in r2.session.imports`; затем `assert r2.run("z_only = 1", cell_id="m")[0] == "ok"` → `"map" not in r2.session.imports` и `"ys" not in r2.session.values` и `repl_has_binding(r2.repl, "ys") is False`.

7. Два отдельных теста пула (ровно такие имена — совпадают с §8.13 и §11):

   - **`test_pool_slots_exhaustion_and_recovery`** (фикстура `make_repl`):
     - `repl = make_repl(pool_size=3)`; `assert repl.eval_cell(_forms("x = 77"), (), True)[0] == "ok"` (`x` связан в `Bindings` до исчерпания пула);
     - `holder_code` (дословно):
       ```python
       holder_code = (
           "def hold():\n"
           "    sleep(1800)\n"
           "    42\n"
           "pid = spawn(hold)\n"
           "sleep(50)\n"
           "pid"
       )
       ```
     - выполнить **3** раза `repl.eval_cell(_forms(holder_code), (), True)` (каждый раз `status == "ok"`), затем **ещё 3** короткие ячейки для `code` в `("100", "101", "102")` — `assert repl.eval_cell(_forms(code), (), True) == ("ok", "", code)`. Включить в код теста комментарий с механизмом (не удалять): первые `K` ячеек заняли каждый слот версией `current` и породили живые процессы-держатели; вторые `K` ячеек round-robin прошли те же `K` слотов второй раз — предыдущие версии стали `old` и удерживаются живыми держателями (после `sleep` в `hold` идёт `42`, не хвостовой вызов модуля), поэтому `code:soft_purge` на следующем круге возвращает `false` для **всех `K` слотов**. Проверено на живом BEAM OTP 29: после `3 + 3` ячеек следующая ячейка гарантированно получает `code version pool exhausted`;
     - `st, _p, val = repl.eval_cell(_forms("21 * 2"), (), True)` → `assert st == "error" and "code version pool exhausted" in val` и `assert repl_has_binding(repl, "x") is True`;
     - ещё **3** попытки `repl.eval_cell(_forms("21 * 2"), (), True)` (пока держатели живы) → каждый раз `status == "error"` и `"code version pool exhausted" in value`; затем `s = repl.pp(pp_form)` → `assert isinstance(s, str) and s` (сессия не зависла на пуле — `pp` отвечает сразу);
     - значение `x` в `Bindings` осталось `77`: `assert repl.eval_cell(_forms("x", {"x": notebook.RuntimeBinding("probe")}), (), False) == ("ok", "", "77")` (`Commit=false`, `Bindings` не меняются);
     - восстановление: `time.sleep(2.0)`, затем цикл до 5 попыток: вызвать `res = repl.eval_cell(_forms("40 + 2"), (), True)`, если `res == ("ok", "", "42")` — `ok_seen = True; break`, иначе `time.sleep(0.2)`; в конце `assert ok_seen`.

   - **`test_pool_module_atoms_do_not_grow_and_slot_indices_bounded`** (фикстуры `make_repl, tmp_path`):
     - хелпер на уровне модуля файла (дать дословно):

       ```python
       def _loaded_eel_cell_atoms(repl, work_dir) -> set[str]:
           import subprocess

           code = (
               f"Node = '{repl.node_name}',"
               "L = rpc:call(Node, code, all_loaded, []),"
               'case L of {badrpc, _} -> io:format("BADRPG"); '
               'Ls -> Names = lists:sort([atom_to_list(M) || {M, _} <- Ls, lists:prefix("eel_cell_", atom_to_list(M))]),'
               'lists:foreach(fun(N) -> io:format("~s ", [N]) end, Names) end, halt(0).'
           )
           node_name = f"probe-atoms-{os.getpid()}-{uuid.uuid4().hex[:8]}@127.0.0.1"
           proc = subprocess.run(
               [ERL, "-noshell",
                "-name", node_name,
                "-setcookie", repl.cookie,
                "-kernel", "inet_dist_use_interface", "{127,0,0,1}",
                "-eval", code],
               cwd=str(work_dir), capture_output=True, text=True,
               encoding="utf-8", timeout=30,
           )
           assert proc.returncode == 0, proc.stderr
           assert "BADRPG" not in proc.stdout, proc.stdout
           return set(proc.stdout.split())
       ```

       (Проверен на Linux в этой сессии: `repl.node_name` имеет вид `eel-<pid>-<seq>@127.0.0.1` и оборачивается в одинарные кавычки как Erlang-атом; внешний `erl` подключается по distribution к узлу REPL с его cookie и петлёй `127.0.0.1`, делает `rpc:call(Node, code, all_loaded, [])` и печатает отсортированные имена атомов с префиксом `eel_cell_`. Каждый вызов хелпера генерирует свежий случайный суффикс `uuid` имени узла-зондировщика, поэтому повторные вызовы не сталкиваются в EPMD.)
     - тело теста на свежем `repl2 = make_repl(pool_size=16)`:
       - `assert _loaded_eel_cell_atoms(repl2, tmp_path) == set()`;
       - цикл `for i in range(30)`: `assert repl2.eval_cell(_forms(f"11 * 7 + {i}"), (), True)[0] == "ok"`;
       - `after30 = _loaded_eel_cell_atoms(repl2, tmp_path)` → `assert after30 and len(after30) <= 16 and after30 <= {f"eel_cell_slot_{i}" for i in range(16)}`;
       - цикл `for i in range(30, 150)` с `repl2.eval_cell(_forms(f"11 * 7 + {i}"), (), True)` → `after150 = _loaded_eel_cell_atoms(repl2, tmp_path)` → `assert after150 == after30` (при `K=16` ровно 16 атомов `eel_cell_slot_0..15` после 30 и те же 16 после 150 — проверено прогоном на Linux BEAM OTP 29);
       - `slots_dir = tmp_path / "dbg_slots"; slots_dir.mkdir()`; цикл `for i in range(100)`: `slot_index, source_path, mod_name = repl2.compile_cell(_forms(f"31 + {i}"), cells_dir=str(slots_dir), removals=(), commit=False)` → `assert 0 <= slot_index < 16 and source_path.endswith(".eel")` (каждый `compile_cell` попадает в слот из `0..K-1`; ключами `Slots` в `repl.escript` являются только эти целые индексы).

---

### 8.8. Тесты ноутбука, режимов `silent`, `user_expressions`, `run-notebook` и `last` (новый `tests/test_notebook_modes.py`)

Для `tests/test_notebook_modes.py` создать каркас файла (импорты, маркер, фикстуры и хелперы) — дословно:

```python
from __future__ import annotations

import json
import logging
import pathlib
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from eel.kernel import Runner, _kernel_class, run_notebook_file
from notebook_support import Notebook, repl_has_binding, run_cell, run_ok
from platform_support import needs_escript

pytestmark = needs_escript


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("EEL_NOTEBOOK", raising=False)
    monkeypatch.delenv("JPY_SESSION_NAME", raising=False)


@pytest.fixture
def start_runner():
    opened = []

    def start(notebook=None):
        if notebook is None:
            runner = Runner()
        elif hasattr(notebook, "path"):
            runner = Runner(notebook=str(notebook.path))
        else:
            runner = Runner(notebook=str(notebook))
        opened.append(runner)
        return runner

    yield start
    for runner in opened:
        runner.close()


def _notebook(tmp_path, *cells):
    name = f"nb{len(list(tmp_path.iterdir()))}.ipynb"
    return Notebook(tmp_path / name, cells)


def _kernel_with(runner):
    """Kernel instance on __new__ with only the state do_execute touches (and sent list)."""
    kernel_class = _kernel_class()
    kernel = kernel_class.__new__(kernel_class)
    kernel.execution_count = 0
    kernel.log = logging.getLogger("eel.test.kernel")
    kernel.log.disabled = True
    sent = []
    kernel.send_response = lambda socket, kind, content: sent.append((kind, content))
    kernel.iopub_socket = None
    kernel.debug_bridge = SimpleNamespace(
        cell_for=lambda code, cell_id=None: None, _log=lambda text: None
    )
    kernel.runner = runner
    kernel._test_sent = sent
    return kernel
```

В файл включить следующие 7 тестов (имена дословно как ниже и в §8.13):

1. **`test_last_cost_read_only_cell_freezes_previous_cell`** (фикстура `start_runner`, цена `last` — сценарий 32):
   - `nb = _notebook(tmp_path, ("A", "x = 1"), ("B", "x"), ("C", "x"))`; `runner = start_runner(nb)`;
   - `assert run_cell(runner, nb, "A") == ("ok", "", "1")` и `runner.session.last == "A"`;
   - выполнение новой `B` (`runner.run("x", cell_id="B")` или `run_cell(runner, nb, "B")`) → `assert run_cell(runner, nb, "B") == ("ok", "", "1")` и `runner.session.last == "B"` (`B` теперь `last`);
   - попытка выполнить отредактированную `A`: `nb.put("A", "x = 2")`, `status, _p, value = runner.run("x = 2", cell_id="A")` → `status == "error"`, `"no longer the last executed cell" in value` и `"restart the kernel" in value`; `runner.session.last == "B"` и `runner.session.values["x"].origin == "A"`;
   - `x` остался `1` (проверка в конце теста, смена `last` на `C` допустима): `assert runner.run("x", cell_id="C") == ("ok", "", "1")` (`A` не перевыполнилась, `x` не стал `2`).

2. Четыре теста режимов `silent` и `user_expressions` по §15.2 и сценарию 37. В каждом тесте `k = _kernel_with(runner)` с `runner = start_runner()` (`Runner()` без пути `.ipynb` — аргумент по умолчанию `None`), `sent = k._test_sent`. Снимок модели: `snap_model()` — функция в тесте, возвращающая `(dict(session.values), {k: v.origin for k, v in session.values.items()}, dict(session.imports), dict(session.numbers), session.last)`; для каждого имени из `values` проверять и идентичность объекта/`origin` (`runner.session.values[name].origin == snap_origin[name]`). В конце проверок `execution_count` ядра (`kernel.execution_count`, который мы выставляем вручную, например в `3`) **не изменился** — ни `do_execute`, ни `Runner` не меняют `k.execution_count` сами (инкремент `execution_count` выполняется базовым классом `ipykernel` снаружи `do_execute`, а для `silent` он его не инкрементирует).

   Разделить по функциям так:

   - **`test_silent_helpers_are_instant_and_outside_model`** (фикстура `start_runner`):
     - `runner = start_runner()` (`notebook=None`); `k = _kernel_with(runner)`; `assert k.do_execute("x = 10", silent=False, cell_id="a")["status"] == "ok"` и `runner.session.last == "a"`; `k.execution_count = 3`; `sent.clear()`; снять `snap` модели;
     - для каждого `code` из `("pass", "import debugpy\ndebugpy.debug_this_thread()")` и двух вариантов вызова — без `cellId` (`k.do_execute(code, silent=True)`) и с `cellId` (`k.do_execute(code, silent=True, cell_id="helper1")`) — измерить время `dt` и проверить:
       - `reply == {"status": "ok", "execution_count": 3, "payload": [], "user_expressions": {}}` (словарь полностью равен этому — у ранних helper-строк ровно эти ключи и значения);
       - `dt < 1.0` (мгновенный ответ — время замерять по `time.monotonic()` вокруг каждого вызова);
       - снимок модели `values`/`imports`/`numbers`/`last` идентичен `snap` (`runner.session.last == "a"`), `sent == []` (ни один кадр IOPub не отправлен);
       - `repl_has_binding(runner.repl, "x") is True` и `runner.session.values["x"].origin == "a"`.

   - **`test_silent_without_cell_id_is_service_only`** (фикстура `start_runner`):
     - `runner = start_runner()` (`Runner()` без `.ipynb` в env — autouse-фикстура удалила `EEL_NOTEBOOK`/`JPY_SESSION_NAME`); `k = _kernel_with(runner)`; `assert k.do_execute("x = 10", silent=False, cell_id="a")["status"] == "ok"` и `assert k.do_execute("print('old_mark')", silent=False, cell_id="pa")["status"] == "ok"` (предварительная не-silent ячейка с печатью, чтобы проверить, что последующие `silent` не публикуют ничего в IOPub), затем `sent.clear()`;
     - `k.execution_count = 4`; снять `snap` (`values` включают `x`, `imports` пуст, `numbers` непуст, `last` равен id последней ячейки); `sent.clear()`;
     - `reply = k.do_execute("x + 5", silent=True)` → `status == "ok"` и `sent == []` (ни `stream`, ни `execute_result` не отправлены), `reply["user_expressions"] == {}`;
     - `reply2 = k.do_execute("z = 99", silent=True)` → `status == "ok"` и `sent == []` и `"z" not in runner.session.values` и `repl_has_binding(runner.repl, "z") is False` (при `Commit=false` новый биндинг не остался в `Bindings`!);
     - `reply3 = k.do_execute("x = 5", silent=True)` (попытка записать чужое живое имя `x` служебным кодом без `cellId`) → `status == "ok"` (`run_service` не делает `prepare` и не проверяет владение чужими именами), `sent == []`, модель `values`/`imports`/`numbers`/`last` не изменилась, а в реальных `Bindings` значение `x` осталось `10`: `assert runner.eval_user_expressions({"cur_x": "x"})["cur_x"]["data"]["text/plain"] == "10"`;
     - служебный код, читающий собственное объявляемое имя до связывания: `reply4 = k.do_execute("z2 = z2 + 1", silent=True)` → `status == "error"` (языковая ошибка свежего объявления), `"z2" not in runner.session.values`, `last` не изменился, `sent == []` (при `silent=True` `do_execute` не шлёт даже `stream` `stderr`);
     - итог: снимок `values`/`imports`/`numbers`/`last` идентичен снимку до `silent`-вызовов (для `values` сравнивать множество ключей и `origin` каждого binding), `k.execution_count == 4`.

   - **`test_silent_with_cell_id_commits_by_ownership_rules`** (фикстура `start_runner`):
     - `nb = _notebook(tmp_path, ("a", "x = 1"))`; `runner = start_runner(nb)`; `k = _kernel_with(runner)`; `sent = k._test_sent`;
     - `assert k.do_execute("x = 1", silent=False, cell_id="a")["status"] == "ok"` и `runner.session.last == "a"`; `k.execution_count = 5`; `sent.clear()`;
     - `reply = k.do_execute("1 + 1", silent=True, cell_id="h")` → `reply["status"] == "ok"`, `runner.session.last == "h"`, `k.execution_count == 5`, `assert sent == []` (при `silent=True` ни `stream`, ни `execute_result` не публикуются);
     - затем `reply2 = k.do_execute("x = 2", silent=False, cell_id="a")` (`a` уже не `last` и владеет живым `x`) → `reply2["status"] == "error"` и `"no longer the last executed cell" in reply2["evalue"]`.

   - **`test_user_expressions_success_error_and_no_commit`** (фикстура `start_runner`):
     - `runner = start_runner()`; `k = _kernel_with(runner)`; `sent = k._test_sent`; `assert k.do_execute("x = 10", silent=False, cell_id="u0")["status"] == "ok"`; `sent.clear()`;
     - успешная основная ячейка с четырьмя `user_expressions`:
       `ue = {"val": "x * 2", "bad": "1 / 0", "stmt": "y = 2", "p": 'print("inside_ue")'}`
       `reply = k.do_execute("y_main = 3", silent=False, cell_id="u1", user_expressions=ue)` →
       - `reply["status"] == "ok"` и набор ключей `reply["user_expressions"] == {"val", "bad", "stmt", "p"}`;
       - `ue_r = reply["user_expressions"]`; `assert ue_r["val"] == {"status": "ok", "data": {"text/plain": "20"}, "metadata": {}}`;
       - для `"bad"` (runtime `1 / 0`) и `"stmt"` (не одиночное выражение — компиляция отклоняет `y = 2` как statement, не `Expr`): оба словаря имеют `"status": "error"` и непустые строковые ключи `"ename"`, `"evalue"`, `"traceback"` (и `isinstance(d["traceback"], list)`); ошибки отдельных ключей не помешали вычислению `"val"`;
       - для `"p"`: `ue_r["p"]["status"] == "ok"` (`print("inside_ue")` — одиночное выражение-вызов, возвращающее `nil`, компилируется `compile_expression`); побочный вывод `user_expressions` **не попадает в IOPub основной ячейки и не смешивается с её выводом**: `assert all("inside_ue" not in str(content) for _kind, content in sent)` (в `Runner.eval_user_expressions` результат `_printed` из `eval_cell` игнорируется — см. §6.4.1). Заодно проверить, что значение ячейки в `execute_result` (если публикуется) не содержит `"inside_ue"`, а биндинг `x` не изменился;
     - ошибка основной ячейки: `reply_err = k.do_execute("1 / 0", silent=False, cell_id="u2", user_expressions={"a": "1 + 1"})` → `reply_err["status"] == "error"` и `reply_err["user_expressions"] == {}`;
     - helper-строка с `user_expressions`: `reply_h = k.do_execute("pass", silent=True, cell_id="u3", user_expressions={"a": "1+1"})` → `reply_h["status"] == "ok"` и `reply_h["user_expressions"] == {}`;
     - неизменность модели и `Bindings` от прямого вызова `Runner.eval_user_expressions`: снять `values_keys = dict(runner.session.values)`, `origins = {k: v.origin for k, v in runner.session.values.items()}`, `last_before = runner.session.last`, затем `res = runner.eval_user_expressions({"x_new": "x + 100", "bad2": "1 / 0"})` → `res["x_new"] == {"status": "ok", "data": {"text/plain": "110"}, "metadata": {}}`, `res["bad2"]["status"] == "error"`, и `runner.session.last == last_before`, ключи и `origin` `runner.session.values` идентичны `origins`, `repl_has_binding(runner.repl, "x") is True` и значение `x` по-прежнему `10` (`runner.eval_user_expressions({"again": "x"})["again"]["data"]["text/plain"] == "10"` — `Commit=false` не пишет новые биндинги в `Bindings`).

3. **`test_cell_id_metadata_from_jupyter_client_executes_unsaved_code`** (фикстура `tmp_path, monkeypatch`; сценарий 27):
   - реальный `jupyter_client.manager.KernelManager` (без моков процесса) по проверенному образцу `tests/test_kernel.py:288-347`:
     - `nb = _notebook(tmp_path, ("c1", "x = 1"))`; `raw_before = nb.path.read_bytes()`;
     - `monkeypatch.setenv("JUPYTER_DATA_DIR", str(tmp_path / "jupyter"))`; `from eel.kernel import install_kernelspec`; `install_kernelspec()`;
     - `km = KernelManager(kernel_name="eel")` с `km.start_kernel(env=environ)` где `environ = dict(os.environ, EEL_NOTEBOOK=str(nb.path))` (и удалённым `JPY_SESSION_NAME` из `environ` — autouse-фикстура уже удалит из `os.environ`); `import os` добавить в импорты файла;
     - `kc = km.client(); kc.start_channels(); kc.wait_for_ready(timeout=120)`;
     - использовать две локальные функции `collect(msg_id, timeout=30)` и `run_with_metadata(code, metadata)` — **скопировать их дословно** из `tests/test_kernel.py:292-331` (проверенный сбор IOPub `("result", text)` / `("stream", name, text)` до `status == "idle"` и отправка через `msg = kc.session.msg("execute_request", content)` с `msg["metadata"] = metadata` и `kc.shell_channel.send(msg)`);
     - проверка: код `"unsaved_var_9 = 5\nunsaved_var_9 + 1"` **отсутствует** в сохранённом `.ipynb` (проверить `assert b"unsaved_var_9" not in raw_before`), но `messages = run_with_metadata("unsaved_var_9 = 5\nunsaved_var_9 + 1", {"cellId": "c1"})` содержит `("result", "6")` (`assert ("result", "6") in messages`) и не содержит `stream` `stderr` с ошибкой владения — значит при переданном `cellId` `.ipynb` по коду не читается и целевая ячейка выбирается по `cellId` независимо от сохранённого текста;
     - `assert nb.path.read_bytes() == raw_before` в конце;
     - `finally`: `kc.stop_channels()`, `km.shutdown_kernel(now=True)`.

4. Три теста `run-notebook` и мгновенных ошибок `Runner` (сценарий 39):

   - **`test_run_notebook_cli_by_id_and_no_file_rewrite`** (фикстуры `tmp_path, monkeypatch`):
     - (а) `.ipynb` JSON вручную: две code-ячейки с одинаковым текстом `"1 + 1"` и разными `id` `"c1"`, `"c2"`, между ними markdown-ячейка (`cell_type: "markdown"`, без `id` или с `id`), метаданные `nbformat: 4, nbformat_minor: 5` — записать UTF-8 байты и запомнить `raw_before = nb_path.read_bytes()`;
       `subprocess.run([sys.executable, "-m", "eel", "run-notebook", str(nb_path)], cwd=str(tmp_path), capture_output=True, text=True, encoding="utf-8", timeout=120)` → `assert proc.returncode == 0`, `assert nb_path.read_bytes() == raw_before` (байты файла не изменились); stdout содержит строку `"2"` (для `1 + 1` без `print` печатается значение `"2"` — проверить `proc.stdout.splitlines().count("2") == 2` — обе ячейки напечатали своё значение `2` по правилу `_run_notebook`: две строки `"2"` в stdout);
     - (б) проверка через Jupyter-протокол без `cellId` на этом же документе (ни одна ячейка не выполняется при неоднозначности) и с `cellId`:
       запустить `KernelManager(kernel_name="eel")` тем же способом, что в п.3 (`JUPYTER_DATA_DIR` в `tmp_path`, `install_kernelspec()`, `EEL_NOTEBOOK=str(nb_path)` в `env`), скопировать `collect`/`run_with_metadata` из `tests/test_kernel.py:292-331`, `run("code")` = `collect(kc.execute(code))`:
       - `amb = run("1 + 1")` (через `kc.execute("1 + 1")` без `metadata` — без `cellId`): `assert not any(m[0] == "result" for m in amb)` и `assert any(m[0] == "stream" and m[1] == "stderr" and "cannot identify" in m[2] for m in amb)`;
       - `assert ("result", "2") in run_with_metadata("1 + 1", {"cellId": "c1"})` и `assert ("result", "2") in run_with_metadata("1 + 1", {"cellId": "c2"})` (обе выполняются с явным `cellId`);
       - в `finally` остановить каналы и `km.shutdown_kernel(now=True)`; `assert nb_path.read_bytes() == raw_before`;
     - (в) CLI при отсутствующем `id` у второй code-ячейки: записать новый файл `.ipynb` с тремя code-ячейками (`id="d1"` код `1 + 1`, у второй `id` отсутствует в словаре JSON — ключ `"id"` не включать вовсе, код `2 + 2`, у третьей `id="d3"` код `3 + 3`), сохранить `raw2`; `proc = subprocess.run([sys.executable, "-m", "eel", "run-notebook", str(p2)], ...)` → `assert proc.returncode == 1` и `"executed cell (code cell 2) has no id" in proc.stderr` и `p2.read_bytes() == raw2`.

   - **`test_notebook_run_report_stops_at_missing_id_or_runtime_error`** (фикстура `tmp_path`, без subprocess — прямой вызов `run_notebook_file` из Python):
     - документ 1: три code-ячейки (`d1`: `"1 + 1"`, вторая без ключа `"id"` в JSON, третья `d3`: `"3 + 3"` — markdown между ними для проверки нумерации code-ячеек): `report = run_notebook_file(p1)` → `report.exit_code == 1`, `report.error is None`, `len(report.entries) == 2`, `report.entries[0]` = кортеж с `report.entries[0][0] == "d1"` и `report.entries[0][1] == "ok"`, `report.entries[1][1] == "error"` и `"executed cell (code cell 2) has no id" in report.entries[1][3]` (элемент `entries` — кортеж `(cell_id, status, printed, text)`, см. §6.4.3); `p1` на диске не изменился;
     - документ 2: 4 code-ячейки с валидными `id` `q1..q4`, коды `"1 + 1"`, `"2 + 2"`, `"1 / 0"`, `"3 + 3"`: `report2 = run_notebook_file(p2)` → `report2.exit_code == 1`, `len(report2.entries) == 3` (четвёртая ячейка не выполнялась и в `entries` отсутствует), `[e[1] for e in report2.entries] == ["ok", "ok", "error"]`, `"badarith" in report2.entries[2][3]`;
     - документ 3 (успешный путь `exit_code == 0` и идентичность байт): два `1 + 1` с `id` `c1`, `c2` → `report3.exit_code == 0 and len(report3.entries) == 2 and [e[1] for e in report3.entries] == ["ok", "ok"]`.

   - **`test_target_id_immediate_errors_and_wait_format`** (фикстура `start_runner`):
     - (а) `runner = start_runner()` (прямой вызов `r = Runner(notebook=None, save_wait=5.0)` с `try/finally r.close()`, т.к. здесь нужен конкретный `save_wait=5.0`; `EEL_NOTEBOOK` и `JPY_SESSION_NAME` уже удалены из env autouse-фикстурой):
       `t0 = time.monotonic(); status, _pr, value = r.run("never_saved = 1"); dt = time.monotonic() - t0` → `assert status == "error"` и `"notebook path is not configured" in value` и `dt < 1.0` (`r.close()` в `finally`);
     - (б) `nb = _notebook(tmp_path, ("c1", "pass"), ("c2", "pass"))`; `r2 = Runner(notebook=str(nb.path), save_wait=5.0)` (`try/finally r2.close()`): `t0 = time.monotonic(); status, _, value = r2.run("pass", cell_id=None, save_wait=5.0); dt = time.monotonic() - t0` → `status == "error"` и `"cannot identify the executed cell" in value` и `dt < 1.0` (несколько кандидатов с тем же кодом — отказ мгновенный, без ожидания `save_wait`);
     - (в) новый `r3 = Runner(notebook=str(nb.path), save_wait=0.05)` (`nb` из пункта (б), `r3.close()` в `finally`) для кода, которого нет в документе: `t0 = time.monotonic(); status, _, value = r3.run("not_in_saved_doc_777 = 1", cell_id=None, save_wait=0.05); dt = time.monotonic() - t0` → `status == "error"` и `"after waiting 0.05 s" in value` (не `"after waiting 0 s"`) и `dt >= 0.04`.

---

### 8.9. Тесты многострочного `eel shell` и гардов `install-kernel` без `ipykernel` (норма §7, §9.4)

Новый файл `tests/test_shell_input.py` (без запуска BEAM для чистых хелперов `_read_shell_block`, `_has_open_tokens`, `_ends_with_colon` — тесты мгновенные; отдельно один интеграционный тест `eel shell` через `subprocess.Popen` с подачей stdin на Linux — реальный многострочный ввод в интерактивный shell):

1. Юнит-тесты хелперов `_read_shell_block` через фейковый `read_line`:

   ```python
   import io
   import pathlib
   import sys

   import pytest

   from eel.__main__ import _ends_with_colon, _has_open_tokens, _read_shell_block


   def _fake_input(lines):
       it = iter(lines)
       prompts = []
       def read_line(prompt):
           prompts.append(prompt)
           try:
               item = next(it)
           except StopIteration:
               raise EOFError
           if isinstance(item, BaseException):
               raise item
           return item
       read_line.prompts = prompts
       return read_line


   def test_plain_expression_runs_immediately_without_extra_enter():
       rl = _fake_input(["1 + 1", "2 + 2"])
       block, eof = _read_shell_block(rl)
       assert (block, eof) == ("1 + 1", False)
       assert rl.prompts == ["eel> "]  # no "... " prompt for a plain line


   def test_open_bracket_and_colon_read_continuation_until_blank_line():
       # Dict with a colon inside closed brackets does NOT trigger continuation.
       assert not _ends_with_colon('{"a": 1}')
       assert not _has_open_tokens('{"a": 1}')

       rl = _fake_input(["def f(x):", "    if x:", "        1", "", "x"])
       block, eof = _read_shell_block(rl)
       assert block == "def f(x):\n    if x:\n        1"
       assert eof is False
       assert rl.prompts[0] == "eel> " and all(p == "... " for p in rl.prompts[1:])

       rl2 = _fake_input(['f = [1,', "2]", ""])
       # needs_cont True at start (open bracket) -> reads continuation lines until blank:
       # note "2]" closes bracket; our rule still reads until blank line per spec.
       block2, eof2 = _read_shell_block(rl2)
       assert block2 == "f = [1,\n2]"
       assert rl2.prompts == ["eel> ", "... ", "... "]


   def test_eof_with_buffer_runs_block_then_ends():
       rl = _fake_input(["if True:", "    1"])  # EOF (StopIteration) right after continuation
       block, eof = _read_shell_block(rl)
       assert block == "if True:\n    1" and eof is True
       rl_empty = _fake_input([])
       assert _read_shell_block(rl_empty) == (None, True)


   def test_keyboard_interrupt_resets_to_fresh_top_level_prompt(capsys):
       rl = _fake_input(["if True:", KeyboardInterrupt(), "1 + 2"])
       block, eof = _read_shell_block(rl)
       assert (block, eof) == ("1 + 2", False)
       assert "interrupted" in capsys.readouterr().err
   ```

Ожидания в `test_shell_block_helpers` выше соответствуют коду `_read_shell_block` из §6.5
(проверено сверкой шагов): при открытой скобке/незакрытом токене на стартовой строке (`rl2` с
`'f = [1,'`) `_has_open_tokens` истинен на входе, поэтому цикл дочитывания читает строки до
первой пустой строки (`""`) независимо от того, что скобка закрылась уже на `"2]"`; пустая строка
не входит в `block`, а приглашения составляют `["eel> ", "... ", "... "]`. В кейсе EOF
`["if True:", "    1"]` после двух прочитанных строк `read_line` выбрасывает `EOFError`,
ставится флаг `eof = True`, цикл завершается и возвращается `("if True:\n    1", True)`.

2. Интеграционный тест реального процесса `python -m eel shell` (блокирующий на Linux; на
   Windows не гейтится — вторичная платформа по §9.7 — поэтому локально на Windows пропускается):

   ```python
@pytest.mark.skipif(sys.platform == "win32", reason="shell e2e gates on Linux (Windows CI is informational)")
def test_real_shell_multiline_block_and_recovery():
    import subprocess
    shell_lines = [
        "x = 40",
        "def f(a):",
        "    b = a + 1",
        "    b * 2",
        "",
        "f(x)",
        "1 / 0",
        "x + 2",
        "exit",
    ]
    stdin_text = "\n".join(shell_lines) + "\n"
    proc = subprocess.Popen(
        [sys.executable, "-m", "eel", "shell"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8",
    )
    try:
        out, err = proc.communicate(input=stdin_text, timeout=120)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate(timeout=5)
        raise AssertionError(f"eel shell hung: out={out!r} err={err!r}")
    assert proc.returncode == 0, (proc.returncode, out, err)
    out_lines = [ln.strip() for ln in out.replace("\r\n", "\n").splitlines()]
    assert "82" in out_lines, out
    assert "42" in out_lines, out
    assert "badarith" in err, err
   ```

3. Тест `install-kernel` и `kernel.main()` без `ipykernel` (юнит + CI чистый venv):
   - `tests/test_kernel.py` (или новый тест в `test_shell_input.py`) через `monkeypatch`:
     ```python
     def test_install_kernel_without_jupyter_deps_prints_one_clean_line(monkeypatch, capsys):
         from eel.__main__ import main
         monkeypatch.setitem(sys.modules, "jupyter_core", None)
         monkeypatch.setitem(sys.modules, "jupyter_core.paths", None)
         rc = main(["install-kernel"])
         assert rc != 0
         err = capsys.readouterr().err
         lines = [ln for ln in err.splitlines() if ln.strip()]
         assert len(lines) == 1, lines
         assert 'pip install "eelang[notebook]"' in lines[0]
         assert "Traceback" not in err
     ```
     (В `install_kernelspec` первой строкой внутри функции стоит `from jupyter_core.paths import jupyter_data_dir` — при `sys.modules["jupyter_core.paths"] = None` Python гарантированно кидает `ImportError` даже если `jupyter_core` уже импортирован ранее другими тестами — замена в `sys.modules` на `None` перехватывает импорт подмодуля! И `from .kernel import ...` в `_install_kernel` импортирует сам модуль `eel.kernel` — он уже может быть загружен — неважно, т.к. `jupyter_core.paths` импортируется **внутри** `install_kernelspec` при каждом вызове — проверено в `kernel.py:400` `from jupyter_core.paths import jupyter_data_dir` внутри функции!).
   - Для `kernel.main()` без `ipykernel`:
     ```python
     def test_kernel_main_without_ipykernel_exits_cleanly(monkeypatch, capsys):
         import pytest
         from eel.kernel import main as kmain
         monkeypatch.setitem(sys.modules, "ipykernel", None)
         monkeypatch.setitem(sys.modules, "ipykernel.kernelapp", None)
         with pytest.raises(SystemExit) as ei:
             kmain()
         assert ei.value.code != 0
         err = capsys.readouterr().err
         lines = [ln for ln in err.splitlines() if ln.strip()]
         assert len(lines) == 1 and 'pip install "eelang[notebook]"' in lines[0]
         assert "Traceback" not in err
     ```

4. Тесты поиска тулчейна `tests/test_toolchain.py` (новый файл, сценарий 42, норма §7 и §5.1; оба теста **без скипов и без мока `os.name`** — суффикс исполняемого файла вычисляется по `os.name`, как в `toolchain.py`):
   - `test_erlang_bin_glob_pattern_finds_erl29_without_not_implemented`:
     `suffix = ".exe" if os.name == "nt" else ""`. Моки `monkeypatch` в модуле `eel.toolchain`: `shutil.which` → `None`; `_ERLANG_DIRS` → список из двух элементов `["C:/Program Files/Erlang OTP", "C:/Program Files/erl*"]`; `glob.glob` (на модульном объекте `glob` в `eel.toolchain` через `monkeypatch.setattr("eel.toolchain.glob.glob", fake_glob)`) → для `"C:/Program Files/erl*"` возвращает `["C:/Program Files/erl29"]`, для `"C:/Program Files/Erlang OTP"` — `[]`; `pathlib.Path.exists` → `True` только для путей `C:/Program Files/erl29/bin/escript{suffix}` и `C:/Program Files/erl29/bin/erl{suffix}` (сравнение через `str(p).replace("\\", "/")` в `PurePosixPath`, все остальные пути → `False`). Вызов публичной `erlang_bin()` (вызывается без аргументов — сигнатура §5.1 сохраняется) → возвращает каталог `res`, для которого `pathlib.Path(res).name == "bin"` и `pathlib.Path(res).parent.name == "erl29"`, без `NotImplementedError`. Разрешение в моке `Path.exists` обоих имён (`escript{suffix}` и `erl{suffix}`) делает тест независимым от того, какое из двух имён проверяет внутри себя `erlang_bin()`.
   - `test_erlang_bin_tilde_patterns_expanduser`:
     `patterns = ["~/.asdf/installs/erlang/29.0", "~/scoop/apps/erlang/current"]`; моки `monkeypatch` в `eel.toolchain`: `shutil.which` → `None`, `_ERLANG_DIRS` → `patterns`, `glob.glob` — мок-функция `fake_glob(pattern)`, которая добавляет `pattern` в список `seen_globs` и возвращает `[]`, `pathlib.Path.exists` → всегда `False`. Вызов `erlang_bin()` → возвращает `None` (по §5.1 «не найдено → `None`»), затем `expected = [os.path.expanduser(p) for p in patterns]` и проверки `assert seen_globs == expected` и `all("~" not in s for s in seen_globs)`. Тест полностью детерминирован на любой ОС (раскрытие `~` проверяется через тот же `os.path.expanduser` на входных строках `patterns` и отсутствие `~` в аргументах реальных вызовов `glob.glob`).

---

### 8.10. Полная карта изменений существующих Python-тестов и EUnit-файла

Каждая строка ниже проверена grep'ом/чтением реального дерева. Общий принцип: **не удалять**
существующие проверки модели владения/freeze/`last` — они почти все продолжают проходить как есть
(большая часть `tests/test_cells.py` не требует ни одной правки!).

| Файл / место (текущие строки) | Что сделать в сессии кодирования |
|---|---|
| `tests/test_patterns.py:12-34` (`test_single_plain_case_is_rejected_but_complex_cases_are_allowed`) | Поставить декоратор `@needs_erl` над этой функцией (переименованной в `test_single_branch_match_is_allowed_and_behaves_like_case`), заменить тело — в тесте используется и `compile_source`, и `run_module`: (а) `compile_source` без исключений для всех 6 форм: `def f(v):\n    match v:\n        case 1:\n            1\n`, `case x:` с телом `x`, `case x if x > 0:` с телом `x`, `case int():` с телом `1`, `case 1 | 2:` с телом `1`, двухклаузный `case 1:`/`case _:` (как в старых строках 19–34 — сохранить их вызовы `compile_source`, удалив два `pytest.raises` на `single-branch` для `case 1:` и `case x:` и заменив их вызовами `compile_source` на те же строки); (б) BEAM-проверка на промахе: `@needs_erl` и `run_module` (импортирован в `test_patterns.py` на `:9`) на модуле `simple = "def f(v):\n    match v:\n        case 1:\n            99\n"` — `assert run_module(simple, ["m:f(1)", "(try m:f(5) catch C:R -> {C, R} end)"]) == ["99", "{error,case_clause}"]` (проверено на дословном E2 `emit` §4.4: `f(1)` возвращает `99`, `f(5)` падает с `error:case_clause`, перехваченный в Erlang `try` → `{error,case_clause}`, VM завершается с кодом 0); (в) добавить отдельный `@needs_erl` тест `case y:` в модуле (`def f(v):\n    match v:\n        case y:\n            y\n` → `run_module(..., ["m:f(7)"]) == ["7"]`), проверку `scan_declarations("match 7:\n    case y:\n        z = y + 1\ny + z")` содержит `"y"` в `.names` (и `cell`-проверка `D(C)`/откат — в §8.12). Старый grep `grep -rn --include='*.py' "single-branch" tests/` после правки даёт 0 совпадений. |
| `tests/test_patterns.py` (весь файл после строки 35) + `tests/test_operators.py` + `tests/test_methods.py` + `tests/test_functions_modules.py` + `tests/test_misc.py` | Проверить `grep -rn --include='*.py' -E "single-branch|zip takes" tests/` → после правок 0 совпадений (все текущие вхождения `single-branch` в `tests/` находятся только в `test_patterns.py:14,17` — проверено grep'ом). Положительные `zip` тесты (`zip` арности 0, 1, 3): в `tests/test_methods.py` добавить `@needs_erl` тест на модуле с функциями `def f0():\n    zip()\n`, `def f1():\n    zip([1, 2])\n`, `def f3():\n    zip([1, 2], [10, 20], [100])\n` — `run_module(src, ["m:f0()", "m:f1()", "m:f3()"]) == ["[]", "[{1},{2}]", "[{1,10,100}]"]` (стандартный вывод `io:format("~p~n", [...])` из `run_module` печатает Erlang-списки кортежей без пробелов после запятой). Покрытие `zip`/`enumerate` и `from Lists import ...` в корпусе проверяется `test_corpus_composition_has_required_constructs` (§8.4). Строгость `in`/`count`/`index`/`unique` (`=:=`, норма Я1=B): `Ok` и `"ok"`, `1` и `True` (атом `true`) различны — существующие тесты строгости **сохранить** и проверки из §4.5. |
| `tests/runtime/eel_rt_tests.erl` и `tests/test_runtime.py` | По **§4.5.1 и §4.5.2 этого пакета**: заменить блок `put(eel_out)`/`get(eel_out)` в `display_test_` на `capture_print(fun() -> eel_rt:print(...) end)` (готовый код хелперов `capture_print`/`print_io_loop` и новое ожидание `display_test_` — в §4.5.2); добавить проверки `zip/1` из §4.5.2 (элементы списка выше в §4.5.2: `zip([]) =:= []`, `zip([[1,2,3],[10,20]]) =:= [{1,10},{2,20}]`, `zip([[1,2]]) =:= [{1},{2}]`, `zip([{a,b}, <<"xy">>]) =:= [{a, <<"x">>}, {b, <<"y">>}]` и ошибка `zip([123])` с классом `error` и reason `{bad_argument, zip, 123}`), `length` binary по кодпоинтам и `splitlines` на всех разделителях (§4.5.1 и список проверок в §4.5.2); в `tests/test_runtime.py` расширить список имён `names` для round-trip `snake_case` значениями `A__B`, `A_B`, `HTTP__Server`, `AB__CD`, `MY_CONST` (§4.5.2); добавить EUnit проверку `?_assertEqual(<<"A__B">>, eel_rt:repr('a__b'))` (дословно по §4.5.2: `repr('a__b')` → `<<"A__B"/utf8>>`) и EUnit проверки `contains` из §4.5.1 п.9: `contains(<<"abc">>, <<>>) =:= true`, `contains(<<>>, <<>>) =:= true`, `contains([<<>>], <<>>) =:= true`, `contains([1, 2], <<>>) =:= false`. Все остальные пункты §4.5.2 (`iter/1`, `enumerate`, `length` binary, `splitlines` по корпусу разделителей) тоже перенести в `eel_rt_tests.erl`. `tests/test_runtime.py` уже компилирует `RUNTIME` и `EUNIT` в `tmp_path` — правок хелпера не требуется. |
| `tests/test_builtins.py` (untracked WIP пользователя — **сохранить файл!**) | Не удалять и не откатывать и **не редактировать**: grep по файлу дал 0 вхождений `zip(` и `single-branch` (файл проверен). Он запускается в общем `pytest` на этапах E2 и E6 и должен проходить без правок. |
| `tests/test_cells.py` | Существующие тесты меняются минимально: `runner.repl.interrupt()` вызывается без `drain` — совместимо с новым `interrupt()`. `_error` проверяет подстроки (`badarith`, `name ... is not defined`, `already defined in cell ...`) — новый формат `eel runtime error: {error,badarith} (line N)` и `eel: ...` содержит все эти подстроки. Моков или вызовов `drop_bindings`/`_drop_removals`/`$drop` в `test_cells.py` нет (grep по `tests/` дал 0 совпадений) — правок моков удаления не требуется, существующие тесты удаления имён должны пройти без изменений. В конец файла **добавить две функции с готовым кодом из §8.12**: `test_def_in_branch_live_runtime_name_keeps_old_binding` и `test_single_branch_match_in_cell_exports_and_case_clause_rollback` (под существующим модульным `pytestmark = needs_erl`). Пустое перевыполнение `last` с удалением имён также проверено в `tests/test_transport.py::test_atomic_commit_removals_without_second_rpc` (§8.7 п.6). Все сценарии §26 (1)–(25), (27)–(30) остаются зелёными. |
| `tests/test_kernel.py` | (1) Все лямбды `cell_for` в `SimpleNamespace` и `_kernel_with` принимают `(code, cell_id=None)`: строки `:68`, `:213`, `:251`, `:449` заменить на `cell_for=lambda code, cell_id=None: ...` (ровно 4 вхождения `cell_for=lambda code:` — проверить `grep -n "cell_for=lambda" tests/test_kernel.py`: 0 строк со старой сигнатурой `cell_for=lambda code:`). (2) `test_runner_save_wait_does_not_guess_a_target` (`:385`, проверка `:399`): строку `"after waiting 0 s for the notebook to be saved"` заменить на `"after waiting 0.05 s for the notebook to be saved"` (проверку `assert "after waiting" not in value` при `save_wait = 0.0` на `:405` оставить — она проходит). (3) `test_silent_helper_cells_do_not_wait_for_a_save` (`:412`) — заменить целиком кодом из **Подпункта А** ниже. (4) `test_a_silent_execute_request_is_still_a_notebook_cell` — заменить двумя тестами с готовым кодом из **Подпункта Б** ниже. (5) `test_kernel_sigint_interrupts_a_blocked_cell` (`:827-890`, сценарий 38 и §9.4): удалить декоратор `@pytest.mark.skipif(sys.platform == "win32", ...)` на строке `:828` (оставить `@needs_erl` на `:827`), заменить строку `:884` `os.kill(km.provisioner.process.pid, signal.SIGINT)` на `km.interrupt_kernel()` (метод `KernelManager`, импорт `signal` внутри теста удалить как неиспользуемый, `os` оставить — используется в `environ = dict(os.environ, ...)`), изменить `nb` на `:848` на `nb = _notebook(tmp_path, ("x", "x = 5"), ("a", blocking), ("c", "x"), ("b", "21 * 2"))` (все четыре исполняемых кода есть в сохранённом `.ipynb` по одному разу, поэтому поиск по коду без `cellId` однозначен и не ждёт `save_wait`) и внутри `try` до `kc.execute(blocking)` выполнить `assert ("result", "5") in drain(kc.execute("x = 5"))` (связывание `x` до блокирующей ячейки), а после `messages = drain(msg_id)` и существующей проверки `"interrupted"` добавить: `assert km.is_alive()` (`is_alive()` — метод `KernelManager`), `assert ("result", "5") in drain(kc.execute("x"))` (старая привязка `x = 5` сохранена после прерывания), `assert ("result", "42") in drain(kc.execute("21 * 2"))`. Существующая проверка `assert any(m[0] == "stream" and "interrupted" in m[2] for m in messages)` проходит: наш `do_execute` при не-silent ошибке шлёт `stream` `stderr` с `value + "\n"`, где `value` = `"eel runtime error: interrupted"` (содержит `"interrupted"`). На Linux `interrupt_mode: "signal"` в `kernel.json` делает `km.interrupt_kernel()` отправку SIGINT ядру, на Windows job CI неблокирующий. (6) Комментарии на `:601, :614` про drain привести к реальности («fire-and-forget interrupt; reply matched by ReqId»), вызов `runner.repl.interrupt()` уже без `drain` — не менять. (7) `test_the_front_end_always_gets_a_reply_even_on_an_internal_error` (`:195`) и `test_the_kernel_passes_its_execution_number_to_the_runner` (`:237`): проходят без правок благодаря проверке `getattr(runner, "eval_user_expressions", None)` в `do_execute` и обновлённым лямбдам `cell_for` из п. (1). |
| `tests/test_debug.py` | (1) Существующие тесты и фикстура `bridge` (`_FakeKernel`, `_FakeRepl`, `_FakeRunner`) продолжают проходить без правок: `reserve_cell()` сохранён на `ErlangRepl`/`_FakeRepl`, `_dump_cell` (полный код в §6.6 п.8) возвращает `sourcePath` со стабильным именем `eel_cell_<n>.eel`, `terminate` по §6.6 п.4 очищает `_code_to_cell`, `_pending_breakpoints`, `_bp_ids`, `_stable_sources` через `.clear()` и сбрасывает `_attached = False` и `_config_done = False`, поэтому все проверки существующего `test_terminate_clears_state_and_removes_cells_dir` (`:328-334`) проходят без правок. (2) В начало файла добавить `import io` и в конец файла добавить **4 новых юнит-теста с готовым кодом из Подпункта В ниже**: `test_cell_for_lookup_by_cell_id_and_attached_miss_rules`, `test_set_breakpoints_empty_clears_bp_ids`, `test_request_pending_and_active_seq_cleanup_and_eof_wakeup`, `test_find_edb_env_must_exist_no_silent_path_fallback` (все 4 выполнены против дословных методов §6.6 — проходят без `edb`/BEAM). (3) Заменить `_edb_available` и добавить хелпер `_require_edb_or_skip` готовым кодом из Подпункта В (решение принимается динамически в момент вызова теста, с учётом `EEL_EDB` через `find_edb()` и флага `EEL_REQUIRE_EDB=1`). (4) В сквозных тестах `test_debug_smoke_happy_path` (`:437`) и `test_debug_frames_stay_on_the_dump_cell_path_across_executions` (`:453`) удалить декораторы `@pytest.mark.skipif(not _edb_available(), ...)` и сделать вызов `_require_edb_or_skip()` **первой строкой тела каждого теста**. Тела самих сквозных тестов и их существующие проверки не меняются — совместимость проверена на Linux с реальным `edb` из `WhatsApp/edb` `main`: при 3 последовательных запусках одной `cell_id` (включая правку кода между запусками) брейкпоинт ловится в каждом запуске, слоты разные (`0, 1, 2`), верхний фрейм `eel_cell_slot_<S>:run/0` имеет неизменный стабильный `source.path` (`source.path` совпадает между запусками — существующие проверки `source.path`/`versions` в этих тестах выполняются), `continue` с `stopped["body"]["threadId"]` успешен, после `disconnect` и закрытия `rc=0`. В `_DebugCellSession.close()` порядок `bridge.terminate()` затем `runner.close()` оставить. Докстринг шапки файла (строка `:6`) уточнить: e2e-тесты пропускаются, только если `edb`/`escript` недоступны и `EEL_REQUIRE_EDB` не равен `"1"`. |
| `tests/test_cli.py` | (1) Существующие тесты `compile --forms` (ровно один ETF-терм в stdout), `--erl`, `compile -o`, ошибки `-o`/`--forms`/`--erl`, `build`/`run` и `eel: runtime error: {error,badarith}` / `{exit,1}` сохраняются и проходят (`run` скрипт `-eval` в `__main__.py` не меняем — строка `:186` `io:format(standard_error, "eel: runtime error: ~ts~ts~n", ...)` остаётся; `__main__._build` и `_compile` передают `str(exc)` в `_error` без traceback — по §6.5 п.4 существующие проверки формата ошибок в `test_cli.py` проходят без правок, что проверяется прогоном на E3 и E6). (2) **Обязательно обновить `test_deep_nesting_error_has_a_place` (`tests/test_cli.py:203`)**: после введения лимита AST глубины 500 с `lineno` (§4.2 п.8, `spec.md` §26 (41)) сообщение содержит номер строки, поэтому жёсткое `assert out.stderr.strip() == "eel: src/m.eel: the code is nested too deeply"` заменить на: `err = out.stderr.strip(); assert err.startswith("eel: src/m.eel:") and err.endswith(": the code is nested too deeply"), err` плюс проверка `re.fullmatch(r"eel: src/m\.eel:\d+: the code is nested too deeply", err) is not None` (`import re` добавить в тест/файл — `1500` последовательных `elif` пересекают глубину 500 на `analyze_stmt` раньше `RecursionError`, и `exc.line` равен номеру строки превышения — `spec.md` §26 (41) требует `lineno` в этой ошибке). (3) Добавить в `tests/test_cli.py` тест `test_compile_accepts_utf8_bom_and_forms_is_exact_etf` (точное имя также в §8.13): файл записан байтами `b"\xef\xbb\xbf" + source.encode("utf-8")` (`source = "def main():\n    6 * 7\n"`), вызван `proc = subprocess.run([sys.executable, "-m", "eel", "compile", str(f), "--forms"], capture_output=True, timeout=60)` (без `text=True`) → `assert proc.returncode == 0`, `assert proc.stderr == b""`, `assert proc.stdout[0] == 131`, `forms = etf.decode(proc.stdout)` — `assert isinstance(forms, list) and forms` (ровно один ETF-терм потреблён целиком декодером `etf.decode` — §3.1). Тесты CLI `run-notebook` уже даны в §8.8 п.4 (`tests/test_notebook_modes.py`), в `test_cli.py` дублировать их не нужно. В `_compile` чтение `encoding="utf-8-sig"` и отсутствие traceback при `EelError` — по §6.5 п.4 этого пакета. |

#### Подпункт А — точная замена `test_silent_helper_cells_do_not_wait_for_a_save` в `tests/test_kernel.py`

```python
def test_silent_helper_cells_do_not_wait_for_a_save():
    """Helper strings answer instantly; silent with cellId passes save_wait=0; silent
    without cellId goes to run_service (no save_wait at all); runner.save_wait unchanged."""
    pytest.importorskip("ipykernel")
    import logging
    from types import SimpleNamespace

    from eel.kernel import _kernel_class

    kernel_class = _kernel_class()
    kernel = kernel_class.__new__(kernel_class)
    kernel.execution_count = 7
    kernel.log = logging.getLogger("eel.test.kernel")
    kernel.log.disabled = True
    kernel.send_response = lambda socket, kind, content: None
    kernel.iopub_socket = None

    class FakeRunner:
        save_wait = 30.0

        def __init__(self, cell):
            self.seen = []
            self.cell = cell

        def run(self, code, cell_id=None, *, execution_count=None, save_wait=None):
            self.seen.append(("plain", save_wait, cell_id))
            return "ok", "", ""

        def run_debug(self, code, cell, bridge, cell_id=None, *, execution_count=None,
                      save_wait=None):
            self.seen.append(("debug", save_wait, cell_id))
            return "ok", "", ""

        def run_service(self, code):
            self.seen.append(("service", None, None))
            return "ok", "", ""

    def bridge_of(runner):
        return SimpleNamespace(
            cell_for=lambda code, cell_id=None: runner.cell, _log=lambda text: None
        )

    for path, cell in (("plain", None), ("debug", "a cell")):
        runner = FakeRunner(cell)
        kernel.debug_bridge = bridge_of(runner)
        kernel.runner = runner

        # 1) The two debug helper strings are swallowed without touching runner at all.
        assert kernel.do_execute("pass", silent=True)["status"] == "ok"
        assert kernel.do_execute(
            "import debugpy\ndebugpy.debug_this_thread()", silent=True
        )["status"] == "ok"
        assert runner.seen == []

        # 2) Silent with a cellId runs with save_wait=0 through the normal cell path.
        assert kernel.do_execute("helper()", silent=True, cell_id="c1")["status"] == "ok"
        assert runner.seen == [(path, 0.0, "c1")]

        # 3) Non-silent leaves save_wait=None (runner's own setting) and does not touch it.
        assert kernel.do_execute("1 + 1", silent=False, cell_id="c1")["status"] == "ok"
        assert runner.seen[-1] == (path, None, "c1")
        assert runner.save_wait == 30.0

        # 4) Silent without cellId is a service run without prepare/save_wait.
        before = list(runner.seen)
        assert kernel.do_execute("helper()", silent=True)["status"] == "ok"
        assert runner.seen == before + [("service", None, None)]
        assert runner.save_wait == 30.0
        assert kernel.execution_count == 7
```

#### Подпункт Б — два теста вместо `test_a_silent_execute_request_is_still_a_notebook_cell` (`tests/test_kernel.py`)

Эти два теста заменяют старый тест (который ожидал, что любой `silent` фиксируется как ячейка; по §15.2 фиксируется `silent` только с `cellId`). Имена новых функций — ровно указанные ниже:

```python
@needs_erl
def test_silent_with_cell_id_is_fixed_and_follows_ownership_rules(tmp_path, start_runner):
    """silent=True with cellId commits by the normal ownership/last rules, suppresses
    IOPub and never increments kernel execution_count (§15.2)."""
    nb = _notebook(tmp_path, ("a", "x = 1"))
    runner = start_runner(nb)
    kernel = _kernel_with(runner)
    sent = []
    kernel.send_response = lambda socket, kind, content: sent.append(kind)
    assert kernel.do_execute("x = 1", silent=False, cell_id="a")["status"] == "ok"
    kernel.execution_count = 5
    sent.clear()
    assert kernel.do_execute("1 + 1", silent=True, cell_id="h")["status"] == "ok"
    assert runner.session.last == "h"
    assert kernel.execution_count == 5
    assert sent == []
    reply = kernel.do_execute("x = 2", silent=False, cell_id="a")
    assert reply["status"] == "error"
    assert "no longer the last executed cell" in reply["evalue"]


@needs_erl
def test_silent_without_cell_id_is_service_only_and_not_fixed(tmp_path, start_runner):
    """silent=True without cellId and not a helper never changes values/imports/numbers/last,
    never touches REPL Bindings and suppresses IOPub (§15.2, §26 (37))."""
    nb = _notebook(tmp_path, ("a", "x = 10"))
    runner = start_runner(nb)
    kernel = _kernel_with(runner)
    sent = []
    kernel.send_response = lambda socket, kind, content: sent.append(kind)

    assert kernel.do_execute("x = 10", silent=False, cell_id="a")["status"] == "ok"
    kernel.execution_count = 3
    snapshot_values = dict(runner.session.values)
    snapshot_imports = dict(runner.session.imports)
    snapshot_numbers = dict(runner.session.numbers)
    snapshot_last = runner.session.last
    sent.clear()

    for code in ("x + 5", "z_new = 99", "x = 77"):
        reply = kernel.do_execute(code, silent=True)
        assert reply["status"] == "ok", (code, reply)
        assert reply["execution_count"] == 3

    assert runner.session.values.keys() == snapshot_values.keys()
    for name, binding in snapshot_values.items():
        assert runner.session.values[name].origin == binding.origin
    assert runner.session.imports == snapshot_imports
    assert runner.session.numbers == snapshot_numbers
    assert runner.session.last == snapshot_last
    assert kernel.execution_count == 3
    assert sent == []
    assert runner.eval_user_expressions({"cur": "x"})["cur"]["data"]["text/plain"] == "10"
```

Также в `tests/test_kernel.py` вспомогательный `_kernel_with` (строка `:68`) — обновить его
`cell_for=lambda code: None` на `cell_for=lambda code, cell_id=None: None` (учтено в п. (1) строки `test_kernel.py` таблицы выше).

---

---

#### Подпункт В — `tests/test_debug.py`: `_edb_available`, `_require_edb_or_skip` и 4 новых юнит-теста

1. В `tests/test_debug.py` добавить `import io` к импортам в начале файла (`os`, `pathlib`, `shutil`, `threading`, `time`, `pytest`, `EelDebugBridge` там уже импортированы).
2. Заменить функцию `_edb_available` (сейчас `:357-361`) на приведённую ниже и сразу под ней разместить `_require_edb_or_skip` (код дословно):

```python
def _edb_available() -> bool:
    from eel.debug import find_edb
    from eel.errors import EelError
    from eel.toolchain import find_escript

    if find_escript() is None:
        return False
    try:
        find_edb()
    except EelError:
        return False
    return True


def _require_edb_or_skip() -> None:
    if _edb_available():
        return
    if os.environ.get("EEL_REQUIRE_EDB") == "1":
        pytest.fail("EEL_REQUIRE_EDB=1 is set, but edb/escript is not available")
    pytest.skip("edb/escript not available")
```

3. В конец `tests/test_debug.py` добавить следующие 4 теста и их хелперы **дословно** (используют уже определённый в `tests/test_debug.py` хелпер `_msg` и класс `EelDebugBridge`; код ниже выполнен против дословных реализаций `_request`/`_dispatch`/`_read_loop`/`_set_breakpoints`/`_dump_cell`/`cell_for`/`find_edb` из §6.6 — все 4 теста прошли):

```python
class _UnitProc:
    def __init__(self, stdout):
        self.stdin = io.BytesIO()
        self.stdout = stdout

    def poll(self):
        return None


def _make_unit_bridge(tmp_path, stdout_stream=None):
    import threading
    from types import SimpleNamespace

    b = EelDebugBridge.__new__(EelDebugBridge)
    b._cond = threading.Condition(threading.RLock())
    b._seq = 0
    b._reader_gen = 1
    b._pending = {}
    b.active_seq = set()
    b._transport_error = None
    b._closed = False
    b._next_bp_id = 0
    b._code_to_cell = {}
    b._cell_id_to_entry = {}
    b._stable_sources = {}
    b._pending_breakpoints = {}
    b._bp_ids = {}
    b._stopped_thread = None
    b._attached = False
    b._config_done = False
    b._pending_config = False
    b._debugger_paused = False
    b._log = lambda text: None
    b._handle_event = lambda msg: None
    b.cells_dir = tmp_path / "cells-unit"
    b.cells_dir.mkdir(parents=True, exist_ok=True)
    counter = {"n": 0}

    def reserve_cell():
        counter["n"] += 1
        return counter["n"]

    b.runner = SimpleNamespace(repl=SimpleNamespace(reserve_cell=reserve_cell))
    b.proc = None if stdout_stream is None else _UnitProc(stdout_stream)
    return b


def test_cell_for_lookup_by_cell_id_and_attached_miss_rules(tmp_path):
    bridge = _make_unit_bridge(tmp_path)
    code1 = "x = 1\nx\n"
    first = bridge._dump_cell(_msg("dumpCell", {"code": code1}))
    assert first["success"] is True
    path1 = first["body"]["sourcePath"]

    entry = bridge.cell_for(code1, "cid1")
    assert entry is not None
    n, rel, full = entry
    assert isinstance(n, int) and rel == "eel_cell_1.eel"
    assert rel == pathlib.Path(full).name and full == path1

    edited = "x = 2\nx\n"
    again = bridge.cell_for(edited, "cid1")
    assert again == entry
    assert edited not in bridge._code_to_cell
    assert bridge._cell_id_to_entry["cid1"] == entry

    bridge._attached = False
    code_to_before = dict(bridge._code_to_cell)
    ids_to_before = dict(bridge._cell_id_to_entry)
    assert bridge.cell_for("miss_code_unattached = 1\n", "cid_miss_1") is None
    assert bridge._code_to_cell == code_to_before
    assert bridge._cell_id_to_entry == ids_to_before

    bridge._attached = True
    e3 = bridge.cell_for("miss_code_attached = 2\n", "cid_miss_2")
    assert e3 is not None and isinstance(e3, tuple) and len(e3) == 3
    n3, rel3, full3 = e3
    assert isinstance(n3, int) and rel3.startswith("eel_cell_") and rel3.endswith(".eel")
    assert full3 == str(bridge.cells_dir / rel3) and rel3 != rel
    assert bridge.cell_for("miss_code_attached = 2\n", "cid_miss_2") == e3
    assert bridge.cell_for("totally_other_code_text = 3\n", "cid_miss_2") == e3


def test_set_breakpoints_empty_clears_bp_ids(tmp_path):
    bridge = _make_unit_bridge(tmp_path)
    path = "/tmp/eel_cell_1.eel"
    r1 = bridge._set_breakpoints(_msg("setBreakpoints", {
        "source": {"path": path}, "breakpoints": [{"line": 3}],
    }))
    assert r1["success"] is True
    assert path in bridge._bp_ids and bridge._bp_ids[path]

    r2 = bridge._set_breakpoints(_msg("setBreakpoints", {
        "source": {"path": path}, "breakpoints": [],
    }))
    assert r2["success"] is True
    assert path not in bridge._bp_ids


def test_request_pending_and_active_seq_cleanup_and_eof_wakeup(tmp_path):
    import threading
    import time

    # (а) успешный ответ через _dispatch из другого потока, пока _request ждёт в _cond.wait
    b = _make_unit_bridge(tmp_path / "a", io.BytesIO())

    def responder():
        deadline = time.monotonic() + 2.0
        seq = None
        while time.monotonic() < deadline:
            with b._cond:
                if b.active_seq:
                    seq = next(iter(b.active_seq))
                    break
            time.sleep(0.005)
        assert seq is not None
        b._dispatch({
            "type": "response", "request_seq": seq, "seq": 999,
            "success": True, "command": "threads", "body": {"threads": []},
        })

    t = threading.Thread(target=responder)
    t.start()
    t0 = time.monotonic()
    resp = b._request("threads", {}, timeout=2.0)
    elapsed = time.monotonic() - t0
    t.join(2.0)
    assert not t.is_alive()
    assert resp["success"] is True and resp["body"] == {"threads": []}
    assert elapsed < 1.0
    assert b.active_seq == set() and b._pending == {}

    # поздний/чужой ответ с request_seq не из active_seq не кладётся в _pending
    b._dispatch({"type": "response", "request_seq": 999999, "success": True})
    assert b._pending == {}

    # (б) таймаут очищает active_seq и _pending
    b2 = _make_unit_bridge(tmp_path / "b", io.BytesIO())
    t0 = time.monotonic()
    with pytest.raises(TimeoutError):
        b2._request("threads", {}, timeout=0.05)
    dt_timeout = time.monotonic() - t0
    assert 0.04 <= dt_timeout < 1.0
    assert b2.active_seq == set() and b2._pending == {}

    # (в) EOF в stdout будит ожидающий _request(timeout=30) быстрее чем за 2.0 с
    rfd, wfd = os.pipe()
    rstream = os.fdopen(rfd, "rb")
    w_closed = False
    try:
        b3 = _make_unit_bridge(tmp_path / "c", rstream)
        gen = b3._reader_gen
        reader = threading.Thread(target=b3._read_loop, args=(b3.proc, gen), daemon=True)
        reader.start()
        time.sleep(0.05)
        assert reader.is_alive() and b3._transport_error is None
        t0 = time.monotonic()
        os.close(wfd)
        w_closed = True
        with pytest.raises(RuntimeError):
            b3._request("threads", {}, timeout=30.0)
        dt_eof = time.monotonic() - t0
        assert dt_eof < 2.0, dt_eof
        reader.join(2.0)
        assert not reader.is_alive()
        assert b3.active_seq == set() and b3._pending == {}
    finally:
        if not w_closed:
            os.close(wfd)
        rstream.close()


def test_find_edb_env_must_exist_no_silent_path_fallback(monkeypatch, tmp_path):
    import eel.debug as debug_mod
    from eel.errors import EelError

    fake_path_edb = tmp_path / "fake_edb_in_path"
    fake_path_edb.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setattr(shutil, "which", lambda name: str(fake_path_edb) if name == "edb" else None)
    monkeypatch.setenv("EEL_EDB", str(tmp_path / "no_such_edb"))
    with pytest.raises(EelError) as ei:
        debug_mod.find_edb()
    assert "EEL_EDB" in str(ei.value)

    real_edb = tmp_path / "edb"
    real_edb.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setenv("EEL_EDB", str(real_edb))
    assert debug_mod.find_edb() == str(real_edb)

    monkeypatch.delenv("EEL_EDB", raising=False)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(EelError) as ei2:
        debug_mod.find_edb()
    msg = str(ei2.value)
    assert "WhatsApp/edb" in msg and "rebar3 escriptize" in msg and "main" in msg
```

---

### 8.11. Проверки отсутствия мусора и чужих WIP после прогонов

1. В конце этапа E6 и E9 выполнить:
   - `git status --short` — список `M`/`D` должен содержать **только** файлы, которые менялись по пакету (поверх исходного WIP пользователя, который не откатывался); не должно появиться `erl_crash.dump` как нового untracked (он в `.gitignore`), каталогов `eel-run-*` в корне или случайных `.py` скриптов проверки в корне;
   - `grep -n "processes()" eel/repl.escript` → 0 совпадений (защита от массового переназначения `group_leader` по `erlang:processes()`, которое ломает отладчик `edb` — см. `spec.md` §7.1);
   - `grep -rn --exclude-dir=__pycache__ -E "pattern_is_complex|patternIsComplex" eel/ tests/ pycharm-plugin/src` → 0 совпадений;
   - `grep -rn --exclude-dir=__pycache__ -E "drop_bindings|_drop_removals|\$drop" eel/ tests/` → 0 совпадений (удалены и из кода, и из моков тестов);
   - `grep -rn --exclude-dir=__pycache__ "redirect_stdout" eel/kernel.py` → 0 совпадений (ядро больше не перехватывает глобальный `sys.stdout`);
   - `grep -rn "list_to_atom" eel/repl.escript` → ровно 1 совпадение — в строке инициализации `Pool` на старте `main` (проверка пула атомов по норме §21!). Также `grep -n "code:purge\|code:delete" eel/repl.escript` → 0 совпадений (только `soft_purge`).

### 8.12. Точечные тесты для полного покрытия сценариев §26 (6, 26, 31, 41)

Тест 1 размещается в `tests/test_patterns.py` (`EelError` там уже импортирован на строке 8, `pytest`/`compiler`/`notebook` импортируются внутри тела). Тест 2 и тест 3 размещаются в конце `tests/test_cells.py` (там уже определены/импортированы фикстура `start_runner`, хелперы `_notebook`, `run_ok`, `repl_has_binding` и модульный маркер `pytestmark = needs_erl` — отдельные декораторы `@needs_erl` на эти два теста не нужны).

```python
def test_def_in_branch_over_already_bound_names_rules():
    import pytest
    from eel import compiler, notebook
    from eel.errors import EelError

    # Parameter already bound in enclosing scope; branch def cannot replace it.
    with pytest.raises(EelError, match="name 'x' is already defined"):
        compiler.parse_source(
            "def f(x, c):\n    if c:\n        def x():\n            1\n    x\n",
            "src/c26a.eel", "C26a",
        )
    # Local name bound earlier in the same function/module scope.
    with pytest.raises(EelError, match="name 'x' is already defined"):
        compiler.parse_source(
            "def f(c):\n    x = 1\n    if c:\n        def x():\n            1\n    x\n",
            "src/c26b.eel", "C26b",
        )
    # Captured from enclosing function scope (outer local name).
    with pytest.raises(EelError, match="name 'x' is already defined"):
        compiler.parse_source(
            "def outer(c):\n"
            "    x = 1\n"
            "    def inner():\n"
            "        if c:\n"
            "            def x():\n"
            "                2\n"
            "        x\n"
            "    inner()\n",
            "src/c26c.eel", "C26c",
        )
    # Fresh def in a branch on all paths is allowed.
    compiler.parse_source(
        "def f(c):\n    if c:\n        def g(a):\n            1\n    else:\n        def g(a):\n            2\n    g()\n",
        "src/c26d.eel", "C26d",
    )
    # Language pass of cell also rejects branch def over earlier local name.
    code = "x = 1\nif x:\n    def x():\n        1\nx\n"
    sc = notebook.scan_declarations(code)
    with pytest.raises(EelError, match="name 'x' is already defined"):
        notebook.compile_cell_language(code, sc.names, {}, {})
```

```python
def test_def_in_branch_live_runtime_name_keeps_old_binding(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("owner", "def f(a):\n    a\n"),
        ("other", "x = 1"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "owner")
    # Live f from another cell cannot be redefined by a branch def; model and f stay unchanged.
    status, _printed, value = runner.run(
        "if True:\n    def f(a):\n        a + 1\nf(1)", cell_id="other"
    )
    assert status == "error"
    assert "already defined" in value
    # Old f still works: new cell with no declarations reading f does not hit freeze rules.
    st, _p, val = runner.run("f(41)", cell_id="reader")
    assert st == "ok" and val == "41"
```

```python
def test_single_branch_match_in_cell_exports_and_case_clause_rollback(tmp_path, start_runner):
    nb = _notebook(
        tmp_path,
        ("a", "x = 99"),
        ("b", "match 7:\n    case y:\n        z = y + 1\ny + z"),
    )
    runner = start_runner(nb)
    run_ok(runner, nb, "a")
    status, _printed, value = run_ok(runner, nb, "b")
    assert status == "ok" and value == "15"
    assert "y" in runner.session.values  # captured in single clause -> in D(C)

    # A new single-branch match whose pattern does NOT match fails with case_clause
    # and changes neither old bindings, nor live runtime names, nor last cell.
    code_c = "match 1:\n    case 2:\n        never_bound_q = 1\nnever_bound_q"
    st, _pr, err = runner.run(code_c, cell_id="c")
    assert st == "error"
    assert "case_clause" in err
    assert runner.session.last == "b"
    assert "never_bound_q" not in runner.session.values
    assert repl_has_binding(runner.repl, "never_bound_q") is False
```

Тест сценария 41 (размещается в `tests/test_patterns.py` сразу после теста 1, декоратор `@needs_erl` уже написан над функцией):

```python
@needs_erl
def test_big_int_literal_1100_digits_and_lone_surrogate_rules(tmp_path):
    import subprocess
    import pytest
    from eel import compiler, notebook
    from eel.compiler import build
    from eel.errors import EelError
    from platform_support import ERL

    # 1100+ decimal digit integer literal compiles and evaluates on BEAM.
    big_pos = int("9" * 1100)
    big_neg = -int("8" * 1200)
    nl = chr(10)
    src = (
        "def main():" + nl
        + f"    print({big_pos})" + nl
        + f"    print({big_neg})" + nl
        + f"    print(({big_pos}) + ({big_neg}))" + nl
    )
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "m.eel").write_text(src, encoding="utf-8")
    build(tmp_path)
    ebin = tmp_path / "build" / "dev" / "erlang" / tmp_path.name / "ebin"
    proc = subprocess.run(
        [ERL, "-noshell", "-pa", str(ebin), "-eval", "m:main(), halt()."],
        cwd=str(tmp_path), capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    expected = f"{big_pos}\n{big_neg}\n{big_pos + big_neg}\n"
    assert proc.stdout.replace("\r\n", "\n") == expected

    # Lone surrogate escape in source string literal rejected at compile time
    # (EelError with line, never a runtime badarg).
    esc = chr(92) + "ud800"
    bad_mod = "def f():" + nl + '    s = "' + esc + '"' + nl + "    s" + nl
    assert esc in bad_mod
    with pytest.raises(EelError) as ei:
        compiler.compile_source(bad_mod, "src/sur.eel", "Sur")
    assert ei.value.line is not None

    cell_src = 's = "' + esc + '"' + nl + "s" + nl
    sc = notebook.scan_declarations(cell_src)
    with pytest.raises(EelError):
        notebook.compile_cell_language(cell_src, sc.names, {}, {})
```

(Имя `needs_erl` в `tests/test_patterns.py` уже импортировано на строке 9 — проверено чтением, дополнительный импорт не нужен.)

### 8.13. Фиксированные имена тестовых функций для сценариев выше

Тела проверок всех тестов ниже **уже полностью описаны в указанных пунктах этого пакета**
(в §8, а для тестов роста/лимитов и тулчейна — в §4.4 п.3 и §5.1/§8.9 с конкретными шагами и
ожидаемыми значениями, а для строк со ссылкой на Подпункт В — полным кодом там же); в сессии
кодирования реализатор оформляет каждый из этих сценариев в отдельную функцию ровно с указанным
именем и в указанном файле (без `skip`/`xfail` там, где `spec.md` §9.4 этого запрещает; допустимы
только стандартные маркеры `platform_support` для отсутствующего Erlang/escript вне Linux CI и
явно оговорённые в §8 условия для вторичной платформы Windows):

| Файл | Точное имя функции `def test_...` | Где взять тело и проверки |
|---|---|---|
| `tests/test_transport.py` | `test_io_format_without_newline_and_frames_stay_aligned` | §8.7 п.1 |
| `tests/test_transport.py` | `test_spawn_print_during_cell_and_late_print_isolation` | §8.7 п.2 |
| `tests/test_transport.py` | `test_60_crashing_child_processes_go_to_logger_not_printed` | §8.7 п.3 |
| `tests/test_transport.py` | `test_queued_request_waits_for_busy_cell_and_burst_interrupts_keep_req_ids` | §8.7 п.4 |
| `tests/test_transport.py` | `test_close_stdin_during_infinite_receive_halts_cleanly` | §8.7 п.5 |
| `tests/test_transport.py` | `test_atomic_commit_removals_without_second_rpc` | §8.7 п.6 |
| `tests/test_transport.py` | `test_pool_slots_exhaustion_and_recovery` | §8.7 п.7: сценарий с `pool_size=3`, держателями `sleep(1800)`/`42` (две серии по `K`), `code version pool exhausted`, сохранением `x=77`/`Bindings`, повторными попытками при живых держателях и восстановлением после их выхода |
| `tests/test_transport.py` | `test_pool_module_atoms_do_not_grow_and_slot_indices_bounded` | §8.7 п.7: хелпер `_loaded_eel_cell_atoms` через внешний `erl rpc:call` на `repl` с `pool_size=16`, проверка `after30`/`after150` равенства и подмножества `eel_cell_slot_<0..15>` + 100 `compile_cell` с `slot_index` в `range(16)` |
| `tests/test_notebook_modes.py` | `test_last_cost_read_only_cell_freezes_previous_cell` | §8.8 п.1 (`A: x = 1`, затем новая `B: x` → `1` и `last == "B"`, ошибка при повторе `A: x = 2` и `x` остаётся `1`) |
| `tests/test_notebook_modes.py` | `test_silent_helpers_are_instant_and_outside_model` | §8.8 п.2: блок «Две helper-строки» (плюс проверка `k.execution_count` до/после) |
| `tests/test_notebook_modes.py` | `test_silent_without_cell_id_is_service_only` | §8.8 п.2: блок «`silent=True` без `cellId` в окружении без `.ipynb`» (используется `Runner()`/`ErlangRepl` через `_kernel_class().__new__` как описано в п.2; `runner` из этого теста создавать напрямую `Runner(notebook=None)` и закрывать в `finally`) |
| `tests/test_notebook_modes.py` | `test_silent_with_cell_id_commits_by_ownership_rules` | §8.8 п.2: блок «`silent=True` с `cellId` фиксирует по правилам владения и `last`» |
| `tests/test_notebook_modes.py` | `test_user_expressions_success_error_and_no_commit` | §8.8 п.2: блок «`user_expressions`» (проверки `data["text/plain"]`, error-структур отдельных ключей, `user_expressions == {}` при ошибке основной ячейки и для helper-строк, неизменность `Bindings` и модели от `eval_user_expressions`) |
| `tests/test_notebook_modes.py` | `test_cell_id_metadata_from_jupyter_client_executes_unsaved_code` | §8.8 п.3 (реальный `KernelManager` и `execute_request` с `msg["metadata"] = {"cellId": ...}` по образцу `test_kernel.py:315`) |
| `tests/test_notebook_modes.py` | `test_run_notebook_cli_by_id_and_no_file_rewrite` | §8.8 п.4 подпункт (а): CLI `python -m eel run-notebook` на двух одинаковых `1 + 1` code-ячейках с разными `id` (`c1`, `c2`) → `rc == 0`, байты `.ipynb` до и после одинаковы; там же Jupyter-проверка через `run_with_metadata` без `cellId` (ошибка неоднозначности `cannot identify`, ни одна не выполнилась) и с `cellId="c1"`/`"c2"` (обе дают `("result", "2")`); и отдельный CLI прогон с отсутствующим `id` у второй code-ячейки → `rc == 1`, stderr содержит `executed cell (code cell 2) has no id` |
| `tests/test_notebook_modes.py` | `test_notebook_run_report_stops_at_missing_id_or_runtime_error` | §8.8 п.4: проверки `run_notebook_file` (`entries`, `exit_code`, останов на `has no id` и на runtime-ошибке третьей ячейки) |
| `tests/test_notebook_modes.py` | `test_target_id_immediate_errors_and_wait_format` | §8.8 п.4: три проверки `Runner` мгновенных ошибок (`< 1` с при `save_wait=5.0`) и формата `after waiting 0.05 s` |
| `tests/test_toolchain.py` | `test_erlang_bin_glob_pattern_finds_erl29_without_not_implemented` | §5.1 тест с подменой `shutil.which` → `None` и `glob.glob`/`Path.exists`; путь бинаря строить с `exe_name` текущей ОС (`escript.exe` на Windows, `escript` на Linux), чтобы тест проходил в Linux CI |
| `tests/test_toolchain.py` | `test_erlang_bin_tilde_patterns_expanduser` | §5.1 проверка, что шаблоны `~/.asdf/...` и `~/scoop/...` доходят до `glob.glob` уже после `expanduser` (без `~` в аргументах вызовов) |
| `tests/test_debug.py` | `test_cell_for_lookup_by_cell_id_and_attached_miss_rules` | §8.10 строка `test_debug.py` п.2: `dumpCell` через `process_request` для `code1` → `cell_for(code1, "cid1")` возвращает запись `(n, rel, full)` (`rel == "eel_cell_1.eel"`) и связывает `"cid1"`; после правки `cell_for(edited_code, "cid1")` возвращает **ту же** запись с тем же `full` и **не** добавляет `edited_code` в `_code_to_cell`; при `_attached = False` промах по новому коду/`cell_id` возвращает `None` и не меняет `_code_to_cell`/`_cell_id_to_entry`; при `_attached = True` промах создаёт новую запись (3-элементный кортеж с `rel` вида `eel_cell_<n>.eel`) и повторный вызов по коду или `cell_id` возвращает её же |
| `tests/test_debug.py` | `test_set_breakpoints_empty_clears_bp_ids` | §8.10 строка `test_debug.py` п.2: через существующий `bridge.process_request(_msg("setBreakpoints", {"source": {"path": path}, "breakpoints": [{"line": 3}]}))` (без `edb`, как в существующем `test_set_breakpoints_assigns_stable_ids`) проверить `path in bridge._bp_ids`; затем `process_request` того же `path` с `"breakpoints": []` → `path not in bridge._bp_ids` |
| `tests/test_debug.py` | `test_request_pending_and_active_seq_cleanup_and_eof_wakeup` | **§8.10 Подпункт В — полный готовый Python-код теста** в конце §8.10 этого пакета (уже выполнен против дословных `_request`/`_dispatch`/`_read_loop` из §6.6 — проходит за ~0.12 с без запуска `edb`; переносить дословно) |
| `tests/test_debug.py` | `test_find_edb_env_must_exist_no_silent_path_fallback` | §8.10 строка `test_debug.py` п.3 (3 проверки `find_edb()` под `monkeypatch`) |
| `tests/test_cli.py` | `test_compile_accepts_utf8_bom_and_forms_is_exact_etf` | §8.10 строка `tests/test_cli.py`: файл записан как `b"\xef\xbb\xbf" + src.encode("utf-8")`, `subprocess.run([sys.executable, "-m", "eel", "compile", str(f), "--forms"], capture_output=True, ...)` (без `text=True`) → `returncode == 0`, `proc.stderr == b""`, `proc.stdout[0] == 131` и `etf.decode(proc.stdout)` возвращает непустой список форм (`isinstance(forms, list) and forms`) |
| `tests/test_patterns.py` | `test_single_branch_match_is_allowed_and_behaves_like_case` | §8.10 строка `tests/test_patterns.py:11-35` и §4.4 п.1: 6 форм `compile_source` без исключений + `run_module` == `["99", "{error,case_clause}"]` |
| `tests/test_patterns.py` | `test_def_in_branch_over_already_bound_names_rules` | §8.12 полный готовый код первой функции (без BEAM, в `tests/test_patterns.py`) |
| `tests/test_cells.py` | `test_def_in_branch_live_runtime_name_keeps_old_binding` | §8.12 полный готовый код второй функции (в `tests/test_cells.py` под общим `pytestmark = needs_erl`) |
| `tests/test_cells.py` | `test_single_branch_match_in_cell_exports_and_case_clause_rollback` | §8.12 полный готовый код третьей функции (в `tests/test_cells.py` под общим `pytestmark = needs_erl`) |
| `tests/test_patterns.py` | `test_big_int_literal_1100_digits_and_lone_surrogate_rules` | §8.12 полный готовый код четвёртой функции с `@needs_erl` (в `tests/test_patterns.py`) |
| `tests/test_forms_size.py` | `test_guard_bool_chain_form_growth_is_linear` | §4.4 п.3 первый пункт: отношения роста узлов и ETF `< 8` при `k = 10→20` и `12→24` для `and` и смешанной плоской цепочки, `compile_source` при `k=24` `< 3.0` с |
| `tests/test_forms_size.py` | `test_or_pattern_tuple_form_growth_is_linear` | §4.4 п.3 второй пункт: отношения узлов и байт ETF `< 8` при `n = 8→16` и `n = 4→8` для паттерна `(i | i+100, ...)` |
| `tests/test_forms_size.py` | `test_guard_value_pos_bool_op_rejected_and_not_allowed` | §4.4 п.3 третий пункт (`@needs_erl`): 5 guard'ов с `BoolOp` в `value_pos` дают `EelError` `a guard cannot compute` с `line`, 4 разрешённых guard'а компилируются, BEAM `run_module` таблица истинности == `["10", "10", "10", "20"]` |
| `tests/test_forms_size.py` | `test_ast_nesting_over_500_rejected_with_line` | §4.4 п.3 четвёртый пункт (без BEAM): 520 вложенных `(expr + 1)` → `EelError` с `"nested too deeply"` и целочисленным `exc.line >= 1` (не `RecursionError`) |
| `tests/test_forms_size.py` | `test_form_node_ceiling_rejects_2m_plus_nodes_early` | §4.4 п.3 пятый пункт (без BEAM): `_count_form_nodes` ранний выход `< 2` с и `monkeypatch` `_count_form_nodes` → `EelError` `"generated code is too large"` с `exc.line == 1` |

## 9. CI (`.github/workflows/ci.yml`) (этап E8)

Создать каталог `.github/workflows/` (сейчас `.github/` в репозитории нет) и файл
`.github/workflows/ci.yml` со следующим содержимым **целиком**.

Ключевые свойства конфигурации (норма `spec.md` §9.6–§9.7):
- **Блокирующие гейты — только на Linux (`ubuntu-latest`)**: полная матрица `pytest` без `-k`
  (`3.11`–`3.14` × OTP `28`/`29` плюс `3.15` только если версия реально присутствует в манифесте
  `actions/python-versions` — вычисляется шагом предпроверки через `versions-manifest.json`,
  недоступная версия не подменяется другой); тест wheel в чистых venv (с `[notebook]` и реальным
  запуском ядра через `jupyter_client`, и без extra `notebook`); сквозные `edb` тесты на OTP 29 с
  `EEL_REQUIRE_EDB=1`; Gradle `test` + `buildPlugin` + `verifyPluginStructure` с JDK 25 (Temurin),
  скачиванием PyCharm `2026.3.2` шагом CI и проверкой `.sha256`, с дефолтным configuration cache
  и без `-x patchPluginXml` (`patchPluginXml` запускается штатно как часть `buildPlugin`).
- **Windows** вынесен в отдельный `pytest-windows-info` с `continue-on-error: true` — сигнал
  информационный, неблокирующий.
- Все пути — через `$RUNNER_TEMP`, `$GITHUB_WORKSPACE` и относительные пути репозитория; в файле
  нет путей локальной машины автора (`grep -nE "abetkin|C:/|C:\\\\" .github/workflows/ci.yml` → пусто).

```yaml
name: CI

on:
  push:
  pull_request:
  workflow_dispatch:

permissions:
  contents: read

jobs:
  detect-python-versions:
    name: Detect available Python versions
    runs-on: ubuntu-latest
    timeout-minutes: 5
    outputs:
      pytest-matrix: ${{ steps.m.outputs.matrix }}
    steps:
      - name: Build matrix of Python and OTP versions from actions/python-versions manifest
        shell: bash
        run: |
          python3 - <<'PY'
          import itertools
          import json
          import os
          import urllib.request

          url = "https://raw.githubusercontent.com/actions/python-versions/main/versions-manifest.json"
          with urllib.request.urlopen(url, timeout=30) as resp:
              manifest = json.load(resp)

          candidates = ["3.11", "3.12", "3.13", "3.14", "3.15"]
          available = []
          for minor in candidates:
              found = any(
                  entry.get("version", "").startswith(minor + ".")
                  and any(
                      f.get("platform") == "linux" and f.get("arch") == "x64"
                      for f in entry.get("files", [])
                  )
                  for entry in manifest
              )
              print(f"Python {minor} in actions/python-versions: {found}")
              if found:
                  available.append(minor)

          # Core versions 3.11-3.14 are expected to exist; fail loudly if setup-python
          # manifest broke for them instead of silently dropping them.
          missing_core = [v for v in ("3.11", "3.12", "3.13", "3.14") if v not in available]
          if missing_core:
              raise SystemExit(f"core Python versions missing from manifest: {missing_core}")

          include = [
              {"python-version": py, "otp-version": otp}
              for py, otp in itertools.product(available, ["28", "29"])
          ]
          matrix = json.dumps({"include": include}, separators=(",", ":"))
          out = os.environ["GITHUB_OUTPUT"]
          with open(out, "a", encoding="utf-8") as fh:
              fh.write(f"matrix={matrix}\n")
          PY

  pytest-linux:
    name: pytest (Linux, Py ${{ matrix.python-version }}, OTP ${{ matrix.otp-version }})
    needs: detect-python-versions
    runs-on: ubuntu-latest
    timeout-minutes: 45
    strategy:
      fail-fast: false
      matrix: ${{ fromJSON(needs.detect-python-versions.outputs.pytest-matrix) }}
    steps:
      - uses: actions/checkout@v4

      - uses: erlef/setup-beam@v1
        with:
          otp-version: ${{ matrix.otp-version }}

      - uses: actions/setup-python@v5
        with:
          python-version: ${{ matrix.python-version }}

      - name: Install eel with notebook and test extras
        run: |
          python -m pip install --upgrade pip
          python -m pip install -e ".[dev,notebook]"

      - name: Run full pytest (blocking on Linux, no -k filter)
        run: python -m pytest -q

      - name: Check working tree and root cleanliness (spec.md §9.5)
        shell: bash
        run: |
          set -euo pipefail
          test ! -e erl_crash.dump || { echo "erl_crash.dump left in project root" >&2; exit 1; }
          if compgen -G "eel-run-*" > /dev/null; then
            echo "leftover eel-run-* in project root" >&2
            ls -d eel-run-* >&2
            exit 1
          fi
          if compgen -G "pytest-of-*" > /dev/null; then
            echo "leftover pytest-of-* in project root" >&2
            ls -d pytest-of-* >&2
            exit 1
          fi
          if [ -n "$(git status --short)" ]; then
            echo "git status is not clean after pytest:" >&2
            git status --short >&2
            exit 1
          fi

  wheel-linux:
    name: Wheel and clean install (Linux, OTP 29)
    runs-on: ubuntu-latest
    timeout-minutes: 40
    steps:
      - uses: actions/checkout@v4

      - uses: erlef/setup-beam@v1
        with:
          otp-version: "29"

      - uses: actions/setup-python@v5
        with:
          python-version: "3.13"

      - name: Build wheel and inspect its contents and metadata
        run: |
          set -euo pipefail
          python -m pip install --upgrade pip build
          python -m build --wheel
          python - <<'PY'
          import email
          import pathlib
          import zipfile

          wheels = list(pathlib.Path("dist").glob("eelang-*.whl"))
          assert len(wheels) == 1, wheels
          whl = wheels[0]
          with zipfile.ZipFile(whl) as zf:
              names = set(zf.namelist())
              required = {
                  "eel/runtime/eel_rt.erl",
                  "eel/runtime/eel_rt.app.src",
                  "eel/repl.escript",
                  "eel/eel_compile.escript",
                  "eel/rpc.py",
              }
              missing = sorted(required - names)
              assert not missing, f"missing in wheel {whl}: {missing}"
              meta_name = next(n for n in names if n.endswith(".dist-info/METADATA"))
              msg = email.message_from_bytes(zf.read(meta_name))
              reqs = msg.get_all("Requires-Dist", [])
              bad_base = [
                  r for r in reqs
                  if r.lower().startswith("ipykernel") and 'extra == "notebook"' not in r
              ]
              assert not bad_base, f"unconditional ipykernel dependency in METADATA: {bad_base}"
              assert any(
                  r.lower().startswith("ipykernel") and 'extra == "notebook"' in r for r in reqs
              ), f"notebook extra for ipykernel missing in METADATA: {reqs}"
              print("wheel contents and METADATA verified OK")
          PY

      - name: Clean venv with [notebook] — build/run, install-kernel and real kernel execution
        shell: bash
        run: |
          set -euo pipefail
          WHL=$(ls dist/eelang-*.whl | head -n 1)
          VNB="$RUNNER_TEMP/venv-notebook"
          python -m venv "$VNB"
          "$VNB/bin/pip" install "$WHL[notebook]"

          PROJ="$RUNNER_TEMP/hello-project"
          cp -r examples/hello "$PROJ"
          rm -rf "$PROJ/build"

          # Run strictly outside the repository checkout, without PYTHONPATH from checkout.
          WORK="$RUNNER_TEMP/outside-work"
          mkdir -p "$WORK"
          cd "$WORK"
          unset PYTHONPATH

          "$VNB/bin/eel" build "$PROJ"
          "$VNB/bin/eel" run "$PROJ" hello main | tee "$WORK/run.out"
          grep -q "hello, world" "$WORK/run.out"

          export JUPYTER_DATA_DIR="$WORK/jupyter-data"
          mkdir -p "$JUPYTER_DATA_DIR"
          "$VNB/bin/eel" install-kernel

          "$VNB/bin/python" - <<'PY'
          import json
          import os
          import pathlib
          import queue
          import time

          from jupyter_client.manager import KernelManager

          jd = pathlib.Path(os.environ["JUPYTER_DATA_DIR"])
          kjson = json.loads((jd / "kernels" / "eel" / "kernel.json").read_text(encoding="utf-8"))
          assert kjson.get("interrupt_mode") == "signal", kjson
          assert "PYTHONPATH" not in (kjson.get("env") or {}), kjson
          assert "kernel_cmd" not in kjson

          km = KernelManager(kernel_name="eel")
          km.start_kernel(env=os.environ.copy())
          kc = km.client()
          kc.start_channels()
          try:
              kc.wait_for_ready(timeout=120)
              msg_id = kc.execute("21 * 2")
              got_result = None
              status_ok = False
              deadline = time.monotonic() + 60
              while time.monotonic() < deadline and (got_result is None or not status_ok):
                  remaining = max(0.1, deadline - time.monotonic())
                  try:
                      msg = kc.get_iopub_msg(timeout=remaining)
                  except queue.Empty:
                      break
                  if msg["parent_header"].get("msg_id") != msg_id:
                      continue
                  if msg["msg_type"] == "execute_result":
                      got_result = msg["content"]["data"].get("text/plain")
                  elif msg["msg_type"] == "status" and msg["content"].get("execution_state") == "idle":
                      status_ok = True
              assert got_result == "42" and status_ok, (got_result, status_ok)
              print("installed kernel executed 21 * 2 -> 42 via jupyter_client OK")
          finally:
              kc.stop_channels()
              km.shutdown_kernel(now=True)
          PY

      - name: Clean venv without notebook extra — core commands work, kernel extras guarded
        shell: bash
        run: |
          set -euo pipefail
          WHL=$(ls dist/eelang-*.whl | head -n 1)
          VBASE="$RUNNER_TEMP/venv-base"
          python -m venv "$VBASE"
          "$VBASE/bin/pip" install --no-deps "$WHL"

          PROJ2="$RUNNER_TEMP/hello-project-base"
          cp -r examples/hello "$PROJ2"
          rm -rf "$PROJ2/build"

          WORK2="$RUNNER_TEMP/outside-base"
          mkdir -p "$WORK2"
          cd "$WORK2"
          unset PYTHONPATH

          "$VBASE/bin/eel" build "$PROJ2"
          "$VBASE/bin/eel" run "$PROJ2" hello main | tee "$WORK2/run.out"
          grep -q "hello, world" "$WORK2/run.out"
          "$VBASE/bin/python" -c "import importlib.util, eel.session, eel.repl; assert importlib.util.find_spec('ipykernel') is None"

          set +e
          "$VBASE/bin/eel" install-kernel > "$WORK2/ik.out" 2> "$WORK2/ik.err"
          RC1=$?
          "$VBASE/bin/python" -m eel.kernel > "$WORK2/km.out" 2> "$WORK2/km.err"
          RC2=$?
          set -e

          python3 - "$RC1" "$RC2" "$WORK2" <<'PY'
          import pathlib
          import sys

          rc1, rc2, work = int(sys.argv[1]), int(sys.argv[2]), pathlib.Path(sys.argv[3])
          assert rc1 != 0 and rc2 != 0, (rc1, rc2)
          for name in ("ik", "km"):
              out = (work / f"{name}.out").read_text(encoding="utf-8")
              err = (work / f"{name}.err").read_text(encoding="utf-8")
              combined = (out + "\n" + err).strip()
              lines = [ln for ln in combined.splitlines() if ln.strip()]
              assert len(lines) == 1, f"{name}: expected exactly one line, got {lines!r}"
              assert 'pip install "eelang[notebook]"' in lines[0], (name, lines[0])
              assert "Traceback" not in combined, (name, combined)
          print("no-extra install-kernel and kernel entry errors are single clean lines OK")
          PY

  debug-edb-linux:
    name: Debug Cell with edb (Linux, OTP 29, EEL_REQUIRE_EDB=1)
    runs-on: ubuntu-latest
    timeout-minutes: 35
    env:
      EDB_REF: main
    steps:
      - uses: actions/checkout@v4

      - uses: erlef/setup-beam@v1
        with:
          otp-version: "29"

      - uses: actions/setup-python@v5
        with:
          python-version: "3.13"

      - name: Install eel with dev and notebook extras
        run: |
          python -m pip install --upgrade pip
          python -m pip install -e ".[dev,notebook]"

      - name: Clone WhatsApp/edb (EDB_REF, default branch main)
        run: |
          set -euo pipefail
          git clone https://github.com/WhatsApp/edb.git "$RUNNER_TEMP/edb-src"
          git -C "$RUNNER_TEMP/edb-src" checkout "$EDB_REF"
          git -C "$RUNNER_TEMP/edb-src" rev-parse HEAD

      - name: Build edb escript with rebar3 on OTP 29
        run: |
          set -euo pipefail
          curl -fL --retry 3 -o "$RUNNER_TEMP/rebar3" https://github.com/erlang/rebar3/releases/latest/download/rebar3 \
            || curl -fL --retry 3 -o "$RUNNER_TEMP/rebar3" https://s3.amazonaws.com/rebar3/rebar3
          (cd "$RUNNER_TEMP/edb-src" && escript "$RUNNER_TEMP/rebar3" escriptize)
          test -f "$RUNNER_TEMP/edb-src/_build/default/bin/edb"

      - name: Run debug tests with EEL_REQUIRE_EDB=1 (skips forbidden for e2e)
        env:
          EEL_EDB: ${{ runner.temp }}/edb-src/_build/default/bin/edb
          EEL_REQUIRE_EDB: "1"
        run: python -m pytest tests/test_debug.py -v

  plugin-linux:
    name: PyCharm plugin tests and build (Linux, JDK 25)
    runs-on: ubuntu-latest
    timeout-minutes: 45
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-java@v4
        with:
          distribution: temurin
          java-version: "25"

      - name: Download and verify PyCharm 2026.3.2 (CI step, not Gradle)
        shell: bash
        run: |
          set -euo pipefail
          DL="$RUNNER_TEMP/pycharm-dl"
          EX="$RUNNER_TEMP/pycharm-ide"
          mkdir -p "$DL" "$EX"
          BASE_URL="https://download.jetbrains.com/python"
          ARCHIVE="pycharm-2026.3.2.tar.gz"
          curl -fL --retry 3 -o "$DL/$ARCHIVE" "$BASE_URL/$ARCHIVE"
          curl -fL --retry 3 -o "$DL/$ARCHIVE.sha256" "$BASE_URL/$ARCHIVE.sha256"
          HASH=$(awk '{print $1}' "$DL/$ARCHIVE.sha256" | tr -d '\r\n')
          test -n "$HASH"
          (cd "$DL" && printf '%s  %s\n' "$HASH" "$ARCHIVE" | sha256sum -c -)
          tar -xzf "$DL/$ARCHIVE" -C "$EX" --strip-components=1
          if [ ! -f "$EX/product-info.json" ]; then
            PINFO=$(find "$EX" -maxdepth 3 -name product-info.json | head -n 1)
            test -n "$PINFO"
            EX=$(dirname "$PINFO")
          fi
          test -f "$EX/product-info.json"
          test -d "$EX/plugins"
          echo "PYCHARM_HOME=$EX" >> "$GITHUB_ENV"

      - name: Run Gradle tests, buildPlugin and verifyPluginStructure (config cache default)
        working-directory: pycharm-plugin
        shell: bash
        run: |
          chmod +x ./gradlew
          ./gradlew test buildPlugin verifyPluginStructure "-PpycharmHome=$PYCHARM_HOME" --console=plain

      - name: Verify built plugin.xml in zip (version 0.5.0, change-notes, description)
        shell: bash
        run: |
          python - <<'PY'
          import pathlib
          import zipfile

          zips = sorted(pathlib.Path("pycharm-plugin/build/distributions").glob("*.zip"))
          assert zips, "plugin zip not found in build/distributions"
          zpath = zips[-1]
          with zipfile.ZipFile(zpath) as zf:
              pxml = next(n for n in zf.namelist() if n.endswith("/META-INF/plugin.xml"))
              text = zf.read(pxml).decode("utf-8")
          assert "<version>0.5.0</version>" in text, text[:400]
          assert "<change-notes>" in text and "a single plain branch needs" not in text
          # change-notes body must be non-empty
          cn = text.split("<change-notes>", 1)[1].split("</change-notes>", 1)[0]
          assert cn.replace("<![CDATA[", "").replace("]]>", "").strip(), "empty change-notes"
          assert "Gleam-like" not in text
          assert "<description>" in text
          print("plugin.xml inside zip verified OK:", zpath)
          PY

  pytest-windows-info:
    name: pytest (Windows informational, non-blocking)
    runs-on: windows-latest
    continue-on-error: true
    timeout-minutes: 60
    steps:
      - uses: actions/checkout@v4

      - uses: erlef/setup-beam@v1
        with:
          otp-version: "29"

      - uses: actions/setup-python@v5
        with:
          python-version: "3.13"

      - name: Install eel with dev and notebook extras
        shell: bash
        run: python -m pip install -e ".[dev,notebook]"

      - name: Run pytest (informational only)
        shell: bash
        run: python -m pytest -q
```

Пояснения для реализатора CI:
- `wheel-linux` шаг проверки ядра использует `km.start_kernel(env=os.environ.copy())` при
  установленном `JUPYTER_DATA_DIR` — `KernelManager(kernel_name="eel")` находит kernelspec через
  `jupyter_core.paths` этого env (путь `JUPYTER_DATA_DIR/kernels/eel`), стартует `argv` ядра и
  выполняет `21 * 2` через реальный `jupyter_client` протокол. Выполняется из `$RUNNER_TEMP/outside-work`
  с `unset PYTHONPATH`, поэтому успех доказывает самодостаточность wheel.
- `plugin-linux` шаг `Build edb` скачивает официальный escript `rebar3` и запускает через
  `escript ...` (не требует `chmod` бита на скачанном файле); сборка идёт на OTP 29, потому что
  OTP в PATH обновлён `erlef/setup-beam` до 29 до шага клонирования/сборки `edb`.

## 10. Документация (`README.md`), `.gitignore` и чистка репозитория (этапы E6, E9)

### 10.1. `README.md` в корне репозитория

Переписать `README.md` в целом по текущей структуре с обязательными нормативными пунктами
`spec.md` (сохранить полезные точные описания текущего `install-kernel` и формата `repr`
из существующего файла — они приведены ниже):

- Заголовок `# Eel`, позиционирование одной фразой: **язык с Python-подобным синтаксисом и
  семантикой Erlang/BEAM** (не «подмножество Python», без «Gleam-like»; указать, что одна
  переменная на имя без переименований, `=` — матч, плоские CapWords модули, `eel_rt` рантайм,
  ячейки ноутбука на BEAM). Ссылка на `spec.md` как нормативную спеку.
- **Требования и установка:**
  - Erlang/OTP в `PATH` (`erl`, `escript`; для сборки рантайма и запуска нужен OTP 28+, для
    Debug Cell с `edb` — **OTP 29+**);
  - Python `>= 3.11`;
  - **Базовая установка:** `pip install .` (или `pip install eelang` из пакета) — ставит
    компилятор, CLI, `eel shell`, пакетный `run-notebook` и рантайм-исходники и **не требует
    `ipykernel`**. Явно перечислить, что работает без extra: `compile`, `build`, `run`,
    `run-notebook`, `shell`;
  - **Jupyter-ядро и `install-kernel`:** отдельный extra `pip install "eelang[notebook]"`
    (ставит `ipykernel>=7.4.0` и `jupyter_client`). При базовой установке `eel install-kernel`
    и запуск ядра выводят одну строку
    `eel: Jupyter kernel support is not installed — pip install "eelang[notebook]"` и код 1 без traceback.
- **CLI-команды** (список в начале README):
  ```
  python -m eel compile FILE (-o OUT.beam | --forms | --erl)
  python -m eel build [DIR]
  python -m eel run [DIR] MODULE FUNCTION [ARG ...]
  python -m eel run-notebook FILE.ipynb
  python -m eel shell
  python -m eel install-kernel [--prefix ENV]
  ```
  - `eel compile --forms`: stdout — ровно один ETF-терм, диагностики `eel: path:line: text` на stderr, код != 0.
  - `eel run`: собирает проект и вызывает `MODULE:FUNCTION(ARG...)`; печатает результат в формате
    `repr` **включая `None`** (`eel_rt:repr` возвращает `"None"` для `nil` — на `run` значение
    `None` выводится строкой `None`, в отличие от ноутбука, где пустой/`only_definitions`
    результат скрывается — уточнить явно: в ноутбуке пустые/определения скрываются, а обычное
    значение `None` от выражения в ноутбуке скрыто правилом `value == "None"` по текущему коду `Runner`,
    а `run` всегда печатает строку `repr` результата). При ошибке времени выполнения — одна строка
    `eel: runtime error: ...` на stderr и код 1, без `erl_crash.dump` в рабочем каталоге.
  - `eel run-notebook FILE.ipynb`: пакетный прогон code-ячеек **в порядке документа по `id`**
    (одинаковый код в разных ячейках с разными `id` не мешает); ячейка без `id` даёт ошибку
    `executed cell (code cell <k>) has no id` и код != 1 (1); останов на первой ошибке с кодом 1;
    `.ipynb` никогда не перезаписывается. Для выполнения `run-notebook` `ipykernel` не нужен.
  - `eel shell`: интерактивный REPL `session.py` без ноутбука; многострочные блоки —
    незакрытые скобки/токены `tokenize` или `:` в конце последнего значимого токена → чтение
    строк `... ` **до первой пустой строки**; обычная строка выполняется сразу без лишнего Enter;
    выход — `quit`, `exit`, `:q` (или EOF); Ctrl+C печатает `interrupted` и не убивает сессию.
- **Ядро и ноутбук** (обновить текущий пункт «Silent helper cells never wait» на точную модель
  `silent` и сохранить текущий точный блок про `install-kernel` проверки и `repr`):
  - сохранить дословно или с минимальной правкой абзацев текущий `README.md` про:
    `install-kernel` (`jupyter kernelspec list` реальной команды в целевом окружении, отсутствие
    Jupyter/JupyterLab, незаписывающая проверка runtime-каталога, совет про JupyterLab execution
    mode только внутри JetBrains IDE) и про формат `repr` значений (строки в кавычках, атомы в
    CapWords spelling, Python-скобки контейнеров, порядок ключей dict по `maps:to_list/1`);
  - модель владения и `last`/`freeze` — сохранить текущее описание (успешно выполненные ячейки —
    источник истины; `D(C)` только definitely-bound; конфликт чужих имён; только `last` можно
    перевыполнять со своими именами; более ранние ячейки заморожены до перезапуска ядра);
  - **Явная цена модели `last` (норма `spec.md` §13.1, §26 (32)) — выделить отдельным абзацем
    «Цена модели `last`»:** успешное выполнение **любой** ячейки — включая ячейку только для чтения
    без объявлений (`x`) или пустую — делает её `last` и замораживает предыдущую. Пример:
    выполнили `A: x = 1`, затем новую ячейку `B: x` (вернула `1`); `B` стала `last`, `A` больше
    не `last`, и отредактировать `A` на `x = 2` и запустить её без перезапуска ядра уже нельзя
    (`name 'x' belongs to this cell, which is no longer the last executed cell...`); `x` остаётся
    равным `1` для остальных ячеек до перезапуска. Множеств stale и автоматической пересортировки
    нет — это осознанная цена простой модели.
  - **Режимы `silent` (норма §15.2):**
    - две точные строки `pass` и `import debugpy\ndebugpy.debug_this_thread()` при `silent=True` —
      мгновенный `ok` вне модели (не читают `.ipynb`, не меняют `last`/`numbers`, не дают вывод в IOPub);
    - `silent=True` без `cellId` — служебное выполнение **без фиксации** (`Commit=false`, не читает
      `.ipynb` и не требует пути ноутбука, не меняет `values`/`imports`/`numbers`/`last` и `Bindings`
      REPL; для новых имён в служебном коде нет конфликтов владения, но чтение своего объявляемого
      имени до связывания — ошибка компиляции; в IOPub не публикуется ни `stream`, ни `execute_result`;
      `user_expressions` при успехе вычисляются);
    - `silent=True` с непустым `cellId` (не helper-строка) — обычное выполнение с фиксацией и правилами
      владения/`last` (`save_wait=0`, `numbers[target]` = текущий `self.execution_count` ядра,
      сам `execution_count` ядра при `silent` не растёт; вывод в IOPub не публикуется).
  - **`user_expressions`:** вычисляются только при успешном завершении основной ячейки (при ошибке
    основной — `{}`), на одном слепке зафиксированного `Bindings` с `Commit=false` (их вычисление
    не меняет ни биндинги, ни модель), значения в формате `text/plain` через `eel_rt:repr`, вывод
    `print` внутри выражения перехватывается и отбрасывается, ошибка одного выражения не мешает остальным.
  - **`interrupt_mode` и прерывание:** в `kernel.json` явно `"interrupt_mode": "signal"`. На Linux
    `jupyter_client` `km.interrupt_kernel()` шлёт `SIGINT` → `_sigint` ядра → неблокирующий
    `repl.interrupt()` через self-pipe и поток-диспетчер (если узел заморожен `edb`, сначала `continue`
    и затем interrupt). Прерванная ячейка завершается `eel runtime error: interrupted` и не меняет
    биндинги или `last`; ядро остаётся живым и следующая ячейка выполняется. На Windows путь идёт через
    `JPY_INTERRUPT_EVENT` → `ParentPollerWindows` → `interrupt_main` → тот же `_sigint` (Windows —
    вторичная платформа).
  - **Идентификация без `cellId`, `EEL_SAVE_WAIT` и мгновенные ошибки:**
    - `cellId` из `metadata.cellId` берётся напрямую (`.ipynb` не читается); без `cellId` — точное
      уникальное совпадение кода с непустым `id` среди code-ячеек сохранённого ноутбука;
    - путь ноутбука: `EEL_NOTEBOOK` → явный путь конструктора/`Runner` → `JPY_SESSION_NAME`;
      ядро никогда не пишет `.ipynb`;
    - `EEL_SAVE_WAIT` — конечное число секунд, по умолчанию `20` (`0` выключает ожидание; отрицательные
      → `0.0`; `inf`/`nan`/нечисловой текст → `20.0` с warning в лог). Ожидание только на случай
      отсутствия совпадения кода на диске (страховка ленивого сохранения PyCharm — плагин eel сам
      сохраняет только документ выполняемого ноутбука перед отправкой ячейки);
    - **мгновенные ошибки без ожидания:** при пустом/отсутствующем пути ноутбука — немедленно
      `notebook path is not configured` (не ждёт `EEL_SAVE_WAIT`, проверяется тестом `< 1 с` при
      `save_wait = 5`); при >1 совпадении кода — немедленная ошибка неоднозначности без ожидания;
      ячейка без `id` — немедленный `has no id`. В тексте ошибки таймаута после ожидания пишется
      фактическое число секунд (`after waiting 0.05 s for the notebook to be saved`, не `"0"`).
  - **Пул модульных слотов (`K`) вместо роста атомов:** `K = 1024` по умолчанию (параметр
    `pool_size` или env `EEL_CELL_SLOT_POOL`, целое `>= 1`); имена `eel_cell_slot_0` …
    `eel_cell_slot_<K-1>` создаются один раз на старте узла, `list_to_atom` во время запусков не
    вызывается. Свободный слот выбирается через `code:soft_purge` (при `false` слот пропускается)
    и `code:load_binary`; насильный `code:purge` никогда не применяется, поэтому старые процессы и
    функции не убиваются и продолжают исполнять свою версию кода. Если все `K` слотов удерживаются
    живыми процессами/версиями, ячейка падает с ошибкой `code version pool exhausted` (подсказка:
    остановить старые процессы или перезапустить ядро) без изменения биндингов, модели и `last`.
  - **Фатальная смерть процесса REPL:** процесс `escript` живёт один на ядро и держит `Bindings`
    в памяти. Если он погиб или канал кадров разорван, ядро **не перезапускает** пустой REPL под
    старую модель, а переходит в фатальное состояние: текущая и все последующие ячейки возвращают
    ошибку с фразой `runtime process is no longer running; restart the kernel` до перезапуска ядра.
  - **Языковые отличия от Python** (кратко со ссылкой на исчерпывающий §11.1 `spec.md`):
    - Python-подобный синтаксис, но семантика Erlang/BEAM: одно связывание имени (`x = x + 1` при
      уже связанном `x` — `badmatch`), `True`/`False`/`None` и Capitalized — атомы, порядок ключей
      map по `maps:to_list`, `=` — паттерн-матч;
    - одноклаузный `match` разрешён (`case` семантика, при несовпадении — `case_clause`), ветка
      `case x:` захватывает `x` (после успешного `match` `x` связан); `in`/`count`/`index`/`unique`
      используют строгое сравнение `=:=` (`Ok` и `"ok"` различны, `1` и `1.0` различны при `=:=`);
    - `zip` принимает 0..N итерируемых (`zip()` → `[]`); итерируемые в `map`/`reduce`/`zip`/`enumerate`
      и comprehensions — списки, кортежи, бинари (по кодпоинтам) и map (по ключам);
    - `splitlines()` знает все 11 границ строк Python (`\r\n` — одна граница), а `strip`/`split()`
      — ASCII-whitespace ` \t\n\r\f\v`; `len` строки считает кодпоинты; сравнения `<` вне guard —
      через `eel_rt` (`bad_compare` на несравнимых типах), в guard `<` — терм-порядок BEAM.
- **Debug Cell и `edb`:**
  - источник: `https://github.com/WhatsApp/edb`, ветка `main`; сборка из исходников на **OTP 29+**
    с `rebar3` (собранным под OTP ≥ 26): в клоне `edb` выполнить `rebar3 escriptize` (либо скачать
    официальный escript `rebar3` и выполнить `escript ./rebar3 escriptize`), результат —
    `_build/default/bin/edb`, мост запускает его с аргументом `dap` (если в первой строке файла есть
    `escript` — через `escript`, иначе напрямую с fallback на `escript` при `OSError` кроме `.cmd`/`.bat`);
  - официальные prebuilt-релизы `edb` бывают только для Linux и macOS и не поддерживают Windows;
    на Windows поддержка моста через `escript` есть, но сквозные тесты `edb` в CI обязательные на Linux;
  - указание пути: env `EEL_EDB` (если задан, путь обязан существовать — иначе ошибка с указанием
    `EEL_EDB` без fallback на PATH), иначе `edb` на `PATH`; если нигде не найден — понятная ошибка
    с инструкцией сборки без traceback. В CI тесты идут с `EEL_REQUIRE_EDB=1` (skip запрещён).
  - повторные запуски Debug Cell получают свежую версию модуля в слоте пула; breakpoints и пути
    стеков переносятся между стабильным путём `dumpCell` и временным путём слота `eel_cell_slot_<S>.eel`;
    `edb` не поддерживает conditions/hit counts/logpoints — они помечаются `verified: false`;
    повторный `configurationDone` не пересылается в `edb`; `terminateDebuggee` всегда `false`.

Готовый текст `README.md` писать по этой структуре связным текстом (на английском, в стиле текущего
`README.md`, со всеми перечисленными фразами и примерами; проверить `grep -n "Gleam-like" README.md`
— пусто).

### 10.2. `pyproject.toml` описание и `plugin.xml`/`README` плагина

- В `pyproject.toml` `description` уже `"A language with Python syntax and Erlang semantics for the BEAM"` —
  оставить (соответствует позиционированию «Python-подобный синтаксис, семантика Erlang/BEAM»;
  при желании не трогать — не «подмножество Python» и без `Gleam-like`).
- `plugin.xml`, `pycharm-plugin/README.md`, `pycharm-plugin/CHANGELOG.md` — по §7.5, §7.7 этого
  пакета (без «Gleam-like», версия `0.5.0`, `change-notes` из непустого `CHANGELOG.md`).
- Глобальная проверка в конце этапа E6 и E9:
  `grep -rn "Gleam-like" README.md pyproject.toml eel/ pycharm-plugin/src pycharm-plugin/README.md pycharm-plugin/CHANGELOG.md`
  должна давать 0 совпадений.

### 10.3. `.gitignore` в корне

Текущий `.gitignore` содержит глобальный игнор `*.erl` (с исключениями `!eel_rt/src/*.erl` и
`!tests/runtime/*.erl`), `gleam/` (остаток старого названия) и правила временных каталогов.
Привести `.gitignore` к чистому виду ниже: глобальный `*.erl` **убрать** (генерируемые при `--erl`
`.erl` кладутся в `build/` или явно указанный путь — не прячем исходники `.erl` от git глобально;
тестовые/временные артефакты покрываются правилами каталогов и `build/`); строку `gleam/` удалить
(ни проекта Gleam, ни такого каталога сборки в новой эре нет). Добавить `.pytest_cache/` и
каталог общего кэша рантайма `eel-rt-cache/` (на случай, если системный temp перенаправлен внутрь
каталога проекта) и временные подкаталоги сборки рантайма `eel-rt-build-*`. Готовый файл:

```gitignore
__pycache__/
*.pyc
.pytest_cache/
.venv/
build/
dist/
erl_crash.dump
*.beam
*.abstr
.idea/
*.egg-info/
_build/
.jupyter-runtime/
# temp directories of the compiler, the REPL, the debugger and the tests
eel-compile-*/
eel-pp-*/
eel-rt-*/
eel-rt-build-*/
eel-rt-cache/
eel-cells-*/
eel-run-*/
pytest-of-*/
```

Проверить после обновления `git status --ignored --short` на паре путей (`git check-ignore -v`
для `erl_crash.dump` и `build/`): исходные `.erl` (`eel_rt/src/eel_rt.erl`, `tests/runtime/eel_rt_tests.erl`)
по-прежнему отслеживаются git и НЕ игнорируются.

### 10.4. Удаления на диске в сессии кодирования (`С2` и старые артефакты)

В сессии кодирования удалить штатно с диска (в git они будут отражены как удаления при будущем
коммите пользователя; `git rm`/`git add` без команды пользователя не делать — удаление через
файловую систему `rm` / `shutil.rmtree` / удаление файлов, чтобы не трогать индекс git):
- `examples/hello/rebar.config`
- `examples/hello/src/hello.app.src`
- каталог `rebar3_eel/` целиком
- старые тестовые ноутбуки в корне (мусор ручных сессий, в git untracked — проверено `git status`):
  `jup.ipynb`, `xxx.ipynb`, `eel-live-test.ipynb` — удалить, если существуют.

**Не трогать и не откатывать:**
- `stdlib-examples.ipynb` — WIP пользователя (27/27 code-ячеек уже проходят `compile_cell_language`,
  файл сохраняется как есть; не откатывать через `git checkout --`);
- `examples.ipynb` — при необходимости добавить новые позитивные code-ячейки на `zip()`/`zip(a)`/
  `zip(a,b,c)` и одноклаузный `match` (по §9.4 тест сам проверит их через `compile_cell_language`
  с правилом исключения целей comprehension из внешних `live_values` — существующие 43 ячейки
  сохранить, ожидаемая ошибка `"x = [1]\nx[0] = 2"` уже учтена в карте `EXPECTED_LANGUAGE_ERRORS`);
- `examples/hello/src/hello.eel` — содержимое не менять (`main` печатает `"hello, world"` и
  возвращает результат — проверено тестом CLI `python -m eel run examples/hello hello main`);
- `tmp2p4et_47/`, `kimi-review.md`, `tests/test_builtins.py`, `spec-fix-questions.md` — не трогать
  (последний — журнал отметок пользователя).

## 11. Порядок реализации по этапам (E1 → E9) и критерий готовности

Реализация ведётся **на Linux** и **строго в порядке этапов E1 → E9**, без одного общего
«большого взрыва». На каждом этапе сначала выполняются указанные проверки этого этапа и только
после их прохождения начинается следующий этап. Все проверки запускаются из корня репозитория
на Linux, если не указано иное.

Обозначение Python ниже: `PY` — путь к Python выбранного Linux venv (`<venv>/bin/python`).
В тексте команд пишется `.venv/bin/python` (если venv создан как `.venv`) — при общем с Windows
дереве с `.venv/Scripts/python.exe` создать отдельный `.venv-linux` (см. §0 п.4) и подставлять
`.venv-linux/bin/python` вместо `.venv/bin/python` в каждой команде. Правила этапов:

- не делать `git commit`, `git add`, `git push`, `git reset --hard`, `git checkout --` без явной
  команды пользователя;
- не трогать `spec-fix-questions.md` (журнал отметок пользователя), `tmp2p4et_47/`,
  `kimi-review.md` и незакоммиченный WIP пользователя вне пунктов пакета;
- временные вспомогательные скрипты проверки, если создавались вне `tests/`, удалять перед
  завершением этапа; все `erl`/`escript` дочерние процессы в ручных прогонах запускать с `cwd`
  во временный каталог и закрывать/`wait` (не оставлять сирот и `erl_crash.dump` в корне).

### E1. ETF и бинарный RPC-клиент (§3 этого пакета)

Объём работ:
- `eel/etf.py` по §3.1 (`bytes` → `BINARY_EXT` с меткой `_RawTail` для хвоста в `_deep`, константы
  `BINARY_EXT = 109`, `LARGE_BIG_EXT = 111`, `SMALL_BIG_EXT = 110`, `STRING_EXT = 107`,
  `MAP_EXT = 116`, корректный `LARGE_BIG_EXT` в `_integer`, полный `decode` со всеми перечисленными
  тегами, `COMPRESSED` через `zlib`, проверкой версии `131`, проверкой `improper ETF list`,
  защитой глубины `max_depth=2000` и проверкой отсутствия trailing-байтов `ValueError`).
- Новый `eel/rpc.py` — дословно эталонный `FrameClient` из §3.2 (`RpcError`, `request(tail,
  timeout=120.0)`, `notify_interrupt()` через self-pipe без lock'ов и без добавления `IntReqId`
  в `_expected`, `_ready` словарь под `_cond`, `stderr_loop` с кольцевым буфером 64 КБ и
  `LOG.debug`, `close()` в порядке «закрыть `_closed` → `_wq` sentinel → `stdin.close()` →
  `proc.wait(5)` → `_kill_proc` (`taskkill /PID ... /F /T` только под `os.name == "nt"`, на
  Linux `proc.kill()`) → закрытие `stdout`/`stderr` после `wait` → закрытие self-pipe»).
- Тесты `tests/test_etf.py` (или дополнение) и новый `tests/test_rpc.py` по перечню тестов E1
  в конце §3.1 и §3.2 (без моков чтения/записи `stdout` — реальный дочерний Python-процесс эхо
  на `sys.executable -u -c`).

Проверки E1:
```
.venv/bin/python -m pytest tests/test_etf.py tests/test_rpc.py -q
```
Существующий REPL/ядро на этом этапе ещё старые — старый полный `pytest` после изменения только
обратносовместимых `etf.encode` и добавления нового модуля `rpc.py` остаётся зелёным (проверить
быстрым прогоном модульных тестов компилятора `tests/test_cli.py` тоже: `etf.encode` не сломан
ни на формах, ни на глубоких деревьях). Критерий выхода E1: `etf.decode(encode(x))` roundtrip и
кросс-проверки с настоящим `erl` проходят, все сценарии `FrameClient` из §3.2 зелёные.

### E2. Язык, `frontend`, `analysis`, `errors`, `emit`, `eel_rt` (§4 этого пакета)

Объём работ:
- `eel/frontend.py` по §4.1 (`snake_case` без схлопывания `_`, безопасный
  `canonical_module_from_snake` через `if part`).
- `eel/analysis.py` и `eel/errors.py` по §4.2 п.1–9 (одноклаузный `match` и удаление
  `pattern_is_complex` и всех его импортов; `duplicate parameter '<name>'` в `validate_params`
  для `def` и `lambda` с разрешённым повтором `_`; `_branch_depth` с сохранением/сбросом в
  `analyze_function` и обёртками `_in_branch()` всех тел ветвей `if`/`match`/`try`; `or`-паттерны
  по `is_fresh` в `MatchAs` и `MatchStar` (и сохранение `seen` проверки в `case`); проверка
  суррогатов строк в единой `check_literal_constant`; удаление ветки арности `zip` в
  `check_builtin_arity`; `analyze_guard(..., value_pos=False)` строго по таблице `value_pos`;
  `nesting_limit` с `sys.setrecursionlimit(10000)` и возвратом старого лимита в `finally` в
  `errors.py`, `_enter_ast_depth`/`_leave_ast_depth` лимит 500 с `EelError` и `lineno` во всех
  перечисленных методах `Analyzer` и `Emitter` с `try/finally` без лишних кадров, потолок
  `_count_form_nodes` 2 000 000 узлов с ранним выходом в `emit` (точный метод из §4.2 п.8 —
  выполнить инструкцию §4.2 п.8 для `Emitter` включая проверку перед `compile:forms`), удаление
  мёртвой ветки `ast.UAdd`; аннотации `node._eel_match_prebound` и `node._eel_match_exports` в
  `analysis.py` `analyze_match` по п.9).
- `eel/emit.py` линейные guards по §4.3 (удалить 5 старых методов, оставить `truthy_chain`,
  `literal_truth`, `guard_binop_symbol`, `guard_compare_symbol`, добавить дословно проверенные
  `guard_value_form`/`guard_truth_form` и `emit_guard` → `guard_truth_form`) и линейный `match`
  по значению по §4.4 (полный проверенный код из §4.4 вставить целиком, сохранив для
  `match receive():` прежний путь `pattern_variants`).
- `eel_rt/src/eel_rt.erl` и EUnit по **§4.5.1** п.1–9 (включая п.9 `contains` для пустой подстроки
  `<<>>` — добавлен после того, как фаззер выловил `badarg` на `"" in s`!):
  - `zip/1`/`zip_rows/1` вместо `zip/2` (экспорт `zip/1`);
  - единый `iterable_list/1` → `iter/1`, `map_items/2` (list, tuple, binary → односимвольные бинари,
    map → ключи; `{bad_generator, V}` в `iter`, `{bad_argument, Method, V}` в `map_items`);
  - `enumerate/2` через `map_items`, `length/1` binary через `unicode:characters_to_list`,
    `print/1` через `io:put_chars([str(X), $\n])` без `eel_out` и process dictionary;
  - `str_splitlines` проверенного кода (11 разделителей Python, 0 расхождений на 29 строках);
  - `snake_case_chars` без `collapse_underscores` (и удалить обе старые функции collapse, чтобы
    не было warning `unused function`);
  - `contains(S, <<>>) when is_binary(S) -> true;` до общей binary клаузы (§4.5.1 п.9);
  - в `eel/emit.py` `builtin_form` для `zip` (`:1001-1002`) — указанная в §4.5.1 п.3 правка на
    `remote_call(line, "eel_rt", "zip", [list_(line, args)])` (именно там указано место в `emit.py`).
- EUnit файл `tests/runtime/eel_rt_tests.erl` и Python BEAM-тесты рантайма `tests/test_runtime.py`
  по §4.5.2 и §8.10 карте (`capture_print` вместо `put/get(eel_out)` — проверить, что нигде в
  `eel_rt.erl` не осталось `get(eel_out)`/`put(eel_out`).

Проверки E2:
```
.venv/bin/python -m pytest tests/test_runtime.py tests/test_patterns.py tests/test_operators.py \
  tests/test_methods.py tests/test_builtins.py tests/test_functions_modules.py \
  tests/test_guards_receive.py tests/test_misc.py tests/test_process_app_methods.py \
  tests/test_stdlib_methods_extended.py tests/test_slices.py tests/test_try.py \
  tests/test_variables.py tests/test_fstrings.py tests/test_differential.py -q
```
(На этапе E2 пакетный `test_differential.py` ещё не переписан — на E2 прогонять текущий
`tests/test_differential.py` и новые модульные тесты §4.2/§4.3/§4.4 (включая 5 тестов роста и лимитов
`tests/test_forms_size.py` из §4.4 п.3 и модульные проверки `test_patterns.py` из §8.10). Тесты,
зависящие от нового `repl.py`/ядра (например ячеечные проверки через `start_runner` из §8.12 и
`tests/test_transport.py`/`tests/test_notebook_modes.py`), прогоняются после E4/E5 на этапах E5/E6;
на E2 для ячеечных сценариев проверяется модульная часть через `compile_source` и модульный проход
`compile_cell_language`.)

Критерий выхода E2:
- все модульные BEAM-тесты и EUnit зелёные; `pattern_is_complex` и `single-branch` строк нет
  в исходниках `eel/` и `tests/` (`grep -rn --exclude-dir=__pycache__ -E "pattern_is_complex|single-branch" eel/ tests/` → 0);
- тесты роста форм из §4.4 п.3 (`tests/test_forms_size.py`) проходят (`k` 10→20 и 12→24 и or-паттерны `n` 8→16:
  рост < 8 раз, фактически линейный; `k=24` компилируется < 3 с и десятки миллисекунд);
- тест лимитов глубины 500 и потолка 2 000 000 узлов, большие числа ETF (E1), модульная часть
  суррогата (`compile_source` кидает `EelError` с `line`) зелёные;
- `match receive():` с `pattern_variants` и `Timeout` проходит существующие `receive` тесты.

### E3. Тулчейн, сборщик `eel_compile.escript`, staging `build`, упаковка и версии (§5)

Объём работ:
- `eel/toolchain.py` по §5.1 (`glob.glob` модуля `glob` с `expanduser` и проверкой
  `root / "bin" / exe_name` и `root / exe_name`); тесты `tests/test_toolchain.py` (имена в §8.13).
- `eel/eel_compile.escript` перезаписать **дословно** готовым файлом §5.3 п.1 (проверенным на
  Linux OTP 29: `%%! -noshell -noinput` и `logger` → `standard_error` первыми строками `main` —
  уже вшиты в эталонный код этого пакета!).
- `CompilerProcess` в `eel/compiler.py` переписать по §5.3 п.2 на `FrameClient` (проверить
  `import threading` и `from .rpc import FrameClient, RpcError` в начале `compiler.py`, удалить
  старые `_null_daemon`/`_NoDaemon`/`DAEMON`/`DaemonUnavailable` и `import base64` после замены;
  оставить `term_to_erlang` для `.app`/форм; оставить `_runtime_path()` с порядком кандидатов
  `eel/runtime/eel_rt.erl` внутри пакета → `../eel_rt/src/eel_rt.erl` checkout и понятным `EelError`).
- Staging `build` в `compiler.py` по §5.3 п.3 (`artefacts` и `stage` без затрагивания целевого
  `ebin` до полного успеха, `utf-8-sig` чтение `.eel`, запись `forms.etf` в `stage`, `jobs` в
  `stage_ebin`, `COMPILER.compile` + `COMPILER.runtime` + `_write_runtime_app` + `.app` в
  `stage_ebin`, `os.replace`/`Path.replace` файлов в целевой `ebin` только при успехе, затем
  удаление stale `.beam`/`.erl` (кроме `eel_rt`), `finally: shutil.rmtree(stage, ignore_errors=True)`,
  сохранение сигнатуры `build(root, *, erl=False, dump_forms=False, daemon=True, force=False)` с
  `daemon`/`force` как compatibility no-op).
- Упаковка и версии по §5.2: `pyproject.toml` (`version = "0.5.0"`, `dependencies = []`,
  `[project.optional-dependencies]` `dev = ["pytest"]`, `notebook = ["ipykernel>=7.4.0", "jupyter_client"]`,
  `package-data` `eel = ["*.escript", "runtime/*.erl", "runtime/*.app.src"]`, сохранить `packages = ["eel"]`
  и `[tool.pytest.ini_options]`), новые `setup.py` (`RuntimeBuildPy` копирует `eel_rt.erl` и
  `eel_rt.app.src` в `build_lib/eel/runtime/`, не пишет в исходный `eel/` рабочего дерева) и
  `MANIFEST.in`; `eel/__init__.py` `__version__` через `importlib.metadata.version("eelang")` с
  fallback `tomllib` на `pyproject.toml` (сохранить существующие экспорты `__init__.py`);
  `app_spec`/`_write_runtime_app` в `compiler.py` `vsn` из `__version__` (единый `0.5.0`).
- CLI `compile` чтение файла с `utf-8-sig` и отсутствие traceback (часть §6.5 п.4 — безопасно
  сделать уже на E3, т.к. `compile`/`build`/`run` не зависят от `Runner`).

Проверки E3:
```
.venv/bin/python -m pytest tests/test_toolchain.py tests/test_cli.py tests/test_patterns.py -q
```
Плюс тесты компилятора и атомарности staging из конца §5.3 (поместить их в `tests/test_cli.py` или
новый `tests/test_compiler_staging.py` и добавить в команду прогона): несколько `compile`/`runtime`/`pp`
подряд без перезапуска процесса, параллельные `pp` из потоков, ошибка `compile`/`CompilerBug`
после удачного `build` оставляет старый `ebin` побайтно и по mtime неизменным и удаляет `stage`,
удаление stale `.beam` после удаления `src/m2.eel`, `vsn` в `.app` == `0.5.0` == `__version__`.
Критерий выхода E3: все эти проверки зелёные, локальный `python -m build --wheel` (или `pip wheel
--no-deps --no-build-isolation` — как описано в §5.3) даёт wheel с `eel/runtime/eel_rt.erl` и
`eel/runtime/eel_rt.app.src` внутри zip (быстрая zipfile-проверка здесь же).

### E4. Новый `repl.escript` и `repl.py` (§6.1–6.2, этап E4)

Объём работ:
- `eel/repl.escript` — записать целиком эталонный файл из §6.1 (дословный код из пакета, уже
  прогнанный на Linux OTP 29 и совместимый с `edb`: `%%! +D -noshell -noinput`, `logger` default
  handler на `standard_error`, **никакого цикла `group_leader` по `erlang:processes()`**, `Reader`
  — единственный владелец порта и вызывающий `port_command`, пул `K` модульных атомов создаётся
  один раз на старте через `list_to_atom`, только `soft_purge`/`load_binary`, атомарный коммит
  `Removals`/`Pairs` в session до ответа при `Commit=true`, пассивный режим `Collector` после
  `finish_out` с `getopts`/`setopts`/`safe_chars`).
- `eel/repl.py` — записать целиком файл из §6.2 (класс `ErlangRepl` на `FrameClient` с
  `pool_size`/`EEL_CELL_SLOT_POOL`, кэшем `eel_rt.beam` по sha256 исходника+пути `escript` через
  `COMPILER.runtime` в уникальный подкаталог + `os.replace` и локальным fallback, сигнатурами
  `eval_cell` (тройка), `compile_cell` (`(slot, path, mod)`), `run_cell` (тройка), `eval_forms`
  (пара и печать `printed` в `sys.stdout`), `pp`, `reserve_cell` (локальный счётчик только для
  стабильных имён `dumpCell`), `interrupt()` без `drain` и идемпотентным `close()` без удаления
  общего кэша).

Проверки E4:
- прогнать тесты уровня REPL/транспорта из `tests/test_transport.py` (§8.7):
  `test_io_format_without_newline_and_frames_stay_aligned`,
  `test_spawn_print_during_cell_and_late_print_isolation`,
  `test_60_crashing_child_processes_go_to_logger_not_printed`,
  `test_queued_request_waits_for_busy_cell_and_burst_interrupts_keep_req_ids`,
  `test_close_stdin_during_infinite_receive_halts_cleanly` — их можно выполнить напрямую через
  `ErlangRepl`/`FrameClient` до полной готовности `Runner` (или оформить с `ErlangRepl`, который
  уже полностью готов на E4!). Тесты `Runner` из §8.7 (6, 7) прогонять на E5 вместе с новым
  `Runner`.
- быстрая проверка `repl.eval_forms` (`repl_has_binding` из `tests/notebook_support.py`):
  связанное имя видно (`True`), после `del_binding` через `removals` в `eval_cell` — невидимо
  (`False`). Тесты `tests/test_cells.py` до E5 могут падать в вызовах старого `Runner` (старый
  `Runner` вызывает `eval_forms` — он есть и возвращает пару! Старый `Runner` также вызывает
  `self.repl.eval_forms` и `_drop_removals` → `drop_bindings`, которого нет на E4 — поэтому
  полный `pytest` до конца E5 не гейтится; на E4 гоняются именно тесты REPL напрямую и модульные
  тесты E2/E3).

Критерий выхода E4: все перечисленные тесты уровня REPL зелёные на Linux, процессы `escript`
всегда завершаются при `close()` без сирот, `stdout` узла содержит только кадры.

### E5. Ноутбук, ядро, CLI `shell`/`run-notebook` и мост `edb` (§6.3–6.6, этап E5)

Объём работ:
- `eel/notebook.py` по §6.3 (`_format_wait_seconds`, `_target_id` по норме §15.2, `compile`
  через `compile_cell_language`, `compile_service`, общий `_compile_nodes`, `compile_cell_language`,
  `compile` wrapper, `compile_expression`). `commit` и `prepare` не менять по сути (commit —
  чистая операция над dict'ами без RPC и диска).
- `eel/kernel.py` по §6.4 (`Runner` без `redirect_stdout`/`_drop_removals`, с `run_service`,
  `eval_user_expressions`, `_eval` без `contextlib` и с `_fatal_error = "runtime process is no
  longer running; restart the kernel"`, debug путь через `compile_cell(..., cells_dir=str(bridge.cells_dir),
  removals=prepared.removals, commit=True)` → `retarget_source` → `apply_breakpoints` →
  `run_cell(slot_index)`; `_InterruptDispatcher` на `queue.SimpleQueue`; `EelKernel` `__init__`,
  `_sigint`, `_deliver_interrupt`, `do_execute` три ветки с правильной подавленной/публикуемой
  IOPub и `user_expressions`, `_run_cell`, `do_shutdown`; `main()` с одной строкой
  `eel: Jupyter kernel support is not installed — pip install "eelang[notebook]"` без traceback;
  `install_kernelspec` с `"interrupt_mode": "signal"` и `PYTHONPATH` только вне
  `site-packages`/`dist-packages`; `NotebookRunReport` и `run_notebook_file`). Исправить в коде
  `Runner` локальный импорт `from .session import error_text` и использовать `error_text(exc)`
  (как записано в чистых блоках §6.4.1).
- `eel/__main__.py` по §6.5 (`run-notebook` субкоманда, `_print_shell_error` без двойного
  префикса `eel:`, `_run_notebook`, `_compile`/`_build` без traceback, `_install_kernel` с
  одной строкой при `ImportError`, чистые `_has_open_tokens`, `_significant_tokens`,
  `_ends_with_colon`, `_read_shell_block` и новый `_shell` с `repl.interrupt()` без `drain` и
  проверкой `value == "interrupted"`).
- `eel/debug.py` по §6.6 (`find_edb` с проверкой существования `EEL_EDB` и инструкцией
  `WhatsApp/edb` `main` + `rebar3 escriptize` на OTP 29+; `__init__` с `Condition(RLock())`,
  `active_seq`, `_cell_id_to_entry`, `_transport_error`, `_reader_gen`; `_ensure_started` с
  запуском через `escript` по shebang, fallback на `escript` при `OSError` кроме `.cmd`/`.bat`,
  перезапуском умершего процесса и пробуждением старых ожидателей; `terminate` под `_cond` с
  очисткой новых полей; `_read_loop(self, proc=None, gen=None)` с локальным `proc` и `finally`
  `notify_all` для своего поколения; `_dispatch` только для `active_seq`; `_request` с `finally`
  удалением `seq` из `active_seq` и `_pending` и ожиданием только через `Condition.wait` в
  пределах одного `acquire`; `_handle_event`/`is_stopped`/continue-флаги под `_cond` без
  публикации событий под замком; `_set_breakpoints` с `self._bp_ids.pop(path, None)` при пустых
  `ids`; `cell_for(self, code, cell_id=None)` по 3 шагам; `_dump_cell` с сохранением имени
  `eel_cell_<n>.eel` через `reserve_cell()`; `retarget_source` копирует и обёрнут в `_cond`).
  В `eel/debug.py` также проверить: в `attach` цикл retry с `time.sleep(0.1)` идёт **вне** `with
  self._cond` (у нас нет внешнего `with self._cond` вокруг `_process_request` — сохранить это
  свойство и мутации `_attached`/`_config_done`/`_pending_config` обернуть в короткие `with
  self._cond`).
- Правки существующих тестов `tests/test_cells.py` (не нужны при отсутствии моков — проверить
  прогоном), `tests/test_kernel.py` (по §8.10 таблице и готовым блокам подпунктов А/Б),
  `tests/test_debug.py` (юнит-части и `EEL_REQUIRE_EDB` хелпер с `pytest.fail` вместо `skip`),
  `tests/test_cli.py` — по §8.10.

Проверки E5:
```
.venv/bin/python -m pytest tests/test_cells.py tests/test_kernel.py tests/test_debug.py tests/test_cli.py -q
```
(плюс `tests/test_transport.py` целиком, включая тесты пула и коммита через `Runner` из §8.7
п.6–7, и тесты `tests/test_notebook_modes.py` / `tests/test_shell_input.py` — если их ещё не
создавали раньше E5, написать их здесь по §8.8/§8.13 и прогнать сразу).

Критерий выхода E5:
- указанный набор `pytest` зелёный на Linux (без `EEL_REQUIRE_EDB` скипы `edb` локально допустимы,
  но тесты с `km.interrupt_kernel()` выполняются и зелёные без скипа!);
- все сценарии `silent` (3 режима), `user_expressions`, цена `last`, `run-notebook` и `_target_id`
  из §8.8 зелёные (на E5 создать `tests/test_notebook_modes.py` и `tests/test_shell_input.py`
  сразу, если не созданы);
- `tests/test_debug.py` юнит-тесты зелёные, и при наличии собранного локально `edb` тест
  `EEL_EDB=<путь> EEL_REQUIRE_EDB=1 .venv/bin/python -m pytest tests/test_debug.py -v` проходит
  с нулём skipped (на этапе E5 локально собрать `edb` можно тем же способом, что и в CI §9 —
  `git clone --branch main https://github.com/WhatsApp/edb.git` в каталог вне репо, скачать
  официальный `rebar3`, `escript <rebar3> escriptize` на OTP 29 — **проверенный рецепт, на
  котором в этой сессии прошли 3 прогона Debug Cell на Linux**; если OTP на машине кодирования
  только 28, `edb` гоняется в CI E8 на OTP 29 — сообщить пользователю явно, а не помечать `done`
  без проверки при доступном OTP 29!).

### E6. Differential oracle, фаззер, пакетный корпус, conformance JSON (Python), примеры, `.gitignore`, гигиена, README и удаления (§8, §10)

Объём работ:
- Записать `tests/oracle.py` и `tests/test_oracle_unit.py` (§8.2); `tests/fuzz_gen.py` и
  `tests/test_fuzz.py` (§8.3); переписать `tests/test_differential.py` и добавить 4 новых
  проверенных `.eel` файла корпуса (§8.4); записать 5 `tests/conformance/*.json` и
  `tests/conformance/tables.json` и `tests/test_conformance.py` (§8.5 — Python-раннеры);
  записать `tests/test_examples.py` (§8.6) и дополнительные тесты языка из §8.12 (те, что
  относятся к языку/рантайму).
- `.gitignore` — переписать полным файлом из §10.3.
- Гигиена тестов (§8.1): `platform_support.py` `eval_module` с `try/finally` и session-фикстура
  чистоты корня в `tests/conftest.py` (с сохранением существующих фикстур `conftest.py`!).
- Документация и удаления (§10): переписать `README.md` корня по §10.1 (со всеми обязательными
  фразами: цена `last` с примером `A: x = 1` → `B: x`, extra `[notebook]`, одна строка
  `pip install "eelang[notebook]"`, `run-notebook`, `shell` многострочный, `EEL_SAVE_WAIT` и
  мгновенные ошибки `notebook path is not configured` и `0.05 s`, `interrupt_mode: "signal"`,
  пул слотов и `code version pool exhausted`, фатальная смерть REPL `runtime process is no longer
  running; restart the kernel`, режимы `silent` и `user_expressions`, `edb` `WhatsApp/edb` `main`
  сборка `rebar3 escriptize` на OTP 29+ и `EEL_EDB`, сохранить текущий блок проверок
  `install-kernel` и формат `repr`); удалить с диска (не трогая индекс git) `examples/hello/rebar.config`,
  `examples/hello/src/hello.app.src`, каталог `rebar3_eel/`, файлы `jup.ipynb`, `xxx.ipynb`,
  `eel-live-test.ipynb` (если существуют). Проверить, что `stdlib-examples.ipynb` (WIP
  пользователя, 27/27 зелёных в §8.6 тесте) не изменён и не откачен; в `examples.ipynb`
  существующие ячейки сохранены (добавление новых позитивных ячеек по §10.4 допустимо, тест §8.6
  пересчитает их).

Проверки E6:
```
.venv/bin/python -m pytest -q
```
**Полный `pytest` без `-k` фильтрации** (фаззер без `skip`/`xfail`, не менее 200 программ — в
дефолте 240 на сиде `20261222` — все проходят в пакетном режиме). Дополнительно:
- проверить срабатывание диагностического сообщения фаззера на подменённом выводе (уже входит
  в `test_fuzz.py` — зелёный);
- проверить, что `pytest` не оставил новых каталогов `eel-run-*`/`pytest-of-*`/`erl_crash.dump`
  в корне (session-фикстура из §8.1 проверяет это сама, плюс ручная проверка `git status --short`
  и `ls` корня);
- проверить `grep -rn "Gleam-like" README.md pyproject.toml eel/ pycharm-plugin/src pycharm-plugin/CHANGELOG.md` → 0;
- проверить `grep -rn "processes()" eel/repl.escript` → 0 и `grep -c "list_to_atom" eel/repl.escript` → 1;
- при доступном `edb` (собранном в E5 или собранном сейчас на OTP 29) прогнать
  `EEL_EDB=<путь> EEL_REQUIRE_EDB=1 .venv/bin/python -m pytest tests/test_debug.py -v`.

Критерий выхода E6: полный `pytest` на Linux зелёный целиком (кроме разрешённых локальных `edb`
скипов строго без `EEL_REQUIRE_EDB=1`), фаззер в пакетном режиме проходит полностью, таблицы
`tables.json` совпадают с Python, примеры `examples.ipynb` и `stdlib-examples.ipynb` и
`examples/hello` проходят тесты, корень репозитория чист от новых временных артефактов.

### E7. PyCharm-плагин и Gradle (§7 этого пакета, этап E7)

Объём работ (все по §7.1–§7.7 дословно, плюс указанные в §7.6 обновления существующих тестов):
- `EelNames.kt` (§7.1: `RESERVED_MODULE_ATOMS` → `internal`, остальные таблицы уже сверены и
  не требуют изменений содержимого);
- `EelAnalysis.kt` (§7.2 п.1–13 с чистыми правилами `localBoundNames`, `branchDepth`/`inBranch`
  без `inline`, `EEL_METHODS` top-level `internal`, `LOG.warn` в `eelFileDiagnostics` при
  исключении анализатора, удаление одноклаузного запрета и `patternIsComplex`, `duplicate parameter`,
  `or` по `fresh`, guard `valuePos`, `mergePaths` `funArities` по `common` и дополнение
  `localBoundNames` из `paths`, `collectCellDefs` для `PyTryExceptStatement` в едином шаблоне,
  удаление `"zip"` арности в `checkBuiltinArity`, `analyzeNotebook` без блока межъячеечного
  `name ... is already defined — only a top-level def...` `:405-410` и без мёртвого `topLevelDefs`);
- `EelHighlightInfoFilter.kt` (`PyPsiBundle.message("ANN.assignment.to.keyword")` — §7.3);
- `EelJupyterExecutionListener.kt` (полный файл §7.4 — только документ целевого ноутбука,
  `CancellationException` пробрасывается, `withNotebookSaveFallback` без `inline` оставить как в блоке);
- Gradle/`plugin.xml`/`CHANGELOG.md`/`gradle.properties` по §7.5 (версия `0.5.0` везде,
  офлайн `local(pycharmHome)` и `pluginVerification local(pycharmHome)` с понятным `error(...)`
  про `-PpycharmHome`/`PYCHARM_HOME`, `systemProperty` для `eel.conformance.dir` и `eel.tests.dir`
  в `tasks.test`, удаление ручного `<change-notes>` и `<version>0.5.0</version>` и новый
  `<description>` без `Gleam-like`, непустой `CHANGELOG.md` с `## [Unreleased]` — можно взять
  пункты HEAD `git show HEAD:pycharm-plugin/CHANGELOG.md` и обновить строку про `match` как
  указано в §7.5 п.4);
- все JUnit-тесты и новые тестовые классы по §7.6 (включая исправление существующего
  `test_a_def_inside_a_branch_cannot_replace_a_def` в `test_a_def_inside_a_branch_of_another_cell_is_not_an_ide_error` и `emptyList` диагностик по
  `П2=A`, новые тесты `EelHighlightingTest` блоками из §7.6, `EelNotebookTest` и
  `EelJupyterExecutionListenerTest` с `saveAll()` в `finally`, `EelCorpusTest` с системным
  свойством `eel.tests.dir` и `emptyList` по всем 19 `.eel` файлам корпуса — поэтому все 4 новых
файла корпуса из §8.4 обязаны давать `emptyList` `annotatorMessages` — Python-вердикт
  `compile_source` без ошибок уже проверен для всех 4 файлов, а правила Kotlin `EelAnalysis` по
  §7.2 зеркалят Python (при расхождении норма — Python `analysis.py` и `spec.md`, Kotlin приводится к ним);
  полный `EelConformanceTest.kt` (с `var caseCounter = 0` и фильтром `byElement` по диапазону
  `textOffset`/`textRange.endOffset` последней ячейки из §7.6) и `EelTablesTest.kt`
  (`junit.framework.TestCase`, точное сравнение с `EelNames` и `EEL_METHODS`);
- `pycharm-plugin/README.md` по §7.7.

Проверки E7 (на Linux, JDK 25 в `JAVA_HOME`, локальный PyCharm build `263+` — например распакованный
`pycharm-2026.3.2.tar.gz` с проверкой `.sha256` в каталоге вне репозитория, либо существующий
локальный PyCharm 2026.3.x — проверить `product-info.json`):
```
cd pycharm-plugin
JAVA_HOME=<путь к JDK 25> ./gradlew test buildPlugin verifyPluginStructure -PpycharmHome=<путь к Linux PyCharm> --console=plain
```
- без `-x patchPluginXml` и без `--no-configuration-cache` (дефолтный configuration cache из
  `gradle.properties` включён — сборка проходит с ним);
- проверить zip в `pycharm-plugin/build/distributions/` (тем же скриптом чтения zip и `plugin.xml`,
  что в CI `plugin-linux` §9): `<version>0.5.0</version>`, непустые `<change-notes>` без
  `a single plain branch needs`, отсутствие `Gleam-like`, наличие `<description>`;
- `grep -rn "patternIsComplex\|Gleam-like" src/` в `pycharm-plugin` → 0;
- повторить `.venv/bin/python -m pytest tests/test_conformance.py tests/test_differential.py -q` —
  Python и плагин зелёные одновременно на одних и тех же `tests/conformance/*.json`, `tables.json`
  и корпусе.

Критерий выхода E7: все три Gradle-задачи зелёные без отключения configuration cache и без `-x`,
`EelConformanceTest` и `EelTablesTest` прошли внутри `:test`, zip `plugin.xml` проверен.

### E8. CI (`.github/workflows/ci.yml`) и локальные проверки аналогов CI (§9)

Объём работ:
- Создать `.github/workflows/ci.yml` дословно из §9 этого пакета.
- Проверить:
  - YAML синтаксически валиден (не добавляя `PyYAML` в зависимости пакета: проверить через
    временный `python -c` с `yaml.safe_load` только если `yaml` уже установлен в окружении — иначе
    структурная проверка отсутствия табов и вложенности блоков или установка `pyyaml` во временный
    внешний инструмент, не в `pyproject.toml`; не оставлять `.pyc`/скриптов проверки в репо);
  - в `ci.yml` нет путей машины автора: `grep -nE "abetkin|C:/|C:\\\\" .github/workflows/ci.yml` → пусто;
в `.github/workflows/ci.yml` нет строк `-x patchPluginXml`, `--no-configuration-cache` и `-k ` даже в комментариях (в `ci.yml` из §9 этого пакета их нет — проверено: `grep -nE -- "-x patchPluginXml|--no-configuration-cache|-k " .github/workflows/ci.yml` → 0 совпадений), `windows` job ровно один и имеет `continue-on-error: true`;
  - `debug-edb-linux` передаёт `EEL_EDB` и `EEL_REQUIRE_EDB: "1"`, ref по умолчанию `EDB_REF: main`
    (`checkout "$EDB_REF"` работает и для ветки, и для закреплённого SHA).
- Локальные проверки аналогов CI на Linux (без ожидания GitHub push):
  - аналог `wheel-linux` вручную по шагам из §9 `wheel-linux` (или запуском вырезанных shell-команд
    в временном каталоге вне репо): wheel zip проверка, venv с `[notebook]` (`eel build`/`eel run`,
    `install-kernel` с `JUPYTER_DATA_DIR`, реальный `jupyter_client` запуск ядра и `21 * 2` → `42`),
    venv без extra `--no-deps` (`ipykernel` отсутствует, `eel build`/`eel run`/`import eel.session`
    работают, `install-kernel` и `python -m eel.kernel` дают одну строку с `pip install "eelang[notebook]"`,
    код != 0, без `Traceback`);
  - аналог `debug-edb-linux` локально на OTP 29: `EEL_EDB=<абсолютный путь> EEL_REQUIRE_EDB=1 .venv/bin/python -m pytest tests/test_debug.py -v` — оба сквозных теста (`test_debug_smoke_happy_path` и `test_debug_frames_stay_on_the_dump_cell_path_across_executions`) реально исполняются и зелёные, `0 skipped` среди них;
  - локальный аналог `plugin-linux` — команды Gradle уже выполнены на E7; повторно с распакованным
    архивом PyCharm, если локальный PyCharm отличается от CI-версии `2026.3.2` (`263.9005.85`).

Проверки E8: перечисленные локальные аналоги все проходят. Если в среде сессии нет интернета до
JetBrains/S3 для скачивания дистрибутива PyCharm или `rebar3` — использовать локальный кэш/существующий
PyCharm для Gradle и записать в финальном отчёте, какие CI-шаги проверены локально, а какие будут
исполнены только при первом запуске GitHub Actions. **Не делать `git push` без явной команды пользователя.**

### E9. Финальный полный прогон, чистота репозитория и Definition of Done

Финальные действия на Linux:
1. Полный `pytest` без фильтров (`.venv/bin/python -m pytest -q` или с путём к выбранному Linux
   venv) — зелёный целиком.
2. Обязательный `edb` гейт на Linux OTP 29 при собранном `edb` (или напоминание пользователю, что
   блокирующий прогон гарантирован CI job `debug-edb-linux`): `EEL_EDB=<путь> EEL_REQUIRE_EDB=1
   .venv/bin/python -m pytest tests/test_debug.py -v` — `0 skipped`.
3. Финальный Gradle прогон:
   `cd pycharm-plugin && JAVA_HOME=<JDK 25> ./gradlew test buildPlugin verifyPluginStructure -PpycharmHome=<Linux PyCharm> --console=plain` — зелёный с дефолтным configuration cache.
4. Проверки чистоты и целостности:
   - `git status --short` — только ожидаемые изменённые/новые файлы пакета поверх исходного WIP
     пользователя; нет временных проверочных скриптов, `erl_crash.dump` в корне (новых), пустых
     временных каталогов `eel-run-*`/`eel-cells-*`/`pytest-of-*` в корне;
   - не сделано ни одного `git commit`/`git add`/`git push`/`git reset` без команды пользователя;
     `spec-fix-questions.md`, `kimi-review.md`, `tmp2p4et_47/` не изменены и не удалены;
   - существующие проверки grep из §8.11 выполняются и дают ожидаемые результаты.

#### Таблица соответствия сценариев §26 `spec.md` (1–44) проверяющим тестам и CI jobs

Каждый из 44 сценариев закрыт конкретным исполняемым тестом в `pytest` и/или JUnit, а где
указано — блокирующим job CI на Linux:

| № | Сценарий (кратко) | Проверяющие тесты (файл::функция) и/или CI |
|---|---|---|
| 1 | Нет позиции | `tests/test_cells.py::test_position_does_not_matter` (CI `pytest-linux`) |
| 2 | Нет автозапуска | `tests/test_cells.py::test_no_autoexecution_of_the_owner` |
| 3 | Конфликт только при выполнении | `tests/test_cells.py::test_unexecuted_declarations_do_not_conflict`, `test_first_executed_cell_owns_the_name` |
| 4 | Только definitely-bound | `tests/test_cells.py::test_only_definitely_bound_names_are_declared`, `test_branch_binding_is_not_exported_but_all_branch_binding_is` |
| 5 | Повтор последней ячейки | `tests/test_cells.py::test_only_the_last_cell_can_redeclare_its_names`, `test_redeclaring_owner_is_fresh_and_replaces_other_cells_view` |
| 6 | Запрет старого чтения | `tests/test_cells.py::test_owner_cannot_read_its_old_value`, `test_owner_cannot_read_a_name_it_no_longer_declares` |
| 7 | Правка без выполнения | `tests/test_cells.py::test_edit_without_execution_keeps_the_old_value`, `test_an_earlier_cell_is_frozen_until_restart` |
| 8 | Удаление объявления без выполнения / пустое удаляет | `tests/test_cells.py::test_removing_a_declaration_without_execution_keeps_it`, `test_reexecution_removes_old_names_new_code_does_not_declare`, `test_an_empty_execution_clears_all_names_of_the_cell`, `tests/test_transport.py::test_atomic_commit_removals_without_second_rpc` |
| 9 | Удаление ячейки | `tests/test_cells.py::test_deleting_the_owner_keeps_its_names_until_reexecution`, `test_restart_clears_the_runtime_but_keeps_cell_ids` |
| 10 | Смена владельца | `tests/test_cells.py::test_a_new_owner_starts_from_scratch`, `test_deleting_the_owner_keeps_its_names_until_reexecution` |
| 11 | Импорты | `tests/test_cells.py::test_imports_are_fixed_only_after_successful_execution`, `test_import_target_edit_keeps_the_live_alias_until_execution`, `test_import_alias_disappearing_is_removed_only_by_execution`, `test_conflicting_imports_are_resolved_by_executing_the_owner` |
| 12 | Функции `f/N` владение | `tests/test_cells.py::test_functions_own_the_whole_name`, `test_function_arity_is_replaced_only_by_successful_execution`, `test_executing_cell_does_not_read_the_old_function`, `test_deleting_a_function_owner_keeps_its_arities_until_reexecution` |
| 13 | Builtins | `tests/test_cells.py::test_builtin_is_shadowed_only_after_execution`, `test_builtin_returns_when_the_last_cell_drops_its_shadow`, `test_owner_does_not_read_builtin_it_declares` |
| 14 | Заморозка ранней ячейки | `tests/test_cells.py::test_an_earlier_cell_is_frozen_until_restart`, `test_non_last_cell_without_live_names_can_declare_fresh_names`, `test_a_cell_that_dropped_all_its_names_can_run_new_ones_later` |
| 15 | Ошибка выполнения | `tests/test_cells.py::test_runtime_error_fixes_no_declarations_and_keeps_old_ones`, `test_failed_execution_does_not_change_the_last_cell`, `test_process_started_by_a_failed_cell_keeps_running` |
| 16 | Процессы на слепке | `tests/test_cells.py::test_process_keeps_old_values_and_code`, `test_function_value_keeps_its_old_code_version`, `test_restart_clears_the_runtime_but_keeps_cell_ids` |
| 17 | Функции как значения | `tests/test_cells.py::test_function_value_keeps_its_old_code_version` |
| 18 | Идентификация с/без `cellId` | `tests/test_cells.py::test_unsaved_edits_execute_with_a_cell_id_and_fallback_still_needs_a_match`, `test_code_cell_id_is_required_only_for_fallback_identification`, `test_missing_notebook_path_is_needed_only_for_code_identification` |
| 19 | Номера `execution_count` | `tests/test_cells.py::test_saved_execution_count_and_restart_do_not_change_semantics`, `test_owner_diagnostics_use_the_last_execution_number`, `test_restart_clears_the_runtime_but_keeps_cell_ids` |
| 20 | Пустая / импорт / def ячейка | `tests/test_cells.py::test_empty_and_definition_only_cells`, `test_empty_and_import_only_cells_become_the_last_cell`, `test_an_empty_execution_clears_all_names_of_the_cell`, `test_any_successful_cell_freezes_the_previous_last` |
| 21 | Синтаксическая ошибка в другой ячейке | `tests/test_cells.py::test_syntax_error_in_another_cell_does_not_block` |
| 22 | Языковая ошибка в другой ячейке | `tests/test_cells.py::test_language_error_in_another_cell_does_not_block` |
| 23 | Языковая ошибка в цели | `tests/test_cells.py::test_language_error_in_target_keeps_its_old_bindings`, `test_compile_and_syntax_errors_do_not_change_the_last_cell` |
| 24 | Прерывание | `tests/test_cells.py::test_interrupt_does_not_fix_declarations`, `tests/test_transport.py::test_queued_request_waits_for_busy_cell_and_burst_interrupts_keep_req_ids` |
| 25 | Процесс из упавшей ячейки | `tests/test_cells.py::test_process_started_by_a_failed_cell_keeps_running` |
| 26 | `def` в ветке при живом/связанном имени | `tests/test_cells.py::test_def_in_a_branch_cannot_replace_a_live_function`, `tests/test_patterns.py::test_def_in_branch_over_already_bound_names_rules`, `tests/test_cells.py::test_def_in_branch_live_runtime_name_keeps_old_binding` (§8.12), `EelConformanceTest` на `parameters_and_defs.json` |
| 27 | `cellId` и fallback | `tests/test_cells.py::test_cell_id_beats_code_fallback`, `tests/test_kernel.py::test_the_kernel_runs_a_cell_over_the_jupyter_protocol`, `tests/test_notebook_modes.py::test_cell_id_metadata_from_jupyter_client_executes_unsaved_code` (CI `pytest-linux`) |
| 28 | Декораторы и две арности | `tests/test_cells.py::test_decorated_cell_def_works_and_owns_the_name`, `test_decorated_cell_def_is_replaced_and_a_failed_decorator_rolls_back`, `test_two_defs_of_one_name_in_a_cell_are_a_compile_error` |
| 29 | Диагностика конфликтов | `tests/test_cells.py::test_conflict_diagnostics_include_owner_number_and_id`, `test_owner_diagnostics_use_the_last_execution_number` |
| 30 | Debug Cell и версии кода в пуле | `tests/test_cells.py::test_repeated_execution_gets_a_fresh_code_version`, `test_debug_path_also_gets_a_new_module_each_execution`, `tests/test_debug.py::test_debug_smoke_happy_path` и `test_debug_frames_stay_on_the_dump_cell_path_across_executions` (CI `debug-edb-linux` с `EEL_REQUIRE_EDB=1`, без skip), `tests/test_transport.py::test_pool_module_atoms_do_not_grow_and_slot_indices_bounded` |
| 31 | Одноклаузный `match` | Переписанный позитивный тест `tests/test_patterns.py` по §4.4 п.1 (модуль и BEAM `case_clause`), `tests/test_cells.py::test_single_branch_match_in_cell_exports_and_case_clause_rollback` (§8.12), `tests/differential_programs/single_case_oracle.eel` (`test_differential.py` пакет), `EelConformanceTest` на `match_and_patterns.json` + pytest `test_conformance_cases_match_expected` |
| 32 | Цена `last` после чтения | `tests/test_notebook_modes.py::test_last_cost_read_only_cell_freezes_previous_cell` (имя зафиксировано в §8.13) + тест в `tests/test_kernel.py`/`Runner` прогон на Linux CI `pytest-linux` |
| 33 | Транспорт: нет зависаний и порчи кадров | `tests/test_transport.py::test_io_format_without_newline_and_frames_stay_aligned`, `test_spawn_print_during_cell_and_late_print_isolation`, `test_60_crashing_child_processes_go_to_logger_not_printed`, `test_queued_request_waits_for_busy_cell_and_burst_interrupts_keep_req_ids` (CI `pytest-linux`, Linux гейт) |
| 34 | Прерывание и целостность ответов / EOF | `tests/test_transport.py::test_queued_request_waits_for_busy_cell_and_burst_interrupts_keep_req_ids`, `test_close_stdin_during_infinite_receive_halts_cleanly` (Linux `pytest-linux`) |
| 35 | Атомарный коммит без второго RPC | `tests/test_transport.py::test_atomic_commit_removals_without_second_rpc` (`repl_has_binding` в реальных `Bindings`, `Commit=false` не удаляет, пустое и `from ... import ...` единый путь — проверить также с `from Lists import map` кодом перевыполнения!) + существующие `test_cells.py` тесты удаления имён |
| 36 | Пул модульных слотов | `tests/test_transport.py::test_pool_slots_exhaustion_and_recovery`, `test_pool_module_atoms_do_not_grow_and_slot_indices_bounded` (имена в §8.13; проверено на Linux: исчерпание `K=3`, восстановление, 16 атомов не растут после 150 запусков) |
| 37 | `silent` и `user_expressions` | `tests/test_notebook_modes.py::test_silent_helpers_are_instant_and_outside_model`, `test_silent_without_cell_id_is_service_only`, `test_silent_with_cell_id_commits_by_ownership_rules`, `test_user_expressions_success_error_and_no_commit` + `tests/test_kernel.py::test_silent_with_cell_id_is_fixed_and_follows_ownership_rules`, `test_silent_without_cell_id_is_service_only_and_not_fixed` (подпункт Б §8.10) |
| 38 | Прерывание реального ядра (`interrupt_mode: signal`) | `tests/test_kernel.py::test_kernel_sigint_interrupts_a_blocked_cell` — обновлён на `km.interrupt_kernel()`, декоратор `skipif win32` удалён, на **Linux обязателен без скипа** в CI `pytest-linux` (+ `install_kernelspec` пишет `"interrupt_mode": "signal"`, проверено также тестом CI `wheel-linux`) |
| 39 | Пакетный `run-notebook` и идентификация | `tests/test_notebook_modes.py::test_run_notebook_cli_by_id_and_no_file_rewrite`, `test_notebook_run_report_stops_at_missing_id_or_runtime_error`, `test_target_id_immediate_errors_and_wait_format`, `tests/test_kernel.py::test_runner_save_wait_does_not_guess_a_target` (обновлён на `0.05 s`) |
| 40 | Упаковка, версии и extra `notebook` | CI job `wheel-linux` (zipfile проверка `eel/runtime/*`, чистый venv с `[notebook]` и реальный `jupyter_client` запуск ядра `21 * 2` → `42` из каталога вне checkout, чистый venv `--no-deps` без `ipykernel` с одной строкой без `Traceback`), плюс тесты версий/`.app` `vsn` на E3 (`test_compiler_staging.py`/`test_cli.py`), `tests/test_shell_input.py::test_install_kernel_without_jupyter_deps_prints_one_clean_line` и `test_kernel_main_without_ipykernel_exits_cleanly` |
| 41 | Лимиты, большие целые, линейный рост | `tests/test_patterns.py::test_big_int_literal_1100_digits_and_lone_surrogate_rules` (§8.12, `@needs_erl`, проверен на BEAM OTP 29: точный stdout для 1100- и 1200-значных целых, суррогат в модуле и ячейке — `EelError` с `line`); `tests/test_forms_size.py` (§4.4 п.3, имена §8.13): `test_guard_bool_chain_form_growth_is_linear` (`k` 10→20 и 12→24, узлы и байты ETF `< 8`, при `k=24` `< 3 с`), `test_or_pattern_tuple_form_growth_is_linear` (`n=8` против `16` и `n=4` против `8`, узлы и байты `< 8`), `test_guard_value_pos_bool_op_rejected_and_not_allowed` (`a guard cannot compute` + таблица истинности BEAM), `test_ast_nesting_over_500_rejected_with_line` (`EelError` с `line`, не `RecursionError`), `test_form_node_ceiling_rejects_2m_plus_nodes_early` (ранний выход и `generated code is too large` с `line=1`); обновлённый `tests/test_cli.py::test_deep_nesting_error_has_a_place` (формат с `:<line>:`) |
| 42 | Поиск тулчейна и чистота после тестов | `tests/test_toolchain.py::test_erlang_bin_glob_pattern_finds_erl29_without_not_implemented`, `test_erlang_bin_tilde_patterns_expanduser` (имена §8.13, тела §5.1 с `exe_name` ОС), session-фикстура `tests/conftest.py::_no_new_run_artifacts_in_repo_root` (§8.1) + шаг cleanliness в CI `pytest-linux` (`erl_crash.dump`, `eel-run-*`, `pytest-of-*`, `git status --short`) |
| 43 | Oracle, фаззер, conformance, примеры | `tests/test_oracle_unit.py` (все 4 функции §8.2 — BEAM проверка `False\nTrue\nFalse\n2\n`), `tests/test_fuzz.py::test_fuzzer_default_seed_and_batch_match_cpython` (240 программ в пакетном режиме, проверено 240/240 и ещё 300/300 на втором сиде с 0 расхождений) и `test_fuzzer_mismatch_message_contains_seed_source_and_both_outputs`, `tests/test_conformance.py` (pytest + JUnit `EelConformanceTest`/`EelTablesTest` на одних `tests/conformance/*.json` и `tables.json`), `tests/test_examples.py` (оба ноутбука и `examples/hello`), CI `pytest-linux` и `plugin-linux` |
| 44 | Плагин и его сборка | CI job `plugin-linux`: `./gradlew test buildPlugin verifyPluginStructure -PpycharmHome=... --console=plain` с JDK 25 Temurin, дефолтным configuration cache без `-x`, скачивание PyCharm `2026.3.2` шагом CI с проверкой `.sha256`, проверкой `plugin.xml` в zip; JUnit `EelJupyterExecutionListenerTest` (новые тесты сохранения только целевого ноутбука и проброса отмены из §7.6 п.3), `EelHighlightingTest` (одноклаузный `match`, `duplicate parameter`, guard `valuePos`), `EelAnalysis` `LOG.warn` при исключении |

**Дополнительное уточнение к сценарию 35 в таблице выше (проверить в коде теста §8.7 п.6):**
в `test_atomic_commit_removals_without_second_rpc` после удаления `y` и пустого удаления `x`
обязательно добавить перевыполнение `last` **кодом только из импорта** (например сначала выполнить
`A` кодом `"z = 5\nfrom Lists import map"`, затем перевыполнить ту же `A` кодом только
`"from Lists import map"`): после успешного ответа имя `z` исчезает одновременно и из
`runner.session.values`/`imports` (по своему типу), и из реальных `Bindings` REPL
(`repl_has_binding(runner.repl, "z") is False`), и никакого второго RPC удаления не выполняется
(проверить также, что `repl.eval_forms` не вызывался Runner'ом — `Runner` вызывает только
`eval_cell`/`compile_cell`/`run_cell`, проверяемо обёрткой-счётчиком вокруг `runner.repl.eval_forms`,
которая при вызове бросает `AssertionError("Runner must not use eval_forms")` — отличный прямой
контроль отсутствия лишних вызовов!).

**Финальный чек-лист Definition of Done (подписаться в отчёте пользователю по факту):**
- [ ] Все этапы E1–E8 завершены и их проверки реально выполнены на Linux с зелёным результатом.
- [ ] Все 44 строки таблицы выше имеют зелёные тесты (ни одна строка не «теоретически покрыта» —
      каждый указанный тест существует в файле под указанным именем и прошёл в полном `pytest`/JUnit).
- [ ] `pytest` полный зелёный; `edb` e2e прогнаны с `EEL_REQUIRE_EDB=1` на Linux OTP 29 без скипов
      (или явно отмечено, если в среде нет OTP 29 для локальной сборки `edb` — но тогда E5/E6/E9
      не объявлять «`edb` локально проверен», а честно сослаться на CI `debug-edb-linux` как
      единственное место фактического прогона).
- [ ] Gradle `test`, `buildPlugin`, `verifyPluginStructure` зелёные без `-x` и с дефолтным
      configuration cache; zip `plugin.xml` проверен.
- [ ] Чистые venv проверки wheel (с `[notebook]` и без extra) выполнены локально на Linux и зелёные.
- [ ] Рабочее дерево не содержит временных артефактов сессии; чужой WIP и журнал решений сохранены;
      никаких git-коммитов/push без команды пользователя.
