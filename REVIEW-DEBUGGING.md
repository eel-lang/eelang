# Eel — ревью фичи отладки в Jupyter ноутбуках (коммит `358f393`)

Рабочий документ для автора. Пишу максимально критично, как просили. Состояние на коммите
`358f393` «debugging» (08.12.2026). Всё, что названо дефектом, воспроизведено запуском в
Docker (WSL2, образ `eel-notebook`: Debian 13, OTP 29.1.3, Python 3.13.5, ipykernel 7.4.0,
настоящий `edb` из `edb-src/_build/default/bin/edb`); то, что установлено только чтением
кода, помечено `[вывод]`. Платформа Windows не рассматривалась (по просьбе пользователя);
живого PyCharm не было — контракт IDE установлен по декомпиляту PyCharm 2026.3 двумя
декомпиляторами: Fernflower (`eel-review/decomp/src/`, три класса не осилил) и CFR 0.152
(`eel-review/decomp/cfr-src/`, добил `DapDebugSessionImpl`/`JupyterPyDapDebugProcess`/
`JupyterPyDapAdapterHandle`).

**Как проверялось.** Прочитаны изменённые исходники: `eel/debug.py` (целиком),
правки `eel/kernel.py`/`repl.py`/`repl.escript`/`session.py`. Харнесы — `mini.py`,
`harness.py`, `probe2.py` (настоящие `do_execute`/`do_debug_request`/`do_shutdown` + заглушка
ядра + настоящий edb; логи — `eel-review/out/*.log`). Сетевой пробник `probe_net*.sh`
(два контейнера в одной docker-сети), набор тестов в Docker (HEAD и `before/eel`), пробник
тихих ячеек `probe_flags.py`, пробник двойного `configurationDone` (`probe_double_cd.py`).

## Вердикт

Happy path отладки работает: брейкпоинт останавливает, кадр резолвится в ячейку по
`source.path`, `continue` дорабатывает ячейку, следующая ячейка работает — проверено
сквозным прогоном. Архитектура (ячейка → модуль в памяти с `beam_debug_info`, отложенные
брейкпоинты, потокобезопасный мост) — рабочая, переписывать не нужно.

Но фичу нельзя выпускать как есть, по четырём причинам:

1. **Безопасность: узел REPL стал сетевым сервисом с публичным паролем.** Для отладчика
   узел стартует с распределением (`-name …@127.0.0.1 -setcookie eel`, `repl.py:39-42`);
   epmd (0.0.0.0:4369) и дистрибуционный порт (0.0.0.0:<ephemeral>) слушают **на всех
   интерфейсах** (проверено по `/proc/net/tcp`); cookie — **фиксированный** `"eel"`. Любой
   процесс на той же машине/в том же сетевом пространстве выполняет произвольные команды
   ОС на узле: `rpc:call('eel-<pid>@127.0.0.1', os, cmd, ["…"])` с cookie `eel` прошёл и
   создал файл (воспроизведено); с неверным cookie — отказ. До коммита распределения не
   было вообще (`before/eel` — ни одного сокета). Извне (другой контейнер) TCP до epmd и
   dist-порта открыт, рукопожатие отвергается только из-за случайности: имя узла
   `@127.0.0.1` не проходит проверку адреса на клиентской стороне. Сменить имя на
   резолвимое (что и придётся сделать для любой реальной установки) — и удалённая атака
   с тем же cookie, скорее всего, пройдёт.
2. **Старт «платформенного» пути (flow A) сломан детерминированно — сессия отладки
   сбрасывается на старте.** Мост шлёт синтетическое `initialized` **до** ответа на
   `initialize` (нарушение порядка DAP). Клиент на каждое `initialized` (SharedFlow с
   `replay=1`) пересылает `sendConfiguration` (setBreakpoints → setExceptionBreakpoints →
   configurationDone); любая ошибка там фатальна (`shutdown`). У моста два `initialized` за
   сессию → `configurationDone` шлётся дважды → второй edb отвергает (`Request sent when
   it was not expected`, воспроизведено в `probe_double_cd`) → сессия падает с «Failed to
   sync breakpoints». Плюс `setExceptionBreakpoints` (`userUnhandled`) edb отвергает всегда.
   А flow A — это путь по умолчанию для сетапа «ядро в Docker» (см. §6).
3. **Жизненный цикл сессии отладки не закрыт.** Stop на брейкпоинте не останавливает
   ячейку (она дорабатывает); `do_shutdown` на стоящей ячейке падает `TimeoutExpired`, а
   `debug_bridge.terminate()` не вызывается — утекают edb и REPL; Interrupt на
   брейкпоинте игнорируется, а после Resume убивает ячейку; кнопка Pause останавливает
   все процессы узла, событие `stopped` приходит **без `threadId`** — Resume в IDE
   продолжит не тот поток, и ячейка останется висеть навсегда; кэш ячеек после disconnect
   не чистится — обычный Run той же ячейки идёт по отладочному пути и может запустить
   edb «в никуда».
