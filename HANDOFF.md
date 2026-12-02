# HANDOFF — eelang: точка продолжения

Заметка для себя (модели), чтобы продолжить после перерыва. Переписана 02.12.2026 (среда
теперь Linux, а не Windows). Всё по-прежнему **незакоммичено** на `master`.

## 0. С чего продолжить (по порядку)

1. **Прогнать полный набор** — последняя пачка правок (маркеры `needs_erl` в старых тестах,
   `find_escript()` → `None`, рантайм через демона, удаление `gen.py`, версия 0.4.0) сделана
   **после** последнего полного прогона и с Erlang не проверена:
   ```
   cd /home/pwtail/ro/eelang
   .venv/bin/python -m pytest -q --no-header -p no:cacheprovider -rfEs
   ```
   Последний полный прогон с Erlang (до этой пачки): **512 passed, 0 failed, 0 skipped**
   (3:49). Ожидание — то же самое: маркеры при живом Erlang не скипают ничего.
2. `REVIEW-MASTER.md`: отметить, что закрыто новой версией (таблица — в §5 ниже, готовый
   текст не перенесён).
3. Решения автора (§6): устаревшие документы и ноутбук; описание/keywords в `pyproject.toml`;
   удаление `eel/gen.py`.
4. **Не коммитить**, пока автор не попросит; предложить ветку (`rewrite` или `v0.4`).
5. Гигиена: тесты не чистят за собой `/tmp` (`eel-run-*`, `eel-snap-*`, `eel-fuzz-*`, а старые
   тесты — `tempfile.mkdtemp()` без префикса). Не сделано.

## 1. Что проверено, а что нет

Проверено запуском:
- Фуззер против CPython: 450 программ (сид по умолчанию) + 2400 на четырёх других сидах —
  **ни одного расхождения, ни одной ошибки компилятора** (после двух фиксов из §2).
- Без Erlang вовсе (честная симуляция — см. §7): **305 passed, 207 skipped, 0 failed**.
- Каждый новый тест демона — мутацией: возврат старого поведения по одному ломает свой тест.
- ETF-кодировщик побайтно равен старому рекурсивному на глубинах 0…1500, включая границу
  переключения (99/100/101); быстрый путь не замедлился (0.99 с на блобе 770 КБ).

Не проверено: полный набор с Erlang после последней пачки правок (п. 0.1). Импорты и
маркеры в порядке — без-Erlang-прогон всё импортировал, — но с Erlang набор не гонялся.

## 2. Сделано в этой сессии

### Найдено фуззером при первом же запуске (два бага компилятора)

1. **`case -1:` → `CompilerBug`** (также `+1`, внутри кортежа, в or-паттерне). CPython даёт
   литерал со знаком как `UnaryOp`, которого не знали ни анализ, ни генератор. Фикс:
   `eel/frontend.py::_value_pattern` сворачивает число со знаком в один литерал.
   Тест: `tests/test_values.py::test_signed_literal_pattern`.
2. **Тело or-паттерна эмитировалось по разу на каждую альтернативу на одной и той же области**
   → второе эмитирование читало версии, начеканенные первым → `erl_lint: unbound_var`.
   Падали 54 из 150 программ фузза. Фикс: `eel/emit.py::emit_match` — тело эмитируется один раз
   и подставляется во все clause. Тест:
   `tests/test_or_patterns.py::test_a_body_that_reassigns_a_name_it_read_is_emitted_once`.

Генератор программ самого фуззера тоже был сломан: `f0` мог стать лямбдой, возвращающей
список, а потом `i0 = f0(3)` (тип нестабилен — падал сам CPython); `[x for x in l if x]` мог дать
пустой список, который потом индексируется. Поправлено в `tests/test_fuzz.py`.

### Демон после переделки (его путь на Linux до сих пор не гонялся)

Измерено: страница фузза компилируется Erlang'ом 9.75 с — дольше 5-секундного таймаута клиента.

