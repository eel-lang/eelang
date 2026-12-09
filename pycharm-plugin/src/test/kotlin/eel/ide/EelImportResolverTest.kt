package eel.ide

import com.intellij.psi.PsiElement
import com.intellij.psi.util.PsiTreeUtil
import com.intellij.testFramework.fixtures.BasePlatformTestCase
import com.jetbrains.python.psi.PyFile
import com.jetbrains.python.psi.PyFunction
import com.jetbrains.python.psi.PyReferenceExpression

/**
 * Cross-module resolution: `from a.b import f` (and `import a.b as u`) resolves `a.b` into
 * `src/a/b.eel`, so a use of `f` navigates to its `def` — the same mapping the compiler's
 * `module_name` does in reverse (`src/a/b/c.eel` → `a@b@c`). A plain `.py` import is untouched.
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
            "from lib.ma<caret>th import double\n",
            mapOf("src/lib/math.eel" to "def double(x):\n    x * 2\n"),
        )
        assertTrue("expected the src file, got $target", target is PyFile)
        assertEquals("math.eel", (target as PyFile).name)
    }

    fun test_a_function_imported_across_modules_resolves_to_its_definition() {
        val target = resolveAt(
            """
            from lib.math import double

            def use(x):
                do<caret>uble(x)
            """,
            mapOf("src/lib/math.eel" to "def double(x):\n    x * 2\n"),
        )
        assertTrue("expected a function, got $target", target is PyFunction)
        assertEquals("double", (target as PyFunction).name)
    }

    fun test_an_aliased_import_resolves() {
        val target = resolveAt(
            """
            import lib.math as m

            def use(x):
                m.d<caret>ouble(x)
            """,
            mapOf("src/lib/math.eel" to "def double(x):\n    x * 2\n"),
        )
        assertTrue("expected a function, got $target", target is PyFunction)
        assertEquals("double", (target as PyFunction).name)
    }

    fun test_an_import_without_a_matching_src_file_stays_unresolved() {
        val target = resolveAt(
            """
            from nowhere.missing import f

            def use():
                f<caret>()
            """,
            emptyMap(),
        )
        assertNull("no src file should mean no resolution, got $target", target)
    }

    // ---- arity checks reach across modules -----------------------------------------------------

    private fun messages(code: String, files: Map<String, String>): List<String> {
        for ((path, content) in files) {
            myFixture.tempDirFixture.createFile(path, content)
        }
        val file = myFixture.configureByText(EelFileType, code.trimIndent())
        return annotatorMessages(file)
    }

    fun test_a_call_of_an_imported_function_is_checked_by_its_arity() {
        val found = messages(
            """
            from lib.math import double

            def use(x):
                double(x)
                double(x, x)
            """,
            mapOf("src/lib/math.eel" to "def double(x):\n    x * 2\n"),
        )
        assertEquals(listOf("function double/2 is not defined (have: double/1)"), found)
    }

    fun test_a_correct_arity_across_modules_is_clean() {
        val found = messages(
            """
            from lib.math import double

            def use(x):
                double(x)
            """,
            mapOf("src/lib/math.eel" to "def double(x):\n    x * 2\n"),
        )
        assertEquals(emptyList<String>(), found)
    }

    fun test_an_aliased_import_is_checked_under_its_alias() {
        val found = messages(
            """
            from lib.math import double as dbl

            def use(x):
                dbl(x, x, x)
            """,
            mapOf("src/lib/math.eel" to "def double(x):\n    x * 2\n"),
        )
        assertEquals(listOf("function dbl/3 is not defined (have: dbl/1)"), found)
    }
}
