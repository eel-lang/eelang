package eel.ide

import com.intellij.codeInsight.completion.CompletionContributor
import com.intellij.codeInsight.completion.CompletionParameters
import com.intellij.codeInsight.completion.CompletionProvider
import com.intellij.codeInsight.completion.CompletionResultSet
import com.intellij.codeInsight.completion.CompletionType
import com.intellij.codeInsight.lookup.LookupElementBuilder
import com.intellij.patterns.PlatformPatterns
import com.intellij.psi.PsiElement
import com.intellij.psi.PsiFile
import com.intellij.psi.util.PsiTreeUtil
import com.intellij.util.ProcessingContext
import com.jetbrains.python.psi.PyCapturePattern
import com.jetbrains.python.psi.PyFile
import com.jetbrains.python.psi.PyReferenceExpression
import com.jetbrains.python.psi.PyTargetExpression

/**
 * Completion in eel offers only eel's own names — never Python's.
 *
 * Eel is a dialect of Python, so the Python plugin's completion contributors run on it and offer
 * what eel does not have (`ArithmeticError`, `Protocol`, …). This contributor replaces them: it
 * runs first, adds the names eel resolves (parameters, locals, module functions, imports, the
 * builtins, `receive`/`Timeout`, and the atoms spelled in the file), then [CompletionResultSet.stopHere]
 * prevents every later contributor from adding anything.
 */
class EelCompletionContributor : CompletionContributor() {
    init {
        extend(CompletionType.BASIC, PlatformPatterns.psiElement(), Provider())
    }

    private class Provider : CompletionProvider<CompletionParameters>() {
        override fun addCompletions(
            parameters: CompletionParameters,
            context: ProcessingContext,
            result: CompletionResultSet,
        ) {
            val file = parameters.originalFile
            if (!file.isEel()) return
            for (name in eelNames(file, parameters.position)) {
                result.addElement(LookupElementBuilder.create(name))
            }
            result.stopHere()
        }
    }
}

/** The names eel resolves at [position], in no particular order — the matcher filters by prefix. */
private fun eelNames(file: PsiFile, position: PsiElement): Set<String> {
    val names = mutableSetOf<String>()
    position.enclosingScopes().forEach { names += it.locals }
    if (file is PyFile) {
        names += file.moduleFunctions().keys
        names += file.importedNames()
    }
    names += EelNames.BUILTINS
    names += EelNames.TIMEOUT
    // `True`/`False`/`None` are the three atoms Python already spells the same way.
    names += setOf("True", "False", "None")
    names += atomsIn(file, position)
    return names
}

/** The atoms the file spells: capitalized names in expression, target and capture positions. */
private fun atomsIn(file: PsiFile, position: PsiElement): Set<String> {
    val names = mutableSetOf<String>()
    fun add(element: PsiElement, name: String?) {
        // the word being typed is an incomplete reference, not an atom to suggest back
        if (element.textRange.contains(position.textOffset)) return
        name?.let(names::add)
    }
    PsiTreeUtil.collectElementsOfType(file, PyReferenceExpression::class.java)
        .forEach { add(it, it.name) }
    PsiTreeUtil.collectElementsOfType(file, PyTargetExpression::class.java)
        .forEach { add(it, it.name) }
    PsiTreeUtil.collectElementsOfType(file, PyCapturePattern::class.java)
        .forEach { add(it, it.getTarget().name) }
    return names.filterTo(mutableSetOf(), EelNames::isAtom)
}
