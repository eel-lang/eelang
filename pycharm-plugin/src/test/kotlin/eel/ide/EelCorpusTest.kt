package eel.ide

import com.intellij.testFramework.fixtures.BasePlatformTestCase
import java.io.File

/**
 * The programs the eel suite compiles and runs (a differential oracle against CPython) are valid
 * eel: the annotator must have nothing to say about them. This is the false-positive guard — a
 * rule that is stricter than the compiler shows up here first.
 */
class EelCorpusTest : BasePlatformTestCase() {
    fun test_the_differential_corpus_has_no_errors() {
        val directory = System.getProperty("eel.tests.dir")?.let { File(it, "differential_programs") } ?: File("../tests/differential_programs")
        val programs = directory.listFiles { file -> file.extension == "eel" }?.sortedBy { it.name }.orEmpty()
        assertTrue("no eel programs found in ${directory.absolutePath}", programs.size >= 10)
        for (program in programs) {
            val file = myFixture.configureByText(EelFileType, program.readText())
            assertEquals("${program.name}: ${annotatorMessages(file)}", emptyList<String>(), annotatorMessages(file))
        }
    }
}
