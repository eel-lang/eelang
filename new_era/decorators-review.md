# Ревью: декораторы локальных функций

Статус: review, 2026-12-15. Предмет — незакоммиченные изменения поверх `6e81ed8` в
[eel/analysis.py](eel/analysis.py), [eel/emit.py](eel/emit.py), [spec.md](spec.md),
[cells-spec.md](cells-spec.md) и двух файлах тестов. Проверено на Erlang/OTP 29 и Python 3.15
из `.venv`: 40 тестов изменённых файлов проходят, полный сьют — 148 passed, 3 failed; те же три
падают на `HEAD` без изменений (раздел 5). Сверх сьюта прогнано 41 поведение (раздел 6).

Компиляторная часть корректна: ошибок в ней не найдено, поведение соответствует §7 спеки.
Фича не закончена в одном месте — плагин PyCharm всё ещё считает локальные декораторы
ошибкой. Остальное — пробелы в тестах и мелочи. Рекурсия мимо декоратора автором принята.

## 1. Плагин всё ещё отклоняет локальные декораторы

**PyCharm подчёркивает код, который компилятор принимает.**
[EelAnalysis.kt:589](../pycharm-plugin/src/main/kotlin/eel/ide/EelAnalysis.kt:589) по-прежнему
выдаёт «decorators are only allowed on a top-level def» для любого `def` с декоратором внутри
функции. В ноутбуках то же самое: `def` на уровне ячейки проходит через этот же
`analyzeNestedFunction`. Плагин не собирался и не запускался — вывод по коду.

Чтобы анализатор соответствовал компилятору ([eel/analysis.py:343](eel/analysis.py:343)),
нужны три правки:

1. Снять запрет в `analyzeNestedFunction`
   ([EelAnalysis.kt:587](../pycharm-plugin/src/main/kotlin/eel/ide/EelAnalysis.kt:587)) и
   анализировать декораторы до `bindPatternName`
   ([EelAnalysis.kt:593](../pycharm-plugin/src/main/kotlin/eel/ide/EelAnalysis.kt:593)) —
   декоратор вычисляется до связывания имени нового `def`.
2. Добавить в `analyzeDecorator` ветку «переменная»
   ([EelAnalysis.kt:485](../pycharm-plugin/src/main/kotlin/eel/ide/EelAnalysis.kt:485)).
   Сейчас проверяются только `moduleArities`, импорты и builtins, поэтому после снятия запрета
   локальный `def`, параметр или lambda в роли декоратора получат `decorator d/1 is not
   defined`, а арность локального `def` не проверится. Нужный `lookupFunArity` в файле уже есть
   ([EelAnalysis.kt:1842](../pycharm-plugin/src/main/kotlin/eel/ide/EelAnalysis.kt:1842)).
3. Верхнеуровневые декораторы не трогать: `analyzeTopDecorators`
   ([EelAnalysis.kt:306](../pycharm-plugin/src/main/kotlin/eel/ide/EelAnalysis.kt:306)) работает
   с пустой областью, как `run()` в analysis.py, и ветка-переменная на него не действует.

Вместе с анализатором ждут правки тесты и описания:

- `test_decorator_rules` ждёт старое сообщение
  ([EelHighlightingTest.kt:622](../pycharm-plugin/src/test/kotlin/eel/ide/EelHighlightingTest.kt:622)),
  а в `test_valid_decorators`
  ([EelHighlightingTest.kt:124](../pycharm-plugin/src/test/kotlin/eel/ide/EelHighlightingTest.kt:124))
  нет локальных декораторов;
- описания плагина говорят «decorators only on top-level `def`s»:
  [README.md:38](../pycharm-plugin/README.md:38),
  [CHANGELOG.md:13](../pycharm-plugin/CHANGELOG.md:13) и change-notes в
  [plugin.xml:5](../pycharm-plugin/src/main/resources/META-INF/plugin.xml:5);