3. **Клиент бросал демона через 5 с** → `build()` молча уходил в in-process escript и компилировал
   всё второй раз (15.6 с вместо 8.8), а демон продолжал ту же работу в фоне. Фикс:
   `CompilerDaemon.timeout = 600.0` (атрибут класса; мёртвый демон виден сразу по закрытию
   сокета, таймаут ограничивает только ожидание занятого или зависшего).
4. **Часы простоя шли от момента подключения, а не от конца обслуживания** — после любого
   запроса дольше idle-периода демон выходил сразу. Фикс в `eel_compile.escript::accept/6`.
5. **Демон при выходе удалял файлы чужого демона** (клитор, бросивший занятого демона, мог
   запустить второго; первый, уходя по простою, стирал сокет и pid-файл второго). Фикс:
   `leave/3` удаляет файлы, только если pid-файл всё ещё называет его; `stop()` в Python —
   только если pid-файл не сменился за время запроса (`_daemon_pid()`).
6. **Рантайм `eel_rt` компилировался in-process у первой сборки без демона** (1.30 с вместо
   0.72), демон стартовал лишь потом. Фикс: `DAEMON.runtime(..., autostart=True)` из
   `_compile_runtime`.

Тесты: `tests/test_daemon.py` — `test_the_idle_clock_starts_when_the_last_client_was_served`,
`test_a_daemon_leaves_files_that_are_no_longer_its_own`,
`test_stop_removes_only_the_files_of_the_daemon_it_stopped`, `test_the_client_waits_for_a_reply`,
расширен `test_a_build_starts_the_daemon_on_demand`; плюс проверка в `tests/test_fuzz.py::_run_eel`
(`COMPILER.starts` не меняется через `build()` — его страницы как раз «долгие»).

### Глубокая вложенность

7. Цепочка из ~300 `elif` роняла ETF-кодировщик (`RecursionError` — traceback вместо ошибки).
   `eel/etf.py`: рекурсия до глубины `_DEEP = 100`, дальше явный стек. Остаток (рекурсия самого
   генератора, ~800–1000 уровней) → `EelError` с местом: `eel/errors.py::nesting_limit`,
   применён в `compiler.py` (`parse_source`, `compile_source`, `build`,
   `_check_cross_module_calls`) и в `session.py`. Тесты:
   `test_errors_contract.py::test_deep_nesting_is_an_error_with_a_place_not_a_traceback`,
   `test_cells.py::test_a_cell_nested_too_deeply_is_an_error_and_changes_nothing`.

### Без Erlang вообще

8. Было 79 падений вместо скипов. `toolchain.find_escript()` возвращал голое имя `"escript"`,
   из-за чего guard `if found is None` в компиляторе был недостижим; теперь возвращает `None`
   как `find_erl()`. `repl.py` при отсутствии escript кидает `EelError`. В
   `tests/platform_support.py`: `ERL`, `needs_erl`, `needs_escript`; `needs_unix_sockets`
   требует и escript. Маркеры расставлены по 15 файлам (список взят из честного прогона).

### Прочее

- **Удалён `eel/gen.py`** — старый генератор (1538 строк), никем не импортировался, в
  `_BUILDER_SOURCES` не входил, но уехал бы в wheel. Файл отслеживался и не менялся с HEAD:
  `git restore eel/gen.py` возвращает его.
- Версии: `pyproject.toml` — `0.4.0`, описание «A language with Python syntax and Erlang
  semantics for the BEAM», из keywords убрано `gleam`; `eel/__init__.py::__version__ = "0.4.0"`,
  ядро берёт версию оттуда.
- Документация переписана: `specs/goal-and-requirements.md` (атомы, guard-ы, or-паттерны,
  `Timeout`, функция как значение, сравнение, отклонения 4/8 переписаны, добавлены 13–14,
  нумерация починена), `specs/patterns.md`, `specs/architecture.md` (Generator, Diagnostics,
  Compiler daemon вместо Build server, REPL, Verification), `specs/SPEC.md` (стадии под
  текущие модули), `README.md`.

