package eel.ide

import com.intellij.lang.ASTNode
import com.intellij.openapi.diagnostic.Logger
import com.intellij.openapi.util.Key
import com.intellij.openapi.util.TextRange
import com.intellij.psi.PsiElement
import com.intellij.psi.PsiFile
import com.intellij.psi.util.CachedValue
import com.intellij.psi.util.CachedValueProvider
import com.intellij.psi.util.CachedValuesManager
import com.intellij.psi.util.PsiModificationTracker
import com.intellij.psi.util.PsiTreeUtil
import com.jetbrains.python.PyTokenTypes
import com.jetbrains.python.psi.PyAssertStatement
import com.jetbrains.python.psi.PyAsPattern
import com.jetbrains.python.psi.PyAssignmentExpression
import com.jetbrains.python.psi.PyAssignmentStatement
import com.jetbrains.python.psi.PyAugAssignmentStatement
import com.jetbrains.python.psi.PyBinaryExpression
import com.jetbrains.python.psi.PyBoolLiteralExpression
import com.jetbrains.python.psi.PyBreakStatement
import com.jetbrains.python.psi.PyCallExpression
import com.jetbrains.python.psi.PyCapturePattern
import com.jetbrains.python.psi.PyCaseClause
import com.jetbrains.python.psi.PyClass
import com.jetbrains.python.psi.PyClassPattern
import com.jetbrains.python.psi.PyComprehensionElement
import com.jetbrains.python.psi.PyComprehensionForComponent
import com.jetbrains.python.psi.PyComprehensionIfComponent
import com.jetbrains.python.psi.PyConditionalExpression
import com.jetbrains.python.psi.PyContinueStatement
import com.jetbrains.python.psi.PyDecorator
import com.jetbrains.python.psi.PyDelStatement
import com.jetbrains.python.psi.PyDictCompExpression
import com.jetbrains.python.psi.PyDictLiteralExpression
import com.jetbrains.python.psi.PyDoubleStarExpression
import com.jetbrains.python.psi.PyDoubleStarPattern
import com.jetbrains.python.psi.PyEllipsisLiteralExpression
import com.jetbrains.python.psi.PyExpression
import com.jetbrains.python.psi.PyExpressionStatement
import com.jetbrains.python.psi.PyFile
import com.jetbrains.python.psi.PyForStatement
import com.jetbrains.python.psi.PyFormattedStringElement
import com.jetbrains.python.psi.PyFromImportStatement
import com.jetbrains.python.psi.PyFunction
import com.jetbrains.python.psi.PyGeneratorExpression
import com.jetbrains.python.psi.PyGlobalStatement
import com.jetbrains.python.psi.PyGroupPattern
import com.jetbrains.python.psi.PyIfStatement
import com.jetbrains.python.psi.PyImportElement
import com.jetbrains.python.psi.PyImportStatement
import com.jetbrains.python.psi.PyKeyValueExpression
import com.jetbrains.python.psi.PyKeyValuePattern
import com.jetbrains.python.psi.PyKeywordArgument
import com.jetbrains.python.psi.PyKeywordPattern
import com.jetbrains.python.psi.PyLambdaExpression
import com.jetbrains.python.psi.PyListCompExpression
import com.jetbrains.python.psi.PyListLiteralExpression
import com.jetbrains.python.psi.PyLiteralPattern
import com.jetbrains.python.psi.PyMappingPattern
import com.jetbrains.python.psi.PyMatchStatement
import com.jetbrains.python.psi.PyNamedParameter
import com.jetbrains.python.psi.PyNoneLiteralExpression
import com.jetbrains.python.psi.PyNonlocalStatement
import com.jetbrains.python.psi.PyNumericLiteralExpression
import com.jetbrains.python.psi.PyOrPattern
import com.jetbrains.python.psi.PyParameter
import com.jetbrains.python.psi.PyParameterList
import com.jetbrains.python.psi.PyParenthesizedExpression
import com.jetbrains.python.psi.PyPassStatement
import com.jetbrains.python.psi.PyPattern
import com.jetbrains.python.psi.PyPrefixExpression
import com.jetbrains.python.psi.PyQualifiedExpression
import com.jetbrains.python.psi.PyRaiseStatement
import com.jetbrains.python.psi.PyReferenceExpression
import com.jetbrains.python.psi.PyReturnStatement
import com.jetbrains.python.psi.PySequencePattern
import com.jetbrains.python.psi.PySetCompExpression
import com.jetbrains.python.psi.PySetLiteralExpression
import com.jetbrains.python.psi.PySingleStarPattern
import com.jetbrains.python.psi.PySingleStarParameter
import com.jetbrains.python.psi.PySlashParameter
import com.jetbrains.python.psi.PySliceItem
import com.jetbrains.python.psi.PyStarArgument
import com.jetbrains.python.psi.PyStarExpression
import com.jetbrains.python.psi.PyStatement
import com.jetbrains.python.psi.PyStringLiteralExpression
import com.jetbrains.python.psi.PySubscriptionExpression
import com.jetbrains.python.psi.PyTargetExpression
import com.jetbrains.python.psi.PyTryExceptStatement
import com.jetbrains.python.psi.PyTupleExpression
import com.jetbrains.python.psi.PyTupleParameter
import com.jetbrains.python.psi.PyTypeDeclarationStatement
import com.jetbrains.python.psi.PyValuePattern
import com.jetbrains.python.psi.PyWhileStatement
import com.jetbrains.python.psi.PyWildcardPattern
import com.jetbrains.python.psi.PyWithStatement
import com.jetbrains.python.psi.PyYieldExpression
import java.math.BigInteger

internal data class EelDiagnostic(val range: TextRange, val message: String)

internal class EelFileDiagnostics(val byElement: Map<PsiElement, List<EelDiagnostic>>)

private val DIAGNOSTICS_KEY: Key<CachedValue<EelFileDiagnostics>> =
    Key.create("eel.fileDiagnostics")

internal fun eelFileDiagnostics(file: PsiFile): EelFileDiagnostics =
    CachedValuesManager.getCachedValue(file as PyFile, DIAGNOSTICS_KEY) {
        val result = try {
            EelAnalyzer(file).run()
        } catch (e: Exception) {
            LOG.warn("eel: analyzer failed on ${file.name}, returning no eel diagnostics", e)
            EelFileDiagnostics(emptyMap())
        }
        CachedValueProvider.Result.create(result, PsiModificationTracker.MODIFICATION_COUNT)
    }

private data class ImportInfo(val module: String, val function: String, val alias: String)

private const val TIMEOUT_ONLY = "Timeout is only allowed inside `match receive():`"
private const val ATTR_ACCESS =
    "attribute access is not supported (stdlib methods are called as value.method(...), modules as Module.function(...))"
private const val CALL_FORM =
    "a call is only allowed on a name, Module.function or a method"
private const val KEY_MUST_BE_LITERAL =
    "a dictionary pattern key must be a literal or a capitalized atom"
private const val GUARD_CANNOT_COMPUTE = "a guard cannot compute"
private val LOG = Logger.getInstance("eel.ide.EelAnalysis")
private val CELL_RESULT_NAME = Regex("_\\d+")

internal val EEL_METHODS: Set<Pair<String, Int>> = setOf(
            "startswith" to 1, "endswith" to 1, "lower" to 0, "upper" to 0,
            "strip" to 0, "lstrip" to 0, "rstrip" to 0, "split" to 0, "split" to 1,
            "join" to 1, "replace" to 2, "splitlines" to 0,
            "strip" to 1, "lstrip" to 1, "rstrip" to 1, "split" to 2,
            "rsplit" to 0, "rsplit" to 1, "rsplit" to 2,
            "find" to 1, "rfind" to 1, "partition" to 1, "rpartition" to 1,
            "to_atom" to 0,
            "count" to 1, "filter" to 1,
            "sort" to 0, "sort" to 1, "sort_desc" to 0, "sort_desc" to 1,
            "reverse" to 0, "index" to 1, "flatten" to 0, "unique" to 0,
            "keys" to 0, "values" to 0, "items" to 0, "get" to 1, "get" to 2,
            "is_alive" to 0, "get_info" to 0, "get_status" to 0, "get_name" to 0,
            "get_dict" to 0, "get_parent" to 0, "get_links" to 0,
            "link" to 1, "unlink" to 1,
            "monitor" to 1, "demonitor" to 1, "demonitor" to 2,
            "get_monitors" to 0, "get_monitored_by" to 0,
            "send" to 1, "send_after" to 2, "exit" to 1, "kill" to 0,
            "trap_exit" to 1, "is_trapping_exit" to 0, "register" to 1,
            "get_env" to 0, "get_env" to 1, "get_env" to 2,
            "set_env" to 2, "unset_env" to 1,
            "is_loaded" to 0, "is_running" to 0,
            "start" to 0, "ensure_started" to 0, "stop" to 0, "load" to 0, "unload" to 0,
            "get_key" to 1, "get_keys" to 0, "get_version" to 0, "get_description" to 0,
            "get_modules" to 0, "get_deps" to 0, "get_dir" to 0, "get_master" to 0,
            "get_processes" to 0,
        )
private const val EXCEPT_HINT =
    "except expects an error kind atom (e.g. Badarith, Error) or a tuple of error kinds"

private class Scope(val parent: Scope?, val isCellBody: Boolean = false) {
    val bound = mutableSetOf<String>()
    val maybe = mutableSetOf<String>()
    val funArities = mutableMapOf<String, Int>()
    val localBoundNames = mutableSetOf<String>()
    /** The own name of a decorated local `def`; a read of it in the body is recursion. */
    var decoratedOwnName: String? = null
    /** That `def` is a top-level function of a cell: its message says so, not "local". */
    var ownDefIsCellLevel: Boolean = false

    fun copy(): Scope {
        val other = Scope(parent, isCellBody)
        other.bound.addAll(bound)
        other.maybe.addAll(maybe)
        other.funArities.putAll(funArities)
        other.localBoundNames.addAll(localBoundNames)
        other.decoratedOwnName = decoratedOwnName
        other.ownDefIsCellLevel = ownDefIsCellLevel
        return other
    }
}

internal fun PyReferenceExpression.isClassNameOfPattern(): Boolean =
    PsiTreeUtil.getParentOfType(this, PyClassPattern::class.java)?.classNameReference === this

private class EelAnalyzer(private val file: PyFile) {
    private val isNotebook = !file.isEelModule()
    private val diagnostics = LinkedHashMap<PsiElement, MutableList<EelDiagnostic>>()
    private val imports = LinkedHashMap<String, ImportInfo>()
    private val moduleArities = LinkedHashMap<String, MutableSet<Int>>()
    private var topFunctions: List<PyFunction> = emptyList()
    /** Import aliases declared by the current module or by the current notebook cell. */
    private var localImports: Set<String> = emptySet()
    /** Suppresses reporting while exports of a cell are collected for the union scope. */
    private var reportingEnabled = true
    private var branchDepth = 0

    private fun inBranch(body: () -> Unit) {
        branchDepth += 1
        try {
            body()
        } finally {
            branchDepth -= 1
        }
    }

