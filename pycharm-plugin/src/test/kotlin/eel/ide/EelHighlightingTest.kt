package eel.ide

import com.intellij.testFramework.fixtures.BasePlatformTestCase
import com.jetbrains.python.PythonFileType
import com.jetbrains.python.inspections.PyStatementEffectInspection
import com.jetbrains.python.inspections.unresolvedReference.PyUnresolvedReferencesInspection
import com.jetbrains.python.inspections.unusedLocal.PyUnusedLocalVariableInspection

/**
 * Highlighting-level checks of an eel file: the Python inspections that would complain about valid
 * eel stay quiet, and what eel itself forbids is an error.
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

    private fun checkEel(code: String) {
        myFixture.configureByText(EelFileType, code.trimIndent())
        myFixture.checkHighlighting()
    }

    // ---- valid eel that Python would complain about ---------------------------------------------

    fun test_atoms_patterns_and_receive_raise_no_python_complaints() = checkEel(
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

        def ping(pid):
            send(pid, Ok)
            spawn(lambda: ping(self()))
            None

        def rebinding(n):
            x = 1
            x = x + n
            x
        """,
    )

    fun test_an_atom_key_of_a_case_mapping_is_not_a_python_error() = checkEel(
        """
        def kind(d):
            match d:
                case {Ok: x}:
                    x
                case {MyError: x}:
                    x
                case _:
                    None

        def nested(d):
            match d:
                case {Info: {Ok: x}}:
                    x
                case _:
                    None
        """,
    )

    fun test_the_last_expression_of_a_body_is_its_value() = checkEel(
        """
        def sign(n):
            if n < 0:
                -1
            elif n == 0:
                y = 0
                y
            else:
                1

        def doubled(n):
            x = n * 2
        """,
    )

    fun test_or_assign_merges_maps() = checkEel(
        """
        def merge(a, b):
            a |= b
            a
        """,
    )

    fun test_nested_defs_lambdas_and_decorators() = checkEel(
        """
        @sync
        def timed(f):
            @trace
            def wrapper(x):
                def inner(y):
                    y
                inner(x)

            lambda y: wrapper(y)
        """,
    )

    fun test_the_timeout_takes_a_name_as_well_as_a_value() = checkEel(
        """
        def wait():
            match receive():
                case Ok:
                    1
                case Timeout(ms):
                    2
        """,
    )

    fun test_module_level_defs_and_imports() = checkEel(
        """
        from lists import reverse
        import a.b.c as u
        from a.b import f as g

        def hello(x):
            u.f(g(x), reverse([1, 2]))
        """,
    )

    // ---- what eel forbids -----------------------------------------------------------------------

    fun test_loops_are_forbidden() = checkEel(
        """
        def f(xs):
            <error descr="loop for is forbidden — eel has no mutation">for</error> x in xs:
                x
            <error descr="loop while is forbidden — eel has no mutation">while</error> xs:
                xs
        """,
    )

    fun test_classes_are_not_supported() = checkEel(
        """
        <error descr="classes are not supported — eel has no types">class</error> T:
            pass
        """,
    )

    fun test_del_is_forbidden() = checkEel(
        """
        def f(x):
            <error descr="del is forbidden">del</error> x
        """,
    )

    fun test_mutating_assignment_is_not_supported() = checkEel(
        """
        def f(x):
            x <error descr="mutating assignment += is not supported">+=</error> 1
            x
        """,
    )

    fun test_or_assign_needs_a_name() = checkEel(
        """
        def merge(a, b):
            <error descr="|= is only allowed on a name">a['k']</error> |= b
            a
        """,
    )

    fun test_is_is_not_supported() = checkEel(
        """
        def same(a, b):
            a <error descr="the is operator is not supported in eel">is</error> b
        """,
    )

    fun test_comparison_chains_are_not_supported_yet() = checkEel(
        """
        def between(a, b, c):
            <error>a < b < c</error>
        """,
    )

    fun test_bitwise_operators_are_not_supported() = checkEel(
        """
        def both(a, b):
            a <error>&</error> b
        """,
    )

    fun test_invert_is_not_supported() = checkEel(
        """
        def inv(a):
            <error descr="operator ~ is not supported in eel">~</error>a
        """,
    )

    fun test_fstrings_and_bytes_are_not_supported() = checkEel(
        """
        def f():
            x = <error descr="f-strings are not supported in eel">f"n"</error>
            y = <error descr="bytes literals are not supported in eel">b"x"</error>
            1
        """,
    )

    fun test_sets_are_not_supported() = checkEel(
        """
        def f(xs):
            a = <error descr="eel has no sets — a set literal is not supported">{1, 2}</error>
            b = <error descr="eel has no sets — set comprehension is not supported">{x for x in xs}</error>
            c = <error descr="generator expressions are not supported yet">(x for x in xs)</error>
            1
        """,
    )

    fun test_slices_are_not_supported_yet() = checkEel(
        """
        def f(xs):
            xs[<error descr="slices are not supported yet">1:2</error>]
        """,
    )

    fun test_named_and_star_arguments_are_not_supported() = checkEel(
        """
        def g(a):
            a

        def h(xs):
            g(<error descr="named arguments are not supported">x=1</error>)
            g(<error descr="star arguments are not supported in eel">*xs</error>)
            g(<error>**xs</error>)
            "a".split(<error descr="named method arguments are not supported">sep=" "</error>)
        """,
    )

    fun test_atoms_take_no_arguments() = checkEel(
        """
        def f():
            <error descr="capitalized names are atoms — they take no arguments">Ok(1)</error>
        """,
    )

    fun test_receive_takes_no_arguments() = checkEel(
        """
        def f():
            <error descr="receive takes no arguments (use `case Timeout(ms):` for a timeout)">receive(100)</error>
        """,
    )

    fun test_assignment_targets() = checkEel(
        """
        def f(xs, obj, d):
            {"k": v} = d
            [h, *t] = xs
            <error descr="unsupported assignment target (index/attribute)">xs[0]</error> = 1
            <error descr="unsupported assignment target (index/attribute)">obj.attr</error> = 1
            <error descr="chained assignment a = b = … is not supported">a = b = 1</error>
            (v, h, t)
        """,
    )

    fun test_star_in_a_pattern() = checkEel(
        """
        def f(xs):
            [<error descr="only one star, and at the end of the pattern">*a</error>, b] = xs
            (a, b)
        """,
    )

    fun test_return_only_in_tail_position() = checkEel(
        """
        def f(x):
            <error descr="return is allowed only in tail position">return</error> x
            1

        def g(x):
            if x:
                <error descr="return is allowed only in tail position">return</error> 1
            2

        def h(x):
            if x:
                return 1
            else:
                return 2
        """,
    )

    fun test_functions_are_lowercase() = checkEel(
        """
        def <error descr="capitalized names are atoms — a function name is lowercase">Ok</error>():
            1

        def <error descr="name 'receive' is reserved by the compiler">receive</error>():
            None

        def <error descr="name 'Timeout' is reserved by the compiler">Timeout</error>():
            None

        def <error descr="name 'eel_rt' is reserved by the compiler">eel_rt</error>():
            None

        def g(<error descr="capitalized names are atoms — a parameter name is lowercase">X</error>):
            X

        def h(<error descr="parameters with defaults/vararg are not supported yet">a=1</error>):
            a

        def i(<error descr="parameters with defaults/vararg are not supported yet">*args</error>):
            args
        """,
    )

    fun test_duplicate_definitions_by_arity() = checkEel(
        """
        def f(a):
            a

        def f(a, b):
            b

        def <error descr="duplicate definition of function f/1">f</error>(x):
            x
        """,
    )

    fun test_a_call_is_by_name_and_arity() = checkEel(
        """
        def one(a):
            a

        def two(a, b):
            b

        def use(x):
            one(x)
            two(x, x)
            <error descr="function one/2 is not defined (have: one/1)">one</error>(x, x)
            <error descr="function two/1 is not defined (have: two/2)">two</error>(x)

        def closures(x):
            def g(a):
                a

            g(x)
            <error descr="function g/2 is not defined (have: g/1)">g</error>(x, x)
        """,
    )

    fun test_a_name_with_several_arities_is_not_a_value() = checkEel(
        """
        def fib(n):
            n

        def fib(n, acc):
            acc

        def use(x):
            <error descr="fib has several arities (fib/1, fib/2) — a bare name cannot choose one">fib</error>
            g = <error descr="fib has several arities (fib/1, fib/2) — a bare name cannot choose one">fib</error>
            (g, x)
        """,
    )

    fun test_a_captured_name_cannot_be_rebound() = checkEel(
        """
        def captured():
            y = 1
            def g(x):
                x + y
            <error descr="name 'y' is captured by a closure and cannot be rebound">y</error> = 100
            g(1)

        def with_lambda():
            y = 1
            f = lambda: y
            <error descr="name 'y' is captured by a closure and cannot be rebound">y</error> = 2
            f()

        def through_two_closures():
            y = 1
            def g():
                def h():
                    y
                h()
            <error descr="name 'y' is captured by a closure and cannot be rebound">y</error> = 2
            g()

        def calling_a_closure_captures_it():
            def g():
                1
            def h():
                g()
            def <error descr="name 'g' is captured by a closure and cannot be rebound">g</error>(a):
                a
            h()
        """,
    )

    fun test_valid_rebindings_stay_clean() = checkEel(
        """
        def rebind_before_the_closure():
            y = 1
            y = 2
            def g(x):
                x + y
            g(1)

        def closure_of_its_own_name():
            y = 1
            def g(y):
                y
            y = 2
            g(y)

        def a_good_rebinding():
            y = 1
            y = 2
            y
        """,
    )

    fun test_an_import_and_a_builtin_are_not_values() = checkEel(
        """
        from lists import reverse
        import a.b as u

        def use(xs):
            <error descr="an imported function is not a value — wrap it in a lambda">reverse</error>
            <error descr="an imported function is not a value — wrap it in a lambda">u</error>
            <error descr="builtin 'print' is not a value">print</error>
            reverse(xs)
            u.f(xs)
            print(xs)
        """,
    )

    fun test_a_local_shadows_the_module_and_the_builtins() = checkEel(
        """
        def fib(n):
            n

        def fib(n, acc):
            acc

        def use(fib, print):
            fib
            print
            g = lambda: fib
            g()

        def shadowed():
            def print(x):
                x

            print(1)
            print
        """,
    )

    fun test_import_forms() = checkEel(
        """
        <error descr="import * is not supported">from lists import *</error>
        <error descr="relative imports are not supported">from . import x</error>
        """,
    )

    fun test_a_dict_target_binds_its_values() = checkEel(
        """
        from lists import reverse

        def f(d):
            {"k": reverse} = d
            reverse

        def g(d):
            {"k": print} = d
            print
        """,
    )

    fun test_a_comprehension_target_does_not_shadow_the_builtin() = checkEel(
        """
        def f(xs):
            [len for len in xs]
            lambda: <error descr="builtin 'len' is not a value">len</error>
        """,
    )

    fun test_builtin_arity_is_checked() = checkEel(
        """
        def f(x):
            <error descr="print takes exactly one argument, got 2">print</error>(x, x)
            <error descr="zip takes exactly two lists, got 1">zip</error>(x)
            <error descr="range takes one to three arguments, got 0">range</error>()
            <error descr="self takes no arguments, got 1">self</error>(x)
            print(x)
            range(1, 2, 3)
        """,
    )

    fun test_a_bare_receive_is_an_undefined_name() = checkEel(
        """
        def f():
            <error descr="name 'receive' is not defined">receive</error>
        """,
    )

    fun test_a_wildcard_or_capture_is_not_dead_code() = checkEel(
        """
        def f(x):
            match x:
                case _:
                    1
                case 2:
                    2

        def g(x):
            match x:
                case n:
                    n
                case 2:
                    2
        """,
    )

    fun test_attribute_access_is_not_supported() = checkEel(
        """
        def f(p):
            <error descr="attribute access is not supported in eel — call a method instead">p.x</error>
            "a".upper()
        """,
    )

    fun test_a_single_branch_match_is_valid() = checkEel(
        """
        def f(x):
            match x:
                case 1:
                    2
        """,
    )

    fun test_an_atom_key_in_a_literal_and_a_single_branch_match() = checkEel(
        """
        def f():
            d = {Info: 42}
            match d:
                case {Info: x}:
                    x
        """,
    )

    fun test_timeout_belongs_to_receive() = checkEel(
        """
        def f(x):
            match x:
                case 1:
                    2
                case <error descr="Timeout is only allowed inside `match receive():`">Timeout</error>(100):
                    3
                case _:
                    4

        def g(x):
            match receive():
                case Ok:
                    1
                case <error descr="the Timeout clause must be the last one">Timeout</error>(100):
                    2
                case Error:
                    3

        def h(x):
            match receive():
                case Ok:
                    1
                case Timeout(100) <error descr="the Timeout clause takes no guard">if x</error>:
                    2

        def i():
            match receive():
                case Ok:
                    1
                case <error descr="Timeout takes exactly one positional argument (milliseconds)">Timeout</error>():
                    2

        def j():
            match receive():
                case Ok:
                    1
                case <error descr="Timeout takes exactly one positional argument (milliseconds)">Timeout</error>(100, 200):
                    2
        """,
    )

    fun test_a_guard_computes_nothing() = checkEel(
        """
        def f(x):
            match x:
                case 1 if <error descr="a guard cannot compute — move it into the branch body">g(x)</error>:
                    1
                case 2 if <error descr="a guard cannot compute — move it into the branch body">x in xs</error>:
                    2
                case 3 if <error descr="a guard cannot compute — move it into the branch body">x[0]</error>:
                    3
                case 4 if <error descr="a guard cannot compute — move it into the branch body">x if x else 0</error>:
                    4
                case 5 if <error descr="`%` is not allowed in a guard — move the computation into the branch body">x % 2</error> == 0:
                    5
                case 6 if <error descr="`//` is not allowed in a guard — move the computation into the branch body">x // 2</error> == 0:
                    6
                case 7 if <error descr="`**` is not allowed in a guard — move the computation into the branch body">x ** 2</error> > 0:
                    7
                case y if x > 0 and -1 < x or y:
                    y
                case _:
                    0
        """,
    )

    fun test_patterns() = checkEel(
        """
        def f(x, y):
            match x:
                case <error descr="capitalized pattern takes no arguments — eel has no types in this release">Ok(1)</error>:
                    1
                case <error descr="int() takes no arguments">int(1)</error>:
                    2
                case <error descr="unknown pattern foo(…) — type patterns are int, float, bool, str, list, tuple, dict">foo(1)</error>:
                    3
                case <error descr="as-pattern is not supported">[1] as y</error>:
                    y
                case {<error descr="**rest in a pattern is not supported">**rest</error>}:
                    4
                case (1, *a) | (2, *a):
                    a
                case _:
                    0
        """,
    )

    fun test_or_pattern_alternatives_bind_the_same_names() = checkEel(
        """
        def f(v):
            match v:
                case (Ok, r) | (Error, r):
                    r
                case (1, *a) | (2, *a):
                    a
                case <error descr="or-pattern alternatives must bind the same names">(Ok, v) | Error</error>:
                    1
                case _:
                    0
        """,
    )

    fun test_star_comes_last_in_a_pattern() = checkEel(
        """
        def f(x):
            match x:
                case <error descr="only one star, and at the end of the pattern">[*a, b]</error>:
                    a
                case _:
                    0
        """,
    )

    fun test_module_level_holds_defs_and_imports_only() = checkEel(
        """
        <error descr="only def/from…import/import are allowed at the top level">x</error> = 1
        <error descr="only def/from…import/import are allowed at the top level">'doc'</error>
        from lists import reverse
        def f():
            1
        """,
    )

    // ---- more syntax eel forbids, ported from the Python plugin's highlighting fixtures ---------

    // python/testData/highlighting/breakInFinallyBlock.py, exceptClauseMissingParentheses.py
    fun test_try_is_forbidden() = checkEel(
        """
        def f(x):
            <error descr="exceptions are not supported in eel">try</error>:
                x
            finally:
                x
        """,
    )

    // python/testData/highlighting/asyncWithInNonAsyncFunction.py
    fun test_with_is_forbidden() = checkEel(
        """
        def f(x):
            <error descr="'with' is not supported in eel">with</error> x:
                x
        """,
    )

    fun test_global_is_forbidden() = checkEel(
        """
        def f():
            <error descr="'global' is not supported in eel — eel has no mutation">global</error> x
        """,
    )

    fun test_nonlocal_is_forbidden() = checkEel(
        """
        def outer():
            x = 1
            def inner():
                <error descr="'nonlocal' is not supported in eel — eel has no mutation">nonlocal</error> x
                x
        """,
    )

    fun test_assert_is_forbidden() = checkEel(
        """
        def f(x):
            <error descr="assert is not supported in eel">assert</error> x
        """,
    )

    // python/testData/highlighting/emptyRaise.py
    fun test_raise_is_forbidden() = checkEel(
        """
        def f():
            <error descr="raise is not supported in eel — eel has no exceptions">raise</error> ValueError
        """,
    )

    // python/testData/highlighting/yieldInLambda.py, yieldOutsideOfFunction.py
    fun test_yield_is_forbidden() = checkEel(
        """
        def f(x):
            <error descr="yield is not supported in eel">yield</error> x
        """,
    )

    // python/testData/highlighting/async.py
    fun test_async_def_is_forbidden() = checkEel(
        """
        <error descr="async functions are not supported in eel">async</error> def f(x):
            x
        """,
    )

    // python/testData/highlighting/invalidAssignmentExpressions.py
    fun test_assignment_expressions_are_forbidden() = checkEel(
        """
        def f(x):
            print(<error descr="assignment expressions are not supported in eel">y := x</error>)
            y
        """,
    )

    fun test_ellipsis_is_forbidden() = checkEel(
        """
        def f():
            x = <error descr="ellipsis is not supported in eel">...</error>
            x
        """,
    )

    fun test_dict_unpacking_is_forbidden() = checkEel(
        """
        def f(d):
            x = {<error descr="dict unpacking is not supported">**d</error>}
            x
        """,
    )

    // python/testData/highlighting/bitwiseOrUnionInOlderVersionsError.py
    fun test_the_other_bitwise_operators() = checkEel(
        """
        def f(a, b):
            a <error descr="operator | is not supported in eel">|</error> b
            a <error descr="operator ^ is not supported in eel">^</error> b
            a <error descr="operator << is not supported in eel"><<</error> b
            a <error descr="operator >> is not supported in eel">>></error> b
        """,
    )

    fun test_annotation_without_a_value_is_forbidden() = checkEel(
        """
        def f(x):
            <error descr="annotation without a value is not supported">y: int</error>
            y
        """,
    )

    // python/testData/highlighting/illegalVariableAnnotationTarget.py
    fun test_annotation_on_a_non_name_is_forbidden() = checkEel(
        """
        def f(x):
            <error descr="annotation is only allowed on a name">x[0]: int = 1</error>
            x
        """,
    )

    fun test_a_capitalized_decorator_is_forbidden() = checkEel(
        """
        <error descr="capitalized names are atoms — not decorators">@Ok</error>
        def f():
            1
        """,
    )

    fun test_named_decorator_arguments_are_forbidden() = checkEel(
        """
        <error descr="named decorator arguments are not supported">@trace(<error descr="named arguments are not supported">level=1</error>)</error>
        def f():
            1
        """,
    )

    fun test_the_match_marker_is_reserved() = checkEel(
        """
        def f(__eel_match__):
            <error descr="'__eel_match__' is reserved by the compiler">__eel_match__</error>
        """,
    )

    // ---- plain Python is left alone -------------------------------------------------------------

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
}
