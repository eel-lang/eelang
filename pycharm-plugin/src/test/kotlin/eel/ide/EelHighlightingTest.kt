package eel.ide

import com.intellij.testFramework.fixtures.BasePlatformTestCase
import com.jetbrains.python.PythonFileType
import com.jetbrains.python.inspections.PyStatementEffectInspection
import com.jetbrains.python.inspections.unresolvedReference.PyUnresolvedReferencesInspection
import com.jetbrains.python.inspections.unusedLocal.PyUnusedLocalVariableInspection

/**
 * Highlighting-level checks of an eel file against the new-era language: valid programs stay
 * clean (the Python inspections are told what eel means), and what the compiler rejects gets the
 * compiler's message.
 */
class EelHighlightingTest : BasePlatformTestCase() {
    override fun setUp() {
        super.setUp()
        myFixture.enableInspections(
            PyUnresolvedReferencesInspection::class.java,
            PyStatementEffectInspection::class.java,
            PyUnusedLocalVariableInspection::class.java,
        )
    }

    private fun checkValid(code: String) {
        myFixture.configureByText(EelFileType, code.trimIndent())
        myFixture.checkHighlighting()
    }

    private fun messages(code: String): List<String> {
        myFixture.configureByText(EelFileType, code.trimIndent())
        return annotatorMessages(myFixture.file)
    }

    private fun assertMessage(expected: String, code: String) {
        val found = messages(code)
        assertTrue("expected [$expected], got $found", expected in found)
    }

    // ---- valid new-era programs ---------------------------------------------------------------

    fun test_valid_atoms_patterns_receive_and_rebinding() = checkValid(
        """
        def classify(code, payload):
            match code, payload:
                case 1, list():
                    Ok
                case 1, n if n > 100:
                    Error
                case 1, n:
                    n
                case _, _:
                    None

        def unpack(d):
            {"key": [x, y], Ok: tag} = d
            (x, y, tag)

        def listen():
            match receive():
                case {'type': Ok, 'value': v}:
                    v
                case Timeout(100):
                    None

        def rebinding(n):
            x = 1
            x = x + n
            x
        """,
    )

    fun test_valid_literal_atom_and_repeated_name_matches() = checkValid(
        """
        def f(x):
            x = 1
            1 = x
            "s" = x
            True = True
            None = None
            Ok = Ok
            (a, b) = x
            (a, a) = x
            a
        """,
    )

    fun test_valid_function_references_overloads_and_imports() = checkValid(
        """
        from Lists import map

        def zero():
            0

        def f(x):
            x

        def f(x, y):
            x

        def use(xs):
            h = f/1
            k = f/2
            g = map/2
            spawn(zero/0)
            Lists.map(f/1, xs)
            h(1)
            k(1, 2)
            g
        """,
    )

    fun test_valid_imports_and_remote_calls() = checkValid(
        """
        from Lists import map
        from Lists import map as m, reverse
        from Lists import map

        def use(xs):
            (map(lambda x: x, xs), m(lambda x: x, xs), reverse(xs),
             Lists.map(lambda x: x, xs), Maps.merge(xs, xs))
        """,
    )

    fun test_valid_decorators() = checkValid(
        """
        def dec(f):
            f

        def factory(n):
            def deco(f):
                def wrapped(x):
                    f(x) + n
                wrapped
            deco

        @dec
        def g(x):
            x

        @factory(1)
        def h(x):
            x

        @dec
        def factorial(n):
            if n > 0:
                n * factorial(n - 1)
            else:
                1

        @Lists.reverse
        def k(x):
            x

        def outer(parameter):
            def local_dec(f):
                f

            @local_dec
            @parameter
            @dec
            def g(x):
                x

            d = lambda f: f

            @d
            def h(x):
                x

            def fact(n):
                if n > 0:
                    n * fact(n - 1)
                else:
                    1

            (g(1), h(1))
        """,
    )

    fun test_valid_stdlib_methods() = checkValid(
        """
        def f(xs, d, s):
            (map(lambda x: x, xs), xs.count(1), d.keys(),
             d.values(), d.items(), d.get("a"), d.get("a", 0), s.startswith("a"),
             s.endswith("b"), s.lower(), s.upper(), s.strip(), s.lstrip(), s.rstrip(),
             s.split(), s.split(","), s.join([s]), s.replace("a", "b"), s.splitlines(),
             (1, 2).count(1))
        """,
    )

