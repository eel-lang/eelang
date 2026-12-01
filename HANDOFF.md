# HANDOFF — новая версия eelang: точка продолжения

Заметка для себя (модели), чтобы продолжить работу после перерыва. Написана 01.12.2026,
когда заканчивался лимит сессии. Всё ниже — состояние на этот момент, **непроверенное
прогоном набора**: последний запуск `pytest` был прерван, так что набор тестов против нового
компилятора ещё ни разу не запускался.

## 0. С чего продолжить (по порядку)

1. Прогнать старый набор нативно (Windows, Erlang в PATH; системный Python 3.15 с pytest 9.2,
   в `.venv` pytest нет):
   ```
   cd "/c/Users/abetkin/Saved Games/eelang — копия"
   export PATH="/c/Program Files/Erlang OTP/bin:$PATH"
   python -m pytest -q --no-header -p no:cacheprovider -rfEs
   ```
   Ожидание: прежние 5 Windows-инфраструктурных падений (`eel shell` + SIGINT — вне рамок)
   и ~4 скипа (`test_daemon.py`, unix-сокеты); всё остальное должно быть зелёным. Чинить по
   одному, своряясь с §7 (что сознательно изменено) и §8 (что я уже знаю о расхождениях).
2. Перепрогнать батарею ячеек через `Runner` (см. §6) — последние две правки
   (`_check_pattern_names` для `MapField`; параметры/выходы ячейки = читаемые/присваиваемые
   имена) сделаны **после** последнего прогона и не проверены.
3. Linux-прогон, когда поднимется Docker-демон (Kiri в конце сессии был недоступен):
   ```
   MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*' docker run --rm -v "$(pwd -W):/work" -w /work eelang-review:linux sh -c 'python -m pytest -q'
   ```
   Образ `eelang-review:linux`: OTP 29, Python 3.15, pytest. particularly важно для
   `test_daemon.py` (на Windows скипается) — путь демона после переделки не проверялся вовсе.
4. Новые тесты (§9), затем спецификации/README/версия (§10).
5. **Не коммитить**, пока автор не попросит. Всё лежит некоммитченным в рабочем дереве на
   `master`; предложить ветку (`rewrite` или `v0.4`).

## 1. Решения автора (зафиксированы в DECISIONS.md)

- **Атомы**: правило «строчная → заглавная», подчёркивания сохраняются (`MY_CONST` →
  `my_const`, `HTTPServer` → `http_server`, `IOError` → `io_error`). Согласовано.
- **Guard-ы**: настоящие Erlang-guard-ы, **без** inline-проверок типов (в guard-е действует
  порядок термов Erlang: `5 < 'zzz'` истинно), но булевость — питоновская, для всего guard-а
  (`case x if v and 1:` при `v = 1` истинно; пустой список — ложь). Вызовы — ошибка компиляции.
- **Сборка**: вариант А — только escript-демон; Python build server удалён. Демон
  перезапускается сам при смене отпечатка escript.
- Windows как платформа не интересует (только WSL). В WSL автора (Ubuntu 26.04) Python 3.14 и
  нет Erlang — маршрут не развёрнут; Linux-тулчейн работает только через образ Docker.

## 2. Состояние файлов