    fun run(): EelFileDiagnostics {
        if (file.isEelModule()) analyzeModule() else analyzeNotebook()
        return EelFileDiagnostics(diagnostics.mapValues { (_, list) -> list.toList() })
    }

    // ---- reporting -------------------------------------------------------------------------

    private fun ownerOf(target: PsiElement): PsiElement? {
        var element: PsiElement? = target
        while (element != null) {
            if (element is PsiFile) return element
            if (element is PyStatement) return element
            element = element.parent
        }
        return null
    }

    private fun report(target: PsiElement, message: String, range: TextRange = target.textRange) {
        if (!reportingEnabled) return
        val owner = ownerOf(target) ?: return
        val list = diagnostics.getOrPut(owner) { mutableListOf() }
        if (list.none { it.range == range && it.message == message }) {
            list.add(EelDiagnostic(range, message))
        }
    }

    private fun reportKeyword(statement: PsiElement, type: com.intellij.psi.tree.IElementType, message: String) {
        val leaf = findLeaf(statement.node, type)
        report(statement, message, leaf?.textRange ?: statement.textRange)
    }

    private fun reportFirstToken(statement: PsiElement, message: String) {
        val leaf = firstLeaf(statement.node)
        report(statement, message, leaf?.textRange ?: statement.textRange)
    }

    private fun findLeaf(node: ASTNode, type: com.intellij.psi.tree.IElementType): ASTNode? {
        var child = node.firstChildNode
        while (child != null) {
            if (child.elementType == type) return child
            findLeaf(child, type)?.let { return it }
            child = child.treeNext
        }
        return null
    }

    private fun firstLeaf(node: ASTNode): ASTNode? {
        var current = node
        while (current.firstChildNode != null) current = current.firstChildNode!!
        return current
    }

    // ---- module and imports ----------------------------------------------------------------

    private fun analyzeModule() {
        val statements = file.children.filterIsInstance<PyStatement>()
        topFunctions = statements.filterIsInstance<PyFunction>()

        for (statement in statements) {
            when (statement) {
                is PyImportStatement ->
                    report(statement, "`import` is not supported — use from Module import function")
                is PyFromImportStatement -> collectImports(statement)
                is PyClass -> reportKeyword(statement, PyTokenTypes.CLASS_KEYWORD, "classes are not supported — eel has no types")
                is PyFunction -> if (statement.isAsync) report(statement, "async functions are not supported")
                else -> reportFirstToken(statement, "only def and from … import are allowed at the top level")
            }
        }
        localImports = imports.keys.toSet()

        for (function in topFunctions) {
            val name = function.name ?: continue
            moduleArities.getOrPut(name) { mutableSetOf() } += functionArity(function)
        }

        val seen = mutableSetOf<Pair<String, Int>>()
        for (function in topFunctions) {
            if (function.isAsync) continue
            val name = function.name ?: continue
            val target = function.nameIdentifier ?: function
            when {
                name.isEmpty() -> report(function, "function name is empty")
                name == "_" -> report(target, "function name '_' is reserved")
                name[0].isUpperCase() -> report(target, "capitalized names are atoms — a function name is lowercase")
                name in EelNames.RESERVED_NAMES -> report(target, "name '$name' is reserved by the compiler")
                name in localImports -> report(target, "defining imported function '$name'")
            }
            val arity = functionArity(function)
            if ((name to arity) in seen) report(target, "duplicate definition of function $name/$arity")
            seen += name to arity
        }

        if (topFunctions.isEmpty()) {
            val target = statements.firstOrNull() ?: file
            report(target, "a module must define at least one function")
        }

        for (function in topFunctions) {
            if (function.isAsync) continue
            analyzeTopDecorators(function)
            analyzeFunction(function, parent = null, ownName = null)
        }
    }

    private fun collectImports(
        statement: PyFromImportStatement,
        target: MutableMap<String, ImportInfo> = imports,
    ) {
        if (statement.relativeLevel > 0) {
            report(statement, "relative imports are not supported")
            return
        }
        val module = statement.importSourceQName?.toString()
            ?: statement.importSource?.text?.replace(" ", "")
        if (module.isNullOrEmpty()) {
            report(statement, "import without a module name")
            return
        }
        if ('.' in module) {
            report(statement, "hierarchical imports are not supported — modules are flat")
            return
        }
        EelNames.moduleNameError(module)?.let { report(statement, it) }
        if (statement.isStarImport) report(statement, "import * is not supported")
        val moduleAtom = EelNames.snakeCase(module)

        for (element in statement.importElements) {
            val function = element.importedQName?.toString() ?: element.name ?: continue
            if (function == "*") continue
            when {
                function.isEmpty() -> report(element, "imported function name is empty")
                function == "_" -> report(element, "imported function name '_' is reserved")
                function[0].isUpperCase() ->
                    report(element, "capitalized names are atoms — a imported function name is lowercase")
                function in EelNames.RESERVED_NAMES ->
                    report(element, "name '$function' is reserved by the compiler")
            }
            val local = element.asName ?: function
            when {
                local.isEmpty() -> Unit
                local[0].isUpperCase() ->
                    report(element, "capitalized names are atoms — an import alias is lowercase")
                local == "_" -> report(element, "'_' cannot be an import alias")
                local in EelNames.RESERVED_NAMES ->
                    report(element, "name '$local' is reserved by the compiler")
            }
            val entry = ImportInfo(moduleAtom, function, local)
            val existing = target[local]
            if (existing == null) {
                target[local] = entry
            } else if (existing != entry) {
                report(
                    element,
                    "duplicate import of '$local' (already from ${existing.module} import ${existing.function})",
                )
            }
        }
    }

    private fun analyzeTopDecorators(function: PyFunction) {
        val moduleScope = Scope(null)
        function.decoratorList?.decorators?.forEach { analyzeDecorator(it, moduleScope) }
    }

    private data class CellExports(val bound: Set<String>, val arities: Map<String, Int>)

    private fun analyzeNotebook() {
        val cells = notebookCells()
        val cellImports = cells.map { cell ->
            val local = LinkedHashMap<String, ImportInfo>()
            for (statement in cell) {
                when (statement) {
                    is PyImportStatement ->
                        report(statement, "`import` is not supported — use from Module import function")
                    is PyFromImportStatement -> collectImports(statement, local)
                }
            }
            local
        }
        val allImports = LinkedHashMap<String, ImportInfo>()
        for (local in cellImports) {
            for ((name, entry) in local) if (name !in allImports) allImports[name] = entry
        }
        // Any cell may have been executed, so the union of all cells' imports is potentially
        // visible.  Duplicate imports in different cells are an execution-time ownership
        // conflict, not a language error of either cell.
        imports.clear()
        imports.putAll(allImports)

        // The IDE approximates possibly live names by the union of D(C) across document cells;
        // kernel ownership and last/freeze checks are not IDE diagnostics (P2=A).
        val exports = cells.mapIndexed { index, cell -> cellExports(cell, cellImports[index]) }
        val allBound = mutableSetOf<String>()
        val arities = mutableMapOf<String, Int>()
        val conflictingArities = mutableSetOf<String>()
        for (export in exports) {
            allBound += export.bound
            for ((name, arity) in export.arities) {
                val previous = arities[name]
                if (previous == null) arities[name] = arity
                else if (previous != arity) conflictingArities += name
            }
        }
        for (name in conflictingArities) arities.remove(name)

        for ((index, cell) in cells.withIndex()) {
            val own = exports[index]
            val ownImports = cellImports[index]
            val ownNames = own.bound + ownImports.keys
            // local scope of this cell: union of D(C) below is only an approximation of possibly live names
            val scope = Scope(null, isCellBody = true)
            for (name in allBound) if (name !in ownNames) scope.bound += name
            for ((name, arity) in arities) if (name !in ownNames) scope.funArities[name] = arity

            // The current cell's own declarations are fresh; its own imports are language
            // aliases. Cross-cell ownership conflicts are left to the kernel (P2=A).
            imports.clear()
            for ((name, entry) in allImports) {
                if (name !in own.bound) imports[name] = entry
            }
            for ((name, entry) in ownImports) imports[name] = entry
            localImports = ownImports.keys.toSet()

            val body = cell.filterNot { it is PyFromImportStatement || it is PyImportStatement }
            val cellDefs = mutableListOf<PyFunction>()
            collectCellDefs(body, cellDefs)
            val seen = mutableSetOf<String>()
            for (function in cellDefs) {
                val name = function.name ?: continue
                if (name in seen) {
                    report(
                        function.nameIdentifier ?: function,
                        "name '$name' is already defined in this cell",
                    )
                    continue
                }
                seen += name
            }
            for ((statementIndex, statement) in body.withIndex()) {
                analyzeStmt(statement, scope, statementIndex == body.lastIndex)
            }
        }
    }

    /** The names a cell exports on every path, computed without reporting any diagnostics. */
    private fun cellExports(
        cell: List<PyStatement>,
        cellImports: Map<String, ImportInfo>,
    ): CellExports {
        val body = cell.filterNot { it is PyFromImportStatement || it is PyImportStatement }
        val scope = Scope(null)
        val savedReporting = reportingEnabled
        val savedLocalImports = localImports
        reportingEnabled = false
        localImports = cellImports.keys.toSet()
        try {
            for ((index, statement) in body.withIndex()) {
                analyzeStmt(statement, scope, index == body.lastIndex)
            }
        } finally {
            reportingEnabled = savedReporting
            localImports = savedLocalImports
        }
        return CellExports(
            scope.bound.toSet(),
            scope.funArities.filterKeys { it in scope.bound }.toMap(),
        )
    }

    private fun notebookCells(): List<List<PyStatement>> {
        val cells = mutableListOf<MutableList<PyStatement>>()
        var current = mutableListOf<PyStatement>()
        for (child in file.children) {
            if (child is com.intellij.psi.templateLanguages.OuterLanguageElement) {
                if (current.isNotEmpty()) {
                    cells += current
                    current = mutableListOf()
                }
            } else if (child is PyStatement) {
                current += child
            }
        }
        if (current.isNotEmpty()) cells += current
        return cells
    }

    private fun collectCellDefs(statements: List<PyStatement>, out: MutableList<PyFunction>) {
        for (statement in statements) {
            when (statement) {
                is PyFunction -> out += statement
                is PyIfStatement -> {
                    statement.ifPart?.statementList?.statements?.toList()?.let { collectCellDefs(it, out) }
                    statement.elifParts.forEach { part ->
                        part.statementList?.statements?.toList()?.let { collectCellDefs(it, out) }
                    }
                    statement.elsePart?.statementList?.statements?.toList()?.let { collectCellDefs(it, out) }
                }
                is PyMatchStatement -> statement.caseClauses.forEach { clause ->
                    clause.statementList?.statements?.toList()?.let { collectCellDefs(it, out) }
                }
                is PyTryExceptStatement -> {
                    collectCellDefs(statement.tryPart?.statementList?.statements?.toList().orEmpty(), out)
                    statement.exceptParts.forEach { part ->
                        collectCellDefs(part.statementList?.statements?.toList().orEmpty(), out)
                    }
                    collectCellDefs(statement.elsePart?.statementList?.statements?.toList().orEmpty(), out)
                    collectCellDefs(statement.finallyPart?.statementList?.statements?.toList().orEmpty(), out)
                }
            }
        }
    }

