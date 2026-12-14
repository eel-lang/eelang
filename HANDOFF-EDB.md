# Handoff: отладчик eel на edb — что проверено и что чинить

Дата: 2026-12-10. OTP 29 (erts 17.1.2), edb 1.0.0 (WhatsApp/edb, escript для OTP 29).
Код репозитория не менялся: все правки ниже проверены как обезьяньи заплатки поверх
существующего кода и предложены как диффы. Старый `HANDOFF-DEBUGGING.md` устарел —
опираться на реализацию (`eel/debug.py`, `eel/kernel.py`, `eel/repl.py`, `eel/repl.escript`,
`eel/session.py`, `eel/emit.py`).

## Как воспроизвести

- edb стоит в `~/.local/share/edb/1.0.0/{edb,otp-28/edb,otp-29/edb}`, симлинк `~/.local/bin/edb`
  указывает на bash-лаунчер.
- Тесты (нужен отдельный venv с pytest и ipykernel; старый был в `/tmp` и умер при перезагрузке):
  `EEL_EDB=$HOME/.local/share/edb/1.0.0/otp-29/edb PYTHONPATH=<venv> <venv>/bin/python -m pytest tests/test_debug.py -p no:cacheprovider`
  → 19 passed.
- Мои драйверы лежат в `/tmp/eel-dbg/` (умирает при перезагрузке):
  - `harness.py` — `Play`: настоящий `Runner.run_debug` + `EelDebugBridge` + edb, лог всех
    сообщений DAP и REPL. Переключатели: `ATTACH_RETRY=ms`, `EEL_FIXES=1`.
  - `brk/corpus.py` + `brk/marks.escript` — куда компилятор ставит маркеры `debug_line`;
    `brk/e2e.py today|fixed` — матрица «точка останова на каждой строке» на настоящем edb.
  - `scn.py` — сценарии живой сессии (`cross_cell`, `re_run`, `crash`, `disconnect`,
    `interrupt`, `pause`, `stepin`). `loop.py` — attach в цикле (написан, не запускался).
  - `brk/fixes.py` — обе правки генератора в виде обезьяньих заплаток.
- Исходники edb тега 1.0.0 скачаны в `/tmp/eel-dbg/edb-src/` (ядро — `apps/edb_core/src`).

## Найденное

