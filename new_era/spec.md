# Eel — новая эра

Статус: draft, 2026-12-11.
История решений: `new_era/answers.md` (вопросы — `new_era/questions.md`).

## Цель

Сильно упростить реализацию eel и приблизить её к Erlang, сохранив Python-синтаксис.
Компилятор переписывается с нуля: без IR, напрямую из Python AST в abstract forms Erlang.
Старый `eel/` остаётся в репозитории как рабочий референс и не трогается.

Ключевые решения:

- переменные — как в Erlang: одно связывание, без версий;
- модули — как в Erlang: глобальные имена, плоские, все функции экспортируются;
- сборка — rebar3;
- операторы и базовые операции — Python-семантика (потому что синтаксис Python), через
  небольшой runtime `eel_rt`;
- ячейки, ядро, Debug Cell и PyCharm-плагин — второй этап.

## 1. Переменные

- Имена переменных и функций — lowercase. Capitalized identifier — атом.
- Одна Erlang-переменная на имя: `new_map` → `NewMap`. Версий (`X@1`, `X@2`) нет.
- `=` — паттерн-матч, не присваивание:
  - `x = 1` связывает `x`, если он ещё не связан;
  - `1 = x` — то же самое, если `x` уже связан;
  - `x = 1; x = 2` компилируется, но второй матч падает в runtime с `badmatch`;
  - `x = x + 1` при связанном `x` — runtime `badmatch`; при несвязанном — ошибка
    компиляции (переменная не определена).
- Параметры функций связаны; `x = ...` для параметра — матч.
- `_` — wildcard; каждое вхождение независимо.
- Повтор имени в одном паттерне:
  - в `=` разрешён: `(x, x) = (1, 1)` → `{X, X} = {1, 1}` — проверка равенства;
  - в `match/case` пока запрещён: Python-парсер не принимает повторный capture;
    позже добавим rewrite и разрешим.
- Тень (shadowing):
  - параметр `lambda`/вложенного `def` с тем же именем, что и внешняя переменная, —
    новая переменная (как fun в Erlang);
  - присваивание имени, захваченного из внешней области, — матч против захваченного
    значения, а не новое связывание.
- `def f` в ячейке связывает `f`; повторное определение `f` — матч/badmatch. Чтобы
  определить новую `f`, нужно перезапустить ядро. Механизма `forget` нет.
- Augmented assignment нет вообще, включая `|=`.

### 1.1. Ветки и правило «связана во всех клаузах»

- `if/elif/else`, `match/case`, `receive` компилируются в Erlang `case`/`receive`.
- Имя, читаемое после ветки, должно быть:
  - связано до ветки, или
  - связано во всех клаузах (включая путь без `else`).
- Иначе — ошибка компиляции `unsafe variable` (как `variable 'X' unsafe in 'case'`
  в Erlang).
- Имя, связанное только в части веток, существует только внутри этих веток. Если оно
  не читается после ветки — это нормально.
- `if` без `else`: путь «else» не связывает имён; чтение после — ошибка.
- Значение `if`/`match` в хвостовой позиции — значение выполненной ветки.
- Никакого join-механизма с версиями: Erlang сам делает имя, связанное во всех
  клаузах, безопасным после `case`.

### 1.2. Ячейки (второй этап)

- Ячейка компилируется в функцию от имён, которые она читает, и всех уже связанных
  имён, которые она присваивает (чтобы `=` оставался матчем).
- Экспортируются только имена, связанные на всех путях; частично связанные остаются
  локальными ветками.
- Чтение maybe-bound имени — ошибка компиляции.
- Переопределение `def` — запрещено (см. выше); перезапуск ядра.
- Импорты — compile-time aliases; повторный импорт идемпотентен.

## 2. Кортежи, списки, паттерны

- `a, b` — кортеж `(a, b)`. `a, b = expr` — tuple-паттерн `{A, B} = expr`, а не
  распаковка итераблов:
  - `a, b = (1, 2)` — совпадение;
  - `a, b = [1, 2]` — `badmatch`;
  - `[a, b] = ...` — list-паттерн.