    // ---- functions, parameters, decorators -------------------------------------------------

    private fun functionArity(function: PyFunction): Int =
        function.parameterList.parameters.count { parameter ->
            parameter.asNamed?.let { named ->
                !named.isKeywordOnly && !named.isPositionalContainer && !named.isKeywordContainer
            } == true
        }

    private fun analyzeFunction(
        function: PyFunction,
        parent: Scope?,
        ownName: String?,
        decorated: Boolean = false,
    ) {
        val parameters = validateParameters(function.parameterList, function, ownName)
        val scope = Scope(parent)
        for (name in parameters) if (name != "_") { scope.bound.add(name); scope.localBoundNames.add(name) }
        if (ownName != null) {
            scope.bound.add(ownName)
            scope.localBoundNames.add(ownName)
            scope.funArities[ownName] = functionArity(function)
            if (decorated) {
                scope.decoratedOwnName = ownName
                scope.ownDefIsCellLevel = parent?.isCellBody == true
            }
        }
        val savedDepth = branchDepth
        branchDepth = 0
        try {
            analyzeBlock(function.statementList?.statements?.toList().orEmpty(), scope, tail = true)
        } finally {
            branchDepth = savedDepth
        }
    }

    private fun validateParameters(list: PyParameterList, function: PsiElement, ownName: String?): List<String> {
        val names = mutableListOf<String>()
        val seenParams = mutableSetOf<String>()
        for (parameter in list.parameters) {
            val named = parameter.asNamed
            if (named == null) {
                if (parameter is PySlashParameter || parameter is PySingleStarParameter ||
                    parameter is PyTupleParameter
                ) {
                    report(parameter, "parameters with defaults/vararg/kwonly are not supported")
                }
                continue
            }
            if (named.hasDefaultValue() || named.isPositionalContainer || named.isKeywordContainer ||
                named.isKeywordOnly || named.isPositionalOnly
            ) {
                report(named, "parameters with defaults/vararg/kwonly are not supported")
            }
            val name = named.name
            if (name == null) continue
            if (name != "_") {
                if (name in seenParams) report(named, "duplicate parameter '$name'") else seenParams += name
                when {
                    name[0].isUpperCase() ->
                        report(named, "capitalized names are atoms — a parameter name is lowercase")
                    name in EelNames.RESERVED_BINDINGS ->
                        report(named, "name '$name' is reserved by the compiler")
                    name in localImports ->
                        report(named, "parameter '$name' has the name of an imported function")
                }
            }
            names += name
        }
        if (ownName != null && ownName in names) {
            report(function, "parameter '$ownName' has the same name as the nested function")
        }
        return names
    }

    private fun analyzeDecorator(decorator: PyDecorator, scope: Scope) {
        if (decorator.hasArgumentList()) {
            analyzeCall(decorator, scope)
            return
        }
        val expression = unwrap(decorator.expression)
        if (expression !is PyReferenceExpression) {
            report(decorator, "decorator must be a name, Module.function or a call of them")
            return
        }
        if (!expression.isQualified) {
            val name = expression.name ?: return
            when {
                name[0].isUpperCase() -> report(decorator, "capitalized names are atoms — not decorators")
                name == "_" -> report(decorator, "decorator name '_' is reserved")
                name in EelNames.RESERVED_BINDINGS ->
                    report(decorator, "name '$name' is reserved by the compiler")
                else -> {
                    if (lookupVar(scope, name, decorator) != null) {
                        val nestedArity = lookupFunArity(scope, name)
                        if (nestedArity != null && nestedArity != 1) {
                            report(
                                decorator,
                                "decorator $name must take 1 argument (defined as $name/$nestedArity)",
                            )
                        }
                        return
                    }
                    when {
                        name in moduleArities -> {
                            val arities = moduleArities[name]!!
                            if (1 !in arities) {
                                report(
                                    decorator,
                                    "decorator $name must take 1 argument (defined as ${listing(name, arities)})",
                                )
                            }
                        }
                        name in imports -> Unit
                        name in EelNames.BUILTINS -> report(decorator, "builtin '$name' is not a decorator")
                        else -> report(decorator, "decorator $name/1 is not defined")
                    }
                }
            }
            return
        }
        val qualifier = unwrap(expression.qualifier)
        val attribute = expression.referencedName ?: return
        if (qualifier is PyReferenceExpression && !qualifier.isQualified &&
            qualifier.name?.firstOrNull()?.isUpperCase() == true
        ) {
            validateModule(qualifier.name!!, decorator)
            validateFunctionAttr(attribute, decorator)
        } else {
            report(decorator, "decorator must be a name, Module.function or a call of them")
        }
    }

    // ---- statements ------------------------------------------------------------------------

    private fun analyzeBlock(statements: List<PyStatement>, scope: Scope, tail: Boolean) {
        for ((index, statement) in statements.withIndex()) {
            analyzeStmt(statement, scope, tail && index == statements.lastIndex)
        }
    }

    private fun analyzeStmt(statement: PyStatement, scope: Scope, isTail: Boolean) {
        when (statement) {
            is PyFunction -> analyzeNestedFunction(statement, scope)
            is PyAssignmentStatement -> analyzeAssignment(statement, scope)
            is PyTypeDeclarationStatement ->
                report(statement, "annotation without a value is not supported")
            is PyAugAssignmentStatement ->
                report(statement, "augmented assignment is not supported")
            is PyExpressionStatement -> analyzeExpr(statement.expression, scope)
            is PyReturnStatement -> {
                if (!isTail) reportKeyword(statement, PyTokenTypes.RETURN_KEYWORD, "return is allowed only in tail position")
                statement.expression?.let { analyzeExpr(it, scope) }
            }
            is PyPassStatement -> Unit
            is PyIfStatement -> analyzeIf(statement, scope, isTail)
            is PyMatchStatement -> analyzeMatch(statement, scope, isTail)
            is PyImportStatement, is PyFromImportStatement ->
                report(statement, "imports are only allowed at the top level")
            is PyForStatement ->
                reportKeyword(statement, PyTokenTypes.FOR_KEYWORD, "loop For is forbidden — eel has no mutation")
            is PyWhileStatement ->
                reportKeyword(statement, PyTokenTypes.WHILE_KEYWORD, "loop While is forbidden — eel has no mutation")
            is PyClass ->
                reportKeyword(statement, PyTokenTypes.CLASS_KEYWORD, "classes are not supported — eel has no types")
            is PyAssertStatement -> reportKeyword(statement, PyTokenTypes.ASSERT_KEYWORD, "assert is not supported")
            is PyDelStatement -> reportKeyword(statement, PyTokenTypes.DEL_KEYWORD, "del is forbidden")
            is PyTryExceptStatement -> analyzeTry(statement, scope, isTail)
            is PyWithStatement ->
                reportKeyword(statement, PyTokenTypes.WITH_KEYWORD, "statement With is not supported")
            is PyGlobalStatement ->
                reportKeyword(statement, PyTokenTypes.GLOBAL_KEYWORD, "statement Global is not supported")
            is PyNonlocalStatement ->
                reportKeyword(statement, PyTokenTypes.NONLOCAL_KEYWORD, "statement Nonlocal is not supported")
            is PyRaiseStatement ->
                reportKeyword(statement, PyTokenTypes.RAISE_KEYWORD, "statement Raise is not supported")
            is PyBreakStatement -> report(statement, "statement Break is not supported")
            is PyContinueStatement -> report(statement, "statement Continue is not supported")
            else -> Unit
        }
    }

    private fun analyzeNestedFunction(function: PyFunction, scope: Scope) {
        if (function.isAsync) {
            report(function, "async functions are not supported")
            return
        }
        val name = function.name
        val target = function.nameIdentifier ?: function
        var validName = name != null
        if (name != null) {
            when {
                name == "_" -> {
                    report(target, "function name '_' is reserved")
                    validName = false
                }
                name[0].isUpperCase() -> {
                    report(target, "capitalized names are atoms — a function name is lowercase")
                    validName = false
                }
                name in EelNames.RESERVED_NAMES -> {
                    report(target, "name '$name' is reserved by the compiler")
                    validName = false
                }
                name in localImports -> {
                    report(target, "defining imported function '$name'")
                    validName = false
                }
            }
        }
        // Decorators are evaluated before the new name is bound, as in the compiler.
        val decorators = function.decoratorList?.decorators
        if (!decorators.isNullOrEmpty()) {
            for (decorator in decorators) analyzeDecorator(decorator, scope)
        }
        if (name != null && validName) {
            if (branchDepth > 0) {
                var s: Scope? = scope
                var already = false
                while (s != null) {
                    if (name in s.localBoundNames) {
                        already = true
                        break
                    }
                    s = s.parent
                }
                if (already) {
                    report(target, "name '$name' is already defined — a def in a branch cannot replace an existing binding")
                }
            }
            val fresh = bindPatternName(name, scope, target)
            if (fresh) scope.funArities[name] = functionArity(function)
        }
        analyzeFunction(
            function,
            scope,
            name,
            decorated = !decorators.isNullOrEmpty(),
        )
    }

    private fun analyzeAssignment(statement: PyAssignmentStatement, scope: Scope) {
        val targets = statement.rawTargets
        if (targets.size > 1) {
            report(statement, "chained assignment a = b = … is not supported")
            return
        }
        if (statement.annotation != null) {
            val first = unwrap(targets.firstOrNull())
            if (first is PyTupleExpression) {
                report(statement, "only single target (not tuple) can be annotated")
                return
            }
            val isName = (first is PyTargetExpression && !first.isQualified) ||
                (first is PyReferenceExpression && !first.isQualified)
            if (first != null && !isName) {
                report(statement, "annotation is only allowed on a name")
                return
            }
            if (statement.assignedValue == null) {
                report(statement, "annotation without a value is not supported")
                return
            }
        }
        statement.assignedValue?.let { analyzeExpr(it, scope) }
        for (target in targets) analyzeTargetExpression(target, scope)
    }

    private fun analyzeIf(statement: PyIfStatement, scope: Scope, isTail: Boolean) {
        val paths = mutableListOf<Scope>()
        val parts = mutableListOf<Pair<PyExpression?, List<PyStatement>>>()
        statement.ifPart?.let { part ->
            parts += part.condition to part.statementList?.statements?.toList().orEmpty()
        }
        statement.elifParts.forEach { part ->
            parts += part.condition to part.statementList?.statements?.toList().orEmpty()
        }
        for ((condition, body) in parts) {
            analyzeExpr(condition, scope)
            val branch = scope.copy()
            inBranch { analyzeBlock(body, branch, isTail) }
            paths += branch
        }
        val elseScope = scope.copy()
        statement.elsePart?.let { part ->
            inBranch { analyzeBlock(part.statementList?.statements?.toList().orEmpty(), elseScope, isTail) }
        }
        paths += elseScope
        mergePaths(scope, paths)
    }

