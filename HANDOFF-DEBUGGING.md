# HANDOFF: штатная отладка eel-ноутбуков в PyCharm через edb

Дата: 2026-12-08. Статус: **W1+W2 реализованы и проверены end-to-end в Docker (OTP 29).** Код eelang изменён (см. §11); edb не менялся. Windows-транспорт edb неработоспособен (см. §11.1) — отладка через Docker/Linux.
Факты ниже помечены как **[проверено]** (запускал / читал декомпилированный код) или **[вывод]** (инженерная оценка — перепроверить).

## 1. Задача

Запросы пользователя (по порядку):

1. «попробуй прикрутить штатную отладку пайчарм (из jupyter ноутбука)»
2. «попробуй использовать Saved Games/edb»
3. «сначала поисследуй саму возможность»
4. «поставь rebar3 из исходников в Saved Games/rebar3-main» — сделано (см. §4)

Итог: Debug Cell / брейкпоинты в ячейках / шаги / переменные в обычном UI Jupyter-ноутбука PyCharm,
а на стороне BEAM отладчик — `edb` (DAP поверх `erl_debugger`). Пользователь просил сначала исследовать,
поэтому **до начала изменения кода нужно показать ему выводы и получить добро на план** (§7).

Пользователь пишет по-русски — отвечать по-русски.

## 2. Вердикт исследования

**Возможно [вывод], но это не «прикрутить», а три куска работы.** Транспорт в PyCharm от языка не зависит,
а вот исполнение ячеек eel сегодня отлаживать нельзя в принципе.

```
PyCharm 2026.3 (штатный Jupyter UI + платформенный DAP-клиент intellij.platform.dap)
   │  Jupyter control/iopub: debug_request / debug_reply / debug_event  (внутри — обычный DAP JSON)
eel kernel (Python, eel/kernel.py) — нужен do_debug_request: мост Jupyter-DAP ↔ stdio DAP
   │  stdio, framing "Content-Length: N\r\n\r\n{json}"
edb dap (узел отладчика)
   │  Erlang-распределение: attach(node, cookie)   — или edb_core прямо в узле REPL: edb:attach(node())
узел REPL (eel/repl.escript): запуск с +D, ячейки компилируются в модули в памяти
```

Почему ячейки нельзя отлаживать сейчас: `eel/repl.escript` исполняет ячейку через `erl_eval:exprs(Forms, Bindings)`.
Это интерпретатор абстрактных форм — нет BEAM-кода, `erl_debugger` (и значит edb) там останавливаться не умеет.
Модули из `.eel`-файлов при сборке проекта компилируются с `debug_info` и `.eel`-строками (`eel_compile.escript:228`) — их отлаживать можно.

## 3. Установленные факты

### 3.1. Окружение [проверено]

| Что | Где |
|---|---|
| Erlang/OTP 29, ERTS 17.1.2 | `C:\Program Files\Erlang OTP\bin` — **нет в PATH** (ни user, ни machine) |
| `erl_debugger` (EXPERIMENTAL, с OTP 28) | `lib\kernel-11.0.4`; доки `doc\html\erl_debugger.md` |
| PyCharm 2026.3 | `C:\Users\abetkin\Videos\PyCharm` (конфиг `%LOCALAPPDATA%\JetBrains\PyCharm2026.3`) |
| IntelliJ IDEA (в ней javap и декомпилятор) | `C:\Users\abetkin\Videos\IntelliJ IDEA` |
| javap | `C:\Users\abetkin\.jdks\jbr-25.0.5.1\bin\javap.exe` |
| декомпилятор (Fernflower) | `IntelliJ IDEA\plugins\java-decompiler\lib\java-decompiler.jar` |
| eelang venv (Python 3.15, ipykernel 7.4.0, debugpy 1.8.22 как зависимость) | `eelang\.venv` |

### 3.2. eelang (взято из кода, не запускалось в IDE)

- `eel/kernel.py`: `EelKernel(Kernel)` — наследует `ipykernel.kernelbase.Kernel`, `language_info.name = "python"`,
  kernelspec `name: "eel"`, `language: "python"`. `do_debug_request` не реализован — базовый обработчик кидает `NotImplementedError`.
- Ячейка компилируется в `fun(Names…) -> Body, {eel_cell, Value, Pairs} end(Names…)` и исполняется в отдельном
  процессе через `erl_eval`. Состояние имён живёт в Python (`Session`), значения — в `Bindings` эскрипта.
- Ошибка времени выполнения не несёт позиции; print копится в словаре процесса и отдаётся одной рамкой после ячейки.
- В `pycharm-plugin` (id `eel.ide`) нет ни одного отладочного расширения — только статический анализ.

### 3.3. BEAM: `erl_debugger` и модуль только в памяти [проверено запуском]

Проба: `<R>\beam\dbg_probe.escript` (запуск `escript dbg_probe.escript`, вторая строка `%%! +D -noshell`).

