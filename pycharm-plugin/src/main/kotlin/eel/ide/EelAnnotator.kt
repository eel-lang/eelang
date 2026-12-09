package eel.ide

import com.intellij.lang.ASTNode
import com.intellij.lang.annotation.AnnotationHolder
import com.intellij.lang.annotation.Annotator
import com.intellij.lang.annotation.HighlightSeverity
import com.intellij.openapi.util.TextRange
import com.intellij.psi.PsiElement
import com.intellij.psi.PsiFile
import com.intellij.psi.impl.source.tree.TreeUtil
import com.intellij.psi.templateLanguages.OuterLanguageElement
import com.intellij.psi.tree.IElementType
import com.intellij.psi.util.PsiTreeUtil
import com.jetbrains.python.PyTokenTypes
import com.jetbrains.python.highlighting.PyHighlighter
import com.jetbrains.python.psi.PyAnnotation
import com.jetbrains.python.psi.PyAsPattern
import com.jetbrains.python.psi.PyAssertStatement
import com.jetbrains.python.psi.PyAssignmentExpression
import com.jetbrains.python.psi.PyAssignmentStatement
import com.jetbrains.python.psi.PyAugAssignmentStatement
import com.jetbrains.python.psi.PyBinaryExpression
import com.jetbrains.python.psi.PyBoolLiteralExpression
import com.jetbrains.python.psi.PyCallExpression
import com.jetbrains.python.psi.PyCapturePattern
import com.jetbrains.python.psi.PyCaseClause
import com.jetbrains.python.psi.PyClass
import com.jetbrains.python.psi.PyClassPattern
import com.jetbrains.python.psi.PyComprehensionElement
import com.jetbrains.python.psi.PyConditionalExpression
import com.jetbrains.python.psi.PyDecorator
import com.jetbrains.python.psi.PyDelStatement
import com.jetbrains.python.psi.PyDictCompExpression
import com.jetbrains.python.psi.PyDictLiteralExpression
import com.jetbrains.python.psi.PyDoubleStarExpression
import com.jetbrains.python.psi.PyDoubleStarPattern
import com.jetbrains.python.psi.PyElementVisitor
import com.jetbrains.python.psi.PyEllipsisLiteralExpression
import com.jetbrains.python.psi.PyExpression
import com.jetbrains.python.psi.PyFile
import com.jetbrains.python.psi.PyForStatement
import com.jetbrains.python.psi.PyFromImportStatement
import com.jetbrains.python.psi.PyFunction
import com.jetbrains.python.psi.PyGeneratorExpression
import com.jetbrains.python.psi.PyGlobalStatement
import com.jetbrains.python.psi.PyImportStatementBase
import com.jetbrains.python.psi.PyKeywordArgument
import com.jetbrains.python.psi.PyKeywordPattern
import com.jetbrains.python.psi.PyLambdaExpression
import com.jetbrains.python.psi.PyListCompExpression
import com.jetbrains.python.psi.PyListLiteralExpression
import com.jetbrains.python.psi.PyLiteralPattern
import com.jetbrains.python.psi.PyMatchStatement
import com.jetbrains.python.psi.PyNamedParameter
import com.jetbrains.python.psi.PyNoneLiteralExpression
import com.jetbrains.python.psi.PyNonlocalStatement
import com.jetbrains.python.psi.PyNumericLiteralExpression
import com.jetbrains.python.psi.PyOrPattern
import com.jetbrains.python.psi.PyParameterList
import com.jetbrains.python.psi.PyParenthesizedExpression
import com.jetbrains.python.psi.PyPattern
import com.jetbrains.python.psi.PyPatternArgumentList
import com.jetbrains.python.psi.PyPrefixExpression
import com.jetbrains.python.psi.PyQualifiedExpression
import com.jetbrains.python.psi.PyRaiseStatement
import com.jetbrains.python.psi.PyReferenceExpression
import com.jetbrains.python.psi.PyReturnStatement
import com.jetbrains.python.psi.PySequencePattern
import com.jetbrains.python.psi.PySetCompExpression
import com.jetbrains.python.psi.PySetLiteralExpression
import com.jetbrains.python.psi.PySingleStarPattern
import com.jetbrains.python.psi.PySliceItem
import com.jetbrains.python.psi.PyStarArgument
import com.jetbrains.python.psi.PyStarExpression
import com.jetbrains.python.psi.PyStatement
import com.jetbrains.python.psi.PyStatementList
import com.jetbrains.python.psi.PyStatementPart
import com.jetbrains.python.psi.PyStringLiteralExpression
import com.jetbrains.python.psi.PySubscriptionExpression
import com.jetbrains.python.psi.PyTargetExpression
import com.jetbrains.python.psi.PyTryExceptStatement
import com.jetbrains.python.psi.PyTupleExpression
import com.jetbrains.python.psi.PyTypeDeclarationStatement
import com.jetbrains.python.psi.PyValuePattern
import com.jetbrains.python.psi.PyWhileStatement
import com.jetbrains.python.psi.PyWithStatement
import com.jetbrains.python.psi.PyYieldExpression