    private fun analyzeMatch(statement: PyMatchStatement, scope: Scope, isTail: Boolean) {
        val clauses = statement.caseClauses
        var isReceive = false
        val subject = statement.subject
        val unwrappedSubject = unwrap(subject)
        val subjectCallee = (unwrappedSubject as? PyCallExpression)?.let { unwrap(it.callee) }
        val subjectIsReceiveCall = subjectCallee is PyReferenceExpression && !subjectCallee.isQualified &&
            subjectCallee.name == EelNames.RECEIVE
        if (subjectIsReceiveCall) {
            if ((unwrappedSubject as PyCallExpression).arguments.isNotEmpty()) {
                report(unwrappedSubject, "receive takes no arguments (use `case Timeout(ms):` for a timeout)")
            } else {
                isReceive = true
            }
        } else {
            analyzeExpr(subject, scope)
        }

        var timeoutCase: PyCaseClause? = null
        val ordinary = mutableListOf<PyCaseClause>()
        for ((index, clause) in clauses.withIndex()) {
            val pattern = clause.pattern
            if (pattern is PyClassPattern && pattern.classNameReference?.name == EelNames.TIMEOUT) {
                if (timeoutCase != null || index != clauses.lastIndex) {
                    report(pattern, "Timeout clause must be the last one")
                }
                if (!isReceive) report(pattern, TIMEOUT_ONLY)
                if (clause.guardCondition != null) report(pattern, "Timeout clause takes no guard")
                val argumentList = pattern.argumentList
                val arguments = argumentList?.patterns.orEmpty()
                val keywords = argumentList?.let {
                    PsiTreeUtil.getChildrenOfTypeAsList(it, PyKeywordPattern::class.java)
                }.orEmpty()
                if (arguments.size != 1 || keywords.isNotEmpty()) {
                    report(pattern, "Timeout takes exactly one positional argument (milliseconds)")
                }
                timeoutCase = clause
            } else {
                ordinary += clause
            }
        }

        if (isReceive && ordinary.isEmpty() && timeoutCase == null) {
            report(statement, "receive without case clauses")
        }

        val paths = mutableListOf<Scope>()
        for (clause in ordinary) {
            val clauseScope = scope.copy()
            val seen = mutableSetOf<String>()
            analyzePattern(clause.pattern, clauseScope, "case", seen)
            clause.guardCondition?.let { analyzeGuard(it, clauseScope) }
            inBranch { analyzeBlock(clause.statementList?.statements?.toList().orEmpty(), clauseScope, isTail) }
            paths += clauseScope
        }
        if (timeoutCase != null) {
            val pattern = timeoutCase.pattern as? PyClassPattern
            analyzeTimeoutPatternArgument(pattern?.argumentList?.patterns?.firstOrNull(), scope)
            val after = scope.copy()
            inBranch { analyzeBlock(timeoutCase.statementList?.statements?.toList().orEmpty(), after, isTail) }
            paths += after
        }
        if (paths.isNotEmpty()) mergePaths(scope, paths)
    }

    private fun analyzeTry(statement: PyTryExceptStatement, scope: Scope, isTail: Boolean) {
        val handlers = statement.exceptParts
        for (handler in handlers.dropLast(1)) {
            if (handler.exceptClass == null) {
                report(handler, "bare except must be last")
            }
        }
        for (handler in handlers) {
            if (handler.isStar) report(handler, "except* is not supported")
            checkExceptClass(handler.exceptClass)
        }

        val bodyScope = scope.copy()
        inBranch {
            analyzeBlock(
                statement.tryPart?.statementList?.statements?.toList().orEmpty(),
                bodyScope,
                isTail && statement.elsePart == null,
            )
        }

        val paths = mutableListOf<Scope>()
        for (handler in handlers) {
            val handlerScope = scope.copy()
            val target = handler.target
            if (target != null) {
                val name = (target as? PyTargetExpression)?.name
                if (name == null) {
                    report(target, "an exception alias must be a name")
                } else if (name != "_") {
                    if (name[0].isUpperCase()) {
                        report(target, "capitalized names are atoms — an exception alias is lowercase")
                    } else {
                        bindPatternName(name, handlerScope, target)
                    }
                }
            }
            inBranch {
                analyzeBlock(
                    handler.statementList?.statements?.toList().orEmpty(),
                    handlerScope,
                    isTail,
                )
            }
            paths += handlerScope
        }

        statement.elsePart?.let { part ->
            inBranch { analyzeBlock(part.statementList?.statements?.toList().orEmpty(), bodyScope, isTail) }
        }
        val preFinally = scope.copy()
        mergePaths(preFinally, listOf(bodyScope) + paths)

        val finallyPart = statement.finallyPart
        if (finallyPart != null) {
            // Finally can run while an exception unwinds, so names from try/handlers
            // are only "maybe" bound there; reading or rebinding them is unsafe.
            val finallyEntry = scope.copy()
            finallyEntry.maybe.addAll((preFinally.bound + preFinally.maybe) - finallyEntry.bound)
            val finalScope = finallyEntry.copy()
            inBranch {
                analyzeBlock(
                    finallyPart.statementList?.statements?.toList().orEmpty(),
                    finalScope,
                    false,
                )
            }
            val bound = preFinally.bound + finalScope.bound
            scope.bound.clear()
            scope.bound.addAll(bound)
            scope.maybe.clear()
            scope.maybe.addAll(
                (preFinally.bound + preFinally.maybe + finalScope.bound + finalScope.maybe) - bound
            )
            val arities = preFinally.funArities.filterKeys { it !in finalScope.bound }.toMutableMap()
            arities.putAll(finalScope.funArities)
            scope.funArities.clear()
            scope.funArities.putAll(arities)
        } else {
            scope.bound.clear()
            scope.bound.addAll(preFinally.bound)
            scope.maybe.clear()
            scope.maybe.addAll(preFinally.maybe)
            scope.funArities.clear()
            scope.funArities.putAll(preFinally.funArities)
        }
    }

    private fun checkExceptClass(expression: PyExpression?) {
        if (expression == null) return
        val expr = unwrap(expression)
        when (expr) {
            is PyTupleExpression -> {
                if (expr.elements.isEmpty()) {
                    report(expression, EXCEPT_HINT)
                    return
                }
                for (element in expr.elements) checkExceptClass(element)
            }
            is PyBinaryExpression -> {
                if (expr.operatorTokensText.replace(" ", "") == "|") {
                    checkExceptClass(expr.leftExpression)
                    checkExceptClass(expr.rightExpression)
                } else {
                    report(expression, EXCEPT_HINT)
                }
            }
            is PyReferenceExpression -> {
                val name = expr.name
                if (
                    expr.isQualified || name == null || name.isEmpty() ||
                    !name[0].isUpperCase() || name in setOf("True", "False", "None") ||
                    name in EelNames.RESERVED_NAMES
                ) {
                    report(expression, EXCEPT_HINT)
                } else if (name != "Error" && EelNames.resolveErrorKind(name) == null) {
                    report(
                        expression,
                        "unknown error kind '$name' (known kinds: " +
                            EelNames.ERROR_KINDS.sorted().joinToString(", ") + ")",
                    )
                }
            }
            else -> report(expression, EXCEPT_HINT)
        }
    }

    // ---- targets ---------------------------------------------------------------------------

    private fun analyzeTargetExpression(expression: PyExpression?, scope: Scope): Set<String> {
        val expr = unwrap(expression) ?: return emptySet()
        return when (expr) {
            is PyTargetExpression -> {
                if (expr.isQualified) {
                    report(expr, "unsupported assignment pattern")
                    emptySet()
                } else {
                    analyzeTargetName(expr.name, expr, scope)
                }
            }
            is PyReferenceExpression -> {
                if (expr.isQualified) {
                    report(expr, "unsupported assignment pattern")
                    emptySet()
                } else {
                    analyzeTargetName(expr.name, expr, scope)
                }
            }
            is PyTupleExpression -> {
                val names = mutableSetOf<String>()
                for (element in expr.elements) {
                    if (element is PyStarExpression) {
                        report(element, "* is not allowed in a tuple pattern")
                    } else {
                        names += analyzeTargetExpression(element, scope)
                    }
                }
                names
            }
            is PyListLiteralExpression -> analyzeListTarget(expr, scope)
            is PyDictLiteralExpression -> analyzeDictTarget(expr, scope)
            is PyNumericLiteralExpression, is PyBoolLiteralExpression,
            is PyNoneLiteralExpression, is PyStringLiteralExpression -> {
                checkPatternLiteralConstant(expr, expr)
                emptySet()
            }
            is PyEllipsisLiteralExpression -> {
                report(expr, "unsupported literal")
                emptySet()
            }
            is PyPrefixExpression -> {
                val text = expr.psiOperator?.text
                val operand = unwrap(expr.operand)
                if ((text == "-" || text == "+") && operand is PyNumericLiteralExpression &&
                    !isComplex(operand)
                ) {
                    emptySet()
                } else {
                    report(expr, "unsupported assignment pattern")
                    emptySet()
                }
            }
            is PyCallExpression -> {
                report(expr, "type patterns are only allowed in match/case")
                emptySet()
            }
            is PyStarExpression -> {
                report(expr, "star is only allowed in a list pattern")
                emptySet()
            }
            else -> {
                report(expr, "unsupported assignment pattern")
                emptySet()
            }
        }
    }

    private fun analyzeTargetName(name: String?, target: PsiElement, scope: Scope): Set<String> {
        if (name == null) return emptySet()
        if (name == "Timeout") {
            report(target, TIMEOUT_ONLY)
            return emptySet()
        }
        if (name == "_") return emptySet()
        if (name[0].isUpperCase()) {
            if (name in EelNames.RESERVED_NAMES) {
                report(target, "name '$name' is reserved by the compiler")
            }
            return emptySet()
        }
        bindPatternName(name, scope, target)
        return setOf(name)
    }

    private fun analyzeListTarget(list: PyListLiteralExpression, scope: Scope): Set<String> {
        val elements = list.elements
        val stars = elements.filterIsInstance<PyStarExpression>()
        if (stars.isNotEmpty() && (stars.size != 1 || elements.lastOrNull() !is PyStarExpression)) {
            report(list, "only one star, and at the end of the pattern")
        }
        val names = mutableSetOf<String>()
        for (element in elements) {
            if (element is PyStarExpression) {
                val operand = unwrap(element.expression)
                val target = operand as? PyTargetExpression ?: operand as? PyReferenceExpression
                val name = target?.let { if (it is PyReferenceExpression && it.isQualified) null else it.name }
                when {
                    name == null -> report(element, "star is only allowed for a lowercase name")
                    name == "_" -> Unit
                    name == "Timeout" -> report(element, TIMEOUT_ONLY)
                    name[0].isUpperCase() -> report(element, "star is only allowed for a lowercase name")
                    else -> {
                        bindPatternName(name, scope, target)
                        names += name
                    }
                }
            } else {
                names += analyzeTargetExpression(element, scope)
            }
        }
        return names
    }

    private fun analyzeDictTarget(dict: PyDictLiteralExpression, scope: Scope): Set<String> {
        val names = mutableSetOf<String>()
        for (child in dict.children) {
            when (child) {
                is PyDoubleStarExpression -> report(child, "** in a pattern is not supported")
                is PyKeyValueExpression -> {
                    checkDictionaryPatternKey(child.key)
                    names += analyzeTargetExpression(child.value, scope)
                }
            }
        }
        return names
    }