- `erl_debugger:supported()` → `true` при `+D`; `instrumentations()` → `#{line_breakpoint => true}`.
- Модуль из `compile:forms(Forms, [debug_info, beam_debug_info, beam_debug_stack, return, {source, "…"}])`
  + `code:load_binary/3` (файла на диске нет) — **брейкпоинты ставятся и срабатывают**.
- Строки для брейкпоинтов берутся из аннотаций строк в формах (`erl_debugger:breakpoints(Mod, run, 2)` → `#{5 => false, 6 => false, 7 => false}`).
- `code:get_debug_info(Mod)` → `[{Line, #{frame_size => …, vars => [{<<"A">>, {x,0}}, …], calls => […]}}]` — имена переменных построчно сохраняются.
- Событие: `{debugger_event, Session, {breakpoint, Pid, MFA, Line, Resume}}`.
- **Ловушка:** процесс в статусе `waiting`; `erl_debugger:stack_frames/2` вернёт `running`, пока не сделать `erlang:suspend_process(Pid)` (edb так и делает — замораживает весь узел). Кадры: `erts_internal:breakpoint/4`, `<breakpoint>` (там лежат сохранённые X-регистры), пользовательский кадр `{Mod, F, A}` с line.
- Повторная остановка на следующей строке работает (шаг = временный брейкпоинт + Resume).

### 3.4. edb

- Два приложения `edb_core` и `edb`, внешних зависимостей нет (`rebar.lock` = `[]`). DAP-сервер: `edb dap`, stdio,
  `open_port({fd, 0, 1}, …)` — **[проверено]** такой порт на Windows открывается.
- Требования: OTP 28+, узел отлаживаемый с `+D`, модули с `debug_info`, `beam_debug_info`, `beam_debug_stack`.
- `attach` в DAP: аргументы вложены в `config`: `{"config": {"node": "имя@хост", "cookie": "атом", "cwd": "…", "stripSourcePrefix": "…"}}`.
  После attach edb сам делает `edb:pause()` (замораживает ВЕСЬ узел) и шлёт событие `initialized`; `configurationDone` возобновляет.
  Состояния: `configuring` → `attached`; `setBreakpoints` валиден в обоих.
- `setBreakpoints`: работает только с `source.path` (без `path` — crash); модуль = базовое имя файла без расширения
  (`edb_dap_language_erlang:source_to_modules/3`). То есть `<cwd>/cell_1.eel` ↔ модуль `cell_1`.
- Возможности (`edb_dap_request_initialize:capabilities/0`): line/function breakpoints, threads, stackTrace, scopes,
  variables, evaluate, next/stepIn/stepOut/continue/pause, launch/attach/disconnect, `supportsClipboardContext`.
  **Нет:** условные брейкпоинты, logpoints, setVariable, stepBack, evaluateForHovers, exception-фильтры (`exceptionBreakpointFilters => []`).
- `sourceReference` не используется — источник обязан иметь `path`.
- Evaluate — компиляция **Erlang**-выражения с переменными кадра (`edb_expr`, `edb_server_eval`), не eel-синтаксис.
- Windows: готовых релизов нет («Windows is not supported yet»), CI только ubuntu/macos. В коде есть win32-ветки
  (`edb_dap_request_disconnect:kill_win_process`, binary-режим stdin/stdout). **[проверено] собирается**, **[не проверено] работает в рантайме**.
- `edb:attach(node())` — attach к собственному узлу формально разрешён (`nonode@nohost` → ok) [не проверено на практике].

### 3.5. PyCharm 2026.3: как устроена штатная отладка [проверено декомпиляцией]

JAR'ы: `plugins\jupyter-plugin\lib\modules\intellij.jupyter.{core,py,py.dap,psi,execution}.jar`,
`lib\intellij.platform.dap.jar`, `plugins\python-dap\lib\intellij.python.dap.jar`.

**Гейты кнопки Debug Cell** (`JupyterDebugAction`, `intellij.jupyter.py.jar`):
- ячейка CODE, `Interval.getLanguage() == PythonLanguage.INSTANCE`, `JupyterCellTypeProvider.isDebugActionSupported()` (для code-ячеек true).
  Язык ячейки = `notebook.getLanguage()?.baseLanguage ?: it`; для eel-ноутбука (kernelspec language=python) это `JupyterPyDialect` → base = Python. **Проходит.**
- `JupyterPyDebugRunnerProvider.Companion.createDebugSession`: нужен модуль с Python SDK (null допустим), сессия ядра,
  затем первый подходящий провайдер из EP `com.intellij.jupyter.core.jupyter.notebookDebugRunnerProvider`.
- Провайдеры по порядку: `JupyterPyDapDebugRunnerProvider` (`order="first"`: `isPyNotebook` && (удалённый сервер || sdk != null && уровень >= 3.9 && бэкенд == DEBUGPY)),
  `PydevJupyterDebugRunnerProvider`, `DeprecatedJupyterPyDapDebugRunnerProvider`. Дефолтный бэкенд — DEBUGPY.
