package eel.ide

import com.intellij.testFramework.fixtures.BasePlatformTestCase

/**
 * Completion in eel is eel's own names only: a builtin, a parameter, an atom from the file —
 * and none of Python's (`Protocol`, `ArithmeticError`, …). A plain `.py` file is untouched.
 */
class EelCompletionTest : BasePlatformTestCase() {
    private fun complete(code: String, path: String): List<String> {
        val file = if (path.endsWith(".eel")) {
            myFixture.configureByText(EelFileType, code.trimIndent())
        } else {
            myFixture.configureByText(path, code.trimIndent())
        }
        val items = myFixture.completeBasic()
        // a single variant is inserted straight away, without a lookup list
        return items?.map { it.lookupString }
            ?: listOf(myFixture.editor.document.text.trim().substringAfterLast('\n').trim())
    }

    fun test_a_builtin_completes_and_python_names_do_not() {
        val names = complete("def f(xs):\n    pri<caret>", "a.eel")
        assertTrue(names.contains("print"))
        assertFalse("Protocol" in names)
    }

    fun test_an_atom_completes_from_the_file_and_not_python_exceptions() {
        val names = complete(
            "def f(d):\n    match d:\n        case {Error: x}:\n            x\n        case _:\n            Err<caret>",
            "b.eel",
        )
        assertTrue(names.contains("Error"))
        assertFalse(names.any { it == "ArithmeticError" || it == "AssertionError" })
    }

    fun test_a_parameter_completes() {
        val names = complete("def f(count):\n    cou<caret>", "c.eel")
        assertTrue(names.contains("count"))
    }

    fun test_plain_python_keeps_its_own_completion() {
        val names = complete("def f(xs):\n    pri<caret>", "d.py")
        assertTrue(names.isNotEmpty())
    }

    /** The whole Python namespace — builtins, exceptions, typing and stdlib — never leaks into eel. */
    fun test_no_python_builtin_or_exception_leaks() {
        val pythonOnly = listOf(
            // builtins (except those eel provides itself: print, repr, zip, enumerate, range, len, map, filter, reduce)
            "abs", "all", "any", "ascii", "bin", "breakpoint", "bytearray", "bytes",
            "callable", "chr", "classmethod", "compile", "complex", "delattr", "dict", "dir",
            "divmod", "eval", "exec", "float", "format", "frozenset", "getattr",
            "globals", "hasattr", "hash", "help", "hex", "id", "input", "int", "isinstance",
            "issubclass", "iter", "list", "locals", "max", "memoryview", "min", "next",
            "object", "oct", "open", "ord", "pow", "property", "reversed", "round",
            "set", "setattr", "slice", "sorted", "staticmethod", "str", "sum", "super", "tuple",
            "type", "vars",
            // exceptions
            "Exception", "BaseException", "ArithmeticError", "AssertionError", "AttributeError",
            "BufferError", "EOFError", "ImportError", "ModuleNotFoundError", "LookupError",
            "IndexError", "KeyError", "MemoryError", "NameError", "OSError", "OverflowError",
            "RecursionError", "ReferenceError", "RuntimeError", "StopIteration", "SyntaxError",
            "TypeError", "ValueError", "ZeroDivisionError", "FileNotFoundError", "KeyboardInterrupt",
            "SystemExit", "Warning", "UserWarning", "DeprecationWarning",
            // typing and stdlib names the Python plugin would offer
            "Protocol", "Any", "TypeVar", "Generic", "Callable", "Iterable", "Sequence", "Mapping",
            "Optional", "Union", "NamedTuple", "dataclass", "os", "sys", "json", "re", "math",
            "random", "datetime", "typing", "collections", "pathlib",
        )
        val names = complete("def f(xs):\n    <caret>", "leak.eel")
        val leaked = pythonOnly.filter { it in names }
        assertTrue("Python names leaked into eel completion: $leaked", leaked.isEmpty())
    }

    fun test_all_eel_builtins_complete() {
        val names = complete("def f(xs):\n    <caret>", "builtins.eel")
        for (builtin in listOf(
            "print", "repr", "zip", "enumerate", "range", "len", "map", "filter", "reduce",
            "send", "self", "spawn", "spawn_link", "spawn_monitor", "whereis", "exit",
            "sleep", "app", "apps", "bool",
        )) {
            assertTrue("eel builtin '$builtin' did not complete", builtin in names)
        }
    }

    fun test_receive_and_timeout_complete() {
        val names = complete("def f():\n    <caret>", "receive.eel")
        assertTrue("receive" in names)
        assertTrue("Timeout" in names)
    }

    fun test_try_branch_locals_and_the_handler_alias_complete() {
        val names = complete(
            """
            def f(xs):
                try:
                    total = xs[0]
                except BadIndex as error:
                    total = error
                else:
                    other = total
                finally:
                    done = True
                <caret>
            """,
            "try.eel",
        )
        assertTrue("total" in names)
        assertTrue("error" in names)
        assertTrue("done" in names)
    }

    fun test_a_module_function_and_an_import_complete() {
        val names = complete(
            """
            from Lists import reverse

            def fib(n):
                n

            def use(xs):
                <caret>
            """,
            "module.eel",
        )
        assertTrue("fib" in names)
        assertTrue("reverse" in names)
    }
}