    private fun checkDictionaryPatternKey(key: PyExpression?) {
        val expr = unwrap(key) ?: return
        when (expr) {
            is PyStringLiteralExpression -> {
                if (expr.stringElements.any { it.isBytes }) report(expr, "bytes literals are not supported")
                else if (expr.stringElements.any { it.isTemplate || it.isFormatted }) report(expr, KEY_MUST_BE_LITERAL)
            }
            is PyNumericLiteralExpression -> if (isComplex(expr)) report(expr, "complex literals are not supported")
            is PyBoolLiteralExpression, is PyNoneLiteralExpression -> Unit
            is PyEllipsisLiteralExpression -> report(expr, "unsupported literal")
            is PyPrefixExpression -> {
                val text = expr.psiOperator?.text
                val operand = unwrap(expr.operand)
                if ((text == "-" || text == "+") && operand is PyNumericLiteralExpression && !isComplex(operand)) {
                    Unit
                } else {
                    report(expr, KEY_MUST_BE_LITERAL)
                }
            }
            is PyReferenceExpression -> {
                if (expr.isQualified) {
                    report(expr, KEY_MUST_BE_LITERAL)
                } else {
                    val name = expr.name
                    if (name == "Timeout") report(expr, TIMEOUT_ONLY)
                    else if (name == null || name.isEmpty() || !name[0].isUpperCase()) report(expr, KEY_MUST_BE_LITERAL)
                }
            }
            is PyTargetExpression -> {
                val name = expr.name
                if (name == "Timeout") report(expr, TIMEOUT_ONLY)
                else if (name == null || name.isEmpty() || !name[0].isUpperCase()) report(expr, KEY_MUST_BE_LITERAL)
            }
            else -> report(expr, KEY_MUST_BE_LITERAL)
        }
    }

    private fun checkPatternLiteralConstant(expression: PyExpression?, target: PsiElement) {
        val expr = unwrap(expression) ?: return
        when (expr) {
            is PyStringLiteralExpression -> {
                if (expr.stringElements.any { it.isBytes }) report(target, "bytes literals are not supported")
                else if (expr.stringElements.any { it.isTemplate || it.isFormatted }) {
                    report(target, "unsupported literal pattern")
                }
            }
            is PyNumericLiteralExpression -> if (isComplex(expr)) report(target, "complex literals are not supported")
            is PyBoolLiteralExpression, is PyNoneLiteralExpression -> Unit
            is PyEllipsisLiteralExpression -> report(target, "unsupported literal")
            is PyPrefixExpression -> {
                val text = expr.psiOperator?.text
                val operand = unwrap(expr.operand)
                if ((text == "-" || text == "+") && operand is PyNumericLiteralExpression && !isComplex(operand)) {
                    Unit
                } else {
                    report(target, "unsupported literal pattern")
                }
            }
            is PyReferenceExpression -> {
                val name = expr.name
                if (name == "Timeout") report(target, TIMEOUT_ONLY)
                else if (name == null || name.isEmpty() || !name[0].isUpperCase()) {
                    report(target, "unsupported literal pattern")
                }
            }
            else -> report(target, "unsupported literal pattern")
        }
    }

    // ---- patterns --------------------------------------------------------------------------

    private fun analyzePattern(
        pattern: PyPattern?,
        scope: Scope,
        mode: String,
        seen: MutableSet<String>,
    ): Set<String> {
        val p = pattern ?: return emptySet()
        return when (p) {
            is PyWildcardPattern -> emptySet()
            is PyCapturePattern -> analyzeCapturePattern(p, scope, mode, seen)
            is PyLiteralPattern -> {
                checkPatternLiteralConstant(p.expression, p)
                emptySet()
            }
            is PyValuePattern -> {
                checkPatternValue(p)
                emptySet()
            }
            is PySequencePattern -> analyzeSequencePattern(p, scope, mode, seen)
            is PyMappingPattern -> analyzeMappingPattern(p, scope, mode, seen)
            is PyClassPattern -> analyzeClassPattern(p, mode)
            is PyOrPattern -> analyzeOrPattern(p, scope, mode, seen)
            is PyAsPattern -> {
                if (p.getPattern() != null) {
                    report(p, "as-pattern is not supported")
                    emptySet()
                } else {
                    val target = p.getTarget()
                    val name = target?.name
                    when {
                        name == null || name == "_" -> emptySet()
                        name == "Timeout" -> {
                            report(p, TIMEOUT_ONLY)
                            emptySet()
                        }
                        name[0].isUpperCase() -> emptySet()
                        else -> {
                            if (mode == "case") {
                                if (name in seen) report(p, "duplicate name '$name' in a pattern")
                                else seen += name
                            }
                            val fresh = bindPatternName(name, scope, target ?: p)
                            if (fresh) setOf(name) else emptySet()
                        }
                    }
                }
            }
            is PyGroupPattern -> analyzePattern(p.pattern, scope, mode, seen)
            is PySingleStarPattern -> analyzeStarPattern(p, scope, mode, seen)
            is PyDoubleStarPattern -> {
                report(p, "**rest in a pattern is not supported")
                emptySet()
            }
            else -> emptySet()
        }
    }

    private fun analyzeCapturePattern(
        pattern: PyCapturePattern,
        scope: Scope,
        mode: String,
        seen: MutableSet<String>,
    ): Set<String> {
        val target = pattern.getTarget()
        val name = target?.name ?: return emptySet()
        if (name == "_") return emptySet()
        if (name == "Timeout") {
            report(pattern, TIMEOUT_ONLY)
            return emptySet()
        }
        if (name[0].isUpperCase()) {
            if (name in EelNames.RESERVED_NAMES) {
                report(pattern, "name '$name' is reserved by the compiler")
            }
            return emptySet()
        }
        if (mode == "case") {
            if (name in seen) report(pattern, "duplicate name '$name' in a pattern")
            else seen += name
        }
        val fresh = bindPatternName(name, scope, target ?: pattern)
        return if (fresh) setOf(name) else emptySet()
    }

    private fun analyzeStarPattern(
        star: PySingleStarPattern,
        scope: Scope,
        mode: String,
        seen: MutableSet<String>,
    ): Set<String> {
        val inner = star.pattern
        if (inner is PyWildcardPattern) return emptySet()
        val capture = inner as? PyCapturePattern
        val target = capture?.getTarget()
        val name = target?.name ?: return run {
            report(star, "star is only allowed for a lowercase name")
            emptySet()
        }
        if (name == "_") return emptySet()
        if (name == "Timeout") {
            report(star, TIMEOUT_ONLY)
            return emptySet()
        }
        if (name[0].isUpperCase()) {
            report(star, "star is only allowed for a lowercase name")
            return emptySet()
        }
        if (mode == "case") {
            if (name in seen) report(star, "duplicate name '$name' in a pattern")
            else seen += name
        }
        val fresh = bindPatternName(name, scope, target ?: star)
        return if (fresh) setOf(name) else emptySet()
    }

    private fun analyzeSequencePattern(
        pattern: PySequencePattern,
        scope: Scope,
        mode: String,
        seen: MutableSet<String>,
    ): Set<String> {
        val elements = pattern.elements
        val isList = pattern.text.trimStart().startsWith("[")
        val stars = elements.filterIsInstance<PySingleStarPattern>()
        if (stars.isNotEmpty()) {
            if (!isList) report(pattern, "* is only allowed in a list pattern")
            if (stars.size > 1 || elements.lastOrNull() !is PySingleStarPattern) {
                report(pattern, "only one star, and at the end of the pattern")
            }
        }
        val names = mutableSetOf<String>()
        for (element in elements) {
            names += if (element is PySingleStarPattern) {
                analyzeStarPattern(element, scope, mode, seen)
            } else {
                analyzePattern(element, scope, mode, seen)
            }
        }
        return names
    }

    private fun analyzeMappingPattern(
        pattern: PyMappingPattern,
        scope: Scope,
        mode: String,
        seen: MutableSet<String>,
    ): Set<String> {
        val names = mutableSetOf<String>()
        if (PsiTreeUtil.getChildrenOfTypeAsList(pattern, PyDoubleStarPattern::class.java).isNotEmpty()) {
            report(pattern, "**rest in a pattern is not supported")
        }
        for (entry in PsiTreeUtil.getChildrenOfTypeAsList(pattern, PyKeyValuePattern::class.java)) {
            checkMappingPatternKey(entry.keyPattern)
            names += analyzePattern(entry.valuePattern, scope, mode, seen)
        }
        return names
    }

    private fun checkMappingPatternKey(pattern: PyPattern?) {
        val p = pattern ?: return
        when (p) {
            is PyCapturePattern -> {
                val name = p.getTarget()?.name ?: return
                when {
                    name == "Timeout" -> report(p, TIMEOUT_ONLY)
                    name.isEmpty() || !name[0].isUpperCase() -> report(p, KEY_MUST_BE_LITERAL)
                }
            }
            is PyValuePattern -> {
                val value = p.value
                if (value.isQualified) {
                    val qualifier = unwrap(value.qualifier)
                    val marker = qualifier as? PyReferenceExpression
                    if (marker != null && !marker.isQualified && marker.name == EelNames.ATOM_KEY_MARKER) {
                        val attr = value.referencedName
                        if (attr == "Timeout") report(p, TIMEOUT_ONLY)
                        else if (attr.isNullOrEmpty() || !attr[0].isUpperCase()) report(p, KEY_MUST_BE_LITERAL)
                    } else {
                        report(p, KEY_MUST_BE_LITERAL)
                    }
                } else {
                    val name = value.name
                    when {
                        name == "Timeout" -> report(p, TIMEOUT_ONLY)
                        name.isNullOrEmpty() || !name[0].isUpperCase() -> report(p, KEY_MUST_BE_LITERAL)
                    }
                }
            }
            is PyLiteralPattern -> checkPatternLiteralConstant(p.expression, p)
            else -> report(p, KEY_MUST_BE_LITERAL)
        }
    }

    private fun checkPatternValue(pattern: PyValuePattern) {
        val value = pattern.value
        if (!value.isQualified) {
            val name = value.name
            when {
                name == "Timeout" -> report(pattern, TIMEOUT_ONLY)
                name.isNullOrEmpty() || !name[0].isUpperCase() -> report(pattern, KEY_MUST_BE_LITERAL)
            }
            return
        }
        val qualifier = unwrap(value.qualifier)
        val marker = qualifier as? PyReferenceExpression
        if (marker != null && !marker.isQualified && marker.name == EelNames.ATOM_KEY_MARKER) {
            val attribute = value.referencedName
            when {
                attribute == "Timeout" -> report(pattern, TIMEOUT_ONLY)
                attribute.isNullOrEmpty() || !attribute[0].isUpperCase() -> report(pattern, KEY_MUST_BE_LITERAL)
            }
        } else {
            report(pattern, KEY_MUST_BE_LITERAL)
        }
    }

