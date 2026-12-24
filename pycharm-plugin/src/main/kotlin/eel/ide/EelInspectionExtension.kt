package eel.ide

import com.intellij.psi.PsiElement
import com.intellij.psi.PsiFile
import com.intellij.psi.PsiReference
import com.intellij.psi.util.PsiTreeUtil
import com.jetbrains.python.inspections.PyInspectionExtension
import com.jetbrains.python.psi.PyElement
import com.jetbrains.python.psi.PyExpressionStatement
import com.jetbrains.python.psi.PyImportStatementBase
import com.jetbrains.python.psi.PyQualifiedExpression
import com.jetbrains.python.psi.PyReferenceExpression
import com.jetbrains.python.psi.types.TypeEvalContext

/**
 * What the Python inspections read wrong in eel.
 *
 * Python resolves names by its own scope and module rules, so its unresolved-reference inspection
 * flags what eel accepts (atoms, builtins, Erlang imports and modules, eel's stdlib methods and
 * notebook cell results) and uses Python's module scope rather than eel's rules. `EelAnalysis`
 * checks every name itself (in notebooks top to bottom over cells) and reports eel's own messages,
 * so Python's unresolved-reference inspection is disabled.
 * Python also lints what eel does not: a discarded value, an unused binding, a rebinding — the
 * compiler compiles with `nowarn_unused_vars` and says nothing about either.
 */
class EelInspectionExtension : PyInspectionExtension() {
    override fun overrideUnresolvedReferenceInspection(file: PsiFile): Boolean? =
        if (file.isEel()) false else null

    override fun ignoreUnresolvedReference(element: PyElement, reference: PsiReference, context: TypeEvalContext): Boolean {
        val file = element.containingFile ?: return false
        if (!file.isEel()) return false
        if (element is PyQualifiedExpression && !element.isQualified) {
            val name = element.referencedName
            if (EelNames.isAtom(name) || name == EelNames.TIMEOUT || name in EelNames.BUILTINS) return true
        }
        // `case foo(…)`: eel itself says that it knows no such pattern
        if (element is PyReferenceExpression && element.isClassNameOfPattern()) return true
        return PsiTreeUtil.getParentOfType(element, PyImportStatementBase::class.java) != null
    }

    /**
     * A discarded value is not a mistake in eel: the last expression of a body is its value, and
     * a statement before it computes a value the language lets go.
     */
    override fun ignoreNoEffectStatement(statement: PyExpressionStatement): Boolean =
        statement.containingFile.isEel()

    /**
     * A binding that is not read afterwards is not a mistake in eel: the compiler compiles with
     * `nowarn_unused_vars`, a trailing assignment is the body's value, and `Ok = f()` is a value
     * check rather than a binding at all.
     */
    override fun ignoreUnused(element: PsiElement, context: TypeEvalContext): Boolean =
        element.containingFile?.isEel() == true

    /** `x = x + 1` is a rebinding: shadowing a name is how the language works. */
    override fun ignoreShadowed(element: PsiElement): Boolean = element.containingFile?.isEel() == true
}