- Паттерны: имена, `_`, литералы, атомы (capitalized), кортежи, списки (`[h, *t]`),
  словари, type patterns (`int()`, `float()`, `bool()`, `str()`, `list()`, `tuple()`,
  `dict()`), or-patterns (`p1 | p2`).
- Атомы: `Ok` → `ok`, `MyError` → `my_error`, `HTTPServer` → `http_server`;
  `True`/`False`/`None` → `true`/`false`/`nil`.
- Литералы строгие (`=:=`): `1` не матчит `1.0`; знаковое число — один литерал.
- Словарные паттерны: `{"k": v}` → binary key; `{Ok: v}` → atom key. Dict-target
  rewrite перед `ast.parse` — как раньше.
- Type patterns — только в `match`/`case`, не в `=`; аргументов нет.
- Or-patterns: альтернативы должны связывать одинаковые имена; каждая альтернатива —
  отдельная клауза с тем же телом.
- `*` — один, в конце, только списки.
- Несовпадение — `badmatch`/`case_clause`, процесс падает («let it crash»).
- Компилятор не требует исчерпывающности.

## 3. Функции и управление

- `def f(a, b): ...` → `f(A, B) -> ...`; перегрузка по арности разрешена; дубликат
  (имя, арность) в модуле — ошибка компиляции; все пользовательские функции модуля
  экспортируются, синтаксиса export нет.
- Функция модуля — значение, если у неё одна арность (`g = f`); при нескольких
  арностях голая ссылка — ошибка. Импорт и builtin — не значения (обернуть в lambda).
- Параметры со значениями по умолчанию, `*args`/`**kwargs` и keyword-аргументы не
  поддерживаются.
- Значение функции — последнее выражение; последнее присваивание возвращает RHS.
- `return` — только в хвостовой позиции; иначе ошибка компиляции.
- `if/elif/else` — statement; в хвосте возвращает значение ветки; без `else` значение
  `nil`.
- `match/case` — statement; `match receive():` — selective receive;
  `case Timeout(ms):` — timeout. `match x, y:` — пара значений (tuple).
- `match/case` с одной веткой — ошибка компиляции: для одного паттерна использовать
  `=` (кроме `match receive():`, где одна ветка допустима).
- Truthiness — Python: false для `False`, `None`, `0`, `0.0`, пустых строк, списков,
  кортежей и словарей.
- `and`/`or` ленивые и возвращают операнд; `not` возвращает boolean.
- `if`/`match`/`and`/`or`/фильтры — через `case`, а не через вызов с eager-аргументами.
- Guard — Erlang guard: вызовы, `in`, индексация, `%`, `//`, `**` в guard — ошибка
  компиляции; сравнения в guard идут по терм-порядку Erlang; truthiness в guard —
  Python-правило, разворачиваемое компилятором.
- Процессы: `match receive():`, `Timeout(ms)`, `send`, `self`, `spawn`.
- `print`, `range`, `zip`, `enumerate`, `send`, `self`, `spawn` — обычные имена:
  пользовательский `def` с тем же именем побеждает builtin.
- Вложенные `def`/`lambda` — funs; захват по значению; рекурсия через named_fun;
  декораторы — как сейчас.
- Comprehensions: list/dict; генераторы и фильтры; цели — паттерны; dict итерируется
  по ключам, строка — по символам.
- `for`, `while`, `class`, `try`, `with`, `del`, `async`, `yield`, `global`,
  `nonlocal` — не поддерживаются.

## 4. Операторы и базовые операции

**Python-семантика, потому что синтаксис Python.** Реализация — `eel_rt`.

- `+` — числа, строки, списки; иначе `{bad_argument, add, ...}`.
- `- * /` — как в Erlang; `/` — float division.
- `%`, `//`, `**` — Python-семантика (`mod`, `floordiv`, `pow`), включая float.
- `==`/`!=` — тотальные, как в Python: `1 == 1.0` true, разные типы просто неравны.
- `< <= > >=` — Python-семантика вне guard: числа с числами, строки со строками,
  списки/кортежи поэлементно; разные типы — `{bad_compare, A, B}`. В guard — терм-порядок
  Erlang.