    private fun analyzeClassPattern(pattern: PyClassPattern, mode: String): Set<String> {
        val reference = pattern.classNameReference
        val name = reference?.name
        if (name == EelNames.TIMEOUT) {
            report(pattern, TIMEOUT_ONLY)
            return emptySet()
        }
        if (name != null && name in EelNames.TYPE_CHECKERS) {
            val argumentList = pattern.argumentList
            val arguments = argumentList?.patterns.orEmpty()
            val keywords = argumentList?.let {
                PsiTreeUtil.getChildrenOfTypeAsList(it, PyKeywordPattern::class.java)
            }.orEmpty()
            if (arguments.isNotEmpty() || keywords.isNotEmpty()) report(pattern, "$name() takes no arguments")
            if (mode != "case") report(pattern, "a type pattern is only allowed in match/case")
            return emptySet()
        }
        if (name != null && name[0].isUpperCase()) {
            report(pattern, "capitalized pattern takes no arguments — eel has no types in this release")
        } else if (name != null) {
            report(
                pattern,
                "unknown pattern $name(…) — type patterns are ${EelNames.TYPE_CHECKERS.joinToString(", ")}",
            )
        } else if (reference != null && reference.isQualified) {
            report(pattern, "pattern Attribute is not supported")
        }
        return emptySet()
    }

    private fun analyzeOrPattern(
        pattern: PyOrPattern,
        scope: Scope,
        mode: String,
        seen: MutableSet<String>,
    ): Set<String> {
        if (mode != "case") {
            report(pattern, "an or-pattern is only allowed in match/case")
            return emptySet()
        }
        val baseBound = scope.bound.toMutableSet()
        val baseMaybe = scope.maybe.toMutableSet()
        val results = mutableListOf<Pair<Scope, MutableSet<String>>>()
        val alternativeNames = mutableListOf<Set<String>>()
        for (alternative in pattern.alternatives) {
            val altScope = Scope(scope.parent)
            altScope.bound.addAll(baseBound)
            altScope.maybe.addAll(baseMaybe)
            val altSeen = seen.toMutableSet()
            alternativeNames += analyzePattern(alternative, altScope, mode, altSeen)
            results += altScope to altSeen
        }
        if (alternativeNames.isNotEmpty() && alternativeNames.any { it != alternativeNames[0] }) {
            report(pattern, "or-pattern alternatives must bind the same names")
        }
        val (firstScope, firstSeen) = results.first()
        scope.bound.clear()
        scope.bound.addAll(firstScope.bound)
        scope.maybe.clear()
        scope.maybe.addAll(firstScope.maybe)
        seen.clear()
        seen.addAll(firstSeen)
        return alternativeNames.firstOrNull().orEmpty()
    }



    private fun analyzeTimeoutPatternArgument(pattern: PyPattern?, scope: Scope) {
        val p = pattern ?: return
        when (p) {
            is PyLiteralPattern -> p.expression?.let { analyzeExpr(it, scope) }
            is PyCapturePattern -> {
                val target = p.getTarget() ?: p
                val name = target.name ?: return
                analyzeNameReference(name, target, scope)
            }
            is PyValuePattern -> analyzeExpr(p.value, scope)
            is PyClassPattern -> {
                val reference = p.classNameReference
                val name = reference?.name
                val arguments = p.argumentList?.patterns.orEmpty()
                if (name != null) {
                    analyzeBareCall(name, reference ?: p, arguments.size, scope)
                }
                for (argument in arguments) analyzeTimeoutPatternArgument(argument, scope)
            }
            is PySequencePattern -> p.elements.forEach { element ->
                when (element) {
                    is PySingleStarPattern -> element.pattern?.let { analyzeTimeoutPatternArgument(it, scope) }
                    else -> analyzeTimeoutPatternArgument(element, scope)
                }
            }
            is PyGroupPattern -> analyzeTimeoutPatternArgument(p.pattern, scope)
            else -> Unit
        }
    }

    // ---- expressions -----------------------------------------------------------------------

    private fun analyzeExpr(expression: PyExpression?, scope: Scope) {
        val expr = unwrap(expression) ?: return
        when (expr) {
            is PyReferenceExpression -> analyzeReference(expr, scope)
            is PyTargetExpression -> analyzeNameReference(expr.name, expr, scope)
            is PyNumericLiteralExpression -> if (isComplex(expr)) report(expr, "complex literals are not supported")
            is PyStringLiteralExpression -> checkStringLiteral(expr, scope)
            is PyBoolLiteralExpression, is PyNoneLiteralExpression -> Unit
            is PyEllipsisLiteralExpression -> report(expr, "unsupported literal")
            is PyListLiteralExpression -> for (element in expr.elements) {
                if (element is PyStarExpression) report(element, "unpacking in a list literal is not supported")
                else analyzeExpr(element, scope)
            }
            is PyTupleExpression -> for (element in expr.elements) {
                if (element is PyStarExpression) report(element, "starred expressions are not supported")
                else analyzeExpr(element, scope)
            }
            is PyDictLiteralExpression -> for (child in expr.children) {
                when (child) {
                    is PyKeyValueExpression -> {
                        analyzeExpr(child.key, scope)
                        analyzeExpr(child.value, scope)
                    }
                    is PyDoubleStarExpression -> report(child, "dict unpacking is not supported")
                }
            }
            is PySetLiteralExpression -> report(expr, "sets are not supported")
            is PySetCompExpression -> report(expr, "eel has no sets — set comprehension is not supported")
            is PyGeneratorExpression -> report(expr, "generator expressions are not supported yet")
            is PyListCompExpression -> analyzeComprehension(expr, scope) { inner ->
                analyzeExpr(expr.resultExpression, inner)
            }
            is PyDictCompExpression -> analyzeComprehension(expr, scope) { inner ->
                val entry = expr.resultExpression as? PyKeyValueExpression
                if (entry != null) {
                    analyzeExpr(entry.key, inner)
                    analyzeExpr(entry.value, inner)
                } else {
                    analyzeExpr(expr.resultExpression, inner)
                }
            }
            is PyBinaryExpression -> analyzeBinary(expr, scope)
            is PyPrefixExpression -> analyzePrefix(expr, scope)
            is PyCallExpression -> analyzeCall(expr, scope)
            is PySubscriptionExpression -> {
                val index = expr.indexExpression
                when (index) {
                    is PySliceItem -> analyzeSlice(index, scope)
                    is PyStarExpression -> report(index, "starred expressions are not supported")
                    else -> analyzeExpr(index, scope)
                }
                expr.operand?.let { analyzeExpr(it, scope) }
            }
            is PyConditionalExpression -> {
                analyzeExpr(expr.condition, scope)
                analyzeExpr(expr.truePart, scope)
                analyzeExpr(expr.falsePart, scope)
            }
            is PyLambdaExpression -> analyzeLambda(expr, scope)
            is PyAssignmentExpression -> report(expr, "walrus operator := is not supported")
            is PyYieldExpression -> report(
                expr,
                if (expr.text.trimStart().startsWith("yield from")) "yieldfrom is not supported"
                else "yield is not supported",
            )
            is PyStarExpression -> report(expr, "starred expressions are not supported")
            is PyDoubleStarExpression -> report(expr, "dict unpacking is not supported")
            is PySliceItem -> analyzeSlice(expr, scope)
            is PyParenthesizedExpression -> analyzeExpr(expr.containedExpression, scope)
        }
    }

    private fun analyzeSlice(index: PySliceItem, scope: Scope) {
        index.lowerBound?.let { analyzeExpr(it, scope) }
        index.upperBound?.let { analyzeExpr(it, scope) }
        index.stride?.let { analyzeExpr(it, scope) }
    }

    private fun checkStringLiteral(expr: PyStringLiteralExpression, scope: Scope) {
        val elements = expr.stringElements
        if (elements.any { it.isTemplate || it.prefix.contains('t', ignoreCase = true) }) {
            report(expr, "unsupported expression TemplateStr")
        } else if (elements.any { it.isBytes }) {
            report(expr, "bytes literals are not supported")
        }
        for (element in elements) {
            if (element !is PyFormattedStringElement) continue
            for (fragment in element.fragments) {
                when {
                    fragment.typeConversion != null ->
                        report(fragment, "f-string conversions are not supported")
                    fragment.formatPart != null ->
                        report(fragment, "f-string formatting is not supported")
                }
                analyzeExpr(fragment.expression, scope)
            }
        }
    }

    private fun analyzeReference(expr: PyReferenceExpression, scope: Scope) {
        if (!expr.isQualified) {
            analyzeNameReference(expr.name, expr, scope)
            return
        }
        val qualifier = unwrap(expr.qualifier)
        val attribute = expr.referencedName ?: expr.name ?: return
        if (qualifier is PyReferenceExpression && !qualifier.isQualified &&
            qualifier.name?.firstOrNull()?.isUpperCase() == true
        ) {
            val module = qualifier.name!!
            validateModule(module, expr)
            validateFunctionAttr(attribute, expr)
            report(expr, "module function $module.$attribute is not a value — use an explicit arity: /N")
        } else if (qualifier is PyReferenceExpression && qualifier.name in EelNames.RESERVED_BINDINGS) {
            report(expr, "name '${qualifier.name}' is reserved by the compiler")
        } else {
            report(expr, ATTR_ACCESS)
        }
    }

    private fun isCellResultName(name: String): Boolean =
        isNotebook && (name == "_" || name == "__" || CELL_RESULT_NAME.matches(name))

    private fun analyzeNameReference(name: String?, target: PsiElement, scope: Scope) {
        if (name == null) return
        when {
            isCellResultName(name) -> return
            name == "Timeout" -> {
                report(target, TIMEOUT_ONLY)
                return
            }
            name in EelNames.RESERVED_BINDINGS -> {
                report(target, "name '$name' is reserved by the compiler")
                return
            }
            name == "_" -> {
                report(target, "wildcard '_' cannot be read as a variable")
                return
            }
            name[0].isUpperCase() -> return
        }
        if (lookupVar(scope, name, target) != null) return
        when {
            name in moduleArities -> report(target, "function '$name' is not a value — use $name/N")
            name in imports -> report(target, "imported function '$name' is not a value — use $name/N")
            name in EelNames.BUILTINS ->
                report(target, "builtin '$name' is not a value — wrap it in a lambda")
            else -> report(target, "name '$name' is not defined")
        }
    }

    private fun analyzePrefix(expr: PyPrefixExpression, scope: Scope) {
        val text = expr.psiOperator?.text
        when (text) {
            "-", "not" -> analyzeExpr(expr.operand, scope)
            "+" -> {
                report(expr.psiOperator ?: expr, "operator UAdd is not supported")
                analyzeExpr(expr.operand, scope)
            }
            "~" -> {
                report(expr.psiOperator ?: expr, "operator Invert is not supported")
                analyzeExpr(expr.operand, scope)
            }
            "await" -> {
                report(expr, "await is not supported")
                analyzeExpr(expr.operand, scope)
            }
            else -> analyzeExpr(expr.operand, scope)
        }
    }