| # | Что | Где | Статус |
|---|---|---|---|
| 1 | Официальный `edb` с PATH не запускается: `find_edb` возвращает bash-лаунчер, мост выполняет `escript <лаунчер> dap` (`eel/debug.py:86-91`), stderr уходить в DEVNULL, через 30 с `TimeoutError: edb did not answer initialize` | `eel/debug.py` `find_edb`, `_ensure_started` | проверено; обход — `EEL_EDB=<escript>` |
| 2 | Гонка attach: если узел REPL ещё не поднялся, edb отвечает `success: false` «Node not found», мост всё равно ставит `_attached = True` и возвращает `message: None`; дальше запросы получают «Request sent when it was not expected», ячейка идёт без отладки | `eel/debug.py:254-265` | причина проверена; retry написан, в цикле не прогнан |
| 3 | `disconnect` с `terminateDebuggee: true` убивает узел отладки — то есть REPL ядра: ячейка падает с `repl process exited`, дальше каждая ячейка — `BrokenPipeError`. Мост пробрасывает аргументы IDE как есть (`eel/debug.py:239`); edb рекламирует `supportTerminateDebuggee` и честно выполняет | `eel/debug.py:237-242` | проверено A/B: `true` → ядро мертво; `false`, `{}`, `{restart: false}` → ячейка доходит до конца, вторая сессия работает |
| 4 | Последняя строка ячейки часто не берёт точку останова («Can't set a breakpoint on this line») | `eel/session.py:75`, `98-106` | причина и правка проверены (см. ниже) |
| 5 | Строки `elif` не берут точку останова («Line is not executable») | `eel/emit.py:332-351` | причина и правка проверены |
| 6 | Step Out из функции доводит ячейку до конца вместо возврата в вызывающего — частный случай #4: следующая строка вызывающего — последняя строка ячейки | — | как есть — воспроизведено; с правкой #4 останавливается на месте |
| 7 | Step Into в функцию пользователя работает; в вызов рантайма (`print`, операторы, `eel_rt`) — отказ: «Couldn't determine call target» или «Module eel_rt not compiled with beam_debug_info» (id -32003). Мост возвращает `success: false, message: None` — IDE не получает текста; процесс остаётся на паузе, `next` после отказа работает | `eel/debug.py:268-274` | проверено; fallback не сделан |
| 8 | Мост отвечает на `setBreakpoints` `verified: true` на всё подряд; отказы edb приходят позже событиями `breakpoint` | `eel/debug.py:302-323`, `401-419` | так и задумано |
| 9 | Точка останова внутри тела `def` работает, в том числе когда функцию вызывает другая отлаживаемая ячейка той же сессии (стек показывает `eel_cell_A:'-run/0-fun-0-'/1` → `eel_cell_B:run/N`) | — | проверено |
| 10 | Точка останова в ячейке, которая до сессии выполнялась обычным Run, никогда не срабатывает и не отклоняется: `apply_breakpoints` применяет только путь текущей debug-ячейки, а модуль обычного запуска имеет другой номер и относительный путь `eel_cell_N.eel` | `eel/debug.py:397-419`, `eel/repl.py:91-98` | проверено |
| 11 | Повторный debug-запуск той же ячейки без повторного `setBreakpoints` не останавливает: `_pending_breakpoints` уже выбран. В Locals видны версии имён (`N@3=1`, `N@4=1`) | `eel/debug.py:404` | проверено |
| 12 | Ячейка с константным условием (`n = 2`, затем `if n == 2`) сворачивается при компиляции: маркеры выстраиваются в начало функции, мёртвые строки не принимают точку останова | — | проверено |
| 13 | Краш отлаживаемой ячейки: остановки по исключению нет, ячейка возвращает ошибку, следующая ячейка отлаживается нормально | — | проверено |
| 14 | Interrupt на остановке (`interrupt_paused`) убивает ячейку, ядро живёт | `eel/debug.py:336-346` | проверено |
| 15 | Pause: событие `stopped` без `threadId`; мост ставит процесс ячейки первым в `threads` — работает | `eel/debug.py:348-379` | проверено |
| 16 | `evaluate` понимает только Erlang (пишет в контексте фрейма, первый вызов 0.2–4 с); им удобно «спрашивать» узел (`processes()`, `process_info/2`) | — | проверено |

## Почему строки не берут точку останова (правило)

Точки останова цепляются за инструкции `debug_line`; их ставит `sys_coverage:beam_debug_info/1`
(`/usr/lib/erlang/lib/compiler-10.0.8/src/sys_coverage.erl`), правило в `munge_body` (`:292-322`):

- маркер ставится **перед каждым выражением верхнего уровня в теле** (тело функции, кляузы
  `case`/`if`, `fun`, блока), но только если эта строка ещё **не помечена в текущей цепочке
  вычислений**;
- неатомарные аргументы вызова заворачиваются в блок и получают маркер на своей строке —
  поэтому `len([n])` в последней строке бьётся, а `print(n)` нет.

Всё, что ниже — следствия:

- **Последняя строка.** Обёртка ячейки (`match` в `eel/session.py:98-106`) помечена первой
  строкой ячейки; та уже помечена, нового маркера нет, строка последнего оператора теряется.
- **`elif`.** `emit_if` вкладывает кейсы и помечает вложенный кейс строкой первого `if`
  (`line = s.line`), она уже помечена — строка `elif` не помечается никогда.
- Не берут точку останова и не должны: `else:`, заголовки `case …:`, продолжения многострочных
  операторов (бьётся первая строка оператора), две инструкции на одной строке (один маркер).
- Состояние на остановке — до выполнения строки (`n = 0 / m = n + 5 / n = m * 2` на строке 3
  показывает `M=5, N=0`).

## Предлагаемые правки

Ни одна не применена к репозиторию.

1. `eel/debug.py`, ветка `disconnect` (`:239`):

   ```python
   reply = self._request(command, {"terminateDebuggee": False})
   ```

2. `eel/debug.py`, ветка `attach` (`:254-265`): повторять attach, пока edb не увидит узел
   (прототип — `_attach_with_retry` в `/tmp/eel-dbg/harness.py`); `timeout` через DAP-конфиг
   передать нельзя — edb 1.0.0 отбивает неизвестное поле:

   ```python
   args = {"config": {"node": self.node_name, "cookie": self.cookie, "cwd": str(self.cells_dir)}}
   deadline = time.monotonic() + 5.0
   while True:
       reply = self._request(command, args)
       if reply.get("success") or time.monotonic() >= deadline:
           break
       time.sleep(0.1)
   out = self._to_jupyter_reply(msg, reply)
   error = (out.get("body") or {}).get("error") or {}
   if not reply.get("success") and error.get("format"):
       out["message"] = error["format"]
   self._attached = bool(reply.get("success"))
   ```

   (перенос `if self._pending_config: …` — как было).

3. `eel/debug.py`, `find_edb` / `_ensure_started`: если найденный `edb` — не escript, взять
   `EDB_DISPATCH_DRYRUN=1 edb` (лаунчер печатает путь к escript; проверено: печатает
   `…/otp-29/edb`) или `otp-<major>/edb` рядом с ним; stderr edb писать в лог, а не в DEVNULL.

4. `eel/debug.py`, шаги (`:268-274`): на отказ `stepIn` (id -32003) отправить `next` и вернуть
   его ответ — иначе IDE показывает Step Into как молчаливый отказ.

5. `eel/session.py` (`:75`, `98-106`): пометить обёртку первой строкой последнего оператора.

   ```python
   last_line = tree.body[-1].lineno if tree.body else line
   forms = forms[:-1] + [match_(last_line, whole, forms[-1])]
   ```

6. `eel/emit.py`, `emit_if` (`:332-351`): вложенный кейс помечать строкой его ветки.

   ```python
   case_line = line if index == 0 else b.line
   return [], case_(case_line, subject, [
       clause(b.line, [atom(b.line, "true")], [], then_body),
       clause(line, [atom(line, "false")], [], else_body),
   ])
   ```

Проверка правок 5 и 6: корпус из 36 ячеек (`brk/corpus.py`), `brk/marks.escript` показывает
маркеры в формах, `brk/e2e.py` — на настоящем edb точку останова на каждой строке.

- Как есть: последняя строка отказана в 21 ячейке из 36, `elif` отказан во всех 5; строка `if`
  последним оператором без `else` принимается, но на истинной ветке не срабатывает.
- С правками: ничего не потеряно; не принимаются только `else:` (3 ячейки), `case` (2),
  продолжения многострочных операторов (2), мёртвые строки свёрнутой ячейки.

## Не проверено / не доделано

- Retry attach в цикле (`loop.py`) — не запускался.
- Fallback `stepIn → next` — не реализовывал, только подтвердил, что `next` после отказа работает.
- Locals для всех видов значений (список, словарь, кортеж, бинарник, pid, fun), раскрытие
  сложных значений, `setVariable`.
- Вторая часть сценария `stepin` (изнутри функции, `print`, `len`) — упёрся в мою
  неряшливую сантехнику сценария; известные результаты по Step Into/Out — в таблице #6, #7.
- Проверить, что именно шлёт PyCharm в `disconnect` (JupyterLab шлёт `{restart: false}`).
- Не запускал настоящий `eel kernel` / Jupyter — всё через `Runner` + мост напрямую.