    fun test_valid_extended_stdlib_methods() = checkValid(
        """
        def f(xs, d, s, p, a):
            (filter(lambda x: x, xs), xs.sort(), xs.sort(lambda x: x),
             xs.sort_desc(), xs.sort_desc(lambda x: x), xs.reverse(), xs.index(1),
             xs.flatten(), xs.unique(), map(lambda x: x, xs),
             xs.count(1), d.get("k"), d.get("k", 0),
             (1, 2).index(1), (1, 2).reverse(),
             (1, 2).sort(), (1, 2).sort_desc(), (1, 2).count(1),
             s.find("a"), s.rfind("a"), s.partition(","), s.rpartition(","),
             s.split(","), s.rsplit(","), s.rsplit(), s.rsplit(",", 1),
             s.split(",", 1), s.strip("x"), s.lstrip("x"),
             s.rstrip("x"), s.to_atom(),
             p.is_alive(), p.get_info(), p.get_status(), p.get_name(),
             p.get_dict(), p.get_parent(), p.get_links(), p.link(p),
             p.unlink(p), p.monitor(p), p.demonitor(p), p.demonitor(p, True),
             p.get_monitors(), p.get_monitored_by(), p.send("x"),
             p.send_after(1, "x"), p.exit("x"), p.kill(), p.trap_exit(True),
             p.is_trapping_exit(), p.register(Name),
             a.get_env(), a.get_env(K), a.get_env(K, 0), a.set_env(K, 1),
             a.unset_env(K), a.is_loaded(), a.is_running(), a.start(),
             a.ensure_started(), a.stop(), a.load(), a.unload(), a.get_key(Vsn),
             a.get_keys(), a.get_version(), a.get_description(), a.get_modules(),
             a.get_deps(), a.get_dir(), a.get_master(), a.get_processes())

        def g():
            (apps(), app(Kernel), whereis(Name), spawn_link(lambda: None),
             spawn_monitor(lambda: None), sleep(1), exit(Ok))
        """,
    )

    fun test_valid_scopes_comprehensions_and_rebinding() = checkValid(
        """
        def f(xs, c):
            ys = [x for x in xs if x]
            zs = [x for x in xs]
            if c:
                v = 1
            else:
                v = 2
            d = {Ok: v, "k": 1}
            (ys, zs, v, d)

        def g():
            x = 1
            y = lambda: x
            x = 2
            y
        """,
    )

    fun test_valid_single_branch_forms() = checkValid(
        """
        def f(v):
            match v:
                case x if x > 0:
                    x
            match v:
                case int():
                    1
            match v:
                case 1 | 2:
                    3
            match receive():
                case x:
                    x
            match receive():
                case Timeout(0):
                    1
        """,
    )

    fun test_valid_annotations_tail_return_and_misc() = checkValid(
        """
        def f(x: Ok) -> MyError:
            y: int = x
            if x:
                y = 1
            pass
            return y

        def strings():
            "привет"

        def semis():
            x = 1; y = 2
            (x, y)
        """,
    )

    fun test_valid_slices_and_fstrings() = checkValid(
        """
        def slices(xs, s):
            (xs[1:4], xs[::-1], xs[1:4:2], xs[:], s[1:4], (1, 2)[1:])
        def fstrings(x):
            (f"hi {x}", f"{x + 1}", f"{{x}}")
        """,
    )

    fun test_valid_try_except_else_finally() = checkValid(
        """
        def safe(xs):
            try:
                try:
                    first = xs[0]
                except (Badarith, BadIndex) as error:
                    first = error
                else:
                    second = first + 1
                    second
                finally:
                    done = True
                done
            except Error as reason:
                reason
            finally:
                cleaned = True
        """,
    )

    // ---- forbidden syntax (compiler messages) ------------------------------------------------

    fun test_loops_classes_and_delete_are_forbidden() {
        assertMessage("loop For is forbidden — eel has no mutation", "def f(xs):\n    for x in xs:\n        x")
        assertMessage("loop While is forbidden — eel has no mutation", "def f(xs):\n    while xs:\n        xs")
        assertMessage("classes are not supported — eel has no types", "class T:\n    pass\ndef f():\n    1")
        assertMessage("del is forbidden", "def f(x):\n    del x")
    }

