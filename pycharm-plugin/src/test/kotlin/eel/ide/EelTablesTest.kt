package eel.ide

import com.google.gson.JsonParser
import java.io.File

class EelTablesTest : junit.framework.TestCase() {
    fun test_tables_match() {
        val file = File(System.getProperty("eel.conformance.dir")!!, "tables.json")
        val json = JsonParser.parseString(file.readText(Charsets.UTF_8)).asJsonObject

        val builtins = json.getAsJsonArray("BUILTINS").map { it.asString }.toSet()
        assertEquals("BUILTINS", EelNames.BUILTIN_FUNCTIONS, builtins)

        assertEquals(
            "RESERVED_NAMES", EelNames.RESERVED_NAMES,
            json.getAsJsonArray("RESERVED_NAMES").map { it.asString }.toSet(),
        )
        assertEquals(
            "RESERVED_BINDINGS", EelNames.RESERVED_BINDINGS,
            json.getAsJsonArray("RESERVED_BINDINGS").map { it.asString }.toSet(),
        )
        assertEquals(
            "ERROR_KINDS", EelNames.ERROR_KINDS,
            json.getAsJsonArray("ERROR_KINDS").map { it.asString }.toSet(),
        )
        assertEquals(
            "TYPE_CHECKERS", EelNames.TYPE_CHECKERS,
            json.getAsJsonArray("TYPE_CHECKERS").map { it.asString },
        )
        assertEquals(
            "RESERVED_MODULE_ATOMS", EelNames.RESERVED_MODULE_ATOMS,
            json.getAsJsonArray("RESERVED_MODULE_ATOMS").map { it.asString }.toSet(),
        )
        assertEquals(
            "METHODS",
            EEL_METHODS,
            json.getAsJsonArray("METHODS").map { it.asJsonArray[0].asString to it.asJsonArray[1].asInt }.toSet(),
        )
    }
}