4. **Мост нечестен с IDE и пользователем.** На любой `setBreakpoints` отвечает
   `verified: true`, выбрасывая вердикт edb («Line is not executable» на неисполняемых
   строках); условия/logpoint/счётчик молча игнорируются edb, но брейкпоинт ставится и
   **срабатывает безусловно** (условие `x == 1` при `x = 20` всё равно остановило —
   воспроизведено); переменные показываются под компиляторными именами (`X`, `Y@1`),
   evaluate понимает только Erlang; тестов на отладку нет вообще, README и SPEC молчат;
   эвристика тихих ячеек глотает настоящий пользовательский код (например, ячейку с
   комментарием `# mention debugpy debug_this_thread` — воспроизведено).

Исправления точечные: случайный cookie и/или bind на loopback, порядок `initialized` (или
очередь `configurationDone` до attach), честный `verified` с вердиктом edb, разбор
disconnect/shutdown/прерывания/pause, чистка кэша, сужение эвристики тихих ячеек.

## Что воспроизведено запуском, что — чтением

| Как установлено | Что |
|---|---|
| Запуском | Happy path; дефекты §1–§5 (все — `mini`/`harness`/`probe2`, логи `out/*.log`) |
| Запуском | Сеть: сокеты 0.0.0.0, rpc с верным/неверным cookie, TCP из второго контейнера, `before/eel` без сокетов (`out/probe-net*.log`) |
| Запуском | Тесты в Docker: HEAD 514/516, `before/eel` 515/516 — падения от окружения, не от коммита (§5.3) |
| Запуском | Тихие ячейки: эвристика глотает пользовательский код (`out/probe-probe_flags.py.log`) |
| Запуском | Двойной `configurationDone`: второй edb отвергает (`out/probe_double_cd.log`) — опора §2 |
| Чтением | Декомпилят PyCharm 2026.3 (Fernflower `decomp/src/` + CFR `decomp/cfr-src/`) — flow A/B, dumpCell, резолвинг кадров, Variables, Stop, таймауты, порядок `sendConfiguration` (§6) |
| [вывод] | Всё, что помечено `[вывод]` по тексту |

## 1. Безопасность: REPL-узел — сетевой сервис с публичным паролем (критично)

До коммита REPL не включал распределение (escript с `%%! +D -noshell`); в коммите
`repl.py:39-42` добавляет `ERL_FLAGS = "-name eel-<pid>@127.0.0.1 -setcookie eel"` — это
нужно, чтобы edb мог attach. Цена:

1. **Cookie фиксированный** — `"eel"` (дефолт `ErlangRepl(cookie="eel")`, `repl.py:25`).
   Cookie — единственная аутентификация классической Erlang-дистрибуции. `eel-<pid>` —
   имя предсказуемо (pid ядра), `@127.0.0.1` — постоянен.
2. **Слушает на всех интерфейсах.** Воспроизведено (`out/probe-net4-a.log`): в
   `/proc/<epmd>/net/tcp` — `tcp 0.0.0.0:4369` (epmd), `tcp6 :::4369`, и
   `tcp 0.0.0.0:33545` (дистрибуционный порт beam). `before/eel` — ни одного сокета
   (`out/probe-net-before.log`: «узел без распределения»).
3. **Локальная атака воспроизведена.** Второй узел с `-setcookie eel` выполнил на узле
   `rpc:call('eel-7@127.0.0.1', os, cmd, ["echo PWNED > /tmp/eel-pwned.txt"])` —
   `RPC=[]` (успех), файл создан («pwned файл создан: True»). С `-setcookie wrong` —
   `{badrpc,nodedown}` (отказ). То есть любой процесс на той же машине (другой Jupyter,
   расширение, другой пользователь) получает произвольные команды ОС от имени ядра.
4. **Удалённая атака не доведена, но защита случайна.** Из второго контейнера epmd
   отвечает (`erl_epmd:port_please` → port), TCP к dist-порту открывается
   (`gen_tcp:connect → {ok,…}`), но `net_adm:ping` → `pang`: имя узла
   `eel-<pid>@127.0.0.1` предъявляется клиенту, который сверяет host-часть имени с
   реальным адресом источника (172.17.0.2 ≠ 127.0.0.1) и рвёт рукопожатие. Попытка
   обойти регистрацией имени в epmd мишени (`attack_bypass.escript`) не сработала
   (epmd закрыл соединение — он проверяет, что регистрирующий узел отвечает на порту).
   Итог: **снаружи сегодня не заходит именно потому, что имя узла — `@127.0.0.1`**. Это
   не осознанная защита, а побочный эффект; любой переход на `@<hostname>`/`@<ip>` (а
   для edb поверх сети он может понадобиться) откроет удалённый доступ с тем же cookie.