    fun test_exceptions_and_scoping_statements_are_forbidden() {
        assertMessage("statement With is not supported", "def f(x):\n    with x:\n        x")
        assertMessage("statement Global is not supported", "def f():\n    global x")
        assertMessage("statement Nonlocal is not supported", "def f():\n    x = 1\n    def g():\n        nonlocal x\n        x")
        assertMessage("assert is not supported", "def f(x):\n    assert x")
        assertMessage("statement Raise is not supported", "def f():\n    raise ValueError")
        assertMessage("yield is not supported", "def f(x):\n    yield x")
        assertMessage("async functions are not supported", "async def f(x):\n    x")
    }

    fun test_try_scope_and_selectors() {
        assertMessage(
            "except expects an error kind atom (e.g. Badarith, Error) or a tuple of error kinds",
            "def f():\n    try:\n        1\n    except nope:\n        2",
        )
        assertMessage(
            "bare except must be last",
            "def f():\n    try:\n        1\n    except:\n        2\n    except Badarith:\n        3",
        )
        assertMessage(
            "except* is not supported",
            "def f():\n    try:\n        1\n    except* Badarith:\n        2",
        )
        assertMessage(
            "name 'first' is not defined",
            "def f():\n    try:\n        first = 1\n    except:\n        first",
        )
        assertMessage(
            "unsafe variable 'x'",
            "def f(c):\n    try:\n        if c:\n            x = 1\n    except:\n        pass\n    x",
        )
        assertMessage(
            "unsafe variable 'x'",
            "def f():\n    try:\n        x = 1\n    finally:\n        x",
        )
        assertMessage(
            "unsafe variable 'x'",
            "def f():\n    try:\n        x = 1\n    finally:\n        x = 2\n    x",
        )
    }

    fun test_unsupported_literals_operators_and_containers() {
        assertMessage("sets are not supported", "def f():\n    x = {1, 2}")
        assertMessage("eel has no sets — set comprehension is not supported", "def f(xs):\n    {x for x in xs}")
        assertMessage("generator expressions are not supported yet", "def f(xs):\n    (x for x in xs)")
        assertMessage("f-string conversions are not supported", "def f(x):\n    f\"{x!r}\"\n")
        assertMessage("f-string formatting is not supported", "def f(x):\n    f\"{x:>10}\"\n")
        assertMessage("bytes literals are not supported", "def f():\n    b\"x\"")
        assertMessage("walrus operator := is not supported", "def f(x):\n    print(y := x)")
        assertMessage("identity comparisons (is/is not) are not supported", "def f(a, b):\n    a is b")
        assertMessage("identity comparisons (is/is not) are not supported", "def f(a, b):\n    a is not b")
        assertMessage("operator Invert is not supported", "def f(a):\n    ~a")
        assertMessage("operator BitAnd is not supported", "def f(a, b):\n    a & b")
        assertMessage("operator BitXor is not supported", "def f(a, b):\n    a ^ b")
        assertMessage("operator LShift is not supported", "def f(a, b):\n    a << b")
        assertMessage("comparison chains are not supported yet", "def f(a, b, c):\n    a < b < c")
        assertMessage("operator MatMult is not supported", "def f(a):\n    a @ a")
        assertMessage("complex literals are not supported", "def f():\n    1j")
        assertMessage("unsupported literal", "def f():\n    x = ...")
        assertMessage("dict unpacking is not supported", "def f(d):\n    x = {**d}")
        assertMessage("starred expressions are not supported", "def f(xs):\n    (1, *xs)")
        assertMessage("unpacking in a list literal is not supported", "def f(xs):\n    [1, *xs]")
    }

    fun test_valid_dict_union() = checkValid(
        """
        def merge(a, b):
            merged = a | b | {"x": 1}
            merged | {}
        """,
    )