- `is`/`is not` — ошибка компиляции.
- `xs[i]`, `d['k']`, `len(x)`, `y in x`, `a if c else b` — `eel_rt`
  (Python-семантика): отрицательные индексы, индексация строки по символам,
  отсутствующий ключ/индекс — падение, `len` строки в символах, `in` строгий (`=:=`)
  для list/tuple.
- `print(x)` — Python-подобный вывод, возвращает `nil`.
- `range`, `zip`, `enumerate` — Python-семантика, eager-списки; имена redefinable.
- Никакого `++`, `rem`/`div`/`math:pow` в языке нет.

### 4.1. Runtime `eel_rt`

- Один Erlang-модуль, не VM; отдельное OTP-приложение-зависимость.
- Экспортирует: `truthy/1`, `add/2`, `lt/2`, `le/2`, `gt/2`, `ge/2`, `mod/2`,
  `floordiv/2`, `pow/2`, `not_/1`, `iter/1`, `range/3`, `zip/2`, `enumerate/2`,
  `join/2`, `at/2`, `length/1`, `contains/2`, `print/1`, `str/1` (+ внутренние
  `str_tuple/1`, `str_map/1`).
- Всё, что выражается Erlang-гардом, инлайнится; `eel_rt` — для Python-семантики,
  которую нельзя выразить одним гардом.
- Имя `eel_rt` зарезервировано.

## 5. Модули и импорты

- Модуль — глобальное имя, capitalized, атом по правилу: `Lists` ↔ `lists`,
  `MyModule` ↔ `my_module`.
- Файлы плоские: `src/lists.eel` → модуль `lists`; только `src/`, подкаталоги не
  сканируются; имена файлов — lowercase snake_case.
- `Lists.map(f, li)` — прямой вызов `lists:map(f, li)`; модуль доступен по имени без
  импорта.
- `from Lists import map` — импорт функции (все арности), `as` разрешён; вызовы
  `map(...)` компилируются в `lists:map(...)`.
- `import Lists` не поддерживается. Иерархические импорты (`from x.y import z`) не
  поддерживаются.
- Импорт — compile-time alias; проверки существования/арности нет: неизвестная функция
  даёт runtime `undef`, как в Erlang.
- Локальный `def` с именем импортированной функции — ошибка компиляции (как
  `defining imported function` в Erlang), для любой арности.
- Дублирующий импорт одного имени из разных модулей — ошибка.
- Импортированное имя не является значением; `g = map` — ошибка, обернуть в lambda.
- Все пользовательские функции модуля экспортируются; export-синтаксиса нет.
- Перекрытие OTP-модуля разрешено (как в Erlang), но не рекомендуется.
- Зарезервированы: `eel_rt`, `receive`, `Timeout`, `__eel_match__`, `__eel_key__`.

## 6. Методы стандартной библиотеки

- Только на stdlib-структурах; non-mutating; closed whitelist; неизвестное имя/арность —
  ошибка компиляции.
- Диспетчеризация по имени; receiver проверяется по типу; неправильный receiver —
  `{bad_receiver, Method, Value}`.
- list: `map(f)` → `lists:map/2`; `count(x)`.
- tuple: `count(x)`.
- dict: `map(f)` → `maps:map/2` (`f/2`: key, value → новое значение); `keys()`,
  `values()`, `items()`, `get(k)`, `get(k, d)`.
- str: `startswith`, `endswith`, `lower`, `upper`, `strip`, `lstrip`, `rstrip`,
  `split`, `join`, `replace`, `splitlines` — как в `specs/methods.md`.
- Мутирующих методов нет.
- Map merge — `Maps.merge(m1, m2)`; метода `merge` нет.
- `li.map(f)` и `Lists.map(f, li)` — один и тот же вызов.

## 7. Компилятор

- Python 3.15, `ast.parse`; `compile()` не вызывается.
- Без IR: `frontend.py` (rewrite + parse) → `emit.py` (AST → abstract forms) +
  scope-анализ.
- `ir.py`/`visit.py` удаляются; `analysis.py`, `emit.py`, `frontend.py`, `session.py`
  переписываются; `forms.py`, `term.py`, `etf.py`, `toolchain.py`, `errors.py`,
  `eel_rt.erl` переносятся.
- Rewrite'ы перед parse: dict-паттерн в `=`, atom-ключи в `case`; больше eel-синтаксис
  Python не покидает.
