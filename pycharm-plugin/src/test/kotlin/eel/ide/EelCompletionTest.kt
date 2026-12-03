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
}