/**
 * The eel rules that need no project: the syntax eel does not have, the shape of a pattern,
 * and the atoms. Everything else is the Python plugin's own checking — it is not told about eel,
 * except for the one annotator error [EelHighlightInfoFilter] drops.
 *
 * Registered for Python, so it reaches `.eel` files and notebook cells alike; [isEel] decides.
 */
class EelAnnotator : Annotator {
    override fun annotate(element: PsiElement, holder: AnnotationHolder) {
        val file = element.containingFile
        if (file == null || !file.isEel()) return

        val visitor = Visitor(holder)
        if (file.isEelModule() && element is PyStatement && element.parent is PyFile) {
            visitor.checkModuleStatement(element)
        }
        element.accept(visitor)
    }
}

private class Visitor(private val holder: AnnotationHolder) : PyElementVisitor() {
    private fun error(element: PsiElement, message: String) {
        holder.newAnnotation(HighlightSeverity.ERROR, message).range(element).create()
    }

    /**
     * An error on a keyword. A keyword is a token, not a PSI element: the range comes from the
     * first leaf of that token type, which is the statement's own keyword — a nested one of the
     * same type comes later in the text.
     */
    private fun errorAtKeyword(statement: PsiElement, type: IElementType, message: String) =
        errorAt(statement.node.findLeaf(type), statement, message)

    /** An error on the first token of a statement — for the ones that do not start with a keyword. */
    private fun errorAtFirstToken(statement: PsiElement, message: String) =
        errorAt(TreeUtil.findFirstLeaf(statement.node), statement, message)

    private fun errorAt(leaf: ASTNode?, fallback: PsiElement, message: String) {
        if (leaf == null) {
            error(fallback, message)
            return
        }
        holder.newAnnotation(HighlightSeverity.ERROR, message)
            .range(TextRange.from(leaf.startOffset, leaf.textLength))
            .create()
    }

    // ---- atoms ---------------------------------------------------------------------------------

    override fun visitPyReferenceExpression(node: PyReferenceExpression) {
        val name = node.name
        if (!node.isQualified) {
            if (EelNames.isAtom(name)) {
                // `Ok`, `MyError`: a literal, shown like the built-in atoms
                holder.newSilentAnnotation(HighlightSeverity.INFORMATION)
                    .textAttributes(PyHighlighter.PY_PREDEFINED_DEFINITION).create()
            }
            when (name) {
                EelNames.TIMEOUT -> if (!node.isClassNameOfPattern()) {
                    error(node, "Timeout is only allowed inside `match receive():`")
                }
                EelNames.MATCH_MARKER -> error(node, "'__eel_match__' is reserved by the compiler")
                else -> checkNameAsValue(node)
            }
        } else if (!node.isAllowedQualifiedUse()) {
            error(node, "attribute access is not supported in eel — call a method instead")
        }
    }

    /**
     * A bare name as a value has to *be* one: a local, a module function of one arity — an imported
     * function and a builtin are called, not passed around, and a name with several arities cannot
     * choose one.
     */
    private fun checkNameAsValue(node: PyReferenceExpression) {
        if (!node.isReadAsValue()) return
        val name = node.name ?: return
        val file = node.containingFile as? PyFile ?: return
        if (node.enclosingScopes().any { name in it.locals }) return
        val arities = file.moduleFunctions()[name]
        when {
            arities != null && arities.size > 1 -> error(
                node,
                "$name has several arities (${listing(name, arities)}) — a bare name cannot choose one",
            )
            arities == null && name in file.importedNames() ->
                error(node, "an imported function is not a value — wrap it in a lambda")
            arities == null && name in EelNames.BUILTIN_FUNCTIONS -> error(node, "builtin '$name' is not a value")
            // `receive()` is the selective receive; a bare `receive` is just an undefined name
            name == EelNames.RECEIVE -> error(node, "name 'receive' is not defined")
        }
    }

    /** The reference is read, not called, bound or otherwise already accounted for. */
    private fun PyReferenceExpression.isReadAsValue(): Boolean {
        val parent = parent
        return !isBoundHere() &&
            !(parent is PyCallExpression && parent.callee === this) &&
            // `u.f(x)`: the qualifier of a qualified name is a module, not a value
            !(parent is PyReferenceExpression && parent.qualifier === this) &&
            parent !is PyDecorator &&
            PsiTreeUtil.getParentOfType(this, PyImportStatementBase::class.java) == null &&
            containingAnnotation() == null
    }