- `isPyNotebook` не смотрит ни SDK, ни capability ядра. Ничто не проверяет `kernel_info.debugger`.
- **[вывод]** в eel-ноутбуке кнопка Debug Cell доступна уже сейчас; нажатие уходит в ядро как `debug_request` и падает на `NotImplementedError`. В IDE не пробовал.
- Брейкпоинт `JupyterLineBreakpointType` (`"jupyter-line"`): разрешён в любом Jupyter-документе; `canPutAt` требует, чтобы PSI-элемент в строке имел язык ровно `PythonLanguage`.

**Транспорт** (`JupyterPyDapAdapterHandle`, `intellij.jupyter.py.dap.jar`): реализует платформенный `DebugAdapterHandle`
(`getInput()/getOutput()/disconnect()`), процесса не запускает. DAP-JSON заворачивается в Jupyter `debug_request`
(control-канал), ответы приходят `debug_reply`, события `debug_event`. **От языка не зависит.**

**Платформа** `intellij.platform.dap` (public-модуль, всё `@ApiStatus.Experimental`):
- EP: `com.intellij.platform.dap.debugAdapterSupportProvider`, `com.intellij.platform.dap.launchArgumentsProvider`.
- `DebugAdapterDescriptor`: abstract `launchDebugAdapter`, `getBreakpointsDescription`; open `getCustomization`, `createXDebugProcess`.
- `DapCustomization`: breakpoints (`initBreakpointsCustomWay`, доп. хендлеры), sources (`DapVirtualFileResolver.resolve(path)` / `getAdapterPath(file)`),
  expression (editors provider, evaluator), presentation, execution UI, runInTerminal, startDebugging.
- Старт сессии: `initialize` → `launch`/`attach` → по событию `initialized`: `setBreakpoints` (по каждому файлу),
  `setFunctionBreakpoints`, `setExceptionBreakpoints`, `configurationDone`, затем `threads`.
- `sourceReference` платформенным клиентом **не читается** — адаптер обязан отдавать `source.path`.
- `CommandLineDebugAdapterHandle(GeneralCommandLine)` — запуск stdio-адаптера как процесса.
- `DapProcessStarter` public — сессию можно запустить программно без `DapProgramRunner`.

**Jupyter-клей** (`JupyterPyDapAdapterDescriptor`): брейкпоинты `JupiterLineBreakpointType`/`JupyterExceptionBreakpointType`
(дефолтный exception-брейкпоинт — `BaseException`), `initBreakpointsCustomWay() = true`, sources = `JupyterPyDapVirtualFileResolver`,
expression = `PyDebuggerEditorsProvider`. `JupyterPyDapDebugProcess.sessionInitialized`:
1. `dumpAll()` → DAP-запрос `dumpCell` для каждой исполненной ячейки (`JupyterPyDapExecutedCellStore`, заполняется `JupyterPyDapExecutionListener`);
2. `initBreakpoints()` → `JupyterPyDapBreakpointHandler.registerBreakpoint` → `setBreakpoints` с **относительной строкой ячейки**
   (`sourcePosition.line - interval.firstContentLine + 1`) на `JupyterPyDapCellFile(sourcePath)`;
3. тихая ячейка `import debugpy\ndebugpy.debug_this_thread()` и затем сама ячейка.
При включённом DAP-логировании шлётся ещё тихая Python-ячейка настройки debugpy-логов.

**Видимость модулей**: `intellij.jupyter.core` — public; `intellij.jupyter.py` — **internal** (EP `notebookDebugRunnerProvider`
объявлен именно там) — доступ стороннего плагина к нему не гарантирован.

## 4. Что сделано руками

