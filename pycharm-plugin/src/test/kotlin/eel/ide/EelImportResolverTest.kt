package eel.ide

import com.intellij.psi.PsiElement
import com.intellij.psi.util.PsiTreeUtil
import com.intellij.testFramework.fixtures.BasePlatformTestCase
import com.jetbrains.python.psi.PyFile
import com.jetbrains.python.psi.PyFunction
import com.jetbrains.python.psi.PyReferenceExpression

/**
 * Cross-module resolution in the new era: modules are flat and canonical CapWords
 * (`HttpServer` → `src/http_server.eel`). `from Math import double` resolves to
 * `src/math.eel`, and a use of `double` navigates to its `def`. A plain `.py` import is
 * untouched.
 */
class EelImportResolverTest : BasePlatformTestCase() {
    private fun resolveAt(code: String, files: Map<String, String>): PsiElement? {
        for ((path, content) in files) {
            myFixture.tempDirFixture.createFile(path, content)
        }
        myFixture.configureByText(EelFileType, code.trimIndent())
        val element = myFixture.file.findElementAt(myFixture.caretOffset)
        val reference = PsiTreeUtil.getParentOfType(element, PyReferenceExpression::class.java)
        return reference?.reference?.resolve()
    }

    fun test_the_module_path_of_a_from_import_resolves_to_the_src_file() {
        val target = resolveAt(
            "from Ma<caret>th import double\n",
            mapOf("src/math.eel" to "def double(x):\n    x * 2\n"),
        )
        assertTrue("expected the src file, got $target", target is PyFile)
        assertEquals("math.eel", (target as PyFile).name)
    }

    fun test_a_canonical_capwords_module_maps_to_a_snake_case_file() {
        val target = resolveAt(
            "from HttpSe<caret>rver import start\n",
            mapOf("src/http_server.eel" to "def start(x):\n    x\n"),
        )
        assertTrue("expected the src file, got $target", target is PyFile)
        assertEquals("http_server.eel", (target as PyFile).name)
    }

    fun test_a_function_imported_across_modules_resolves_to_its_definition() {
        val target = resolveAt(
            """
            from Math import double

            def use(x):
                do<caret>uble(x)
            """,
            mapOf("src/math.eel" to "def double(x):\n    x * 2\n"),
        )
        assertTrue("expected a function, got $target", target is PyFunction)
        assertEquals("double", (target as PyFunction).name)
    }

    fun test_an_aliased_import_resolves() {
        val target = resolveAt(
            """
            from Math import double as dbl

            def use(x):
                db<caret>l(x)
            """,
            mapOf("src/math.eel" to "def double(x):\n    x * 2\n"),
        )
        assertTrue("expected a function, got $target", target is PyFunction)
        assertEquals("double", (target as PyFunction).name)
    }

    fun test_an_import_without_a_matching_src_file_stays_unresolved() {
        val target = resolveAt(
            """
            from Missing import f

            def use():
                f<caret>()
            """,
            emptyMap(),
        )
        assertNull("no src file should mean no resolution, got $target", target)
    }

    fun test_an_invalid_module_name_is_not_resolved() {
        val target = resolveAt(
            "from lists import revers<caret>e\n",
            mapOf("src/lists.eel" to "def reverse(xs):\n    xs\n"),
        )
        assertNull("a lowercase module name is not a valid module, got $target", target)
    }

    // ---- imported calls are not arity-checked (the compiler leaves that to runtime undef) ----

    private fun messages(code: String, files: Map<String, String>): List<String> {
        for ((path, content) in files) {
            myFixture.tempDirFixture.createFile(path, content)
        }
        val file = myFixture.configureByText(EelFileType, code.trimIndent())
        return annotatorMessages(file)
    }

    fun test_an_imported_function_call_is_not_checked_by_arity() {
        val found = messages(
            """
            from Math import double

            def use(x):
                double(x, x)
            """,
            mapOf("src/math.eel" to "def double(x):\n    x * 2\n"),
        )
        assertEquals(emptyList<String>(), found)
    }

    fun test_a_function_reference_to_an_imported_function_is_allowed() {
        val found = messages(
            """
            from Math import double

            def use():
                f = double/2
                f
            """,
            mapOf("src/math.eel" to "def double(x):\n    x * 2\n"),
        )
        assertEquals(emptyList<String>(), found)
    }
}