Дополнительно: тот же фиксированный cookie использует сам edb при attach — атакующий
процесс на той же машине неотличим от отладчика. `+D` (erl_debugger) и открытый epmd
расширяют поверхность.

**Фиксы (по убыванию важности):** случайный cookie на каждое ядро (секрет на подпроцесс,
не строка в коде) — минимально необходимое; `-kernel inet_dist_use_interface {127,0,0,1}`
и epmd только на loopback (edb attach локальный — сеть ему не нужна); не использовать
`-name` с longname без необходимости. Как минимум задокументировать в README «не
публикуйте порты ядра».

## 2. Порядок сообщений flow A: двойной `initialized` → гарантированный сброс сессии (критично)

`debug.py:198-203`: мост публикует синтетическое `initialized` **сразу после ответа
`initialize` и до `attach`**. Сделано ради flow B (remote-адаптер шлёт `initialize` через
`sendRequestAndWaitForEvent` и без события висит), но ломает flow A — а flow A это путь
по умолчанию для сетапа «ядро в Docker» (§6). Механика сбоя восстановлена полностью по
декомпиляту (`decomp/cfr-src/`, классы, где Fernflower падал) и подтверждена запуском:

1. Клиент обрабатывает **каждое** событие `initialized`. `DapDebugSessionImpl`:
   `sessionInitialized` — это `MutableSharedFlow(replay=1, DROP_OLDEST)`
   (`DapDebugSessionImpl.java:1004`), коллектор `launchConfigurationSender`
   (`:2289`) запускается в `start()` (`:2748`). replay=1 означает, что раннее
   синтетическое `initialized` **не теряется** — оно отдаётся коллектору при подписке.
   На каждый emit коллектор зовёт `breakpointManager.sendConfiguration()` + `threads`.
2. `sendConfiguration` (`DapBreakpointManagerImpl.java:1916`) в порядке: `setBreakpoints`
   (по файлам, параллельно) → function-брейкпоинты → exception-брейкпоинты →
   `configurationDone`. И `configurationDone`, и `setExceptionBreakpoints` вызываются через
   `ResultKt.throwOnFailure` — **любой отказ = исключение**.
3. Исключение ловится в `launchConfigurationSender`: лог «Failed to sync breakpoints»,
   уведомление `dap.notification.failed.to.initialize.breakpoints` и **`shutdown(false)`**
   — сессия отладки завершается.
4. У моста за сессию **два** `initialized` (синтетическое + настоящее от edb после attach)
   → `sendConfiguration` выполняется дважды → `configurationDone` шлётся **дважды**.
   Воспроизведено (`out/probe_double_cd.log`): первый `configurationDone` — `success=True`,
   второй — `success=False` (`Request sent when it was not expected`).
   Значит второй прогон `sendConfiguration` роняет сессию **всегда**, независимо от
   порядка (второе `configurationDone` приходит после attach и всё равно отвергается edb).
5. Дополнительно: `setExceptionBreakpoints` с фильтром `"userUnhandled"` (дефолтный
   exception-брейкпоинт PyCharm, шлётся при наличии exception-брейкпоинтов) edb отвергает
   **в любом состоянии** (`Invalid parameters: on field 'filters'`) — та же фатальная
   цепочка.

Отдельно — `configurationDone` до attach (если бы порядок сложился иначе) тоже даёт отказ
edb и зависшую ячейку (см. `probe2 flowA1`: «ОСТАНОВКИ ЗА 15 с НЕТ, ВСЁ ЕЩЁ ВИСИТ»), но
в реальном клиенте attach уходит раньше конфигурации (и мост сериализует запросы к edb
общим `_cond` в `debug.py:139-153`), поэтому первичная поломка — именно п.4/п.5, а не
зависание.

**Фикс (всё вместе, детерминированно):** (а) отвечать на `setExceptionBreakpoints`
самостоятельно — `success: true, breakpoints: []` (у edb фильтров нет — это честно и
нефатально); (б) перехватывать `configurationDone` и делать его идемпотентным — если уже
успешно отправлен, отвечать `success: true`, не пересылая edb повторно; (в) не слать
синтетический `initialized` для flow A — отличать поток по `initialize.adapterID`
(`"JupyterPythonDap"` у flow A против `"dataspell"` у flow B) и синтезировать событие
только для flow B, либо вообще не слать и заодно убрать для flow B через
`sendRequestAndWaitForEvent` (проверить). Пункты (а)+(б) уже закрывают сбой без знания
потока.

## 3. Жизненный цикл сессии отладки

### 3.1. Stop на брейкпоинте не останавливает ячейку (`mini-stop`)