1. **rebar3 3.28.1** собран из исходников (оффлайн, без сети): `C:\Users\abetkin\Saved Games\rebar3-main\rebar3-main\`
   → `rebar3` (escript), `rebar3.cmd`, `rebar3.ps1`. Все три запускаются: `rebar 0.0.0 on Erlang/OTP 29 Erts 17.1.2`
   (`0.0.0` — потому что распакованный zip, не git-клон; косметика).
2. **edb** собран штатно: `rebar3 escriptize` в `C:\Users\abetkin\Saved Games\edb` →
   `_build\default\bin\edb` (+ `edb.cmd`), чисто даже с `warnings_as_errors`. `_build` в .gitignore.
   Раньше собрал его же вручную через `erlc` в `<R>\beam\build\` — больше не нужно.
3. Декомпилированы отладочные классы PyCharm в `<R>\src\{pydap,pydebug,coredebug,platformdap}`, дескрипторы плагинов в `<R>\xml\`.
4. Проба `erl_debugger` — `<R>\beam\dbg_probe.escript`.

`<R>` = `C:\Users\abetkin\AppData\Local\Temp\eel-debug-research` — **временная папка, может быть вычищена** (рецепт пересборки в §9).

PATH, переменные окружения и файлы вне этих папок не трогал.

## 5. Что НЕ сделано

1. **DAP smoke test edb на Windows не написан и не запущен** (черновик в §8): initialize → attach → брейкпоинт → stopped → stackTrace/scopes/variables.
2. Разбор IDE-стороны: поток запросов и контракт ядра — **получен** (итог в §6-A); переменные/evaluate — **не получен** (вопросы и файлы в §6-B).
3. В живом PyCharm ничего не запускалось: доступность кнопки и поведение на eel-ядре — вывод из кода.
4. Кода eelang/edb не менял; планы §7 не согласованы с пользователем.

## 6. Открытые вопросы IDE-стороны (дочитать по декомпилированному)

Файлы в `<R>\src\pydap\com\intellij\jupyter\py\dap\`. Два класса не декомпилировались (NPE в Fernflower) — читать javap'ом:
`impl\JupyterPyDapDebugProcess`, `impl\adapter\JupyterPyDapAdapterHandle`.

**A. Поток запросов — РАЗОБРАНО [проверено декомпиляцией]. Контракт ядра:**

Последовательность при Debug Cell:

1. Только если включены DAP-логи и сервер локальный — тихая `execute_request` с Python-кодом настройки логов debugpy (не фатально).
2. DAP `initialize` (таймаут 10 с; из аргументов важно `adapterID: "JupyterPythonDap"`, `pathFormat: "path"`). Ответ обязан быть `success: true`, иначе `DapInitializationException`.
   Все поля `Capabilities` необязательны; нужно `supportsConfigurationDoneRequest: true` (иначе шлётся пустой `setExceptionBreakpoints` и не шлётся `configurationDone`).
3. DAP `attach` (таймаут 20 с) с аргументами **ровно** `{"justMyCode": true|false, "request": "attach"}`. Всегда `attach`, никогда `launch`, других ключей нет.
4. По событию `initialized` от ядра: `setExceptionBreakpoints` (если есть exception-брейкпоинты), `configurationDone`, `threads`.
5. `JupyterPyDapDebugProcess.sessionInitialized`: `dumpAll()` → по одному `dumpCell` на каждую исполненную в сессии ядра ячейку плюс текущую:
   `{"command": "dumpCell", "arguments": {"code": "<текст ячейки>"}}` → **обязателен** ответ `success: true`, `body: {"sourcePath": "<путь>"}`.
   Ошибка `dumpCell` фатальна: сессия останавливается (`debugger.disconnected`) до всякого исполнения.
   Затем `initBreakpoints()` → `setBreakpoints` (+ `setExceptionBreakpoints` с фильтром `"userUnhandled"`) и ожидание подтверждений.
6. `JupyterDapDebugCellTask`: `interrupt_request` (2 с, ошибки игнорируются) → **обязательная** тихая `execute_request`
   `"import debugpy\ndebugpy.debug_this_thread()"` (не `FinishedSuccessfully` → ячейка не исполняется вообще) → обычный `execute_request` ячейки → тихая `"pass"` (2 с, ошибки игнорируются).
7. По завершении ячейки: DAP `disconnect` (без `terminate`, таймаут 2 с), затем ещё `interrupt_request`.

Из пяти кастомных запросов (`dumpCell`, `debugInfo`, `inspectVariables`, `richInspectVariables`, `copyToGlobals`) реально вызывается **только `dumpCell`**; остальные объявлены, но нигде не используются.

Правила форматов:

- `dumpCell.sourcePath` обязан быть синтаксически валидным путём для `java.nio.file.Paths.get` на ОС IDE
  (на Windows `<`, `>`, `:` и т.п. не пройдут — `<ipython-input-1>` нельзя). Файл на диске не нужен. Путь должен быть **уникальным на ячейку**
  (одинаковые пути → брейкпоинты остальных ячеек молча пропускаются).
- `setBreakpoints` приходит с `source = {name, path}`, где `path` = `sourcePath` из `dumpCell` с заменой `\` → `/`; `sourceReference` не используется.
  Строка — 1-based **внутри ячейки** (`notebookLine0 − firstContentLine + 1`).
- `stackTrace`: кадр резолвится по `source.path` **точным** совпадением с нормализованным `sourcePath` (здесь замены `\`→`/` уже нет),
  затем `notebookLine = cellInterval.lines.first + frame.line` → `frame.line` 1-based внутри ячейки.
  Путь к настоящему `.ipynb` не годится: документ `.ipynb` в PyCharm — синтетический `#%%`-текст, не JSON.
- `stopped`: PyCharm шлёт `threads`, затем `stackTrace`. `JupyterPyDapPresentationFactory.createSuspendContext` берёт **только `threads[0]`**
  (остальные потоки отбрасывает, `activeThread` игнорирует) → остановленный процесс обязан стоять первым в ответе `threads`.
  Непустой `stopped.hitBreakpointIds`, не совпавший с брейкпоинтом IDE, приводит к автопродолжению → проще не слать.
