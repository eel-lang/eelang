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

    /** The functions the compiler provides: `BUILTINS` in `eel/emit.py`, callable by name only. */
    val BUILTIN_FUNCTIONS = setOf("print", "zip", "enumerate", "range", "len", "send", "self", "spawn")

    /** Defined by the runtime and resolved by name like any other, so nothing in a file points at them. */
    val BUILTINS = BUILTIN_FUNCTIONS + RECEIVE

    /** The names the compiler mints for itself: `RESERVED_NAMES` in `eel/emit.py`. */
    val RESERVED = setOf("receive", TIMEOUT, "eel_rt", MATCH_MARKER, ATOM_KEY_MARKER)

    /** The type patterns: `case int():` checks the type and binds nothing. */
    val TYPE_CHECKERS = listOf("int", "float", "bool", "str", "list", "tuple", "dict")

    /** `Ok`, `MyError`: a capitalized name is an atom literal. */
    fun isAtom(name: String?): Boolean =
        name != null && name[0].isUpperCase() && name != TIMEOUT && name !in PYTHON_CONSTANTS
}