| Файл | Статус |
|---|---|
| `eel/ir.py` | новый. IR: `Node` → `Expr`/`Stmt`/`Pattern`; поля-узлы объявлены с ролями (`EXPR`, `BLOCK`, `PATTERN`, `PARAMS`, `QUAL`). Классы: Int, Float, String, AtomLit, Bool, Nil, Var, Tuple, List, DictPair, Dict, UnaryOp, BinOp, Compare, Merge, BoolOp, Call, FunRef, RemoteFunRef, RemoteCall, Method, Subscript, IfExp, Lambda, Receive, Gen, MapGen, Filter, ListComp, DictComp, Wildcard, PName, PStar, PTuple, PList, MapField, PMap, TypePattern, OrPattern, Assign, ExprStmt, Return, NestedDef, Branch, If, Case, After, Match, Function, Module. **У `Dict` и `PMap` добавлено `line`** (забыл при первом написании). |
| `eel/visit.py` | новый. Один обходчик: `fields(node)` → `(name, value, role)`, `children`, `walk`. Поле с узлами без роли → `CompilerBug`. Пустой кортеж — контейнер узлов (нужна роль). |
| `eel/analysis.py` | новый. `pattern_names`, `pattern_keys` (через `children`), `scope_locals`, `reads` (принимает и блок-кортеж), `assigned`, `definitely`, `live_outs`, `own_statements`, `fun_arities`. Реестры `SCOPE_RULES`, `ASSIGN_RULES`, `DEFINITE_RULES`; неизвестный класс оператора → `CompilerBug`. |
| `eel/errors.py` | `EelError(message, line=None)` + `CompilerBug(EelError)`. |
| `eel/frontend.py` | переписан по старому: `snake_case` (новое правило), `_if` разворачивает `elif` (и `else: if`) в плоский список `Branch`, `_timeout_clause` принимает имя/любое выражение, `_name_pattern(name, line)`, `_check_returns`, без `_normalize`. `_check_pattern_names` починен под `MapField`. |
| `eel/emit.py` | переписан целиком (~1150 строк): `Kont`, `Ctx`, `Names`, `Scope`, `Gen`, потом функции уровня модуля (`module_forms`, `function_form`, `decorator_value`, `builtin_form`, `truthy_chain`, `check_guard`, `calls_of`…). Дымовой тест проходил. |
| `eel/toolchain.py` | новый: `erlang_bin`, `find_escript`, `find_erl` — единственное место поиска Erlang. |
| `eel/session.py` | переписан: ячейка = тело функции с `Kont(True, assigned)`. |
| `eel/checks.py` | `RESERVED_NAMES` теперь из `emit`. |
| `eel/compiler.py` | пропатчен: `emit` вместо `gen`; `_BUILDER_SOURCES` включает `visit.py`, `analysis.py`, `emit.py`; escript через `toolchain`; демон: `available()`, `fingerprint()`, `ensure()` сверяет `build`, `start()` передаёт отпечаток четвёртым аргументом; `_error()` → `CompilerBug` по маркеру «this is a compiler bug»; `build()` вызывает `DAEMON.compile(..., autostart=True)`. **Docstrings устарели** (упоминают build server). |
| `eel/repl.py` | берёт `erlang_bin`/`find_escript` из `toolchain` (реэкспорт для `kernel.py`). |
| `eel/repl.escript` | `eval_cell` понимает `{eel_cell, Value, Pairs}` и складывает пары в bindings. |
| `eel/eel_compile.escript` | `--daemon SOCK PID BUILD`; `ping` отвечает `build=…`; **любая** ошибка `erl_lint`/`compile` форматируется как «the generated Erlang was rejected — this is a compiler bug». Заголовочный комментарий устарел. |
| `eel/__main__.py` | без build server: `_build` сразу в `compiler.build`; `_daemon` — только демон (`start|stop|status`, `DAEMON.available()`); `_run` через `find_erl`; `_shell` вызывает `session.failed()` при ошибке. |
| `eel/kernel.py` | `Runner.run` вызывает `self.session.failed()` при `status == "error"`. |
| `eel/runtime/eel_rt.erl` | `cmp_` сравнивает списки/кортежи поэлементно (`cmp_seq`); `iter` для бинарной строки — список односимвольных бинарников; `and_`/`or_` удалены. |
| **Удалены** | `eel/client.py`, `eel/server.py`, `tests/test_build_server.py` (удаления не застейджены). |
| `tests/conftest.py` | только жизненный цикл демона. |
| `tests/runtime/eel_rt_tests.erl` | убраны `and_`/`or_`, добавлены `sequence_ordering_test_`, `string_iteration_test`. |
| `DECISIONS.md`, `REVIEW-MASTER.md` | вторая редакция ревью + ответы. Оригинал ревью: `%TEMP%\eel-probes\REVIEW-MASTER.orig.md`. |

## 3. Устройство нового генератора (шпаргалка)

- **Анализ отделён**: `analysis.py` — чистые функции по общему обходчику; `emit.py` не ищет
  имена обходом дерева.
- **Kont(value, escape)** — что нужно продолжению блока. Тело функции: `Kont(True, ())`.
  Ветка в середине тела: `Kont(False, join)`. Ячейка: `Kont(True, присвоенные имена)`.
  Последняя ветка блока получает продолжение самого блока — это и чинит `elif`, вложенные
  `if`/`match` и ячейки.
- **`Scope`**: плоские локалы (`locals` = параметры ∪ всё присваиваемое в теле), `vars` —
  точно присвоенные на данный момент → текущая версия. `fork()` — та же область в ветке.
  `Names.version()` — версии только растут (`X`, `X@1`, …), отката нет → имя не чеканится
  дважды. Захваты: `names.captured` с ключом `(id(scope.root), name)`.
- **Формы**: выражение → ровно одна форма; инструкции могут добавлять связывание.
  Ветка в середине: `join = live_after ∩ assigned`; одна фамилия → `V@3 = case …`, несколько
  → `{A, B} = case …`. Значение + выходы → всегда `{Value, {E1, …, Ek}}` (вложенный кортеж
  даже для одного имени). Последняя форма-`match` (хвостовое присваивание) при экспорте
  **остаётся** в списке форм, а значением становится её переменная.
