package eel.ide

/**
 * What eel reserves and provides, mirroring the compiler (eel/frontend.py, eel/checks.py).
 */
internal object EelNames {
    /** The three atoms Python spells the same way; the Python plugin already knows them. */
    private val PYTHON_CONSTANTS = setOf("True", "False", "None")

    /** `Timeout(ms)` is the timeout clause of `match receive():` — the one capitalized name that is not an atom. */
    const val TIMEOUT = "Timeout"

    const val RECEIVE = "receive"

    /** The marker the compiler rewrites a dictionary pattern into. */
    const val MATCH_MARKER = "__eel_match__"

    /** The marker the compiler rewrites an atom key of a case mapping into. */
    const val ATOM_KEY_MARKER = "__eel_key__"

    /** The functions the compiler provides: `BUILTINS` in `eel/frontend.py`, callable by name only. */
    val BUILTIN_FUNCTIONS = setOf(
        "print", "repr", "zip", "enumerate", "range", "len", "map", "reduce",
        "send", "self", "spawn", "spawn_link", "spawn_monitor", "whereis", "exit",
        "sleep", "app", "apps",
    )

    /** Defined by the runtime and resolved by name like any other, so nothing in a file points at them. */
    val BUILTINS = BUILTIN_FUNCTIONS + RECEIVE

    /** The names the compiler reserves in every role: `RESERVED_NAMES` in `eel/frontend.py`. */
    val RESERVED_NAMES = setOf(
        RECEIVE, TIMEOUT, "eel_rt", "eel_on_load", MATCH_MARKER, ATOM_KEY_MARKER,
    )

    /** The names that cannot be a variable, parameter, import alias or function. */
    val RESERVED_BINDINGS = setOf(RECEIVE, "eel_rt", MATCH_MARKER, ATOM_KEY_MARKER)

    /** Module atoms the language reserves: `RESERVED_MODULE_ATOMS` in the compiler. */
    private val RESERVED_MODULE_ATOMS = setOf("eel_rt", RECEIVE, "timeout")

    /** The type patterns: `case int():` checks the type and binds nothing. */
    val TYPE_CHECKERS = listOf("int", "float", "bool", "str", "list", "tuple", "dict")

    /** Error-kind atoms accepted by `except Kind:` — `ERROR_KINDS` in `eel/frontend.py`. */
    val ERROR_KINDS = setOf(
        "badarg", "badarith", "badmatch", "function_clause", "undef", "badfun",
        "badmap", "badkey", "badrecord", "badbool", "system_limit", "noproc",
        "timeout", "case_clause", "if_clause", "try_clause",
        "bad_argument", "bad_receiver", "bad_compare", "bad_generator", "bad_index",
        "not_found", "application_error", "link_server_down", "link_server_timeout",
        "link_server_start_failed",
    )

    /** `Ok`, `MyError`: a capitalized name is an atom literal. */
    fun isAtom(name: String?): Boolean =
        name != null && name[0].isUpperCase() && name != TIMEOUT && name !in PYTHON_CONSTANTS

    /** `MyError` -> `my_error`, `HTTPServer` -> `http_server`: the compiler's `snake_case`. */
    fun snakeCase(name: String): String {
        val first = name.replace(Regex("(.)([A-Z][a-z]+)"), "\$1_\$2")
        val second = first.replace(Regex("([a-z0-9])([A-Z])"), "\$1_\$2")
        return second.replace(Regex("_+"), "_").lowercase()
    }

    /** The compiler's error-kind resolution, accepting camel-case aliases; null when unknown. */
    fun resolveErrorKind(name: String): String? {
        val kind = snakeCase(name)
        if (kind in ERROR_KINDS) return kind
        val flat = kind.replace("_", "")
        val matches = ERROR_KINDS.filter { it.replace("_", "") == flat }
        return if (matches.size == 1) matches[0] else null
    }

    /** `http_server` -> `HttpServer`; the suggestion the compiler puts in its module-name error. */
    fun canonicalSuggestion(name: String): String {
        val parts = snakeCase(name).split("_").filter { it.isNotEmpty() }
        val joined = parts.joinToString("") { it[0].uppercase() + it.substring(1) }
        return joined.ifEmpty { name }
    }

    private val SNAKE_PART = Regex("^[a-z][a-z0-9]*$")
    private val CAP_WORD = Regex("[A-Z][a-z0-9]*")
    private val CANONICAL = Regex("^(?:${CAP_WORD.pattern})+$")

    fun isCanonicalModule(name: String): Boolean {
        if (!CANONICAL.matches(name)) return false
        val parts = snakeCase(name).split("_").filter { it.isNotEmpty() }
        return parts.joinToString("") { it[0].uppercase() + it.substring(1) } == name
    }

    /** The compiler's `validate_module_name` message, or null when the name is fine. */
    fun moduleNameError(name: String): String? {
        if (name in RESERVED_MODULE_ATOMS || name in RESERVED_NAMES) {
            return "module name '$name' is reserved"
        }
        if (isCanonicalModule(name)) {
            val atom = snakeCase(name)
            if (atom in RESERVED_MODULE_ATOMS) return "module name '$name' is reserved"
            return null
        }
        return "invalid module name '$name' — a module name is CapWords like '${canonicalSuggestion(name)}'"
    }
}