- Scope: bound/maybe-bound, all-paths, capture, shadowing; без версий.
- Forms: `-module`, `-export` всех пользовательских def, `-compile(debug_info)`,
  `-file`; line-маркеры; `-on_load` для декораторов.
- Ошибки: `eel: <path>:<line>: <text>`, без traceback; ошибка Erlang-линтера — баг eel,
  а не пользователя.
- CLI: `python -m eelc compile file.eel -o file.beam`; `--forms` печатает ETF forms в
  stdout (для rebar3-плагина и тестов), `--erl` — Erlang-текст.
- Структура `new_era/`:

```
new_era/
  pyproject.toml
  eelc/                 # Python-компилятор (рабочее имя)
  tests/
  examples/
  rebar3_eel/           # Erlang rebar3-плагин
  eel_rt/               # OTP-приложение рантайма
```

## 8. Сборка через rebar3

- `rebar3_eel` — rebar3-плагин; `rebar3_eel:init/1` добавляет `rebar_compiler_eel`
  через `rebar_state:append_compilers/2`.
- `rebar_compiler_eel` реализует behaviour `rebar_compiler`:
  - `context/1`: `src_dirs => ["src"]`, `src_ext => ".eel"`,
    `out_mappings => [{".beam", EbinDir}]`, `include_dirs => []`;
  - `needed_files/4`: `.eel` по mtime; межмодульных compile-зависимостей нет
    (импорты — remote calls);
  - `compile/4`: вызывает Python CLI, получает ETF forms, делает `compile:forms` и
    пишет `.beam` в ebin; ошибки — `{error, Lines, []}`;
  - `clean/2`: удаляет beam для `.eel`.
- Контракт Python CLI: на stdout — один ETF-терм (список forms), на stderr — ошибки
  `eel: ...`; exit code != 0 при ошибке.
- Путь к Python-компилятору и интерпретатору — в конфиге плагина, например
  `{eel, [{python, "python"}, {compiler, "..."}]}`.
- Проект — стандартный rebar3: `rebar.config`, `src/<app>.app.src`, `src/*.eel`.
  `.app.src` и `rebar.config` пишет пользователь; eel-плагин их не генерирует.
- `eel_rt` — отдельное OTP-приложение-зависимость (`{deps, [{eel_rt, {path, ...}}]}`
  или hex).
- Пример `new_era/examples/hello`; проверка `rebar3 compile` + `erl`.
- rebar3: OTP 29; локально `Saved Games/rebar3-main/rebar3-main/rebar3.cmd` с PATH на
  Erlang (проверено).

## 9. Ошибки и тесты

- Unit/snapshot: forms, scope, паттерны, методы, импорты, операторы.
- BEAM-тесты: badmatch, unsafe, методы, receive.
- rebar3-интеграция: compile/clean/error/incremental.
- Дифференциальный oracle с CPython — только пересечение семантик; без
  переприсваивания, атомов и процессов; с учётом Python-операторов.
- Rejection-тесты: loops, classes, `|=`, `import Lists`, иерархические импорты,
  неизвестные методы, локальный def vs импорт.
- `new_era/tests` — pytest; интеграционные фикстуры — rebar3-проекты.

## 10. Второй этап

- Ячейки/REPL: без версий, экспорт definitely-bound, переопределение `def` запрещено,
  перезапуск ядра.
- Debug Cell/DAP: адаптировать под новый компилятор и forms; line mapping.
- PyCharm-плагин: `Lists.map`, `from Lists import map`, без `import Lists`, плоские
  модули.
- Старый `eel/` остаётся референсом.

## 11. Не цели и миграция

- Старый код с переприсваиванием, `import x`, иерархическими модулями и `|=` не
  компилируется.
- Нет mutation, loops, classes, exceptions.
- Нет `++` и Erlang-операторов; операторы — Python.
- Backward compatibility не гарантируется.

## 12. Отложено

- Повтор имён в `match/case` (rewrite).
- Точная упаковка/версионирование `eel_rt` и rebar3-плагина.
- Kernel/debug/plugin.
- Возможные предупреждения о shadowing и перекрытии OTP.