    /**
     * A call resolves by name: a closure, a module function, an imported function or a builtin. An
     * eel function is called by *(name, arity)*, so an arity nobody defines is a compile error.
     */
    private fun checkCall(node: PyCallExpression) {
        val callee = node.callee as? PyReferenceExpression ?: return
        if (callee.isQualified) return
        val name = callee.name ?: return
        val arity = node.arguments.size
        val owner = callee.enclosingScopes().firstOrNull { name in it.locals }
        if (owner != null) {
            // a closure of a known arity; a value-local (a parameter, an assigned name) is unknowable
            val arities = owner.closureArities(name) ?: return
            if (arity !in arities) {
                error(callee, "function $name/$arity is not defined (have: ${listing(name, arities)})")
            }
            return
        }
        // a module function and an imported function have known arities; a builtin has its own
        val file = node.containingFile as? PyFile
        val moduleArities = file?.moduleFunctions()?.get(name)
        if (moduleArities != null) {
            if (arity !in moduleArities) {
                error(callee, "function $name/$arity is not defined (have: ${listing(name, moduleArities)})")
            }
            return
        }
        val importedArities = file?.importedArities()?.get(name)
        if (importedArities != null) {
            if (arity !in importedArities) {
                error(callee, "function $name/$arity is not defined (have: ${listing(name, importedArities)})")
            }
            return
        }
        checkBuiltinArity(name, arity, callee)
    }

    /** The arities the compiler fixes for its builtins, with its own messages (`emit.builtin_form`). */
    private fun checkBuiltinArity(name: String, arity: Int, callee: PsiElement) {
        val message = when (name) {
            "print" -> if (arity != 1) "print takes exactly one argument, got $arity" else null
            "zip" -> if (arity != 2) "zip takes exactly two lists, got $arity" else null
            "enumerate" -> if (arity !in 1..2) "enumerate takes one or two arguments, got $arity" else null
            "len" -> if (arity != 1) "len takes one argument, got $arity" else null
            "send" -> if (arity != 2) "send takes a pid and a message, got $arity arguments" else null
            "self" -> if (arity != 0) "self takes no arguments, got $arity" else null
            "spawn" -> if (arity != 1) "spawn takes one function, got $arity arguments" else null
            "range" -> if (arity !in 1..3) "range takes one to three arguments, got $arity" else null
            else -> null
        }
        if (message != null) error(callee, message)
    }

    /**
     * `module.function` reads as a call, a decorator, an import or an annotation. Anything else —
     * reading an attribute off a value — eel does not have: there are calls to methods of stdlib
     * values, and nothing else.
     */
    private fun PyReferenceExpression.isAllowedQualifiedUse(): Boolean {
        val parent = parent
        return parent is PyCallExpression || parent is PyDecorator || parent is PyReferenceExpression ||
            parent is PyAssignmentStatement || parent is PyAugAssignmentStatement ||
            PsiTreeUtil.getParentOfType(this, PyImportStatementBase::class.java) != null ||
            containingAnnotation() != null
    }

    override fun visitPyTargetExpression(node: PyTargetExpression) {
        if (EelNames.isAtom(node.name)) {
            // `Ok = f()` checks the value, `case Ok:` is a literal: both are atoms, not variables
            holder.newSilentAnnotation(HighlightSeverity.INFORMATION)
                .textAttributes(PyHighlighter.PY_PREDEFINED_DEFINITION).create()
        }
    }

    // ---- statements eel does not have ----------------------------------------------------------

    override fun visitPyForStatement(node: PyForStatement) =
        errorAtKeyword(node, PyTokenTypes.FOR_KEYWORD, "loop for is forbidden — eel has no mutation")

    override fun visitPyWhileStatement(node: PyWhileStatement) =
        errorAtKeyword(node, PyTokenTypes.WHILE_KEYWORD, "loop while is forbidden — eel has no mutation")

    override fun visitPyClass(node: PyClass) =
        errorAtKeyword(node, PyTokenTypes.CLASS_KEYWORD, "classes are not supported — eel has no types")

    override fun visitPyDelStatement(node: PyDelStatement) =
        errorAtKeyword(node, PyTokenTypes.DEL_KEYWORD, "del is forbidden")

    override fun visitPyTryExceptStatement(node: PyTryExceptStatement) =
        errorAtKeyword(node, PyTokenTypes.TRY_KEYWORD, "exceptions are not supported in eel")

    override fun visitPyWithStatement(node: PyWithStatement) =
        errorAtKeyword(node, PyTokenTypes.WITH_KEYWORD, "'with' is not supported in eel")

    override fun visitPyGlobalStatement(node: PyGlobalStatement) =
        errorAtKeyword(node, PyTokenTypes.GLOBAL_KEYWORD, "'global' is not supported in eel — eel has no mutation")

