package eel.ide

import com.intellij.psi.PsiElement
import com.intellij.psi.util.PsiTreeUtil
import com.intellij.testFramework.fixtures.BasePlatformTestCase
import com.jetbrains.python.psi.PyFunction
import com.jetbrains.python.psi.PyNamedParameter
import com.jetbrains.python.psi.PyReferenceExpression

/**
 * Navigation in eel is the Python plugin's own resolution over the Python PSI — eel is a dialect,
 * so a reference to a parameter, a module function or a closure resolves exactly as it does in
 * Python. The only eel-specific fact to pin is that a capitalized name is an atom, a literal: it
 * is not a reference to a variable, so it resolves to nothing.
 *
 * Cross-module resolution (`from a.b import f` → `src/a/b.eel`) is not implemented yet — it needs
 * a PyImportResolver (Stage 2 in HANDOFF.md) — so no test covers it here.
 */
class EelReferenceTest : BasePlatformTestCase() {
    private fun resolveAt(code: String): PsiElement? {
        myFixture.configureByText(EelFileType, code.trimIndent())
        val element = myFixture.file.findElementAt(myFixture.caretOffset)
        val reference = PsiTreeUtil.getParentOfType(element, PyReferenceExpression::class.java)
        return reference?.reference?.resolve()
    }

    fun test_a_parameter_resolves_to_itself() {
        val target = resolveAt("def f(count):\n    cou<caret>nt\n")
        assertTrue("expected a parameter, got $target", target is PyNamedParameter)
        assertEquals("count", (target as PyNamedParameter).name)
    }

    fun test_a_module_function_resolves_to_its_definition() {
        val target = resolveAt(
            """
            def fib(n):
                n

            def use(x):
                fi<caret>b(x)
            """,
        )
        assertTrue("expected a function, got $target", target is PyFunction)
        assertEquals("fib", (target as PyFunction).name)
    }

    fun test_a_closure_resolves_to_the_nested_definition() {
        val target = resolveAt(
            """
            def outer():
                def inner(x):
                    x
                inn<caret>er(1)
            """,
        )
        assertTrue("expected a function, got $target", target is PyFunction)
        assertEquals("inner", (target as PyFunction).name)
    }

    fun test_an_atom_is_a_literal_and_resolves_to_nothing() {
        val target = resolveAt("def f():\n    O<caret>k\n")
        assertNull("an atom is a literal, not a reference — but it resolved to $target", target)
    }
}
