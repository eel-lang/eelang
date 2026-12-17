package eel.ide

import com.intellij.openapi.util.Key
import com.intellij.psi.PsiElement
import com.intellij.psi.PsiFile
import com.intellij.psi.util.CachedValue
import com.intellij.psi.util.CachedValueProvider
import com.intellij.psi.util.CachedValuesManager
import com.intellij.psi.util.PsiModificationTracker
import com.intellij.psi.util.PsiTreeUtil
import com.jetbrains.python.PyTokenTypes
import com.jetbrains.python.psi.PyAssignmentStatement
import com.jetbrains.python.psi.PyAugAssignmentStatement
import com.jetbrains.python.psi.PyCapturePattern
import com.jetbrains.python.psi.PyCaseClause
import com.jetbrains.python.psi.PyClassPattern
import com.jetbrains.python.psi.PyComprehensionElement
import com.jetbrains.python.psi.PyDictLiteralExpression
import com.jetbrains.python.psi.PyExpression
import com.jetbrains.python.psi.PyFile
import com.jetbrains.python.psi.PyFunction
import com.jetbrains.python.psi.PyIfStatement
import com.jetbrains.python.psi.PyKeyValueExpression
import com.jetbrains.python.psi.PyLambdaExpression
import com.jetbrains.python.psi.PyListLiteralExpression
import com.jetbrains.python.psi.PyMatchStatement
import com.jetbrains.python.psi.PyNamedParameter
import com.jetbrains.python.psi.PyParenthesizedExpression
import com.jetbrains.python.psi.PyPattern
import com.jetbrains.python.psi.PyReferenceExpression
import com.jetbrains.python.psi.PyStarExpression
import com.jetbrains.python.psi.PyStatement
import com.jetbrains.python.psi.PyStatementList
import com.jetbrains.python.psi.PyTargetExpression
import com.jetbrains.python.psi.PyTryExceptStatement
import com.jetbrains.python.psi.PyTupleExpression

/**
 * What a scope binds, for the rules that are about names rather than syntax: which names are local
 * (so a module function or a builtin of the same name is shadowed), which names are closures of a
 * known arity, and what a module defines or imports.
 *
 * The model mirrors the compiler's `analysis.assigned` / `analysis.fun_arities` over the PSI:
 * a name is local when it is a parameter, the target of an assignment, the name of a nested `def`,
 * or a capture of a `case` pattern (an atom captures nothing, `_` is a wildcard). A comprehension
 * target is local *to the comprehension*, not to the enclosing function.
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
    val collector = ScopeCollector()
    collector.collectStatementList(statementList)
    return FunctionScope(this, true, parameterNames(), collector.assigned, collector.defs)
}

private fun PyFunction.parameterNames(): Set<String> =
    parameterList.parameters.mapNotNull { it.asNamed?.parameterName }.toSet()

private fun PyLambdaExpression.parameterNames(): Set<String> =
    parameterList.parameters.mapNotNull { it.asNamed?.parameterName }.toSet()

private val PyNamedParameter.parameterName: String? get() = name

/**
 * The bindings of one function body, walked the way the compiler walks it: statements and their
 * branches, but never inside a nested `def`, a lambda, or a comprehension — those are their own
 * scopes. Assignment targets contribute their pattern names (a dict target's *values* included),
 * nested `def`s contribute their name and arity.
 */
private class ScopeCollector {
    val assigned = mutableSetOf<String>()
    val defs = mutableMapOf<String, MutableSet<Int>>()

    fun collectStatementList(list: PyStatementList) {
        for (statement in list.statements) collectStatement(statement)
    }

    private fun collectStatement(statement: PyStatement) {
        when (statement) {
            is PyFunction -> statement.name?.let { name -> defs.getOrPut(name) { mutableSetOf() } += statement.arity() }
            is PyAssignmentStatement -> statement.rawTargets.forEach { collectPattern(it) }
            is PyAugAssignmentStatement -> collectPattern(statement.target)
            is PyIfStatement -> {
                collectStatementList(statement.ifPart.statementList)
                statement.elifParts.forEach { collectStatementList(it.statementList) }
                statement.elsePart?.statementList?.let(::collectStatementList)
            }
            is PyMatchStatement -> statement.caseClauses.forEach { clause ->
                // `case Timeout(ms):` reads `ms` — it captures nothing
                val pattern = clause.pattern
                if (pattern != null && !pattern.isTimeoutPattern()) collectCasePattern(pattern)
                collectStatementList(clause.statementList)
            }
            is PyTryExceptStatement -> {
                collectStatementList(statement.tryPart.statementList)
                statement.exceptParts.forEach { handler ->
                    collectPattern(handler.target)
                    collectStatementList(handler.statementList)
                }
                statement.elsePart?.statementList?.let(::collectStatementList)
                statement.finallyPart?.statementList?.let(::collectStatementList)
            }
            else -> Unit
        }
    }

    private fun collectCasePattern(pattern: PyPattern) {
        PsiTreeUtil.collectElementsOfType(pattern, PyCapturePattern::class.java)
            .mapNotNull { it.getTarget().name }
            .filterNot(EelNames::isAtom)
            .forEach { assigned += it }
    }

    private fun collectPattern(expr: PyExpression?) = collectPatternNames(expr, assigned)
}