«Stop (disconnect) на брейкпоинте: True / ячейка после Stop: ПРОДОЛЖИЛА и доработала до
конца». Кнопка Stop в PyCharm завершает сессию отладки (disconnect), но ячейку не
прерывает. [вывод: у debugpy в Jupyter поведение похожее — Stop отцепляет отладчик, ячейка
продолжается; по декомпиляту flow A на Stop шлётся `disconnect` (без `terminateDebuggee`),
`interrupt_request` на Stop не виден]. Задокументировать как ограничение; в идеале —
прерывать ячейку вместе с disconnect (у моста есть `repl.interrupt()`).

### 3.2. `do_shutdown` на стоящей ячейке падает и утекает edb + REPL

`probe2-shutdown_at_bp`: ячейка стоит на брейкпоинте, `do_shutdown` → `TimeoutExpired`
из `runner.close()` (`repl.py:134`: `stdin.close()` + `wait(5)` — узел заморожен,
эскрипт не отвечает) → `debug_bridge.terminate()` (`kernel.py:188`) **не достигнут**:
«до debug_bridge.terminate() дошло: False; живых edb: 1; REPL жив: True». Сценарий —
закрытие ноутбука или перезапуск ядра, пока ячейка стоит. `mini-shutdown_paused` — тот же
исход на замороженном узле. **Фикс:** в `do_shutdown` сначала `self.debug_bridge.terminate()`
(смерть edb размораживает узел — см. 3.1, ячейка дорабатывает), затем `runner.close()`.

### 3.3. Interrupt на брейкпоинте игнорируется; после Resume убивает ячейку (`mini-interrupt_paused`)

«Interrupt на брейкпоинте: ячейка ВСЁ ЕЩЁ ВИСИТ — прерывание проигнорировано» (узел
заморожен целиком: эскрипт-сессия не читает stdin, пока edb держит паузу); после Resume —
«ячейка УБИТА отложенным прерыванием». Пользователь, нажавший Stop/прерывание ячейки в
паузе, видит «ничего не произошло», затем после Resume ячейка умирает. **Фикс:** в
SIGINT-обработчике/`interrupt()` проверять, стоит ли узел на паузе (например, есть ли
`stopped`-состояние в мосту), и вместо stdin-прерывания слать edb `continue` или
завершать сессию отладки.

### 3.4. Кнопка Pause: событие без `threadId`, Resume вешает ячейку (`probe2-pause_running`)

`pause` → `stopped {reason: 'pause', allThreadsStopped: True, preserveFocusHint: True}` —
**без `threadId`** (останавливаются все процессы узла). `threads` возвращает 3 процесса;
`threads[0]` (который читает PyCharm) — процесс **сессии эскрипта**, а не ячейки: кадры
`repl_escript__escript__…:session/5`, `escript:run/2`… — IDE показывает внутренности REPL.
`continue` на `threads[0]` размораживает только его — «ячейка после continue: ВСЁ ЕЩЁ
ВИСИТ» (процесс ячейки остался заморожен; спас только Interrupt). Мост в `_threads`
переставляет остановленный процесс на индекс 0 только при `_stopped_thread`, а его при
`pause` нет. **Фикс:** на `pause`/`stopped` без `threadId` — брать процесс ячейки (например,
запоминать его в мосте по запуску ячейки) и подставлять в `threads`; либо на `continue`
размораживать все процессы узла.

### 3.5. Кэш ячеек живёт дольше сессии: обычный Run идёт по отладочному пути (`mini-stale`, `harness-stale`, `probe2-plain_rerun`)

`_code_to_cell` не чистится ни при disconnect, ни при terminate. Последствия:

- Брошенная сессия (disconnect без запуска ячейки): обычный Run той же ячейки → `cell_for`
  попадает в кэш → `run_debug` → `apply_breakpoints` → `_ensure_started` **запускает edb**,
  который никто не завершит («процессов edb запущено: 1 (их никто не завершит)»).
- После полной сессии: обычный Run идёт по `run_debug` (компиляция модулем вместо
  erl_eval-пути) — работает, но семантика уже отладочная; edb не запускается только потому,
  что `_pending_breakpoints` был вычерпан (`plain_rerun`: «пошёл через run_debug: True;
  edb процессов: 0»).
- `restart` (`probe2-restart`): `disconnect{restart: true}` → `cells_dir` удалён, а кэш
  возвращает прежний путь в несуществующую папку; новая сессия на нём работает (путь —
  только метаданные), `_closed = True` нигде не читается, `_stopped_thread` не сбрасывается.

**Фикс:** очищать `_code_to_cell`/`_pending_breakpoints`/`_stopped_thread` в `terminate()`
(и отделять «кэш dumpCell» от «признака отладочного исполнения»: обычный Run не должен
идти по run_debug только потому, что ячейку когда-то дампили).