    override fun visitPyNonlocalStatement(node: PyNonlocalStatement) =
        errorAtKeyword(node, PyTokenTypes.NONLOCAL_KEYWORD, "'nonlocal' is not supported in eel — eel has no mutation")

    override fun visitPyAssertStatement(node: PyAssertStatement) =
        errorAtKeyword(node, PyTokenTypes.ASSERT_KEYWORD, "assert is not supported in eel")

    override fun visitPyRaiseStatement(node: PyRaiseStatement) =
        errorAtKeyword(node, PyTokenTypes.RAISE_KEYWORD, "raise is not supported in eel — eel has no exceptions")

    override fun visitPyYieldExpression(node: PyYieldExpression) =
        errorAtKeyword(node, PyTokenTypes.YIELD_KEYWORD, "yield is not supported in eel")


    override fun visitPyReturnStatement(node: PyReturnStatement) {
        // the value of a body is its last expression; `return` only spells that out
        if (!node.isInTailPosition()) {
            errorAtKeyword(node, PyTokenTypes.RETURN_KEYWORD, "return is allowed only in tail position")
        }
    }

    fun checkModuleStatement(statement: PyStatement) {
        when (statement) {
            is PyFunction, is PyImportStatementBase, is PyClass -> return
            else -> errorAtFirstToken(statement, "only def/from…import/import are allowed at the top level")
        }
    }

    // ---- assignment ----------------------------------------------------------------------------

    override fun visitPyAssignmentStatement(node: PyAssignmentStatement) {
        if (node.rawTargets.size > 1) {
            error(node, "chained assignment a = b = … is not supported")
            return
        }
        if (node.annotation != null) {
            if (node.assignedValue == null) {
                error(node, "annotation without a value is not supported")
                return
            }
            if (node.targets.firstOrNull() !is PyTargetExpression) {
                error(node, "annotation is only allowed on a name")
                return
            }
        }
        node.rawTargets.forEach { target ->
            checkPattern(target, starNeedsLowercase = true)
            target.boundNames().forEach { (name, element) -> checkCapturedRebinding(node, name, element) }
        }
    }

    /**
     * `x: int` is a type declaration, not an assignment: a bare annotation has no value, and eel
     * has no types, so it is forbidden. (`visitPyAssignmentStatement` never sees it — the Python
     * PSI represents an annotation *with* a value as an assignment, but a bare one as this node.)
     */
    override fun visitPyTypeDeclarationStatement(node: PyTypeDeclarationStatement) =
        error(node, "annotation without a value is not supported")

    /**
     * Capture is by value at the point the closure is written: after `lambda: y` (or a nested `def`
     * reading `y`) the name `y` belongs to that closure, so rebinding it would change what the
     * closure saw — the compiler makes that an error.
     */
    private fun checkCapturedRebinding(statement: PyStatement, name: String, target: PsiElement) {
        val owner = PsiTreeUtil.getParentOfType(statement, PyFunction::class.java, true) ?: return
        val reads = PsiTreeUtil.collectElementsOfType(owner, PyReferenceExpression::class.java)
        for (read in reads) {
            if (read.name != name || read.isQualified || read.textOffset >= statement.textOffset) continue
            val scopes = read.enclosingScopes()
            val binding = scopes.firstOrNull { name in it.locals } ?: continue
            if (binding.owner !== owner) continue
            // a read at the same level does not capture; one inside a closure does
            if (scopes.takeWhile { it !== binding }.none { it.isClosure }) continue
            error(target, "name '$name' is captured by a closure and cannot be rebound")
            return
        }
    }

    override fun visitPyAugAssignmentStatement(node: PyAugAssignmentStatement) {
        val operation = node.operation
        if (operation?.text == "|=") {
            if (!node.target.isPlainName()) error(node.target, "|= is only allowed on a name")
            node.target.boundNames().forEach { (name, element) -> checkCapturedRebinding(node, name, element) }
        } else {
            error(operation ?: node, "mutating assignment ${operation?.text ?: ""} is not supported")
        }
    }

    override fun visitPyListCompExpression(node: PyListCompExpression) = checkComprehensionTargets(node)

    override fun visitPyDictCompExpression(node: PyDictCompExpression) = checkComprehensionTargets(node)

    private fun checkComprehensionTargets(node: PyComprehensionElement) {
        node.forComponents.forEach { checkPattern(it.getIteratorVariable(), starNeedsLowercase = true) }
    }