- **and/or** → `case truthy(a) of true -> …; false -> … end`; если левая форма не
  «чистая» (`is_pure`), она один раз вычисляется через немедленно вызванную анонимную
  функцию `(fun(B) -> case … end)(A)`. Субъект внутри — `truthy(B)`.
- **Guard-ы**: `check_guard` (запрет вызовов, `%`, `//`, `**`, `in`, индексов…), затем
  `guard_form` переводит всё в булево: имя → `truthy_chain`, литерал → `true`/`false`
  статически, арифметика → `(…) =/= 0`, сравнения — родные операторы Erlang.
- **or-паттерны**: альтернативы должны связывать одинаковые имена (иначе ошибка «or-pattern
  alternatives must bind the same names»); каждая альтернатива — свой clause со своими
  guard-ами от тип-паттернов (тип-паттерны в альтернативах разрешены).
- **fun_arities**: имя, связываемое только вложенными `def`, — статическая проверка арности
  вызова.

## 4. Протокол ячеек REPL (`session.py` ↔ `repl.escript`)

```
fun(СвободныеИмена…) -> Тело, R = <значение>, {eel_cell, R, [{'X@7', T}, …]} end(Значения…)
```
- параметры — только имена, которые ячейка **читает** (`reads(stmts, bound=assigned)`),
  выходы — только имена, которые она **присваивает**; версии `after` чеканятся после
  эмиссии; связанные значения выходят через свежие временные имена (после хвостовой ветки
  у каждого пути своя версия).
- `start = dict(scope.vars)` берётся **до** эмиссии (соединение в середине ячейки пишет
  прямо в `scope` сессии), параметры строятся из `start`.
- `Session.failed()` — откат имён последней ячейки после **runtime**-падения (REPL-то
  bindings не обновил). Вызывается из `kernel.Runner` и `_shell`; тесты, которые гоняют
  `Session` + `ErlangRepl` напрямую, его не зовут.
- Ошибка компиляции откатывает состояние в `compile()`.

## 5. Что проверено пробниками (до двух последних правок)

Через `dump.py` (erl_pp): `elif` с заранее связанным именем + код после → `V@3 = case …`
(без `unsafe_var`); чтение `x[1]` после ветки → `eel_rt:at(X@2, 1)`; ленивые `or`/`and` с
вызовом слева; guard-ы; or-паттерн со связыванием; `Timeout(ms)` из параметра.
Через `Runner`: хвостовая ветка ячейки сохраняет связывание (`x` → 2); `match` в хвосте
ячейки; `elif` внутри `def` в ячейке → `{1,3}`; захваты лямбдой и вложенным `def`;
`from lists import reverse` в ячейке; `a, b = (1, 2)`; `range(3) or 1` → `[0,1,2]`;
`if False: w = 1` в ячейке → ошибка «may be unbound at the end of the block».
**Не перепроверено после правок**: `{"k": c} = {"k": 7}` в ячейке, каскад после
runtime-ошибки, `len(range(5))` после упавшей ячейки.

## 6. Подводные камни, найденные по ходу

- **erl_eval не выполняет `match` внутри выражения-кортежа** (`{X = 2, X}` падает) — поэтому
  в `export` значением хвостового присваивания становится переменная, а не форма `match`.
- **Bindings внутри вызванной анонимной функции не выходят наружу** в erl_eval — поэтому
  ячейка возвращает `{eel_cell, Value, Pairs}`, а не полагается на bindings.
- `(fun M:F/A)(Args)` в erl_eval работает; `lists:reverse(fun)` → `function_clause` (мой
  пробный «декоратор» был некорректен, это не баг компилятора).
- В erl_eval форма `(fun(X) -> … end)(X)` требует, чтобы аргумент-переменная была в
  bindings — отсюда careful с версиями между ячейками.