    fun test_assignment_forms() {
        assertMessage("chained assignment a = b = … is not supported", "def f():\n    a = b = 1")
        assertMessage("annotation without a value is not supported", "def f():\n    y: int")
        assertMessage("annotation is only allowed on a name", "def f(x):\n    x[0]: int = 1")
        assertMessage("only single target (not tuple) can be annotated", "def f(v):\n    (a, b): int = v")
        assertMessage("augmented assignment is not supported", "def f(x):\n    x += 1")
        assertMessage("augmented assignment is not supported", "def merge(a, b):\n    a |= b\n    a")
        assertMessage("unsupported assignment pattern", "def f(xs):\n    xs[0] = 1")
        assertMessage("unsupported assignment pattern", "def f(obj):\n    obj.attr = 1")
        assertMessage("* is not allowed in a tuple pattern", "def f(v):\n    a, *b = v")
        assertMessage("star is only allowed for a lowercase name", "def f(v):\n    [*Ok] = v")
        assertMessage("only one star, and at the end of the pattern", "def f(xs):\n    [*a, b] = xs")
        assertMessage(
            "a dictionary pattern key must be a literal or a capitalized atom",
            "def f(d, k):\n    {k: x} = d\n    x",
        )
        assertMessage("return is allowed only in tail position", "def f(x):\n    return x\n    1")
        assertMessage("return is allowed only in tail position", "def f(x):\n    if x:\n        return 1\n    2")
    }

    // ---- imports -----------------------------------------------------------------------------

    fun test_import_forms() {
        assertMessage("`import` is not supported — use from Module import function", "import Lists\ndef f():\n    1")
        assertMessage(
            "hierarchical imports are not supported — modules are flat",
            "from a.b import f\ndef g():\n    1",
        )
        assertMessage(
            "invalid module name 'lists' — a module name is CapWords like 'Lists'",
            "from lists import reverse\ndef f(xs):\n    reverse(xs)",
        )
        assertMessage(
            "invalid module name 'HTTPServer' — a module name is CapWords like 'HttpServer'",
            "from HTTPServer import x\ndef f():\n    1",
        )
        assertMessage("module name 'EelRt' is reserved", "from EelRt import x\ndef f():\n    1")
        assertMessage("module name 'Timeout' is reserved", "from Timeout import x\ndef f():\n    1")
        assertMessage("module name 'Receive' is reserved", "from Receive import x\ndef f():\n    1")
        assertMessage("import * is not supported", "from Lists import *\ndef f():\n    1")
        assertMessage("relative imports are not supported", "from . import x\ndef f():\n    1")
        assertMessage(
            "imports are only allowed at the top level",
            "def f():\n    from Lists import reverse\n    1",
        )
    }

    fun test_import_aliases_and_collisions() {
        assertMessage(
            "name 'receive' is reserved by the compiler",
            "from Lists import map as receive\ndef f():\n    1",
        )
        assertMessage(
            "capitalized names are atoms — an import alias is lowercase",
            "from Lists import map as M\ndef f():\n    1",
        )
        assertMessage("'_' cannot be an import alias", "from Lists import map as _\ndef f():\n    1")
        assertMessage(
            "duplicate import of 'map' (already from lists import map)",
            "from Lists import map\nfrom Maps import map\ndef f():\n    1",
        )
        assertMessage(
            "duplicate import of 'map' (already from lists import map)",
            "from Lists import map\nfrom Lists import reverse as map\ndef f():\n    1",
        )
        assertMessage(
            "defining imported function 'map'",
            "from Lists import map\ndef map(x):\n    x",
        )
        assertMessage(
            "name 'map' is an imported function and cannot be used as a variable",
            "from Lists import map\ndef f():\n    map = 1",
        )
        assertMessage(
            "parameter 'map' has the name of an imported function",
            "from Lists import map\ndef f(map):\n    1",
        )
        assertMessage(
            "name 'map' is an imported function and cannot be used as a variable",
            "from Lists import map\ndef f(xs):\n    [map for map in xs]",
        )
        assertMessage(
            "defining imported function 'map'",
            "from Lists import map\ndef f():\n    def map(x):\n        x",
        )
    }

    // ---- names, scopes and function references ------------------------------------------------