### 3.6. `disconnect{terminateDebuggee: true}` убивает REPL (`mini/harness-terminate_true`)

`terminate()` в edb убивает подчинённый узел: «REPL жив: False; следующая ячейка:
BrokenPipeError(32, 'Broken pipe')» — исключение вылетает из `do_execute` (в `ipykernel`
его поймает обвязка ядра и ответит ошибкой — но это необработанное состояние).
[вывод: штатный PyCharm `terminateDebuggee: true` не шлёт (flow A — `stop(false)`, flow B —
`terminateDebuggee: false`); дефект — устойчивость, не контракт]. **Фикс:** в `disconnect`
игнорировать флаг или перезапускать REPL.

## 4. Честность моста и качество данных

### 4.1. `verified: true` на всё, вердикт edb выбрасывается (`mini-verified`, `probe2-lines_table`)

`debug.py:225-234` отвечает `verified: true` не глядя; `debug.py:266-277` (`apply_breakpoints`)
реальный ответ edb **выбрасывает**. Тем временем edb честно отвечает: строка 4 ячейки
`x = 20\ny = 3\nprint(x+y)\nx*y` → `{'line': 4, 'message': 'Line is not executable',
'reason': 'failed', 'verified': False}` («остановки не было»). Таблица по 10 программам
(`out/probe2-lines_table.log`): неисполняемы последняя строка-выражение (7 программ из 10),
`else:`/`elif`-строки, пустые строки; в `match` — только **взятая** ветка исполняема
(`case 2: r = 20` — да, `case 1`/`case _` — нет); `nested` L5 `outer(1)` — «Can't set a
breakpoint on this line»; `print`-строки исполняемы. Следствие: IDE рисует
подтверждённый (красный) брейкпоинт, который никогда не сработает, а у `match`/`if-elif`
брейкпоинты на невзятых ветках мертвы по построению. **Фикс:** пробрасывать вердикт edb в
ответ `setBreakpoints` (кэшировать ответ edb из `apply_breakpoints` и подменять ответ
моста; или не отвечать verified до реального запроса).

### 4.2. Условия/logpoint/счётчик молча игнорируются — брейкпоинт срабатывает безусловно (`probe2-cond`)

`setBreakpoints` с `condition: "x == 1"` + `logMessage` + `hitCondition: "3"`:
мост ответил `verified: true` на оба; edb тоже ответил `verified: true` на оба (условия он
не понимает и отбрасывает); **ячейка остановилась на строке 2, хотя условие ложно
(x = 20)**. То есть «условный» брейкпоинт у пользователя молча превращается в безусловный.
Это ограничение edb (условных брейкпоинтов в нём нет) — но мост обязан честно отвечать
(например, `verified: false, message: "conditions not supported"` на запросы с
condition/hitCondition/logMessage), а не подтверждать то, чего не будет.

### 4.3. Брейкпоинты «на лету» не работают (`probe2-bp_toggle`)

`setBreakpoints` во время остановки: через мост — запись в `_pending_breakpoints`, но
модуль уже загружен и `apply_breakpoints` для него больше не вызовется: новые брейкпоинты
просто не ставятся (ответ IDE — `verified: true`, т.е. опять ложь). Напрямую в edb во
время остановки: старые остановки исчезают вообще (дальнейших остановок нет — edb
переставляет набор на замороженном узле и теряет его). [вывод: вторая половина — про
поведение edb, деталей механизма в коде edb не читал]. Как минимум — не подтверждать то,
что не применится.

### 4.4. Кросс-ячейки: брейкпоинт в функции из другой ячейки (`harness-cross_cell`, `probe2-cross2`)

`def f` в ячейке A исполнена **обычным** Run, Debug ячейки B (`r = f(41)`) с брейкпоинтом
на строке 2 ячейки A: «calling cell: finished WITHOUT stopping in f»;
`_pending_breakpoints: {'eel_cell_3.eel': 1}` — запись повисла навсегда. Причина:
`dumpCell` резервирует **новый** номер модуля, а живая `f` осталась в модуле от обычного
Run (`debug.py:214-223`, `reserve_cell`); брейкпоинт применяется к модулю, который никогда
не загрузится. **Но**: если ячейку с `def` тоже прогнать через Debug (`probe2-cross2` E2) —
брейкпоинт внутри `f` **срабатывает**, кадр `eel_cell_4:'-run/1-fun-0-'/1:2`, и
`frame.source.path == sourcePath ячейки A из dumpCell` — IDE отрисует кадр в ячейке A
(flow A резолвит по карте путей). `stepIn` из B в f тоже работает (E3, reason=step).
Итог: ограничение задокументировать (брейкпоинты в чужих ячейках оживают после Debug-прогона
ячейки-определения), плюс не отвечать `verified: true` на несуществующий модуль. В `mini-cross_cell`
«ОСТАНОВИЛАСЬ» — артефакт мини-харнеса (сам ставит брейкпоинт на ячейку B); цитировать
`harness-cross_cell`.