- Скрипты в `%TEMP%\eel-probes\`: `probe.py` (сборка + вызов в erl), `shellprobe.py`
  (ячейки через `Runner`, разделитель `---`), `dump.py` (erl_pp форм), `ev.py`/`ev2.py`
  (erl_eval по формам через `file:consult`), `linux.sh` (пакет для Docker). **Не называть
  скрипты именами модулей stdlib** (`bisect.py` сломал импорт `random`).
- Херодоки с `'''` внутри bash-ломаются — патчи писать файлом (`patch1.py` сработал).

## 7. Сознательные изменения языка (нужно отразить в спеке и тестах)

1. Атомы: `snake_case` по новому правилу.
2. `elif` (и `else: if`) — плоский список веток; семантика та же.
3. Guard-ы: Erlang-guard + питоновская булевость всего выражения; порядок термов в guard-е
   (документируемое отклонение). Вызовы — ошибка.
4. `and`/`or` ленивые, возвращают операнд (в т.ч. в фильтрах comprehension).
5. Or-паттерны связывают имена, если все альтернативы связывают одинаковые; тип-паттерны
   в альтернативах разрешены.
6. `Timeout(ms)` — любое выражение, включая имя.
7. Функция модуля — значение, если у имени одна арность (`fun f/N`); несколько арностей →
   ошибка; импорт и builtin не значения (с подсказкой).
8. Сравнение списков/кортежей лексикографическое (разные типы — падение); итерация строки по
   символам.
9. Сообщения об ошибках: локальное имя до присваивания → «name 'x' is used before it is
   assigned»; имя после ветки, не присвоенное нигде → «name 'x' is not defined» (раньше было
   «is read after this branch but never assigned»); ячейка → «may be unbound at the end of
   the block»; ошибка `erl_lint` → «the generated Erlang was rejected — this is a compiler
   bug» (`CompilerBug`).
10. Вызов произвольного выражения (`(lambda: 1)()`) по-прежнему не поддерживается.

## 8. Ожидаемые расхождения со старыми тестами (ещё не виденные)

- Тексты сообщений (§7.9): `test_values.py` ожидает «never assigned» (строка ~216),
  «or-pattern cannot bind variables»; `test_control.py`/`test_values.py` — формы
  (`_body`, `test_if_form`, `test_match_no_fallthrough`, `test_or_pattern_expands`,
  `test_no_temp_variables` и др.).
- `tests/test_daemon.py`: путь демона после переделки (отпечаток, autostart) — проверить на
  Linux; `test_daemon.py:99` ждёт «function nope/0 is not defined» — текст сохранён.
- Правило атомов: тесты со `snake_case`/`CustomType` и т.п. — сверить.
- `test_kernel.py` (Runner): после runtime-ошибки состояние сессии теперь откатывается.
- Тесты с `Session`+`ErlangRepl` напрямую: `test_zip_enumerate.py`, `test_range.py`,
  `test_print.py`, `test_nested_defs.py`.
- 5 Windows-падений и скипы unix-сокетов — вне рамок.

## 9. Что ещё сделать (не начато)

- **Новые тесты**: полнота обходчика (`tests/test_ir.py`: каждый класс IR посещает всех
  детей; каждый `Stmt` есть в `ASSIGN_RULES`/`DEFINITE_RULES`); ветки/соединения (§1.0–1.1
  ревью: `elif`, вложенный `if`/`match`, чтение через индекс/`in`/условное выражение после
  ветки, dict-паттерн после ветки, захват через индекс); атомы-таблица; ленивость
  (`1 or boom()`, побочные эффекты, фильтр comprehension); guard-ы (порядок термов —
  документировано; булевость `v and 1`, `not 0`, пустой список); `Timeout(ms)`; or-паттерны
  со связыванием; отклонения семантики (списки, строка, функция как значение); ячейки через
  `Runner`; инлайн-снимки сгенерированного Erlang; маленький грамматический фуззер против
  оракула CPython (`tests/oracle.py` уже есть).
- **Спецификации и README**: `goal-and-requirements.md`, `architecture.md`, `patterns.md`,
  `SPEC.md` под §7; README (раздел Language, установка, `eel daemon`); `pyproject.toml`
  (описание «Gleam-like», keyword `gleam`, версия 0.3.0 → 0.4.0); устаревшие docstrings в
  `compiler.py`, `eel_compile.escript`, `repl.escript`; убрать упоминания build server.
- **REVIEW-MASTER.md**: отметить, что §1.0–1.1, 1.2, 1.4, 1.5, §2.6–2.10 закрыты новой
  версией (после того как тесты это подтвердят).
- `DECISIONS.md` — там уже записаны оба ответа.

## 10. Окружение

- Репозиторий: `C:\Users\abetkin\Saved Games\eelang — копия`, ветка `master`, HEAD `5b0fe77`.
  Все изменения не закоммичены. Удаления `eel/client.py`, `eel/server.py`,
  `tests/test_build_server.py` не застейджены.
- Erlang: `C:\Program Files\Erlang OTP\bin` (OTP 29.1.3) — в PATH нет; Python 3.15.2
  (системный, с pytest 9.2.0); `.venv` — для ноутбука (ipykernel), без pytest.
- Docker: контекст `kiri` (WSL2-демон Kiri), образ `eelang-review:linux`. В конце сессии
  демон был недоступен (`npipe:////./pipe/kiri` не отвечал) — проверить `docker info`.
- Пробники: `C:\Users\abetkin\AppData\Local\Temp\eel-probes\`.