- Событие `terminated` от адаптера немедленно останавливает сессию.

Python-специфика, не закрываемая ответами DAP (деградация, не блок): фильтр имён переменных в `JupyterPyDapStackFrame.computeChildren`
(`_pydevd_bundle`, `pydev_jupyter_vars`, `special variables`, `protected variables`, имена с пробелами); `PythonDapValue` парсит
debugpy-префиксы (`qualifiedType`, `typeSourceFile`, `shape`, `dtype`, `(return)`); для типов `Image`/`Figure`/… шлётся Python-`evaluate`
(ошибки глотаются); редактор выражений и консоль — Python (`PyDebuggerEditorsProvider`, `PythonDebugLanguageConsoleView`), hover — Python PSI.

**A. Исходный список файлов (вопросы закрыты ответами выше):** (`impl\JupyterDapDebugCellTask`, `impl\breakpoints\JupyterPyDapBreakpointHandler`, `JupyterPyDapExceptionBreakpointHandler`,
`impl\JupyterPyDapRunProfile`, `JupyterPyDapDebugRunState`, `JupyterPyDapLaunchArgumentsProvider`, `protocol\JupyterDapProtocolServerKt`, `cells\*`):
- Точный порядок сообщений при Debug Cell; какие аргументы кладутся в `attach` (connect/pydevd/clientIDE/…).
- Обязателен ли успех `dumpCell`/`debugInfo`, или ошибка просто логируется. Какой `sourcePath` шлёт PyCharm и что ждёт в ответе.
- Как `JupyterPyDapVirtualFileResolver` превращает `source.path` из `stackTrace` в ячейку: какой формат пути нужен, чтобы подсветилась строка в нужной ячейке.
- Когда шлётся `disconnect`; что происходит по `stopped` и по завершении ячейки.

**B. Переменные и evaluate** (`impl\JupyterPyDapStackFrame(+Kt)`, `JupyterPyDapFrameAccessor`, `JupyterPyDapValue`, `JupyterFreshDapVariable`,
`JupyterFreshLazyDapVariable`, `JupyterFreshStructuredDapVariable`, `JupyterSpecialVariablesGroup`, `JupyterPyDapEvaluation`, `JupyterPyDapPresentationFactory`):
- Сколько скоупов и с какими именами ожидаются (позиция или имя), какие поля `variables` читаются.
- Что захардкожено под Python (Special Variables, типы list/dict/DataFrame, `inspectVariables`/`richInspectVariables`/`copyToGlobals`).
- Как формируются `evaluate` (hover/watch/repl, frameId) и не отбивается ли eel-синтаксис на клиенте.

Референс ядерной стороны Jupyter-DAP — `ipykernel\debugger.py` в `.venv\Lib\site-packages` (`debug_request`, `dump_cell`, `debug_info`).

## 7. План работ (предложить пользователю, после добра — делать)

- **W1. REPL: ячейка → модуль в памяти.** `-module(eel_cell_N)` + экспортируемая функция с видимыми именами как аргументами,
  результат `{eel_cell, Value, Pairs}`; опции `debug_info, beam_debug_info, beam_debug_stack, {source, Путь}`; строки = строки исходника ячейки;
  `code:load_binary`, запуск в отдельном процессе. Эскрипт стартует с `+D` и `-name … -setcookie …`.
  Следить за семантическими отличиями от `erl_eval` (тесты `tests/test_cells.py`, `tests/test_kernel.py`).
- **W2. Ядро: `do_debug_request` — мост.** Запуск `edb dap` как сабпроцесса; `debug_request.request` → stdin; stdout → `debug_reply`/`debug_event`.
  По контракту из §6-A мост обязан:
  1. отвечать на `initialize` (пробросить в edb, добавить `supportsConfigurationDoneRequest: true`);
  2. подменить аргументы `attach` `{justMyCode, request}` на формат edb `{config: {node, cookie, cwd}}`; по ответу edb послать событие `initialized`;
  3. **сам** отвечать на `dumpCell`: запомнить `code → sourcePath` (уникальный, валидный для `Paths.get`, с `/`, например `C:/<temp>/eel_cells/eel_cell_<N>.eel`);
  4. `setBreakpoints` пробрасывать так, чтобы базовое имя `source.path` = имя модуля edb (`eel_cell_N` ↔ `eel_cell_N.eel`, §3.4);
  5. `threads`: переставлять остановленный процесс на индекс 0; из `stopped` убирать `hitBreakpointIds`;
  6. `stackTrace`: `source.path` приводить ровно к `sourcePath` из `dumpCell` (с `/`), строка — 1-based внутри ячейки
     (проще всего компилировать модуль ячейки сразу с `{source, <тот же путь с />}` и правильными строками форм);
  7. в `do_execute` перехватывать тихие ячейки **до** `Runner.run`: `"import debugpy\ndebugpy.debug_this_thread()"` → `status: "ok"` (сейчас eel вернёт ошибку и PyCharm отменит ячейку),
     `"pass"` → `ok`, скрипт настройки логов debugpy → `ok`; `interrupt_request` в простое должен проходить без последствий
     (проверить `eel/repl.py`: что делает `ErlangRepl` с незапрошенной строкой `INT no cell running`).