    /**
     * The left-hand side of `=` is a pattern: names, `_`, atoms, tuples, lists and dictionaries.
     * Anything else is not a place a value can be matched against.
     */
    private fun checkPattern(target: PyExpression?, starNeedsLowercase: Boolean) {
        when (target) {
            is PyParenthesizedExpression -> checkPattern(target.containedExpression, starNeedsLowercase)
            // PyTargetExpression is not a PyReferenceExpression, but both are PyQualifiedExpression
            is PyQualifiedExpression -> if (target.isQualified) {
                error(target, "unsupported assignment target (index/attribute)")
            }
            is PyTupleExpression -> checkItems(target.elements, starNeedsLowercase)
            is PyListLiteralExpression -> checkItems(target.elements, starNeedsLowercase)
            is PyDictLiteralExpression -> target.elements.forEach { checkPattern(it.value, starNeedsLowercase) }
            is PyNumericLiteralExpression, is PyBoolLiteralExpression, is PyNoneLiteralExpression,
            is PyStringLiteralExpression ->
                error(target, "cannot assign to literal here. Maybe you meant '==' instead of '='?")
            is PyCallExpression ->
                error(target, "cannot assign to function call here. Maybe you meant '==' instead of '='?")
            else -> if (target != null) error(target, "unsupported assignment target (index/attribute)")
        }
    }

    private fun checkItems(items: Array<out PyExpression>, starNeedsLowercase: Boolean) {
        val stars = items.filterIsInstance<PyStarExpression>()
        if (stars.size > 1 || (stars.size == 1 && items.last() !is PyStarExpression)) {
            error(items.first(), "only one star, and at the end of the pattern")
        }
        for (item in items) {
            if (item is PyStarExpression) {
                val operand = item.expression
                if (!operand.isPlainName()) {
                    error(item, "star is only allowed for a lowercase name")
                } else if (starNeedsLowercase && EelNames.isAtom(operand?.name)) {
                    error(item, "star is only allowed for a lowercase name")
                }
            } else {
                checkPattern(item, starNeedsLowercase)
            }
        }
    }

    // ---- expressions ---------------------------------------------------------------------------

    private val comparisons = setOf("==", "!=", "<", "<=", ">", ">=", "in", "not in", "is", "is not")
    private val allowedBinaryOperators =
        setOf("+", "-", "*", "/", "//", "%", "**", "and", "or") + comparisons - setOf("is", "is not")

    /** What Erlang has a guard for: arithmetic and comparisons; `and`/`or` are guard expressions too. */
    private val guardOperators = setOf("+", "-", "*", "/", "==", "!=", "<", "<=", ">", ">=", "and", "or")

    override fun visitPyBinaryExpression(node: PyBinaryExpression) {
        val operation = node.psiOperator ?: return
        val text = node.operatorTokensText
        when {
            text == "is" || text == "is not" -> error(operation, "the $text operator is not supported in eel")
            text !in allowedBinaryOperators -> error(operation, "operator $text is not supported in eel")
        }
        // `a < b < c`: eel compares two values at a time
        val left = node.leftExpression
        if (text in comparisons && left is PyBinaryExpression && left.operatorTokensText in comparisons) {
            error(node, "comparison chains are not supported yet")
        }
    }

    override fun visitPyPrefixExpression(node: PyPrefixExpression) {
        // `await x` is a prefix expression too, and Python's own annotator already rejects it
        val operator = node.psiOperator
        if (operator?.text == "~") error(operator, "operator ~ is not supported in eel")
    }

    override fun visitPyCallExpression(node: PyCallExpression) {
        val callee = node.callee
        val bareName = (callee as? PyReferenceExpression)?.takeIf { !it.isQualified }?.name
        if (bareName == EelNames.RECEIVE && node.arguments.isNotEmpty()) {
            error(node, "receive takes no arguments (use `case Timeout(ms):` for a timeout)")
        }
        if (EelNames.isAtom(bareName)) {
            error(node, "capitalized names are atoms — they take no arguments")
        }
        if (bareName != null) checkCall(node)
        for (argument in node.arguments) {
            when {
                argument is PyKeywordArgument -> error(
                    argument,
                    if (callee is PyQualifiedExpression && callee.isQualified) "named method arguments are not supported"
                    else "named arguments are not supported",
                )
                argument is PyStarArgument -> error(argument, "star arguments are not supported in eel")
                else -> Unit
            }
        }
    }

    override fun visitPyStringLiteralExpression(node: PyStringLiteralExpression) {
        if (node.stringElements.any { it.isFormatted }) error(node, "f-strings are not supported in eel")
        if (node.stringElements.any { it.isBytes }) error(node, "bytes literals are not supported in eel")
    }

    override fun visitPySetLiteralExpression(node: PySetLiteralExpression) =
        error(node, "eel has no sets — a set literal is not supported")

    override fun visitPySetCompExpression(node: PySetCompExpression) =
        error(node, "eel has no sets — set comprehension is not supported")

    override fun visitPyGeneratorExpression(node: PyGeneratorExpression) =
        error(node, "generator expressions are not supported yet")

