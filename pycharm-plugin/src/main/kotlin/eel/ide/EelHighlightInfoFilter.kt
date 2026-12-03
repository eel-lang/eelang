package eel.ide

import com.intellij.codeInsight.daemon.impl.HighlightInfo
import com.intellij.codeInsight.daemon.impl.HighlightInfoFilter
import com.intellij.psi.PsiElement
import com.intellij.psi.PsiFile
import com.intellij.psi.util.PsiTreeUtil
import com.jetbrains.python.PyPsiBundle
import com.jetbrains.python.PyTokenTypes
import com.jetbrains.python.psi.PyAssignmentStatement
import com.jetbrains.python.psi.PyCapturePattern
import com.jetbrains.python.psi.PyCaseClause
import com.jetbrains.python.psi.PyDictLiteralExpression
import com.jetbrains.python.psi.PyKeyValueExpression
import com.jetbrains.python.psi.PyKeyValuePattern
import com.jetbrains.python.psi.PyListLiteralExpression
import com.jetbrains.python.psi.PyParenthesizedExpression
import com.jetbrains.python.psi.PyPattern
import com.jetbrains.python.psi.PyTupleExpression

/**
 * The Python errors eel reads differently — eel is a dialect, so Python's annotators run on it
 * unfiltered. `PythonVisitorFilter` cannot switch off a visitor inside `PySyntaxAnnotator`, but
 * the filter every reported problem passes through can drop the errors eel does not have:
 *
 *  - `{"key": x} = d` is a pattern, not an assignment to a dictionary literal;
 *  - a capitalized name in a pattern is an atom, not a capture — so it binds nothing and matches
 *    one value, which makes Python's unreachable/unbound conclusions wrong.
 */
class EelHighlightInfoFilter : HighlightInfoFilter {
    override fun accept(info: HighlightInfo, file: PsiFile?): Boolean {
        if (file == null || !file.isEel()) return true
        val description = info.description ?: return true
        return when {
            description == CANT_ASSIGN_TO_LITERAL -> !info.rangeHoldsDictPattern(file)
            // `case {Ok: x}:` — a capitalized key is an atom, not a capture Python rejects
            description == KEY_PATTERN_ONLY_VALUE_OR_LITERAL -> !info.isAtomMappingKey(file)
            // eel checks or-patterns itself: EelAnnotator states the rule the compiler has
            description == UNREACHABLE_ALTERNATIVE || DOES_NOT_BIND.any { description.startsWith(it) } -> false
            // Python reads a capture as irrefutable; in eel a capitalized one is an atom and a
            // `_`/lowercase capture is a binding the compiler accepts — so the clause is never dead
            description == UNREACHABLE_CASE -> patternAt(file, info.startOffset)?.isIrrefutable != true
            else -> true
        }
    }

    /** `{"k": x} = d` — the dictionary is a target of `=`, so it is a pattern. */
    private fun HighlightInfo.rangeHoldsDictPattern(file: PsiFile): Boolean =
        dictLiteralAt(file, startOffset)?.isAssignmentPattern() == true

    /** `case {Ok: x}:` — the key is a capture Python rejects, but eel reads it as the atom `ok`. */
    private fun HighlightInfo.isAtomMappingKey(file: PsiFile): Boolean {
        val element = file.findElementAt(startOffset) ?: return false
        val keyValue = PsiTreeUtil.getParentOfType(element, PyKeyValuePattern::class.java) ?: return false
        return (keyValue.keyPattern as? PyCapturePattern)?.let { EelNames.isAtom(it.getTarget().name) } == true
    }

    /** The dictionary literal a problem's range starts at, if it is one. */
    private fun dictLiteralAt(file: PsiFile, offset: Int): PyDictLiteralExpression? {
        var element: PsiElement? = file.findElementAt(offset)
        while (element != null) {
            if (element is PyDictLiteralExpression) return element
            element = element.parent
        }
        return null
    }

    private fun patternAt(file: PsiFile, offset: Int): PyPattern? {
        val element = file.findElementAt(offset) ?: return null
        PsiTreeUtil.getParentOfType(element, PyCaseClause::class.java)?.let { return it.pattern }
        return PsiTreeUtil.getParentOfType(element, PyPattern::class.java)
    }

    /** The literal is a target of `=`, maybe through a tuple / list / parentheses and dict values. */
    private fun PyDictLiteralExpression.isAssignmentPattern(): Boolean {
        var node: PsiElement = this
        while (true) {
            val parent = node.parent
            node = when (parent) {
                is PyKeyValueExpression -> if (parent.value === node) parent else return false
                is PyTupleExpression, is PyListLiteralExpression, is PyParenthesizedExpression -> parent
                // Python produces no target for a dictionary, so the position decides: before the `=`
                is PyAssignmentStatement -> return parent.node.findChildByType(PyTokenTypes.EQ)
                    ?.let { node.textRange.endOffset <= it.startOffset } == true
                else -> return false
            }
        }
    }

    private companion object {
        val CANT_ASSIGN_TO_LITERAL = PyPsiBundle.message("ANN.cant.assign.to.literal")
        val KEY_PATTERN_ONLY_VALUE_OR_LITERAL = PyPsiBundle.message("ANN.patterns.key.pattern.can.only.be.value.or.literal.pattern")
        val UNREACHABLE_CASE = PyPsiBundle.message("ANN.patterns.pattern.makes.remaining.case.clauses.unreachable")
        val UNREACHABLE_ALTERNATIVE = PyPsiBundle.message("ANN.patterns.pattern.makes.remaining.alternatives.unreachable")
        // the message is a MessageFormat choice: one name or several
        val DOES_NOT_BIND = listOf(1, 2).map {
            PyPsiBundle.message("ANN.patterns.pattern.does.not.bind.names", it, "")
        }
    }
}