### 4.5. Панель Variables и evaluate (`probe2-vars`, `harness-sessions`)

- Имена — **компиляторные**: `X`, `Y` в первой сессии; во второй и далее — `X@1`, `X@2`,
  `Y@3`, … (версии имён копятся от сессии к сессии, `harness-sessions` — до `X@6`).
  Скоупы: `Locals` (переменные ячейки) и `Process` (`self()`, `Messages in queue`,
  `Process dictionary`, `Memory usage` — внутренности Erlang-процесса).
- Значения — Erlang-термы без поля `type`: `'20'`, `'<<"eel">>'`, `'#{<<"a">> => 1}'`,
  `'{1,2}'`, `'[1,2,3]'`; коллекции раскрываются по индексам (`0=101; 1=101; 2=108` —
  бинарь как коды символов).
- `evaluate` понимает **только Erlang с компиляторными именами**: `'X + 1'` → `21`;
  `'length(Xs)'` → `3`; а eel-синтаксис — `'x'` → атом `x` (не переменная!),
  `'x + 1'` → `badarith`, `'len(xs)'` → `function len/1 undefined`, `'Y@1 + 1'` →
  `variable 'Y@1' is unbound` (то самое имя, которое IDE показывает в Variables, в
  evaluate не работает: `@` требует кавычек). [вывод: в flow A выражения идут в
  PythonDapEvaluator — eel-выражение там заведомо не скомпилируется; честной альтернативы
  edb не даёт — это ограничение edb, документировать].
- `setVariable` — «Method not found» (edb не поддерживает).
- `threads` — все процессы узла: `['<0.103.0>', '<0.10.0>', '<0.94.0>']` — в IDE это список
  «потоков» с именами пидов.
- Значение кадра: при существующих именах функция кадра `run/2`, при отсутствии — `run/0`;
  имена кадров — компиляторные (`'-run/0-fun-0-'`, `'-run/1-fun-0-'`).

**Фикс (минимальный):** в `scopes`/`variables` подменять компиляторные имена на имена из
исходника (сессия знает соответствие — `session.scope.vars`), убирать версии `@N`; всё
остальное — документировать как ограничения edb.

### 4.6. Два `initialized` за сессию и мелочи

Синтетическое `initialized` сразу после `initialize` + настоящее от edb после `attach`
(`debug.py:198-203`) — клиент получает два события; это же источник §2. Повторная сессия
с тем же кодом переиспользует номер модуля (`eel_cell_1.eel` во всех сессиях) — пути
клеток стабильны, это хорошо. `_closed` устанавливается в `terminate()` и нигде не
читается. `compile_cell` в `run_debug` (`kernel.py:64`) — вне `try`: `EelError` от
компиляции модуля улетит исключением из `do_execute`. `kernel.py` и `debug.py` без
перевода строки в конце файла.

Ещё два ограничения (не дефекты кода, но надо знать): **(а)** исключение в ячейке под
отладчиком не останавливает отладчик — edb не поддерживает exception-брейкпоинты
(`capabilities.exceptionBreakpointFilters == []`), события `stopped` нет, REPL выживает, а
текст ошибки совпадает с прогоном без отладчика (`out/probe2-errs.log`); **(б)** вывод
`print` буферизуется в процессе ячейки и отдаётся только по её завершении — во время
остановки на брейкпоинте напечатанное ранее не видно, появляется только после continue
(`out/probe2-out_paused.log`: в паузе 0 сообщений, после завершения — `before\nmid\n`).
То есть «живого» stdout из-под брейкпоинта нет по построению.

## 5. Тихие ячейки, тесты, документация

### 5.1. Эвристика тихих ячеек глотает пользовательский код (`probe_flags.py`)

`_is_silent_debug_cell` (`kernel.py:131-137`): `"debugpy" in s and ("debug_this_thread" in s
or s.startswith("import debugpy"))` — проглотит и ответит `ok`, **не исполняя**:
`import debugpy\nx = 1\nprint('real user code')`; `import debugpy`; `x = 1  # mention debugpy
debug_this_thread` (комментарий!). Воспроизведено (`out/probe-probe_flags.py.log`). Тихие
ячейки PyCharm — это ровно `import debugpy\ndebugpy.debug_this_thread()` и `pass`; всё
остальное должно исполняться. **Фикс:** сравнивать нормализованный код с константами
(`code.strip() in {SILENT_CELLS}` или префикс ровно первой строки), не «содержит подстроку».

### 5.2. Тестов на отладку нет