    fun test_unsafe_and_undefined_names() {
        assertMessage("unsafe variable 'x'", "def f(c):\n    if c:\n        x = 1\n    x")
        assertMessage("unsafe variable 'x'", "def f(c):\n    if c:\n        x = 1\n    x = 2\n    x")
        assertMessage("unsafe variable 'x'", "def f(c, v):\n    if c:\n        x = 1\n    (x, y) = v")
        assertMessage("unsafe variable 'x'", "def f(c):\n    if c:\n        x = 1\n    g = lambda: x\n    g")
        assertMessage(
            "unsafe variable 'x'",
            "def f(c, v):\n    if c:\n        x = 1\n    match v:\n        case y if y == x:\n            1\n        case _:\n            2",
        )
        assertMessage(
            "unsafe variable 'x'",
            "def f(v):\n    if v == 1:\n        x = 1\n    elif v == 2:\n        x = 2\n    x",
        )
        assertMessage(
            "unsafe variable 'x'",
            "def f(v):\n    match v:\n        case 1:\n            x = 1\n        case 2:\n            1\n    x",
        )
        assertMessage("name 'x' is not defined", "def f():\n    x")
        assertMessage("name 'y' is not defined", "def f():\n    g = lambda: y\n    g")
        assertMessage("wildcard '_' cannot be read as a variable", "def f():\n    _")
    }

    fun test_comprehension_targets() {
        assertMessage(
            "comprehension target 'x' is already bound",
            "def f(xs):\n    x = 1\n    [x for x in xs]",
        )
        assertMessage(
            "comprehension target 'x' is already bound",
            "def f(xs):\n    [x + y for x in xs for x in xs]",
        )
        assertMessage(
            "comprehension target 'x' is already bound",
            "def f(xs, x):\n    [x for x in xs]",
        )
    }

    fun test_function_references_and_values() {
        assertMessage("function 'f' is not a value — use f/N", "def f(x):\n    x\ndef g():\n    h = f\n    h")
        assertMessage(
            "imported function 'map' is not a value — use map/N",
            "from Lists import map\ndef f():\n    g = map\n    g",
        )
        assertMessage(
            "module function Lists.map is not a value — use an explicit arity: /N",
            "def g():\n    h = Lists.map\n    h",
        )
        assertMessage(
            "builtin 'print' is not a value — wrap it in a lambda",
            "def f():\n    g = print\n    g",
        )
        assertMessage(
            "function f/2 is not defined (have: f/1)",
            "def f(x):\n    x\ndef g():\n    h = f/2\n    h",
        )
        assertMessage(
            "builtin 'range' is not a value — wrap it in a lambda",
            "def g():\n    h = range/1",
        )
        assertMessage(
            "function 'f' is not a value — use f/N",
            "def f(x):\n    x\ndef g():\n    f/-1",
        )
        assertMessage(
            "function g/1 is not defined (nested g/2)",
            "def f():\n    def g(a, b):\n        a\n    h = g/1\n    h",
        )
    }

    fun test_calls_and_methods() {
        assertMessage("name 'nope' is not defined (function nope/1)", "def f():\n    nope(1)")
        assertMessage("function one/2 is not defined (have: one/1)", "def one(a):\n    a\ndef use(x):\n    one(x, x)")
        assertMessage(
            "method append/1 is not supported (standard library only)",
            "def f():\n    [1].append(2)",
        )
        assertMessage(
            "method map/0 is not supported (standard library only)",
            "def f():\n    [1].map()",
        )
        assertMessage(
            "method filter/1 is not supported (standard library only)",
            "def f(xs):\n    xs.filter(lambda x: x)",
        )
        assertMessage(
            "method get/0 is not supported (standard library only)",
            "def f(d):\n    d.get()",
        )
        assertMessage(
            "a call is only allowed on a name, Module.function or a method",
            "def f():\n    (lambda x: x)(1)",
        )
        assertMessage(
            "a call is only allowed on a name, Module.function or a method",
            "def g():\n    1\ndef f():\n    g()()",
        )
        assertMessage(
            "attribute access is not supported (stdlib methods are called as value.method(...), modules as Module.function(...))",
            "def f(p):\n    p.x",
        )
        assertMessage("receive is only allowed as `match receive():`", "def f():\n    x = receive()\n    x")
        assertMessage(
            "receive takes no arguments (use `case Timeout(ms):` for a timeout)",
            "def f():\n    receive(100)",
        )
        assertMessage(
            "capitalized names are atoms — they take no arguments",
            "def f():\n    Ok(1)",
        )
    }