## 3. Шпаргалка по компилятору (из прежнего HANDOFF, всё ещё верно)

- **Анализ отделён**: `analysis.py` — чистые функции по обходчику `visit.py` (роли полей
  `EXPR`/`BLOCK`/`PATTERN`/`PARAMS`/`QUAL`); `emit.py` не ищет имена обходом дерева.
- **`Kont(value, escape)`** — что нужно продолжению блока. Тело функции: `Kont(True, ())`.
  Ветка в середине тела: `Kont(False, join)`, `join = read_after ∩ assigned`. Ячейка:
  `Kont(True, присвоенные имена)`. **Ветка, последняя в блоке, продолжается продолжением
  самого блока** — это чинит `elif`, вложенные `if`/`match` и ячейки.
- **`Scope`**: плоские локалы, `vars` → текущая версия, `fork()` на ветку. Версии только
  растут (`X`, `X@1`, …), имени не чеканится дважды. Захваты: `names.captured`.
- **Формы**: выражение → одна форма. Ветка в середине: `V@3 = case …` или `{A, B} = case …`.
  Значение + выходы: `{Value, {E1..Ek}}`. Or-паттерн: clause на альтернативу, **тело одно**.
- **and/or** → `case truthy(a)`; непure левый операнд — через немедленно вызванную анонимную
  функцию. **Guard-ы**: настоящий Erlang-guard, порядок термов Erlang внутри, питоновская
  булевость всего выражения, вызовы — ошибка.
- **Ошибка `erl_lint`** → `CompilerBug` («the generated Erlang was rejected — this is a
  compiler bug»).

## 4. Протокол ячеек REPL (`session.py` ↔ `repl.escript`)

```
fun(СвободныеИмена…) -> Тело, R = <значение>, {eel_cell, R, [{'X@7', T}, …]} end(Значения…)
```
- параметры — только читаемые имена, выходы — только присваиваемые; версии `after` чеканятся
  после эмиссии. `Session.failed()` — откат имён после runtime-падения (зовут `kernel.Runner`
  и `_shell`).

## 5. REVIEW-MASTER.md — что закрыть (текст не перенесён)

| Находка | Чем закрыта | Тесты |
|---|---|---|
| §1.0 молчаливо неверный код | один обходчик + анализ: чтение через индекс/`in`/условное выражение/вызов входит в join | `test_joins.py`, `test_analysis.py` |
| §1.1 ветка в хвосте блока; §1.1б сырой `erl_lint` | `Kont`; любая ошибка линтера — `CompilerBug` | `test_joins.py`, `test_cells.py`, `test_errors_contract.py` |
| §1.2 `and`/`or` | `case truthy`, левый операнд один раз | `test_lazy.py` |
| §1.3 guard-ы | решение автора: Erlang-guard | `test_guards.py` |
| §1.4 атомы | правило Ruby-underscore | `test_atoms.py` |
| §1.5 `Timeout(ms)` | любое выражение | `test_semantics.py` |
| §2.1–2.2 or-паттерны | одинаковые имена, тип-паттерны в альтернативах | `test_or_patterns.py` |
| §2.6–2.10 сравнение, строка, функция как значение, dict, `Timeout` | `cmp_seq`, `iter`, `fun f/N`, отклонения 13–14 | `test_semantics.py` |
| §2.12–2.13 architecture.md | переписана | — |
| §3 дыры 1–10 | все одиннадцать файлов новых тестов существуют; по пунктам не сверял | — |
| §4.1 `erlang_bin()` | `toolchain.py` | — |
| §4.2 скип без `escript` | см. §2.8 | 305/207/0 без Erlang |
| §9.1–9.3, 9.5–9.6, 9.8–9.9 | сделаны; §9.4 — решение автора (Erlang-guard); §9.7 — вариант А | — |

В REVIEW стоит дописать и находки этой сессии (§2, пункты 1–8).

## 6. Решения автора (не сделано, жду)