`grep` по `tests/`: ни `run_debug`, ни `compile_cell`/`run_cell` из `repl.py`, ни
`EelDebugBridge`, ни `_is_silent_debug_cell` — ни одного. Вся фича (мост, отложенные
брейкпоинты, тихие ячейки, shutdown) живёт без регрессионной сетки; харнесы ревью это
подтвердили бы, но они не в репозитории. **Фикс:** юнит-тесты моста (заглушка edb через
stdio — та же, что в `mini.py`), сценарии §3 как тесты.

### 5.3. Набор тестов в Docker: регрессий нет

HEAD: **514 passed, 2 failed** (`out/tests-head.log`); `before/eel` поверх того же
репозитория: **515 passed, 1 failed** (`out/tests-before.log`). Оба падения — окружение,
не коммит:

- `test_signed_literal_pattern`: `case -1 | +2:` — унарный плюс в паттерне, синтаксис
  Python 3.14+; в образе 3.13.5 → `SyntaxError` (проверено изолированно, `py313.py`).
- `test_daemon_start_status_stop`: гонка («stopped» получен, процесс ещё жив) — в прогоне
  `before` прошёл, т.е. флаки.

Раньше в handoff фигурировало «498 зелёных» — набор вырос до 516, все зелёные в Docker
кроме этих двух.

### 5.4. Документация

README и `specs/` об отладке молчат; `specs/SPEC.md:102-106` описывает REPL без
распределения и модулей (устарело). `HANDOFF-DEBUGGING.md` (456 строк) закоммичен в
репозиторий — рабочий документ, не спецификация. `messages/JupyterPyDapBundle.properties`
(ресурс PyCharm) закоммичен в корень репозитория — непонятно зачем, это не код eelang.
`examples.ipynb` в коммите изменён только косметически (ExecuteTime-метаданные, счётчики
исполнения, формат outputs) — шум, к отладке отношения не имеет.

## 6. Контракт IDE по декомпиляту PyCharm 2026.3

**Два пути, мост писался под не тот, который идёт по умолчанию.** Порядок провайдеров
(`JupyterPyDebugRunnerProvider`): `JupyterPyDapDebugRunnerProvider` (flow A, платформенный
DAP-клиент `intellij.platform.dap`) → `PydevJupyterDebugRunnerProvider` →
`DeprecatedJupyterPyDapDebugRunnerProvider` (flow B, remote-адаптер
`JupyterRemoteDebuggerAdapter`).

- **Flow A выигрывает при** `isPyNotebook && (удалённый Jupyter-сервер || sdk>=3.9 &&
  DEBUGPY)`. Ядро в Docker = удалённый Jupyter-сервер для PyCharm → **flow A** (проверено
  по `JupyterConnectionSettingsManager.isLocal()` в `JupyterPyDapDebugRunnerProvider`).
  Flow B выигрывает только в нише «sdk remote + локальный сервер + Python<3.9». Pydev —
  при локальном сервере и не-DEBUGPY бэкенде.
- **Flow A** (по `pydap/` + `decomp/cfr-src/` — CFR добрал три класса, где Fernflower падал:
  `DapDebugSessionImpl`, `JupyterPyDapDebugProcess`, `JupyterPyDapAdapterHandle`):
  - Старт: `initialize` → `attach {justMyCode: bool, request: "attach"}`
    (`JupyterPyDapLaunchArgumentsProvider` → `DapStartRequest.Attach`).
  - Транспорт — `JupyterPyDapAdapterHandle`: DAP JSON в/из Jupyter `debug_request`/
    `debug_reply`/`debug_event` через пары pipe; `disconnect` закрывает их в `runCatching`.
  - **На каждое DAP-событие `initialized`** (клиент хранит его в `MutableSharedFlow(replay=1)`)
    выполняется `sendConfiguration` + `threads`. `sendConfiguration` шлёт `setBreakpoints`
    (по файлам) → `setExceptionBreakpoints` (только при наличии exception-брейкпоинтов,
    фильтр `"userUnhandled"`) → `configurationDone`; отказ любого = `throwOnFailure` →
    «Failed to sync breakpoints» + `shutdown(false)` — **фатально**. Отсюда §2.
  - `dumpAll` (`dumpCell` на каждую запускавшуюся ячейку) происходит в
    `JupyterPyDapDebugProcess.sessionInitialized` (колбэк XDebugSession, **после**
    initialize+attach), затем `initBreakpoints()` → `awaitPendingUpdates()` →
    `submitTask(JupyterDapDebugCellTask)`; ошибка → `reportError("failed.to.execute.cell")`.
  - `dumpCell` обязан вернуть `sourcePath`, валидный для `Paths.get` на машине IDE;
    `success: false`/ошибка валит всю сессию до исполнения. Путь моста
    `/tmp/eel-cells-…/eel_cell_N.eel` валиден и уникален — **ok**.
  - Кадры: `stackTrace.source.path` резолвится точным совпадением с картой из dumpAll →
    ячейка → строка ноутбука; несовпавший путь → кадр «unknown source». В мосте путь кадра
    == путь из `dumpCell` — **ok**; кадры чужой ячейки (кросс-ячейка) резолвятся в ячейку
    определения — **ok** (по карте).
  - `threads[0]` — единственный поток, который читает PyCharm (остальные отбрасываются) →
    мост переставляет остановленный процесс на 0 — **ok**, кроме случая §3.4.
  - Непустой `hitBreakpointIds`, не совпавший с брейкпоинтами IDE, ведёт к автопродолжению
    → мост его вырезает — **ok**.
  - Stop: `disconnect` без `terminateDebuggee`, событие `terminated` не требуется —
    завершение сессии по остановке процесса — **ok** для моста.
  - Variables: скоупы как пришли; имена с пробелами уезжают в «Special Variables»,
    `_pydevd_bundle`-префиксы прячутся; значения парсит `PythonDapValue` (debugpy-префиксы)
    — на eel-термы не рассчитан, покажет сырые строки (см. §4.5).
  - evaluate — Python (`PythonDapEvaluator`, контексты repl/variables) — eel-выражение
    заведомо не сработает; ошибка показана в тултипе/логе.
  - `verified: false` помечает брейкпоинт неподтверждённым (серым) — поэтому враньё §4.1
    видно пользователю как «подтверждён, но не срабатывает», что хуже честного отказа.
  - `initialized` до ответа `initialize` — нарушение порядка; клиент конфигурируется по
    каждому `initialized` → §2.