    fun test_repr_builtin() {
        checkValid(
            """
            def f(x):
                repr(x)
            """,
        )
        assertMessage("repr takes one argument, got 2", "def f(x):\n    repr(x, x)")
        assertMessage(
            "builtin 'repr' is not a value — wrap it in a lambda",
            "def f():\n    g = repr\n    g",
        )
        assertMessage("builtin 'repr' is not a decorator", "@repr\ndef f():\n    1")
    }

    fun test_bool_builtin() {
        checkValid(
            """
            def f(x):
                bool(x)

            def g(x):
                match x:
                    case bool():
                        True
                    case _:
                        bool(x)
            """,
        )
        assertMessage("bool takes one argument, got 0", "def f():\n    bool()")
        assertMessage("bool takes one argument, got 2", "def f(x):\n    bool(x, x)")
        assertMessage(
            "builtin 'bool' is not a value — wrap it in a lambda",
            "def f():\n    g = bool\n    g",
        )
    }

    fun test_map_filter_and_reduce_builtins() {
        checkValid(
            """
            def f(xs):
                (map(lambda x: x + 1, xs),
                 filter(lambda x: x > 0, xs), filter(None, xs),
                 reduce(lambda acc, x: acc + x, xs, 0))
            """,
        )
        assertMessage("map takes exactly two arguments, got 1", "def f(xs):\n    map(xs)")
        assertMessage("filter takes exactly two arguments, got 1", "def f(xs):\n    filter(xs)")
        assertMessage("filter takes exactly two arguments, got 3", "def f(xs):\n    filter(None, xs, xs)")
        assertMessage("reduce takes two or three arguments, got 1", "def f(xs):\n    reduce(xs)")
        assertMessage(
            "builtin 'map' is not a value — wrap it in a lambda",
            "def f():\n    g = map\n    g",
        )
        assertMessage(
            "builtin 'filter' is not a value — wrap it in a lambda",
            "def f():\n    g = filter\n    g",
        )
        assertMessage(
            "builtin 'reduce' is not a decorator",
            "@reduce\ndef f():\n    1",
        )
    }

    fun test_reserved_and_function_names() {
        assertMessage(
            "capitalized names are atoms — a function name is lowercase",
            "def Ok():\n    1",
        )
        assertMessage("name 'receive' is reserved by the compiler", "def receive():\n    None")
        assertMessage("name 'eel_rt' is reserved by the compiler", "def eel_rt():\n    None")
        assertMessage("function name '_' is reserved", "def _():\n    1")
        assertMessage("name 'eel_on_load' is reserved by the compiler", "def eel_on_load():\n    1")
        assertMessage("name 'eel_on_load' is reserved by the compiler", "def f():\n    def eel_on_load():\n        1")
        assertMessage("name 'receive' is reserved by the compiler", "def f():\n    receive = 1")
        assertMessage("name 'receive' is reserved by the compiler", "def f(receive):\n    1")
        assertMessage("name '__eel_key__' is reserved by the compiler", "def f():\n    __eel_key__ = 1")
        assertMessage("name '__eel_match__' is reserved by the compiler", "def f(__eel_match__):\n    __eel_match__")
        assertMessage(
            "capitalized names are atoms — a parameter name is lowercase",
            "def f(X):\n    X",
        )
        assertMessage(
            "parameters with defaults/vararg/kwonly are not supported",
            "def f(a=1):\n    a",
        )
        assertMessage(
            "parameters with defaults/vararg/kwonly are not supported",
            "def f(*args):\n    args",
        )
        assertMessage(
            "parameters with defaults/vararg/kwonly are not supported",
            "def f(*, x):\n    x",
        )
        assertMessage(
            "parameters with defaults/vararg/kwonly are not supported",
            "def f(x, /):\n    x",
        )
        assertMessage(
            "parameter 'g' has the same name as the nested function",
            "def f():\n    def g(g):\n        1",
        )
        assertMessage(
            "duplicate definition of function f/1",
            "def f(a):\n    a\n\ndef f(b):\n    b",
        )
        assertMessage("name 'receive' is reserved by the compiler", "def f():\n    receive")
    }

    // ---- match, patterns and guards -----------------------------------------------------------