- **Устаревшее**: `OPEN-QUESTIONS.md` и `REDESIGN.md` (кавычки-атомы, Gleam-паритет),
  `eel.ipynb` (68 ячеек: `'ok'`, `class CustomType(AtomPrefixed)` — прежний язык; из README
  ссылка убрана), `playground.ipynb`, `Untitled.ipynb`, `specs/{steps.md, idea.txt,
  decorators.txt, notebook.txt}`. Переписать, перенести в `specs/history/` или удалить.
- `pyproject.toml`: описание и keywords — согласиться или вернуть `gleam`.
- Удаление `eel/gen.py` — подтвердить.
- Отклонение 14 («имя после ветки — ошибка компиляции») и нумерация 10–12 в
  `goal-and-requirements.md` — моя редактура, глянуть.
- `architecture.md`: «Deferred: гонка старта демона» (два клиента одновременно → два демона)
  осталась, записана честно.

## 7. Окружение

- Репозиторий `/home/pwtail/ro/eelang`, ветка `master`, HEAD `8934831` («GLM-5.4» — сам rewrite
  уже закоммичен). Поверх него всё незакоммичено, включая удаление `eel/gen.py`.
- Erlang: OTP 29, `erl`/`erlc`/`escript` в `/usr/sbin`. Системный Python 3.14.10 **без pytest**;
  `.venv` — Python 3.15 с pytest (ipykernel тоже). Запуск — только через `.venv/bin/python`.
- Полный набор ~4 минуты; фузз ~22 с на страницу. Другой сид:
  `EEL_FUZZ_SEED=7 EEL_FUZZ_PROGRAMS=200 .venv/bin/python -m pytest -q tests/test_fuzz.py`.
- «Без Erlang» честно (пространства имён работают):
  ```
  unshare -Urm sh -c 'mount -t tmpfs none /usr/lib/erlang && export PATH=/usr/bin:/bin XDG_CACHE_HOME=/tmp/eel-nocache && cd /home/pwtail/ro/eelang && .venv/bin/python -m pytest -q -p no:cacheprovider -rfEs'
  ```
  (`XDG_CACHE_HOME` — чтобы не достучаться до живого демона.)
- Пробники: `/tmp/eel-probes/` (`probe_unbound.py` — какие программы фузза не компилируются;
  `probe_timing*.py`; `probe_daemon_race*.py`; `probe_profile.py`; `no_erlang.py` —
  нечестная симуляция, лучше `unshare`).
- Может остаться сирота-демон от мутационного прогона (pid 53832) — уйдёт сам по простою.
- `erl_crash.dump` в корне репозитория — git-ignored, создают упавшие `erl`; я удалял.

## 8. Подводные камни этой сессии

- **Guard в Erlang не вызывает функций**: `{ok, Pid} when Pid =:= list_to_binary(os:getpid())`
  не компилируется. Править escript — проверять `escript -c eel/eel_compile.escript`.
  Сломанный escript = каждый тест демона ждёт 10 с и сдаётся.
- `pgrep -f "pytest -q"` и `pkill -f <подстрока>` ловят командную строку **собственной**
  оболочки zsh (в ней есть текст heredoc). Я так убил собственный пробник.
- В `eval_module`/`run_module` аргументы вызова — Erlang-термы: строка это `<<"a">>`, а `"a"`
  (charlist) падает с `{bad_argument,add,["a",<<"!">>]}`.
- `elif`-цепочка берёт первую истинную ветку: `c > 0: v + 0` даёт 0 — мои «ожидания» в
  пробнике были неверны, не код.
- Heredoc с экранированными кавычками внутри Python-строки ломается — править через Edit.
- Проверка «Deep nesting» в ячейке: сначала срабатывают другие проверки (имя присвоено не во
  всех ветках; имя читается до присваивания) — цепочке нужны `v = 0` до и `else:` после.
- Написание checks для «первой страницы фузза»: `COMPILER.starts` считал и компиляцию
  рантайма — теперь рантайм идёт через демона (п. 2.6).