    override fun visitPySubscriptionExpression(node: PySubscriptionExpression) {
        val index = node.indexExpression
        if (index is PySliceItem) error(index, "slices are not supported yet")
    }

    override fun visitPyAssignmentExpression(node: PyAssignmentExpression) =
        error(node, "assignment expressions are not supported in eel")

    override fun visitPyEllipsisLiteralExpression(node: PyEllipsisLiteralExpression) =
        error(node, "ellipsis is not supported in eel")

    override fun visitPyDoubleStarExpression(node: PyDoubleStarExpression) {
        // `g(**xs)` spells its stars as a star argument; what is left is `{**d}`
        if (node.parent !is PyStarArgument) error(node, "dict unpacking is not supported")
    }

    // ---- imports, functions, decorators --------------------------------------------------------

    override fun visitPyFromImportStatement(node: PyFromImportStatement) {
        if (node.isStarImport) error(node, "import * is not supported")
        if (node.relativeLevel > 0) error(node, "relative imports are not supported")
    }

    override fun visitPyFunction(node: PyFunction) {
        val name = node.name
        if (name in EelNames.RESERVED) {
            error(node.nameIdentifier ?: node, "name '$name' is reserved by the compiler")
        } else if (EelNames.isAtom(name)) {
            error(node.nameIdentifier ?: node, "capitalized names are atoms — a function name is lowercase")
        }
        val identifier = node.nameIdentifier ?: node
        if (node.parent is PyFile) {
            checkDuplicateDefinition(node)
        } else if (name != null) {
            // a nested def binds its name in the enclosing function's scope
            checkCapturedRebinding(node, name, identifier)
        }
        if (node.isAsync) errorAtKeyword(node, PyTokenTypes.ASYNC_KEYWORD, "async functions are not supported in eel")
        checkParameters(node.parameterList)
        node.decoratorList?.decorators?.forEach { checkDecorator(it) }
    }

    /**
     * As in Erlang and Gleam, `fib/1` and `fib/3` are different functions, so a module may define
     * both — but the same name and arity twice is one definition too many.
     */
    private fun checkDuplicateDefinition(function: PyFunction) {
        val file = function.containingFile ?: return
        val name = function.name ?: return
        val arity = function.arity()
        var sibling: PsiElement? = file.firstChild
        while (sibling != null && sibling.textOffset < function.textOffset) {
            if (sibling is PyFunction && sibling.name == name && sibling.arity() == arity) {
                error(function.nameIdentifier ?: function, "duplicate definition of function $name/$arity")
                return
            }
            sibling = sibling.nextSibling
        }
    }

    override fun visitPyLambdaExpression(node: PyLambdaExpression) = checkParameters(node.parameterList)

    private fun checkParameters(list: PyParameterList) {
        for (parameter in list.parameters) {
            val named = parameter.asNamed
            if (named == null) {
                error(parameter, "tuple parameters are not supported in eel")
                continue
            }
            if (named.hasDefaultValue() || named.isPositionalContainer || named.isKeywordContainer) {
                error(named, "parameters with defaults/vararg are not supported yet")
            }
            if (named.isKeywordOnly) error(named, "keyword-only parameters are not supported yet")
            if (EelNames.isAtom(named.name)) {
                error(named.nameIdentifier ?: named, "capitalized names are atoms — a parameter name is lowercase")
            }
        }
    }

    /** A decorator is a name, a `module.function`, or a call of either. */
    private fun checkDecorator(decorator: PyDecorator) {
        val callee = if (decorator.hasArgumentList()) decorator.callee else decorator.expression
        if (decorator.argumentList?.arguments?.any { it is PyKeywordArgument } == true) {
            error(decorator, "named decorator arguments are not supported")
        }
        when (callee) {
            is PyReferenceExpression -> if (callee.isQualified) {
                if (callee.qualifier !is PyReferenceExpression || (callee.qualifier as PyReferenceExpression).isQualified) {
                    error(decorator, "decorator must be a name, module.function or a call of them")
                }
            } else if (EelNames.isAtom(callee.name)) {
                error(decorator, "capitalized names are atoms — not decorators")
            }
            else -> error(decorator, "decorator must be a name, module.function or a call of them")
        }
    }

    // ---- match ---------------------------------------------------------------------------------

    override fun visitPyMatchStatement(node: PyMatchStatement) {
        // a single `case` is a valid match, like `Pattern = expr` — both forms are allowed
    }

    /**
     * `case Timeout(ms):` — the guard belongs to the clause, not to the pattern, and an
     * annotation's range must lie inside the element being annotated: it is reported here.
     * Any other guard is checked against what Erlang accepts in a guard.
     */
    override fun visitPyCaseClause(node: PyCaseClause) {
        val guard = node.guardCondition ?: return
        if (node.pattern.isTimeout()) {
            reportTimeoutGuard(node, guard)
        } else {
            checkGuard(guard)
        }
    }

