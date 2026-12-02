package eel.ide

import com.intellij.psi.PsiElement
import com.intellij.psi.PsiReference
import com.intellij.psi.util.PsiTreeUtil
import com.jetbrains.python.inspections.PyInspectionExtension
import com.jetbrains.python.psi.PyElement
import com.jetbrains.python.psi.PyExpressionStatement
import com.jetbrains.python.psi.PyImportStatementBase
import com.jetbrains.python.psi.PyQualifiedExpression
import com.jetbrains.python.psi.PyStatement
import com.jetbrains.python.psi.PyReferenceExpression
import com.jetbrains.python.psi.PyStatementList
import com.jetbrains.python.psi.PyTargetExpression
import com.jetbrains.python.psi.types.TypeEvalContext

/**
 * What the Python inspections read wrong in eel.
 *
 * Python resolves, and eel names a few things nothing in the file defines: the atoms, the runtime
 * functions, and the imports (they name Erlang modules, `from lists import reverse`, or eel ones).
 * Python also treats the last expression of a body as a discarded value — in eel it is the value.
 */
class EelInspectionExtension : PyInspectionExtension() {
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

    /** The last expression of a body is its value, not a statement without effect. */
    override fun ignoreNoEffectStatement(statement: PyExpressionStatement): Boolean =
        statement.containingFile.isEel() && statement.isTrailingValue()

    /** `def f(): x = 5` returns 5: a trailing assignment is the value of the body. */
    override fun ignoreUnused(element: PsiElement, context: TypeEvalContext): Boolean {
        val statement = PsiTreeUtil.getParentOfType(element, PyStatement::class.java, false) ?: return false
        if (!statement.containingFile.isEel()) return false
        // `case Ok:` is a literal atom in eel, not a captured variable that went unused
        if (EelNames.isAtom((element as? PyTargetExpression)?.name)) return true
        return statement.isTrailingValue()
    }

    /** `x = x + 1` is a rebinding: shadowing a name is how the language works. */
    override fun ignoreShadowed(element: PsiElement): Boolean = element.containingFile?.isEel() == true
}

private fun PyStatement.isTrailingValue(): Boolean {
    val list = parent as? PyStatementList ?: return false
    return list.statements.lastOrNull() === this
}