- датированная запись в [HANDOFF.md:6](../pycharm-plugin/HANDOFF.md:6) перечисляет «top-level
  decorators» и сверку с компилятором на корпусе из 316 программ (316/316). После правки
  анализатора сверку надо пересчитать; самого корпуса в репозитории нет.

## 2. Чего нет в тестах

Новые тесты покрывают основное: применение декораторов при выполнении `def` (вложенный `def`,
фабрика с захватом, lambda-переменная), рекурсию, арность локального `def`, «не определён»,
отсутствие `on_load` для локального `def` и ячейку с декоратором из прошлой ячейки
([tests/test_functions_modules.py:288](tests/test_functions_modules.py:288),
[tests/test_cells.py:65](tests/test_cells.py:65)). Не покрыто следующее; всё прогнано вручную
и проходит (раздел 6):

- декоратор — вложенный `def` из объемлющей функции и параметр объемлющей функции;
- декорированный `def` в ветке `if` и `match`, в том числе дважды под одним именем в разных
  ветках тела функции;
- захваченный `def` арности 2 как декоратор и декоратор, связанный не на всех путях;
- локальный `def`, затеняющий функцию модуля, которая служит его декоратором;
- `g/N` после декорирования — даёт декорированное значение;
- порядок вычисления фабрик: `@f2(2)` над `@f1(1)` совпадает с CPython;
- в ячейках: замена декорированного `def` верхнего уровня и откат сессии после падения
  декоратора в рантайме.

## 3. Принято автором: рекурсия мимо декоратора

**Рекурсия из локального декорированного `def` идёт мимо декоратора.** Отличие записано в
спеке ([spec.md:408](spec.md:408), [spec.md:570](spec.md:570)) и закреплено тестом (`fact(3)`
даёт `7`).

Оставляю измерение, чтобы к вопросу не возвращаться: `@trace` на рекурсивном `fact(3)` на
уровне модуля печатает `call` четыре раза, внутри функции — один раз. В теле именованного fun
и `fact(n - 1)`, и `fact/1` дают функцию без обёртки. Следствие: `@memo` на рекурсивном
локальном `def` не кэширует рекурсивные вызовы. Дешёвого способа повторить Python нет —
обёртка ещё не связана, когда создаётся тело.

## 4. Мелочи

- `fun_arities` теперь нужен и декораторам ([eel/analysis.py:204](eel/analysis.py:204)), а
  комментарий говорит «только для `f/N`» ([eel/analysis.py:60](eel/analysis.py:60)).
- Вызов декоратора получает строку `def`, а Python относит применение декоратора к строке
  декоратора ([eel/emit.py:245](eel/emit.py:245)). Проверено: при падении внутри `@d` кадр
  стека указывает на строку `def`. Достаточно `dec.lineno`.
- Цикл `reversed(decorator_list)` написан дважды — в `on_load_form`
  ([eel/emit.py:173](eel/emit.py:173)) и в `emit_nested_def`
  ([eel/emit.py:244](eel/emit.py:244)).
- Арность lambda-переменной не проверяется: `d = lambda a, b: …; @d` компилируется и падает
  в рантайме с `badarity`. Спеке соответствует — арность проверяется только у модульной и
  локальной `def` ([spec.md:406](spec.md:406)), — хотя у lambda она известна синтаксически.
  Для проверки нужен отдельный регистр: `fun_arities` управляет синтаксисом `f/N`.
- `@g` на верхнеуровневый `def g` в ячейке, где `g` — уже функция сессии, даёт `decorator
  g/1 is not defined`: заменяемое имя в ячейку не передаётся
  ([eel/session.py:107](eel/session.py:107)). Python бы принял. Это старое правило ячеек, но
  декораторы делают его достижимым — стоит добавить одну фразу к
  [cells-spec.md:339](cells-spec.md:339).
- [nb-review.md:58](nb-review.md:58) говорит, что декораторы в ячейках отклоняются. Запись
  датирована, но читать её будут как актуальную.