    fun test_single_branch_match_and_timeout_rules() {
        assertMessage(
            "Timeout is only allowed inside `match receive():`",
            "def f(x):\n    match x:\n        case Timeout(100):\n            1\n        case _:\n            2",
        )
        assertMessage(
            "Timeout clause must be the last one",
            "def f():\n    match receive():\n        case Timeout(100):\n            1\n        case Ok:\n            2",
        )
        assertMessage(
            "Timeout clause takes no guard",
            "def f(x):\n    match receive():\n        case Ok:\n            1\n        case Timeout(100) if x:\n            2",
        )
        assertMessage(
            "Timeout takes exactly one positional argument (milliseconds)",
            "def f():\n    match receive():\n        case Ok:\n            1\n        case Timeout():\n            2",
        )
        assertMessage(
            "Timeout is only allowed inside `match receive():`",
            "def f(v):\n    match v:\n        case (Timeout(5), x):\n            x\n        case _:\n            0",
        )
        assertMessage(
            "Timeout is only allowed inside `match receive():`",
            "def f():\n    match receive():\n        case (Timeout(5), x):\n            x",
        )
    }

    fun test_patterns() {
        assertMessage(
            "capitalized pattern takes no arguments — eel has no types in this release",
            "def f(x):\n    match x:\n        case Ok(1):\n            1\n        case _:\n            0",
        )
        assertMessage(
            "int() takes no arguments",
            "def f(x):\n    match x:\n        case int(1):\n            1\n        case _:\n            0",
        )
        assertMessage(
            "unknown pattern foo(…) — type patterns are int, float, bool, str, list, tuple, dict",
            "def f(x):\n    match x:\n        case foo(1):\n            1\n        case _:\n            0",
        )
        assertMessage(
            "as-pattern is not supported",
            "def f(x):\n    match x:\n        case [1] as y:\n            y\n        case _:\n            0",
        )
        assertMessage(
            "**rest in a pattern is not supported",
            "def f(x):\n    match x:\n        case {**rest}:\n            rest\n        case _:\n            0",
        )
        assertMessage(
            "only one star, and at the end of the pattern",
            "def f(x):\n    match x:\n        case [*a, b]:\n            a\n        case _:\n            0",
        )
        assertMessage(
            "* is only allowed in a list pattern",
            "def f(x):\n    match x:\n        case (1, *a):\n            a\n        case _:\n            0",
        )
        assertMessage(
            "star is only allowed for a lowercase name",
            "def f(x):\n    match x:\n        case [*Ok]:\n            1\n        case _:\n            0",
        )
        assertMessage(
            "duplicate name 'x' in a pattern",
            "def f(v):\n    match v:\n        case (x, x):\n            x\n        case _:\n            0",
        )
        assertMessage(
            "or-pattern alternatives must bind the same names",
            "def f(v):\n    match v:\n        case (Ok, w) | Error:\n            w\n        case _:\n            0",
        )
    }

    fun test_guards() {
        assertMessage(
            "a guard cannot compute",
            "def f(x):\n    match x:\n        case 1 if g(x):\n            1\n        case _:\n            0",
        )
        assertMessage(
            "a guard cannot compute",
            "def f(xs):\n    match xs:\n        case x if x[0]:\n            1\n        case _:\n            0",
        )
        assertMessage(
            "a guard cannot compute",
            "def f(x):\n    match x:\n        case x if (lambda: 1)():\n            1\n        case _:\n            0",
        )
        assertMessage(
            "a guard cannot compute",
            "def f(x):\n    match x:\n        case x if (1 if x else 2):\n            1\n        case _:\n            0",
        )
        assertMessage(
            "a guard cannot compute",
            "def f(xs):\n    match xs:\n        case x if 1 in x:\n            1\n        case _:\n            0",
        )
        assertMessage(
            "`%` is not allowed in a guard — move the computation into the branch body",
            "def f(x):\n    match x:\n        case n if n % 2 == 0:\n            1\n        case _:\n            0",
        )
        assertMessage(
            "`//` is not allowed in a guard — move the computation into the branch body",
            "def f(x):\n    match x:\n        case n if n // 2:\n            1\n        case _:\n            0",
        )
        assertMessage(
            "`**` is not allowed in a guard — move the computation into the branch body",
            "def f(x):\n    match x:\n        case n if n ** 2:\n            1\n        case _:\n            0",
        )
        assertMessage(
            "a guard cannot compute",
            "def f(x):\n    match x:\n        case y if +y:\n            1\n        case _:\n            0",
        )
        assertMessage(
            "a guard cannot compute",
            "def f(x):\n    match x:\n        case d if d | {}:\n            1\n        case _:\n            0",
        )
    }