/** The names a binding pattern binds (a dict target's values included); atoms bind nothing. */
private fun collectPatternNames(expr: PyExpression?, into: MutableSet<String>) {
    when (expr) {
        is PyStarExpression -> collectPatternNames(expr.expression, into)
        is PyTupleExpression, is PyListLiteralExpression -> expr.elements.forEach { collectPatternNames(it, into) }
        is PyParenthesizedExpression -> collectPatternNames(expr.containedExpression, into)
        is PyDictLiteralExpression -> expr.elements.forEach { collectPatternNames(it.value, into) }
        is PyTargetExpression -> expr.name?.takeUnless(EelNames::isAtom)?.let(into::add)
        is PyReferenceExpression -> if (!expr.isQualified) expr.name?.takeUnless(EelNames::isAtom)?.let(into::add)
        else -> Unit
    }
}

/** The names a comprehension binds: its `for` targets, which are local to it. */
private fun PyComprehensionElement.comprehensionTargets(): Set<String> {
    val names = mutableSetOf<String>()
    forComponents.forEach { component ->
        component.getIteratorVariable<PyExpression>()?.let { collectPatternNames(it, names) }
    }
    return names
}

// ---- the module's own table --------------------------------------------------------------------

private val MODULE_FUNCTIONS_KEY = Key.create<CachedValue<Map<String, Set<Int>>>>("eel.moduleFunctions")
private val IMPORTED_NAMES_KEY = Key.create<CachedValue<Set<String>>>("eel.importedNames")
private val IMPORTED_ARITIES_KEY = Key.create<CachedValue<Map<String, Set<Int>>>>("eel.importedArities")

/** What a module defines: its top-level `def`s → their arities (`fib/1` and `fib/3` are two). */
internal fun PyFile.moduleFunctions(): Map<String, Set<Int>> =
    CachedValuesManager.getCachedValue(this, MODULE_FUNCTIONS_KEY) {
        val functions = mutableMapOf<String, MutableSet<Int>>()
        for (statement in children) {
            if (statement is PyFunction) {
                val name = statement.name ?: continue
                functions.getOrPut(name) { mutableSetOf() } += statement.arity()
            }
        }
        CachedValueProvider.Result.create(
            functions.mapValues { (_, v) -> v.toSet() },
            PsiModificationTracker.MODIFICATION_COUNT,
        )
    }

/** The names a module imports: `from Lists import map as m` — the only import form eel has. */
internal fun PyFile.importedNames(): Set<String> =
    CachedValuesManager.getCachedValue(this, IMPORTED_NAMES_KEY) {
        val names = mutableSetOf<String>()
        for (statement in fromImports) {
            for (element in statement.importElements) {
                names += (element.asName ?: element.name) ?: continue
            }
        }
        CachedValueProvider.Result.create(names, PsiModificationTracker.MODIFICATION_COUNT)
    }

/** The arities of the functions a module imports, resolved into their `src/` files via the import
 *  resolver (`from lib.math import double` → `double` in `src/lib/math.eel` → its arity). A name
 *  that does not resolve (no `src/` file, or not a function) is left out, so no false arity error.
 */
@Suppress("DEPRECATION")
internal fun PyFile.importedArities(): Map<String, Set<Int>> =
    CachedValuesManager.getCachedValue(this, IMPORTED_ARITIES_KEY) {
        val arities = mutableMapOf<String, MutableSet<Int>>()
        for (statement in fromImports) {
            for (element in statement.importElements) {
                val alias = element.asName ?: element.name ?: continue
                val target = element.resolve() as? PyFunction ?: continue
                arities.getOrPut(alias) { mutableSetOf() } += target.arity()
            }
        }
        CachedValueProvider.Result.create(
            arities.mapValues { (_, v) -> v.toSet() },
            PsiModificationTracker.MODIFICATION_COUNT,
        )
    }

/** What a `def` takes: positional parameters are the arity (`*`/`**` and keyword-only are rejected). */
internal fun PyFunction.arity(): Int =
    parameterList.parameters.count { it.asNamed?.let { named -> named.isPlainParameter } == true }

private val PyNamedParameter.isPlainParameter: Boolean
    get() = !isPositionalContainer && !isKeywordContainer && !isKeywordOnly

/**
 * The reference is a place a value is bound — the target of `=`, of `x |= y`, a name inside
 * `[h, *t] = xs` or a dict target's value — rather than a name being read.
 */
internal fun PyReferenceExpression.isBoundHere(): Boolean {
    var node: PsiElement = this
    while (true) {
        node = when (val parent = node.parent) {
            is PyStarExpression -> parent
            is PyTupleExpression, is PyListLiteralExpression, is PyParenthesizedExpression,
            is PyDictLiteralExpression -> parent
            is PyKeyValueExpression -> if (parent.value === node) parent else return false
            is PyAssignmentStatement ->
                return parent.node.findChildByType(PyTokenTypes.EQ)
                    ?.let { node.textRange.endOffset <= it.startOffset } == true
            is PyAugAssignmentStatement -> return parent.target === node
            else -> return false
        }
    }
}

private fun PyPattern.isTimeoutPattern(): Boolean =
    this is PyClassPattern && classNameReference.name == EelNames.TIMEOUT