## 5. Вне предмета — найдено при прогоне сьюта

- **Рантайм не в git.** [`.gitignore:7`](../.gitignore) игнорирует `*.erl`, а исключения
  сделаны только для старых путей (`!eel/runtime/*.erl`, `!tests/runtime/*.erl`, строки 8–9).
  В `new_era` под git попадают только `eel_rt/rebar.config` и `eel_rt/src/eel_rt.app.src`, а
  `eel_rt.erl` — нет. В свежем клоне компилятор падает с `eel_rt.erl is not found next to the
  compiler` ([eel/compiler.py:40](eel/compiler.py:40)). Нужны `!new_era/eel_rt/src/*.erl` и
  `!new_era/tests/runtime/*.erl`.
- **`tests/test_runtime.py::test_runtime_unit_tables`** компилирует
  `tests/runtime/eel_rt_tests.erl` ([tests/test_runtime.py:15](tests/test_runtime.py:15)),
  которого в `new_era` нет. В git есть только старый `tests/runtime/eel_rt_tests.erl` в корне
  репозитория.
- **`tests/test_methods.py::test_list_tuple_and_map_methods`** падает с `{undef, eel_rt,
  count, …}` ([tests/test_methods.py:16](tests/test_methods.py:16)). Компилятор разрешает
  `count/1` у list и tuple ([eel/analysis.py:41](eel/analysis.py:41)), спека его описывает
  ([spec.md:344](spec.md:344)), а в `eel_rt.erl` функции `count` нет.
- **`tests/test_debug.py::test_debug_smoke_happy_path`** падает с `TimeoutError: edb did not
  answer initialize` ([eel/debug.py:219](eel/debug.py:219)). В установленном Erlang модуля
  `edb` нет (`code:which(edb)` даёт `non_existing`) — это окружение, не код.

## 6. Проверено по факту

Модули:

- декоратор — вложенный `def` из объемлющей функции: `3`; параметр объемлющей функции: `3`;
- декорированный `def` в одной ветке `if`: `12`, `0`; под одним именем в двух ветках: `3`, `3`;
  в ветке `match`: `11`, `0`;
- локальный `def g`, декорированный функцией модуля `g`: `3`;
- функция, декорированная на верхнем уровне, как декоратор локального `def`: `4`;
- вложенные друг в друга декорированные рекурсивные `def`: `8`;
- `g/1` после декорирования даёт декорированное значение: `3`; декорированный `def` последним
  оператором — значение функции;
- `@g` на `def g`: `decorator g/1 is not defined`; `@d(g)` на `def g`: `name 'g' is not
  defined`;
- захваченный `def/2` как декоратор: `decorator d must take 1 argument (defined as d/2)`;
- декоратор, связанный не на всех путях: `unsafe variable 'd'`;
- `@print` локально: `builtin 'print' is not a decorator`;
- `@f2(2)` над `@f1(1)`: печать `eval f2`, `eval f1` — как в CPython.

Ячейки:

- декоратор — lambda-переменная из прошлой ячейки: `g(1)` даёт `3`, `g/1` в следующей ячейке —
  `5`;
- декоратор-`def` и декорированный `def` в одной ячейке: `3`;
- замена декорированного `def` верхнего уровня: `4`; рекурсивный декорированный `def`: `7`;
- функция арности 2 из прошлой ячейки как декоратор: ошибка компиляции, имени `g` после неё
  нет;
- падение декоратора в рантайме (`badarity`): сессия откатывается, `g` не определён.

Вне фичи — ведёт себя так же без декоратора:

- локальный `def`, затеняющий захваченное имя (переменную или собственное имя функции),
  компилируется и падает с `badmatch`;
- два одинаково названных `def` в ветках `if` на уровне ячейки дают `name 'g' is already
  defined in this cell`, а в теле функции модуля проходят — правило ячеек из cells-spec.

Раздел 1 — единственное, что отделяет фичу от законченной; раздел 3 закрыт решением автора,
остальное — по желанию.