    // ---- decorators --------------------------------------------------------------------------

    fun test_decorator_rules() {
        assertMessage(
            "decorator d must take 1 argument (defined as d/2)",
            "def outer():\n    def d(a, b):\n        a\n    @d\n    def g():\n        1\n    g()",
        )
        assertMessage(
            "decorator d must take 1 argument (defined as d/2)",
            "def outer():\n    def d(a, b):\n        a\n    def inner():\n        @d\n        def g():\n            1\n        g()\n    inner()",
        )
        assertMessage(
            "decorator nope/1 is not defined",
            "def outer():\n    @nope\n    def g():\n        1\n    g()",
        )
        assertMessage(
            "unsafe variable 'd'",
            "def outer(c):\n    if c:\n        def d(f):\n            f\n    @d\n    def g():\n        1\n    g()",
        )
        assertMessage(
            "decorator d must take 1 argument (defined as d/2)",
            "def d(a, b):\n    a\n@d\ndef f():\n    1",
        )
        assertMessage("decorator nope/1 is not defined", "@nope\ndef f():\n    1")
        assertMessage("builtin 'print' is not a decorator", "@print\ndef f():\n    1")
        assertMessage(
            "function d/3 is not defined (have: d/2)",
            "def d(a, b):\n    a\n@d(1, 2, 3)\ndef f():\n    1",
        )
        assertMessage(
            "decorator must be a name, Module.function or a call of them",
            "@a.b.c\ndef f():\n    1",
        )
        assertMessage(
            "capitalized names are atoms — not decorators",
            "@Ok\ndef f():\n    1",
        )
        assertMessage(
            "named arguments are not supported",
            "@trace(level=1)\ndef f():\n    1",
        )
        assertMessage(
            "decorated local function cannot be recursive — recursion would bypass its decorators",
            "def dec(f):\n    f\ndef outer():\n    @dec\n    def fact(n):\n        if n > 0:\n            fact(n - 1)\n        else:\n            1\n    fact(3)",
        )
        assertMessage(
            "decorated local function cannot be recursive — recursion would bypass its decorators",
            "def dec(f):\n    f\ndef outer():\n    @dec\n    def fact(n):\n        g = fact/1\n        g(n - 1)\n    fact(3)",
        )
    }

    // ---- module shape ------------------------------------------------------------------------

    fun test_module_shape() {
        assertMessage("only def and from … import are allowed at the top level", "1\ndef f():\n    1")
        assertMessage("only def and from … import are allowed at the top level", "x = 1\ndef f():\n    1")
        assertMessage("a module must define at least one function", "from Lists import map")
        assertMessage("a module must define at least one function", "")
    }

    // ---- plain Python is left alone ------------------------------------------------------------

    fun test_python_unresolved_reference_inspection_is_off_for_eel_files() {
        myFixture.configureByText(
            EelFileType,
            """
            def f():
                Ok
                missing_call(1)
                missing_value
            """.trimIndent(),
        )
        assertEquals(
            emptyList<String>(),
            pythonUnresolvedReferenceMessages(myFixture.file, testRootDisposable),
        )
    }

    fun test_python_unresolved_reference_inspection_stays_on_for_python_files() {
        myFixture.configureByText(PythonFileType.INSTANCE, "missing_value\n")
        assertEquals(
            listOf("Unresolved reference 'missing_value'"),
            pythonUnresolvedReferenceMessages(myFixture.file, testRootDisposable),
        )
    }

    fun test_python_file_keeps_python_rules() {
        myFixture.configureByText(
            PythonFileType.INSTANCE,
            """
            <error>{'k': v}</error> = d
            def f():
                <warning>x + 1</warning>
            """.trimIndent(),
        )
        myFixture.checkHighlighting()
    }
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
}