- **Flow B** (по `pydebugger/`): `initialize`/`attach` через `sendRequestAndWaitForEvent`;
  `dumpCell` только текущей ячейки; `setBreakpoints` только на её путь; кадры рисуются
  **всегда в текущей ячейке** (`cellStart.line + frame.line + 1`), `source.path`
  игнорируется; `disconnect {restart: null, terminateDebuggee: false}` — **ждёт события**
  без таймаута: мост после disconnect шлёт только reply и сразу `terminate()` — клиент
  завис бы [вывод: flow B для сетапа пользователя не активен, но поддержку мост заявляет];
  `stopped.reason` обязан быть одним из enum (STEP/BREAKPOINT/EXCEPTION/PAUSE/ENTRY/GOTO) —
  edb шлёт `breakpoint`/`step`/`pause` — **ok**; требует `kernelspec.metadata.debugger: true`
  — в kernelspec моста есть — **ok**.

**Итог по flow A** (§2) — сбой установлен по коду клиента и по поведению edb, осталась
только одна непроверенная в живом PyCharm деталь: есть ли в сессии exception-брейкпоинт
по умолчанию (тогда `setExceptionBreakpoints` тоже фатален — но фикс это закрывает). Сам
двойной `configurationDone` и его отказ edb — подтверждены запуском.

## План фиксов (по порядку)

1. **Безопасность (§1):** случайный cookie на ядро; `inet_dist_use_interface {127,0,0,1}`;
   README-предупреждение. (≈10 строк.)
2. **Flow A (§2):** отвечать на `setExceptionBreakpoints` самостоятельно (`success: true`,
   пустой список — у edb нет фильтров); перехватывать `configurationDone` и делать его
   идемпотентным (повторный — `success: true` без пересылки edb); не слать синтетический
   `initialized` для flow A (отличать по `initialize.adapterID`). (≈20 строк.)
3. **`do_shutdown` (§3.2):** `debug_bridge.terminate()` до `runner.close()`. (1 строка.)
4. **Pause (§3.4):** запоминать процесс ячейки; на `stopped` без `threadId` подставлять
   его в `threads`; `continue`/`next` при `allThreadsStopped` размораживать всех. (≈20 строк.)
5. **Interrupt в паузе (§3.3):** при активной остановке — выйти из сессии отладки вместо
   stdin-прерывания. (≈10 строк.)
6. **Честный `verified` (§4.1–4.3):** пробрасывать вердикт edb из `apply_breakpoints`;
   на `condition/hitCondition/logMessage` отвечать отказом; не подтверждать `setBreakpoints`
   на незагруженный модуль. (≈30 строк.)
7. **Кэш (§3.5):** чистить `_code_to_cell`/`_pending_breakpoints`/`_stopped_thread` в
   `terminate()`; обычный Run — только по свежему `dumpCell` текущей сессии. (≈10 строк.)
8. **Тихие ячейки (§5.1):** точное сравнение с двумя константами. (5 строк.)
9. **Имена переменных (§4.5):** подменять компиляторные имена на имена ячейки (если сессия
   их знает) — опционально; минимум — документировать.
10. **Тесты (§5.2):** юнит-тесты моста на заглушке edb + сценарии §3; README/SPEC про
    отладку и ограничения edb.
