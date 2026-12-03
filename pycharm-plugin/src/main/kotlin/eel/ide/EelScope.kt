package eel.ide

import com.intellij.psi.PsiElement
import com.intellij.psi.PsiFile
import com.jetbrains.python.PyTokenTypes
import com.jetbrains.python.psi.PyAssignmentStatement
import com.jetbrains.python.psi.PyAugAssignmentStatement
import com.jetbrains.python.psi.PyCapturePattern
import com.jetbrains.python.psi.PyComprehensionElement
import com.jetbrains.python.psi.PyExpression
import com.jetbrains.python.psi.PyFile
import com.jetbrains.python.psi.PyFunction
import com.jetbrains.python.psi.PyKeyValueExpression
import com.jetbrains.python.psi.PyLambdaExpression
import com.jetbrains.python.psi.PyListLiteralExpression
import com.jetbrains.python.psi.PyNamedParameter
import com.jetbrains.python.psi.PyParenthesizedExpression
import com.jetbrains.python.psi.PyReferenceExpression
import com.jetbrains.python.psi.PyStarExpression
import com.jetbrains.python.psi.PyTargetExpression
import com.jetbrains.python.psi.PyTupleExpression

/**
 * What a scope binds, for the rules that are about names rather than syntax: which names are local
 * (so a module function or a builtin of the same name is shadowed), which names are closures of a
 * known arity, and what a module defines or imports.
 *
 * Scoping is Python's own: a name is local to a function when it is a parameter or assigned
 * somewhere in its body — the bodies of the closures it holds are their own scopes.
 */
internal class FunctionScope(
    /** The element the scope belongs to: a `def`, a lambda or a comprehension. */
    val owner: PsiElement,
    /** A function or a lambda: reading an outer name from inside one captures it by value. */
    val isClosure: Boolean,
    private val params: Set<String>,
    private val assigned: Set<String>,
    /** The nested `def`s in this scope's own statements → their arities. */
    private val defs: Map<String, Set<Int>>,
) {
    val locals: Set<String> = params + assigned + defs.keys

    /**
     * The arities of a name that is a closure — bound by nested `def`s and nothing else, so a call
     * of it with another arity is a compile error rather than a crash. `null` when the name may be
     * something else (a value passed in, a module function).
     */
    fun closureArities(name: String): Set<Int>? =
        if (name in params || name in assigned) null else defs[name]
}

/**
 * The scopes a name is read in, innermost first, up to the module. A closure sees the locals of
 * the functions around it, so a shadowing name may be several scopes up.
 */
internal fun PsiElement.enclosingScopes(): List<FunctionScope> {
    val scopes = mutableListOf<FunctionScope>()
    var element: PsiElement? = parent
    while (element != null && element !is PsiFile) {
        when (element) {
            is PyFunction -> scopes += element.scope()
            is PyLambdaExpression -> scopes += FunctionScope(
                element, true, element.parameterNames(), emptySet(), emptyMap(),
            )
            is PyComprehensionElement -> scopes += FunctionScope(
                element, false, emptySet(), element.comprehensionTargets(), emptyMap(),
            )
        }
        element = element.parent
    }
    return scopes
}

private fun PyFunction.scope(): FunctionScope {
    val body = statementList
    val defs = mutableMapOf<String, MutableSet<Int>>()
    for (statement in body.statements) {
        if (statement is PyFunction) {
            val name = statement.name ?: continue
            defs.getOrPut(name) { mutableSetOf() } += statement.arity()
        }
    }
    val bindings = BindingCollector()
    bindings.collect(body)
    return FunctionScope(this, true, parameterNames(), bindings.bound, defs)
}

private fun PyFunction.parameterNames(): Set<String> =
    parameterList.parameters.mapNotNull { it.asNamed?.parameterName }.toSet()

private fun PyLambdaExpression.parameterNames(): Set<String> =
    parameterList.parameters.mapNotNull { it.asNamed?.parameterName }.toSet()

private val PyNamedParameter.parameterName: String? get() = name

/** The names a body assigns, not looking into the bodies of the closures it holds. */
private class BindingCollector {
    val bound = mutableSetOf<String>()

    fun collect(element: PsiElement) {
        for (child in element.children) {
            when (child) {
                is PyLambdaExpression, is PyFunction -> Unit
                is PyTargetExpression -> child.name?.let(bound::add)
                is PyCapturePattern -> child.getTarget().name?.let(bound::add)
                else -> collect(child)
            }
        }
    }
}

/** What a module defines: its top-level `def`s → their arities (`fib/1` and `fib/3` are two). */
internal fun PyFile.moduleFunctions(): Map<String, Set<Int>> {
    val functions = mutableMapOf<String, MutableSet<Int>>()
    for (statement in children) {
        if (statement is PyFunction) {
            val name = statement.name ?: continue
            functions.getOrPut(name) { mutableSetOf() } += statement.arity()
        }
    }
    return functions
}

/** The names a module imports: `from a import f as g` and `import a.b as u` alike. */
internal fun PyFile.importedNames(): Set<String> {
    val names = mutableSetOf<String>()
    for (statement in fromImports) {
        for (element in statement.importElements) {
            names += (element.asName ?: element.name) ?: continue
        }
    }
    for (element in importTargets) {
        names += (element.asName ?: element.name) ?: continue
    }
    return names
}

/** The names a comprehension binds: its `for` targets, which are local to it. */
private fun PyComprehensionElement.comprehensionTargets(): Set<String> {
    val bindings = BindingCollector()
    forComponents.forEach { component -> component.getIteratorVariable<PyExpression>()?.let(bindings::collect) }
    return bindings.bound
}

/** What a `def` takes: eel has no defaults and no varargs, so the named parameters are the arity. */
internal fun PyFunction.arity(): Int =
    parameterList.parameters.count { it.asNamed?.let { named -> named.isPlainParameter } == true }

private val PyNamedParameter.isPlainParameter: Boolean
    get() = !isPositionalContainer && !isKeywordContainer

/**
 * The reference is a place a value is bound — the target of `=`, of `x |= y`, a name inside
 * `[h, *t] = xs` — rather than a name being read.
 */
internal fun PyReferenceExpression.isBoundHere(): Boolean {
    var node: PsiElement = this
    while (true) {
        node = when (val parent = node.parent) {
            is PyStarExpression -> parent
            is PyTupleExpression, is PyListLiteralExpression, is PyParenthesizedExpression -> parent
            is PyKeyValueExpression -> if (parent.value === node) parent else return false
            is PyAssignmentStatement ->
                return parent.node.findChildByType(PyTokenTypes.EQ)
                    ?.let { node.textRange.endOffset <= it.startOffset } == true
            is PyAugAssignmentStatement -> return parent.target === node
            else -> return false
        }
    }
}