    private fun analyzeBinary(expr: PyBinaryExpression, scope: Scope) {
        val text = expr.operatorTokensText
        val op = text.replace(" ", "")
        val left = expr.leftExpression
        val right = expr.rightExpression
        if (op in COMPARISON_OPERATORS) {
            if (op == "is" || op == "isnot") {
                report(expr.psiOperator ?: expr, "identity comparisons (is/is not) are not supported")
            } else if (unwrap(left) is PyBinaryExpression &&
                (unwrap(left) as PyBinaryExpression).operatorTokensText.replace(" ", "") in COMPARISON_OPERATORS
            ) {
                report(expr, "comparison chains are not supported yet")
            }
            analyzeExpr(left, scope)
            analyzeExpr(right, scope)
            return
        }
        if (op == "and" || op == "or") {
            analyzeExpr(left, scope)
            analyzeExpr(right, scope)
            return
        }
        if (op == "/" && analyzeFunctionReference(expr, scope)) return
        if (op in BINARY_OPERATORS) {
            analyzeExpr(left, scope)
            analyzeExpr(right, scope)
            return
        }
        report(expr.psiOperator ?: expr, "operator ${operatorName(text)} is not supported")
        analyzeExpr(left, scope)
        analyzeExpr(right, scope)
    }

    private fun analyzeFunctionReference(expr: PyBinaryExpression, scope: Scope): Boolean {
        val right = unwrap(expr.rightExpression) as? PyNumericLiteralExpression ?: return false
        if (!right.isIntegerLiteral || isComplex(right)) return false
        val value = right.bigIntegerValue ?: return false
        if (value.signum() < 0) return false
        val left = unwrap(expr.leftExpression) ?: return false
        if (left is PyReferenceExpression && left.isQualified) {
            val qualifier = unwrap(left.qualifier)
            if (qualifier is PyReferenceExpression && !qualifier.isQualified &&
                qualifier.name?.firstOrNull()?.isUpperCase() == true
            ) {
                val module = qualifier.name!!
                val attribute = left.referencedName ?: left.name ?: return true
                validateModule(module, left)
                validateFunctionAttr(attribute, left)
                return true
            }
            return false
        }
        val name = when (left) {
            is PyReferenceExpression -> if (!left.isQualified) left.name else null
            is PyTargetExpression -> if (!left.isQualified) left.name else null
            else -> null
        } ?: return false
        if (name.isEmpty() || name[0].isUpperCase()) return false
        if (name == "Timeout") {
            report(left, TIMEOUT_ONLY)
            return true
        }
        if (name in EelNames.RESERVED_BINDINGS) {
            report(left, "name '$name' is reserved by the compiler")
            return true
        }
        if (isCellResultName(name)) return false
        if (name == "_") {
            report(left, "wildcard '_' cannot be read as a variable")
            return true
        }
        val arity = if (value.bitLength() < 31) value.toInt() else -1
        val status = lookupVar(scope, name, left)
        if (status != null) {
            val nested = lookupFunArity(scope, name)
            if (nested != null) {
                if (arity == nested) return true
                report(expr, "function $name/$arity is not defined (nested $name/$nested)")
                return true
            }
            return false
        }
        val arities = moduleArities[name]
        if (arities != null) {
            if (arity !in arities) {
                report(expr, "function $name/$arity is not defined (have: ${listing(name, arities)})")
            }
            return true
        }
        if (name in imports) return true
        if (name in EelNames.BUILTINS) {
            report(left, "builtin '$name' is not a value — wrap it in a lambda")
            return true
        }
        report(expr, "function $name/$arity is not defined")
        return true
    }

    private fun analyzeCall(call: PyCallExpression, scope: Scope) {
        val arguments = call.arguments
        for (argument in arguments) {
            when (argument) {
                is PyKeywordArgument -> report(argument, "named arguments are not supported")
                is PyStarArgument -> report(
                    argument,
                    if (argument.isKeyword) "named arguments are not supported"
                    else "starred arguments are not supported",
                )
            }
        }
        val callee = unwrap(call.callee)
        if (callee is PyReferenceExpression) {
            if (!callee.isQualified) {
                analyzeBareCall(callee.name ?: return, callee, arguments.size, scope)
            } else {
                val qualifier = unwrap(callee.qualifier)
                val attribute = callee.referencedName ?: callee.name ?: return
                if (qualifier is PyReferenceExpression && !qualifier.isQualified &&
                    qualifier.name?.firstOrNull()?.isUpperCase() == true
                ) {
                    validateModule(qualifier.name!!, callee)
                    validateFunctionAttr(attribute, callee)
                } else {
                    if (!isKnownMethod(attribute, arguments.size)) {
                        report(callee, "method $attribute/${arguments.size} is not supported (standard library only)")
                        return
                    }
                    analyzeExpr(qualifier, scope)
                }
            }
        } else {
            report(call, CALL_FORM)
        }
        for (argument in arguments) {
            when (argument) {
                is PyKeywordArgument -> argument.valueExpression?.let { analyzeExpr(it, scope) }
                is PyStarArgument -> argument.expression?.let { analyzeExpr(it, scope) }
                else -> analyzeExpr(argument, scope)
            }
        }
    }

    private fun analyzeBareCall(name: String, target: PsiElement, arity: Int, scope: Scope) {
        if (isCellResultName(name)) return
        when {
            name == "receive" -> {
                if (arity > 0) report(target, "receive takes no arguments (use `case Timeout(ms):` for a timeout)")
                else report(target, "receive is only allowed as `match receive():`")
            }
            name == "Timeout" -> report(target, TIMEOUT_ONLY)
            name in EelNames.RESERVED_BINDINGS ->
                report(target, "name '$name' is reserved by the compiler")
            name[0].isUpperCase() ->
                report(target, "capitalized names are atoms — they take no arguments")
            name == "_" -> report(target, "wildcard '_' cannot be called")
            else -> {
                if (lookupVar(scope, name, target) != null) return
                val arities = moduleArities[name]
                when {
                    arities != null -> if (arity !in arities) {
                        report(target, "function $name/$arity is not defined (have: ${listing(name, arities)})")
                    }
                    name in imports -> Unit
                    name in EelNames.BUILTINS -> checkBuiltinArity(name, arity, target)
                    else -> report(target, "name '$name' is not defined (function $name/$arity)")
                }
            }
        }
    }

    private fun analyzeLambda(lambda: PyLambdaExpression, scope: Scope) {
        val parameters = validateParameters(lambda.parameterList, lambda, null)
        val child = Scope(scope)
        for (name in parameters) if (name != "_") child.bound.add(name)
        analyzeExpr(lambda.body, child)
    }

    private fun analyzeComprehension(
        comprehension: PyComprehensionElement,
        outer: Scope,
        analyzeResult: (Scope) -> Unit,
    ) {
        val scope = Scope(outer)
        for (component in comprehension.components) {
            when (component) {
                is PyComprehensionForComponent -> {
                    if (component.isAsync) report(comprehension, "async generator is not supported")
                    analyzeExpr(component.getIteratedList<PyExpression>(), scope)
                    bindComprehensionTarget(component.getIteratorVariable<PyExpression>(), scope, comprehension)
                }
                is PyComprehensionIfComponent -> analyzeExpr(component.getTest<PyExpression>(), scope)
            }
        }
        analyzeResult(scope)
    }

    private fun bindComprehensionTarget(target: PyExpression?, scope: Scope, owner: PsiElement) {
        val names = mutableListOf<Pair<String, PsiElement>>()
        collectComprehensionTarget(target, names, owner)
        for ((name, element) in names) {
            if (name == "_") continue
            when (variableExists(scope, name)) {
                "bound" -> report(element, "comprehension target '$name' is already bound")
                "maybe" -> report(element, "unsafe variable '$name'")
            }
        }
        for ((name, _) in names) if (name != "_") scope.bound.add(name)
    }

    private fun collectComprehensionTarget(
        target: PyExpression?,
        names: MutableList<Pair<String, PsiElement>>,
        owner: PsiElement,
    ) {
        val expr = unwrap(target) ?: return
        when (expr) {
            is PyTargetExpression -> collectComprehensionName(expr.name, expr, names)
            is PyReferenceExpression -> {
                if (expr.isQualified) report(expr, "unsupported comprehension target")
                else collectComprehensionName(expr.name, expr, names)
            }
            is PyTupleExpression -> for (element in expr.elements) {
                if (element is PyStarExpression) report(element, "* is not allowed in a tuple pattern")
                else collectComprehensionTarget(element, names, owner)
            }
            is PyListLiteralExpression -> {
                val elements = expr.elements
                val stars = elements.filterIsInstance<PyStarExpression>()
                if (stars.isNotEmpty() && (stars.size != 1 || elements.lastOrNull() !is PyStarExpression)) {
                    report(expr, "only one star, and at the end of the pattern")
                }
                for (element in elements) {
                    if (element is PyStarExpression) {
                        val operand = unwrap(element.expression)
                        val targetElement = operand as? PyTargetExpression ?: operand as? PyReferenceExpression
                        val name = targetElement?.let {
                            if (it is PyReferenceExpression && it.isQualified) null else it.name
                        }
                        when {
                            name == null -> report(element, "star is only allowed for a lowercase name")
                            name == "_" -> Unit
                            name == "Timeout" -> report(element, TIMEOUT_ONLY)
                            name[0].isUpperCase() -> report(element, "star is only allowed for a lowercase name")
                            else -> collectComprehensionName(name, targetElement, names)
                        }
                    } else {
                        collectComprehensionTarget(element, names, owner)
                    }
                }
            }
            is PyNumericLiteralExpression, is PyBoolLiteralExpression,
            is PyNoneLiteralExpression, is PyStringLiteralExpression -> checkPatternLiteralConstant(expr, expr)
            is PyEllipsisLiteralExpression -> report(expr, "unsupported literal")
            is PyPrefixExpression -> {
                val text = expr.psiOperator?.text
                val operand = unwrap(expr.operand)
                if (!((text == "-" || text == "+") && operand is PyNumericLiteralExpression && !isComplex(operand))) {
                    report(expr, "unsupported comprehension target")
                }
            }
            else -> report(expr, "unsupported comprehension target")
        }
    }

    private fun collectComprehensionName(
        name: String?,
        target: PsiElement,
        names: MutableList<Pair<String, PsiElement>>,
    ) {
        if (name == null) return
        if (name == "Timeout") {
            report(target, TIMEOUT_ONLY)
            return
        }
        if (name == "_" || (name.isNotEmpty() && name[0].isUpperCase())) return
        checkBindingName(name, target)
        names += name to target
    }

    // ---- guards ----------------------------------------------------------------------------