- **W3. PyCharm-сторона.** По идее ноль изменений. Если что-то Python-специфичное мешает (рендер значений, evaluate, `canPutAt`) — точечные правки в `pycharm-plugin`.
- **W4. Ограничения edb, о которых надо сказать пользователю:** evaluate понимает Erlang, а не eel (либо переводить выражение компилятором eel,
  либо честно отдавать ошибку); нет условных брейкпоинтов/logpoints/setVariable/stepBack; exception-брейкпоинтов нет (а дефолтный `BaseException` в PyCharm включён).

Альтернатива, если Python-клей окажется непробиваемым [вывод]: собственный плагин на **public** EP платформы
(`debugAdapterSupportProvider` + `launchArgumentsProvider`, `CommandLineDebugAdapterHandle` для `edb dap`,
свой тип брейкпоинтов и `DapVirtualFileResolver` для ячеек). Это уже не «штатная» кнопка из ноутбука.

Риски по убыванию: edb на Windows в рантайме не проверен; согласование форматов источников; Python-специфика клея;
переписывание REPL; edb замораживает весь узел (REPL не отвечает на interrupt, пока стоит пауза);
`erl_debugger` и `intellij.platform.dap` — experimental API.

## 8. Черновик smoke test (не запускался)

Положить оба файла в `<R>\beam\`, запускать `python -I dap_smoke.py`. Именованный узел слушает TCP-порт —
Windows может спросить про брандмауэр.

`debuggee.escript`:

```erlang
#!/usr/bin/env escript
%%! +D -noshell -name eelprobe@127.0.0.1 -setcookie eelprobe
main(_) ->
    {ok, cell_1, Bin, []} = compile:forms(cell_forms(), [debug_info, beam_debug_info, beam_debug_stack, return, {source, "cell_1.eel"}]),
    {module, cell_1} = code:load_binary(cell_1, "cell_1.eel", Bin),
    io:format("READY~n"),
    loop().
loop() ->
    case io:get_line("") of
        eof -> halt(0);
        "run\n" -> spawn(fun() -> io:format("RESULT ~p~n", [cell_1:run(20, 3)]) end), loop();
        _ -> loop()
    end.
cell_forms() ->
    [{attribute, 1, module, cell_1}, {attribute, 1, export, [{run, 2}]},
     {function, 4, run, 2, [{clause, 4, [{var, 4, 'A'}, {var, 4, 'B'}], [],
        [{match, 5, {var, 5, 'C'}, {op, 5, '+', {var, 5, 'A'}, {var, 5, 'B'}}},
         {match, 6, {var, 6, 'D'}, {call, 6, {atom, 6, double}, [{var, 6, 'C'}]}},
         {tuple, 7, [{var, 7, 'C'}, {var, 7, 'D'}]}]}]},
     {function, 9, double, 1, [{clause, 9, [{var, 9, 'X'}], [], [{op, 10, '*', {var, 10, 'X'}, {integer, 10, 2}}]}]}].
```

`dap_smoke.py`:

```python
import json, os, queue, subprocess, threading, time

ERL_BIN = r"C:\Program Files\Erlang OTP\bin"
EDB = r"C:\Users\abetkin\Saved Games\edb\_build\default\bin\edb"
HERE = os.path.dirname(os.path.abspath(__file__))
NODE, COOKIE = "eelprobe@127.0.0.1", "eelprobe"

def frames(stream, out):
    while True:
        length = None
        while True:
            line = stream.readline()
            if not line:
                out.put(None); return
            if line in (b"\r\n", b"\n"):
                break
            if line.lower().startswith(b"content-length:"):
                length = int(line.split(b":")[1].strip())
        out.put(json.loads(stream.read(length)))

def send(proc, msg):
    body = json.dumps(msg).encode()
    proc.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body); proc.stdin.flush()

def wait(q, pred, timeout=20):
    end = time.time() + timeout
    while True:
        left = end - time.time()
        if left <= 0:
            raise TimeoutError("timeout")
        msg = q.get(timeout=left)
        if msg is None:
            raise EOFError("adapter closed")
        print("<<", json.dumps(msg)[:700])
        if pred(msg):
            return msg