    private fun reportTimeoutGuard(node: PyCaseClause, guard: PyExpression) {
        val keyword = node.node.findLeaf(PyTokenTypes.IF_KEYWORD)
        if (keyword == null) {
            error(guard, "the Timeout clause takes no guard")
        } else {
            holder.newAnnotation(HighlightSeverity.ERROR, "the Timeout clause takes no guard")
                .range(TextRange(keyword.startOffset, guard.textRange.endOffset))
                .create()
        }
    }

    /**
     * A guard is not `if`: it must stay an Erlang guard, so it compares and computes arithmetic
     * over names and literals, and can do nothing else. Calls, indexing, comprehensions, `a if c
     * else b`, `in` and the operators Erlang has no guard for are compile errors.
     */
    private fun checkGuard(guard: PyExpression) {
        val offending = PsiTreeUtil.collectElements(guard) { guardMessage(it) != null }
        for (element in offending) {
            // the outermost offending element is the one to report: the rest is inside it
            if (offending.any { it !== element && PsiTreeUtil.isAncestor(it, element, false) }) continue
            error(element, guardMessage(element)!!)
        }
    }

    /** What a guard may not hold — null when [element] is fine there. */
    private fun guardMessage(element: PsiElement): String? = when (element) {
        is PyCallExpression, is PySubscriptionExpression, is PyLambdaExpression,
        is PyListCompExpression, is PyDictCompExpression, is PyConditionalExpression ->
            GUARD_CANNOT_COMPUTE
        is PyBinaryExpression -> when (val text = element.operatorTokensText) {
            "in", "not in" -> GUARD_CANNOT_COMPUTE
            in guardOperators -> null
            // `is` is rejected everywhere, by visitPyBinaryExpression
            "is", "is not" -> null
            else -> "`$text` is not allowed in a guard — move the computation into the branch body"
        }
        else -> null
    }

    override fun visitPyClassPattern(node: PyClassPattern) {
        val reference = node.classNameReference
        val name = reference.name
        if (name == EelNames.TIMEOUT) {
            checkTimeoutClause(node, reference)
            return
        }
        val argumentList = node.argumentList
        val takesArguments = argumentList.patterns.isNotEmpty() || argumentList.keywordPatterns().isNotEmpty()
        when {
            name in EelNames.TYPE_CHECKERS ->
                if (takesArguments) error(node, "$name() takes no arguments")
            EelNames.isAtom(name) ->
                error(node, "capitalized pattern takes no arguments — eel has no types in this release")
            else -> error(node, "unknown pattern $name(…) — type patterns are ${EelNames.TYPE_CHECKERS.joinToString()}")
        }
    }

    /** `case Timeout(ms):` — only in a receive, as the last clause, with no guard and one value. */
    private fun checkTimeoutClause(pattern: PyClassPattern, name: PsiElement) {
        val clause = PsiTreeUtil.getParentOfType(pattern, PyCaseClause::class.java) ?: return
        val match = clause.parent as? PyMatchStatement ?: return
        if (!match.subject.isReceive()) {
            error(name, "Timeout is only allowed inside `match receive():`")
            return
        }
        if (match.caseClauses.lastOrNull() !== clause) error(name, "the Timeout clause must be the last one")
        val positional = pattern.argumentList.patterns
        if (positional.size != 1 || pattern.argumentList.keywordPatterns().isNotEmpty()) {
            error(name, "Timeout takes exactly one positional argument (milliseconds)")
        } else if (!positional[0].isTimeoutMilliseconds()) {
            error(positional[0], "Timeout expects a value in milliseconds")
        }
    }

    override fun visitPyAsPattern(node: PyAsPattern) = error(node, "as-pattern is not supported")

    /**
     * `case (Ok, r) | (Error, r):` — one clause per alternative, so they must bind the same names.
     * A capitalized name is an atom: it binds nothing.
     */
    override fun visitPyOrPattern(node: PyOrPattern) {
        val alternatives = node.alternatives.map { it.patternNames() }.toSet()
        if (alternatives.size > 1) error(node, "or-pattern alternatives must bind the same names")
    }

    override fun visitPyDoubleStarPattern(node: PyDoubleStarPattern) =
        error(node, "**rest in a pattern is not supported")

    override fun visitPySequencePattern(node: PySequencePattern) {
        val items = node.elements
        val stars = items.filterIsInstance<PySingleStarPattern>()
        if (stars.size > 1 || (stars.size == 1 && items.last() !is PySingleStarPattern)) {
            error(node, "only one star, and at the end of the pattern")
        }
    }
}

// ---- helpers ------------------------------------------------------------------------------------

