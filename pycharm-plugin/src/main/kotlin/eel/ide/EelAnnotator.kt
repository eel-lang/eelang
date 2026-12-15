package eel.ide

import com.intellij.lang.annotation.AnnotationHolder
import com.intellij.lang.annotation.Annotator
import com.intellij.lang.annotation.HighlightSeverity
import com.intellij.psi.PsiElement
import com.intellij.psi.util.PsiTreeUtil
import com.jetbrains.python.highlighting.PyHighlighter
import com.jetbrains.python.psi.PyImportStatementBase
import com.jetbrains.python.psi.PyQualifiedExpression
import com.jetbrains.python.psi.PyReferenceExpression
import com.jetbrains.python.psi.PyTargetExpression

/**
 * Reports the diagnostics of [EelAnalysis] at the element they belong to, and highlights
 * capitalized names as the atom literals they are. The analysis itself is one pass over the file
 * (cached by the modification count) — it mirrors the new-era compiler's frontend, checks,
 * scope analysis and emitter checks.
 */
class EelAnnotator : Annotator {
    override fun annotate(element: PsiElement, holder: AnnotationHolder) {
        val file = element.containingFile ?: return
        if (!file.isEel()) return
        for (diagnostic in eelFileDiagnostics(file).byElement[element].orEmpty()) {
            holder.newAnnotation(HighlightSeverity.ERROR, diagnostic.message)
                .range(diagnostic.range)
                .create()
        }
        highlightAtom(element, holder)
    }

    private fun highlightAtom(element: PsiElement, holder: AnnotationHolder) {
        val name = when (element) {
            is PyTargetExpression -> element.name
            is PyReferenceExpression -> if (element.isQualified) null else element.name
            else -> null
        } ?: return
        if (!EelNames.isAtom(name)) return
        // A module name (`Lists.map`) is a module, not an atom; an import names a module/function.
        val parent = element.parent
        if (element is PyReferenceExpression && parent is PyQualifiedExpression && parent.qualifier === element) return
        if (PsiTreeUtil.getParentOfType(element, PyImportStatementBase::class.java) != null) return
        holder.newSilentAnnotation(HighlightSeverity.INFORMATION)
            .textAttributes(PyHighlighter.PY_PREDEFINED_DEFINITION)
            .create()
    }
}