env = dict(os.environ, PATH=ERL_BIN + os.pathsep + os.environ["PATH"])
gee = subprocess.Popen([os.path.join(ERL_BIN, "escript.exe"), os.path.join(HERE, "debuggee.escript")],
                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
print("debuggee:", gee.stdout.readline())
dap = subprocess.Popen([os.path.join(ERL_BIN, "escript.exe"), EDB, "dap"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                       stderr=open(os.path.join(HERE, "edb.stderr.log"), "wb"), env=env)
q = queue.Queue()
threading.Thread(target=frames, args=(dap.stdout, q), daemon=True).start()
seq = 0

def request(command, arguments):
    global seq
    seq += 1
    send(dap, {"type": "request", "command": command, "arguments": arguments, "seq": seq})
    return wait(q, lambda m: m.get("type") == "response" and m.get("request_seq") == seq)

request("initialize", {"adapterID": "edb", "clientID": "probe", "linesStartAt1": True, "columnsStartAt1": True, "pathFormat": "path"})
request("attach", {"config": {"node": NODE, "cookie": COOKIE, "cwd": HERE}})
request("setBreakpoints", {"source": {"name": "cell_1.eel", "path": os.path.join(HERE, "cell_1.eel")}, "breakpoints": [{"line": 5}]})
request("configurationDone", {})
gee.stdin.write(b"run\n"); gee.stdin.flush()
stopped = wait(q, lambda m: m.get("type") == "event" and m.get("event") == "stopped")
tid = stopped["body"]["threadId"]
request("threads", {})
fid = request("stackTrace", {"threadId": tid})["body"]["stackFrames"][0]["id"]
vr = request("scopes", {"frameId": fid})["body"]["scopes"][0]["variablesReference"]
request("variables", {"variablesReference": vr})
request("next", {"threadId": tid})
wait(q, lambda m: m.get("type") == "event" and m.get("event") == "stopped")
request("continue", {"threadId": tid})
request("disconnect", {"terminateDebuggee": False})
gee.kill(); dap.kill()
```

## 9. Рецепты

```bash
export PATH="/c/Program Files/Erlang OTP/bin:$PATH"          # Erlang нет в PATH
REBAR3="C:/Users/abetkin/Saved Games/rebar3-main/rebar3-main/rebar3"
(cd "C:/Users/abetkin/Saved Games/edb" && escript.exe "$REBAR3" escriptize)   # → _build/default/bin/edb
```

Пересборка декомпилированных источников, если `<R>` вычистили (для jar целиком — передать jar, получится jar с .java):

```bash
R="C:/Users/abetkin/AppData/Local/Temp/eel-debug-research"; mkdir -p "$R/classes" "$R/src"
"C:/Users/abetkin/Videos/IntelliJ IDEA/jbr/bin/java.exe" -cp "C:/Users/abetkin/Videos/IntelliJ IDEA/plugins/java-decompiler/lib/java-decompiler.jar" \
  org.jetbrains.java.decompiler.main.decompiler.ConsoleDecompiler -dgs=1 -log=ERROR "$R/classes/<набор .class>" "$R/src/<имя>"
"C:/Users/abetkin/.jdks/jbr-25.0.5.1/bin/javap.exe" -cp "<jar>" -c -p <класс>            # классы с $ — в кавычках
```

`.class` доставать из jar питоном (`zipfile`, запускать с `-I`): из `intellij.jupyter.py.jar` — пакеты
`com/intellij/jupyter/py/debugger/**` и `helper/JupyterPyUtils*`; из `intellij.jupyter.py.dap.jar` — всё; из `intellij.platform.dap.jar` — всё.
Декомпилятор — это Kotlin → Java-подобный код, исходные имена функций лежат в `@Metadata(d2 = {…})`.

## 10. Грабли

- Git Bash превращает `/c` у `cmd.exe` в путь: звать через `cmd.exe //d //c` с `MSYS2_ARG_CONV_EXCL="*"`, либо через PowerShell.
- В декомпиляте опечатка-паттерн: `JupiterLineBreakpointType` в §3.5 означает `JupyterLineBreakpointType`.
- `erlc` для edb: `-include_lib("edb/include/edb_dap.hrl")` требует `-I <edb>/apps`.
- У rebar3 в глобальном конфиге прописан прокси `127.0.0.1:9119` (`~/.config/rebar3/rebar.config`); в offline-режиме это даёт безвредные строки `httpc:set_options failed … inets_not_started`.
- escript: флаги эмулятора — вторая строка `%%! …`; `+D` работает, `erl_debugger` без него вернёт `supported() = false`.
- `erl_debugger:stack_frames` → `running`, пока процесс не `suspend_process`.
- edb пишет лог в `filename:basedir(user_log, "edb")` и на stderr.
- Тесты eelang пропускаются без `erl` в PATH (`tests/platform_support.py`).
- В репозитории eelang есть чужие незакоммиченные изменения: `examples.ipynb` (M), `aa.ipynb`, `.ipynb_checkpoints/` — не трогать, не коммитить.
- Коммитить/пушить только по явной просьбе пользователя.

## 11. Реализация (W1 + W2) — done, проверено end-to-end

### 11.1. Ключевая находка: Windows-транспорт edb сломан [проверено]

`open_port({fd,0,1})` на Windows режет `\r` (CRT-перевод текстового режима): edb получает
`Content-Length: N\n\n` вместо `\r\n\r\n` и падает с `invalid_data` в
`edb_dap:decode_frames/2`. `io:setopts([binary])` не помогает (порт читает fd 0 напрямую).
**Вывод:** DAP-транспорт edb на Windows неработоспособен без правки edb. Решение — запуск
всей связки (REPL + edb + kernel) в Docker/Linux. Проверено на **OTP 29** (не 28: формат
`code:get_debug_info` в OTP 28 — tuple `{Line,{Calls,Vars}}`, в OTP 29 — map
`#{frame_size,vars,calls}`, который и ждёт edb; CI edb собирает под 29.1, под 28 — ветка `otp-28.0`).

### 11.2. W1: ячейка → модуль в памяти [проверено]

`eel/repl.escript`: узел стартует с `+D`, `-name`/`-setcookie` (через `ERL_FLAGS` из
`repl.py`). Ячейка (`fun(Read…) -> Body end(Read…)`) превращается в модуль
`eel_cell_<N>` (`compile:forms` с `debug_info, beam_debug_info, beam_debug_stack, {source, Path}`,
`code:load_binary`) и запускается в отдельном процессе. Протокол REPL: `{cell,N,Path,Forms}`
(компиляция+запуск), `{compile_cell,N,Path,Forms}` (только компиляция, для отладчика),
`{run_cell,N}` (запуск ранее скомпилированного).

`eel/session.py`: параметры ячейки теперь включают старые версии **присвоенных** имён
(не только читаемых) — в erl_eval их видели bindings, а функция-модуль видит только параметры
(иначе `unbound_var` на «нетронутой» ветке `if`). 498 тестов зелёные.

### 11.3. W2: мост `eel/debug.py` [проверено]

`EelDebugBridge` — потокобезопасный прокси Jupyter-DAP ↔ `edb dap` (stdio). `do_debug_request`
на control-потоке, `do_execute` на shell-потоке (ipykernel — раздельные потоки), оба говорят с
edb через один lock.

Важный нюанс: `attach` **замораживает весь узел** REPL (edb:pause), поэтому компилировать
ячейку в `dumpCell` нельзя (REPL не отвечает). Решение — **отложенные брейкпоинты**:
* `dumpCell` — только резервирует sourcePath (`<cwd>/eel_cell_<N>.eel`), без обращения к REPL;
* `setBreakpoints` — запоминается локально, отвечает `verified: true`;
* `do_execute` — компилирует ячейку (модуль загружен, узел уже возобновлён), применяет
  брейкпоинт через `apply_breakpoints`, затем запускает.

Прочие правки: `attach` переписывает `{justMyCode,request}` → `{config:{node,cookie,cwd}}`;
`{source, Path}` при компиляции — **абсолютный** путь (иначе edb склеивает относительный с
рабочей директорией REPL, а не с cwd attach); `threads` переставляет остановленный процесс
на индекс 0; `stopped` без `hitBreakpointIds`; `initialize` гарантирует
`supportsConfigurationDoneRequest: true`; тихие ячейки (`pass`, `import debugpy…`) в
`do_execute` перехватываются и отвечают `ok`.

End-to-end smoke-тест (Docker, `erlang:29` + edb из `rebar3 escriptize`): initialize → attach
→ dumpCell/setBreakpoints (узел ещё заморожен) → configurationDone → execute → stopped(line 3)
→ threads (reordered) → stackTrace (source.path == sourcePath) → scopes → variables (X=20,Y=3)
→ continue → disconnect — **прошёл**.

### 11.4. Как запускать (Docker)

Контекст сборки: `C:\Users\abetkin\AppData\Local\Temp\eel-debug-docker` (Dockerfile
`FROM erlang:29`, портабельный rebar3 escript, исходники edb, smoke/).
```bash
docker build -t eel-debug .   # → edb в /build/edb/_build/default/bin/edb
docker run --rm -v "<eelang>:/eelang" -v ".../smoke:/smoke"   -e PYTHONPATH=/eelang -e EEL_EDB=/build/edb/_build/default/bin/edb   eel-debug python3 /smoke/w2_bridge_test.py
```
`EEL_EDB` — путь к escript edb (или `edb` в PATH). Примечание: `requires-python >= 3.15`
оказался декларативным — код работает на Python 3.13 (в образе).

### 11.5. Что осталось (W3/W4)

* **W3**: в живом PyCharm не проверено (доступность кнопки, реальный поток debug_request,
  резолвинг ячейки по source.path). Требует запуска kernel+edb в Docker и PyCharm на хосте.
* **W4 (ограничения edb)**: evaluate понимает Erlang, а не eel; нет условных брейкпоинтов/
  logpoints/setVariable/stepBack/exception-брейкпоинтов; edb замораживает весь узел.
* Повторный Debug одной и той же ячейки резервирует новый `eel_cell_<N>` (пока без hash-имён,
  как у debugpy) — для первой версии достаточно.