private const val GUARD_CANNOT_COMPUTE = "a guard cannot compute — move it into the branch body"

/** The first leaf of [type] in the subtree, in document order: a keyword is a token, not an element. */
private fun ASTNode.findLeaf(type: IElementType): ASTNode? {
    var child = firstChildNode
    while (child != null) {
        if (child.elementType == type) return child
        child.findLeaf(type)?.let { return it }
        child = child.treeNext
    }
    return null
}

/** `f/1, f/3` — how eel names a function: by name and arity, sorted as the compiler sorts them. */
private fun listing(name: String, arities: Set<Int>): String =
    arities.sorted().joinToString { "$name/$it" }

/** A bare lowercase name: neither an attribute, nor a subscript, nor an atom. */
private fun PyExpression?.isPlainName(): Boolean =
    this is PyQualifiedExpression && !isQualified && !EelNames.isAtom(referencedName)

/** `Timeout(100)`, or `Timeout(ms)` — a name is read as a value, not captured. */
private fun PyPattern.isTimeoutMilliseconds(): Boolean =
    this is PyLiteralPattern || this is PyValuePattern ||
        (this is PyCapturePattern && getTarget().name?.let { it == it.lowercase() } == true)

internal fun PyReferenceExpression.isClassNameOfPattern(): Boolean =
    PsiTreeUtil.getParentOfType(this, PyClassPattern::class.java)?.classNameReference === this

private fun PsiElement.containingAnnotation(): PsiElement? =
    PsiTreeUtil.getParentOfType(this, PyAnnotation::class.java)

private fun PyPatternArgumentList.keywordPatterns(): List<PyKeywordPattern> =
    PsiTreeUtil.getChildrenOfTypeAsList(this, PyKeywordPattern::class.java)

/** The names a binding pattern binds, with the element each is written at. */
private fun PyExpression.boundNames(): List<Pair<String, PsiElement>> {
    val names = mutableListOf<Pair<String, PsiElement>>()
    fun walk(element: PsiElement) {
        when (element) {
            is PyStarExpression -> element.expression?.let(::walk)
            is PyTupleExpression -> element.elements.forEach(::walk)
            is PyListLiteralExpression -> element.elements.forEach(::walk)
            is PyParenthesizedExpression -> element.containedExpression?.let(::walk)
            is PyDictLiteralExpression -> element.elements.forEach { it.value?.let(::walk) }
            is PyTargetExpression -> names += (element.name ?: return) to element
            is PyReferenceExpression -> if (!element.isQualified) names += (element.name ?: return) to element
        }
    }
    walk(this)
    // an atom (`Ok = f()`) is a value check, not a binding
    return names.filterNot { EelNames.isAtom(it.first) }
}

/** The names a pattern binds: what the alternatives of an or-pattern must agree on. */
private fun PyPattern.patternNames(): Set<String> =
    PsiTreeUtil.collectElementsOfType(this, PyCapturePattern::class.java)
        .mapNotNull { it.getTarget().name }
        .filterNot { EelNames.isAtom(it) }
        .toSet()

private fun PyExpression?.isReceive(): Boolean =
    this is PyCallExpression && arguments.isEmpty() &&
        (callee as? PyReferenceExpression)?.let { !it.isQualified && it.name == EelNames.RECEIVE } == true

private fun PyPattern?.isTimeout(): Boolean =
    this is PyClassPattern && classNameReference.name == EelNames.TIMEOUT

/**
 * `return` is allowed only in tail position: as the last statement of a body that is itself in
 * tail position — a function's, or a branch of a trailing `if`/`match`. A notebook cell is a body too.
 */
private fun PyStatement.isInTailPosition(): Boolean {
    val owner = parent
    // top-level statements are direct children of the file — only a notebook cell is a body there
    if (owner is PyFile) return owner.isEel() && !owner.isEelModule() && isLastOfCell()
    val list = owner as? PyStatementList ?: return false
    if (list.statements.lastOrNull() !== this) return false
    return when (val part = list.parent) {
        is PyFunction -> true
        // a case clause is a statement part too, so it comes first
        is PyCaseClause -> (part.parent as? PyMatchStatement)?.isInTailPosition() == true
        is PyStatementPart -> (part.parent as? PyStatement)?.isInTailPosition() == true
        else -> false
    }
}

/**
 * A notebook is one file of cells, the cells separated by outer-language elements (`#%%`): the
 * last statement before one of them is the last statement of its cell.
 */
private fun PyStatement.isLastOfCell(): Boolean {
    var sibling: PsiElement? = nextSibling
    while (sibling != null) {
        when {
            sibling is PyStatement -> return false
            sibling is OuterLanguageElement -> return true
            else -> sibling = sibling.nextSibling
        }
    }
    return true
}