    private fun analyzeGuard(expression: PyExpression?, scope: Scope, valuePos: Boolean = false) {
        val expr = unwrap(expression) ?: return
        when (expr) {
            is PyStringLiteralExpression -> {
                val elements = expr.stringElements
                when {
                    elements.any { it.isTemplate || it.isFormatted } -> report(expr, GUARD_CANNOT_COMPUTE)
                    elements.any { it.isBytes } -> report(expr, "bytes literals are not supported")
                }
            }
            is PyNumericLiteralExpression -> if (isComplex(expr)) report(expr, "complex literals are not supported")
            is PyBoolLiteralExpression, is PyNoneLiteralExpression -> Unit
            is PyEllipsisLiteralExpression -> report(expr, "unsupported literal")
            is PyReferenceExpression -> {
                if (expr.isQualified) report(expr, GUARD_CANNOT_COMPUTE)
                else analyzeGuardName(expr.name, expr, scope)
            }
            is PyTargetExpression -> analyzeGuardName(expr.name, expr, scope)
            is PyTupleExpression -> for (element in expr.elements) {
                if (element is PyStarExpression) report(element, GUARD_CANNOT_COMPUTE)
                else analyzeGuard(element, scope, valuePos = true)
            }
            is PyListLiteralExpression -> for (element in expr.elements) {
                if (element is PyStarExpression) report(element, GUARD_CANNOT_COMPUTE)
                else analyzeGuard(element, scope, valuePos = true)
            }
            is PyDictLiteralExpression -> for (child in expr.children) {
                when (child) {
                    is PyKeyValueExpression -> {
                        analyzeGuard(child.key, scope, valuePos = true)
                        analyzeGuard(child.value, scope, valuePos = true)
                    }
                    is PyDoubleStarExpression -> report(child, GUARD_CANNOT_COMPUTE)
                }
            }
            is PyPrefixExpression -> {
                val text = expr.psiOperator?.text
                if (text == "-") analyzeGuard(expr.operand, scope, valuePos = true)
                else if (text == "not") analyzeGuard(expr.operand, scope, valuePos = false)
                else report(expr, GUARD_CANNOT_COMPUTE)
            }
            is PyBinaryExpression -> analyzeGuardBinary(expr, scope, valuePos)
            is PyParenthesizedExpression -> analyzeGuard(expr.containedExpression, scope, valuePos)
            else -> report(expr, GUARD_CANNOT_COMPUTE)
        }
    }

    private fun analyzeGuardName(name: String?, target: PsiElement, scope: Scope) {
        if (name == null) return
        when {
            isCellResultName(name) -> return
            name == "Timeout" -> {
                report(target, TIMEOUT_ONLY)
                return
            }
            name in EelNames.RESERVED_BINDINGS -> {
                report(target, "name '$name' is reserved by the compiler")
                return
            }
            name == "_" -> {
                report(target, "wildcard '_' cannot be read as a variable")
                return
            }
            name[0].isUpperCase() -> return
        }
        if (lookupVar(scope, name, target) == null) report(target, "name '$name' is not defined")
    }

    private fun analyzeGuardBinary(expr: PyBinaryExpression, scope: Scope, valuePos: Boolean) {
        val text = expr.operatorTokensText
        val op = text.replace(" ", "")
        if (op in COMPARISON_OPERATORS) {
            val chain = (unwrap(expr.leftExpression) as? PyBinaryExpression)
                ?.operatorTokensText?.replace(" ", "") in COMPARISON_OPERATORS
            if (op == "is" || op == "isnot" || op == "in" || op == "notin" || chain) {
                report(expr, GUARD_CANNOT_COMPUTE)
                return
            }
            analyzeGuard(expr.leftExpression, scope, valuePos = true)
            analyzeGuard(expr.rightExpression, scope, valuePos = true)
            return
        }
        when (op) {
            "and", "or" -> {
                if (valuePos) {
                    report(expr, GUARD_CANNOT_COMPUTE)
                } else {
                    analyzeGuard(expr.leftExpression, scope, false)
                    analyzeGuard(expr.rightExpression, scope, false)
                }
            }
            "+", "-", "*", "/" -> {
                analyzeGuard(expr.leftExpression, scope, valuePos = true)
                analyzeGuard(expr.rightExpression, scope, valuePos = true)
            }
            "%" -> report(expr, "`%` is not allowed in a guard — move the computation into the branch body")
            "//" -> report(expr, "`//` is not allowed in a guard — move the computation into the branch body")
            "**" -> report(expr, "`**` is not allowed in a guard — move the computation into the branch body")
            else -> report(expr, GUARD_CANNOT_COMPUTE)
        }
    }

    // ---- scope -----------------------------------------------------------------------------

    private fun checkBindingName(name: String, target: PsiElement) {
        when {
            name in EelNames.RESERVED_BINDINGS ->
                report(target, "name '$name' is reserved by the compiler")
            name in localImports ->
                report(target, "name '$name' is an imported function and cannot be used as a variable")
        }
    }

    private fun bindPatternName(name: String, scope: Scope, target: PsiElement): Boolean {
        if (name == "_") return false
        checkBindingName(name, target)
        if (name in scope.bound) return false
        if (name in scope.maybe) {
            report(target, "unsafe variable '$name'")
            scope.maybe.remove(name)
            scope.bound.add(name)
            scope.localBoundNames.add(name)
            return false
        }
        var outer = scope.parent
        while (outer != null) {
            if (name in outer.bound) return false
            if (name in outer.maybe) {
                report(target, "unsafe variable '$name'")
                scope.bound.add(name)
                scope.localBoundNames.add(name)
                return true
            }
            outer = outer.parent
        }
        scope.bound.add(name)
            scope.localBoundNames.add(name)
        return true
    }

    private fun lookupVar(scope: Scope, name: String, target: PsiElement): String? {
        if (name in scope.bound) {
            rejectDecoratedLocalRecursion(scope, name, target)
            return "local"
        }
        if (name in scope.maybe) {
            report(target, "unsafe variable '$name'")
            return "local"
        }
        var outer = scope.parent
        while (outer != null) {
            if (name in outer.bound) {
                rejectDecoratedLocalRecursion(outer, name, target)
                return "captured"
            }
            if (name in outer.maybe) {
                report(target, "unsafe variable '$name'")
                return "captured"
            }
            outer = outer.parent
        }
        return null
    }

    private fun rejectDecoratedLocalRecursion(scope: Scope, name: String, target: PsiElement) {
        if (scope.decoratedOwnName != name) return
        report(
            target,
            if (scope.ownDefIsCellLevel) {
                "a decorated function cannot be recursive in a cell — recursion would " +
                    "bypass its decorators; move it to a module"
            } else {
                "decorated local function cannot be recursive — recursion would bypass its decorators"
            },
        )
    }

    private fun variableExists(scope: Scope, name: String): String? {
        if (name in scope.bound) return "bound"
        if (name in scope.maybe) return "maybe"
        var outer = scope.parent
        while (outer != null) {
            if (name in outer.bound) return "bound"
            if (name in outer.maybe) return "maybe"
            outer = outer.parent
        }
        return null
    }

    private fun lookupFunArity(scope: Scope, name: String): Int? {
        scope.funArities[name]?.let { return it }
        if (name in scope.bound || name in scope.maybe) return null
        var outer = scope.parent
        while (outer != null) {
            outer.funArities[name]?.let { return it }
            if (name in outer.bound || name in outer.maybe) return null
            outer = outer.parent
        }
        return null
    }

    private fun mergePaths(scope: Scope, paths: List<Scope>) {
        if (paths.isEmpty()) return
        val common = paths[0].bound.toMutableSet()
        val names = mutableSetOf<String>()
        for (path in paths) {
            common.retainAll(path.bound)
            names += path.bound
            names += path.maybe
        }
        scope.bound.clear()
        scope.bound.addAll(common)
        scope.maybe.clear()
        scope.maybe.addAll(names - common)
        val newArities = mutableMapOf<String, Int>()
        for (name in common) {
            val arities = paths.map { it.funArities[name] }.toSet()
            if (arities.size == 1) {
                val arity = arities.first()
                if (arity != null) newArities[name] = arity
            }
        }
        scope.funArities.clear()
        scope.funArities.putAll(newArities)
        for (path in paths) scope.localBoundNames.addAll(path.localBoundNames)
    }

    // ---- small helpers ---------------------------------------------------------------------

    private fun validateModule(name: String, target: PsiElement) {
        EelNames.moduleNameError(name)?.let { report(target, it) }
    }

    private fun validateFunctionAttr(attribute: String, target: PsiElement) {
        when {
            attribute.isEmpty() -> report(target, "function name is empty")
            attribute == "_" -> report(target, "function name '_' is reserved")
            attribute[0].isUpperCase() ->
                report(target, "capitalized names are atoms — a function name is lowercase")
            attribute in EelNames.RESERVED_NAMES ->
                report(target, "name '$attribute' is reserved by the compiler")
        }
    }

    private fun checkBuiltinArity(name: String, arity: Int, target: PsiElement) {
        val message = when (name) {
            "print" -> if (arity != 1) "print takes exactly one argument, got $arity" else null
            "repr" -> if (arity != 1) "repr takes one argument, got $arity" else null
            "bool" -> if (arity != 1) "bool takes one argument, got $arity" else null
            "enumerate" -> if (arity !in 1..2) "enumerate takes one or two arguments, got $arity" else null
            "len" -> if (arity != 1) "len takes one argument, got $arity" else null
            "send" -> if (arity != 2) "send takes a pid and a message, got $arity arguments" else null
            "self" -> if (arity != 0) "self takes no arguments, got $arity" else null
            "spawn" -> if (arity != 1) "spawn takes one function, got $arity arguments" else null
            "spawn_link" -> if (arity != 1) "spawn_link takes one function, got $arity arguments" else null
            "spawn_monitor" -> if (arity != 1) "spawn_monitor takes one function, got $arity arguments" else null
            "whereis" -> if (arity != 1) "whereis takes one name, got $arity arguments" else null
            "exit" -> if (arity != 1) "exit takes one reason, got $arity arguments" else null
            "sleep" -> if (arity != 1) "sleep takes one number of milliseconds, got $arity arguments" else null
            "app" -> if (arity != 1) "app takes one application name, got $arity arguments" else null
            "apps" -> if (arity != 0) "apps takes no arguments, got $arity" else null
            "range" -> if (arity !in 1..3) "range takes one to three arguments, got $arity" else null
            "map" -> if (arity != 2) "map takes exactly two arguments, got $arity" else null
            "reduce" -> if (arity !in 2..3) "reduce takes two or three arguments, got $arity" else null
            else -> null
        }
        if (message != null) report(target, message)
    }

    private fun isKnownMethod(name: String, arity: Int): Boolean = (name to arity) in EEL_METHODS

    private fun isComplex(expr: PyNumericLiteralExpression): Boolean =
        expr.text.trim().endsWith("j", ignoreCase = true)

    private fun unwrap(expression: PyExpression?): PyExpression? {
        var expr = expression
        while (expr is PyParenthesizedExpression) expr = expr.containedExpression
        return expr
    }

    private fun isLastOfCell(statement: PyStatement): Boolean {
        var sibling: PsiElement? = statement.nextSibling
        while (sibling != null) {
            when {
                sibling is PyStatement -> return false
                sibling is com.intellij.psi.templateLanguages.OuterLanguageElement -> return true
                else -> sibling = sibling.nextSibling
            }
        }
        return true
    }

    private fun listing(name: String, arities: Set<Int>): String =
        arities.sorted().joinToString { "$name/$it" }

    private fun operatorName(text: String): String = when (text) {
        "&" -> "BitAnd"
        "|" -> "BitOr"
        "^" -> "BitXor"
        "<<" -> "LShift"
        ">>" -> "RShift"
        "@" -> "MatMult"
        "~" -> "Invert"
        "+" -> "UAdd"
        else -> text
    }

    private companion object {
        val COMPARISON_OPERATORS = setOf("==", "!=", "<", "<=", ">", ">=", "in", "notin", "is", "isnot")
        val BINARY_OPERATORS = setOf("+", "-", "*", "/", "//", "%", "**", "|")

    }
}
