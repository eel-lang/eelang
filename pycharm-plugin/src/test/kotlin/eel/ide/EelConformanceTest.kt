package eel.ide

import com.google.gson.JsonArray
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.intellij.psi.PsiManager
import com.intellij.psi.templateLanguages.OuterLanguageElement
import com.intellij.testFramework.fixtures.BasePlatformTestCase
import com.jetbrains.python.psi.PyFile
import com.jetbrains.python.psi.PyStatement
import java.io.File

class EelConformanceTest : BasePlatformTestCase() {
    private var caseCounter = 0

    fun test_conformance_cases() {
        val dir = File(System.getProperty("eel.conformance.dir") ?: error("eel.conformance.dir not set"))
        val files = dir.listFiles { f -> f.isFile && f.extension == "json" && f.name != "tables.json" }
            .orEmpty().sortedBy { it.name }
        assertTrue("no conformance json files in $dir", files.isNotEmpty())

        for (file in files) {
            val array = JsonParser.parseString(file.readText(Charsets.UTF_8)).asJsonArray
            for (element in array) {
                val obj = element.asJsonObject
                val name = obj.get("name").asString
                val source = obj.get("source").asString
                val context = obj.get("context").asString
                val expected = obj.get("expected").asString
                val regexStr = if (obj.has("message_regex") && !obj.get("message_regex").isJsonNull) {
                    obj.get("message_regex").asString
                } else null

                val diags: List<String> = if (context == "module") {
                    val pyFile = myFixture.configureByText(EelFileType, source)
                    annotatorMessages(pyFile)
                } else {
                    val cells = JsonArray()
                    val nbCells = if (obj.has("notebook_cells") && !obj.get("notebook_cells").isJsonNull) {
                        obj.getAsJsonArray("notebook_cells")
                    } else null
                    val allSources = mutableListOf<String>()
                    if (nbCells != null) {
                        for (nbCell in nbCells) allSources.add(nbCell.asString)
                    }
                    allSources.add(source)
                    for ((index, code) in allSources.withIndex()) {
                        val cellObj = JsonObject()
                        cellObj.addProperty("cell_type", "code")
                        cellObj.addProperty("id", "c$index")
                        cellObj.add("metadata", JsonObject())
                        cellObj.add("outputs", JsonArray())
                        val srcArr = JsonArray()
                        srcArr.add(code)
                        cellObj.add("source", srcArr)
                        cells.add(cellObj)
                    }
                    val root = JsonObject()
                    root.add("cells", cells)
                    val meta = JsonObject()
                    val kernelspec = JsonObject()
                    kernelspec.addProperty("display_name", "eel")
                    kernelspec.addProperty("language", "python")
                    kernelspec.addProperty("name", "eel")
                    meta.add("kernelspec", kernelspec)
                    root.add("metadata", meta)
                    root.addProperty("nbformat", 4)
                    root.addProperty("nbformat_minor", 5)

                    caseCounter++
                    val vFile = myFixture.tempDirFixture.createFile("conf_${caseCounter}.ipynb", root.toString())
                    val allFiles = PsiManager.getInstance(project).findViewProvider(vFile)!!.allFiles
                    val pyFile: PyFile = allFiles.filterIsInstance<PyFile>().single()

                    val segments = mutableListOf<List<PyStatement>>()
                    val current = mutableListOf<PyStatement>()
                    for (child in pyFile.children) {
                        if (child is OuterLanguageElement) {
                            if (current.isNotEmpty()) {
                                segments.add(current.toList())
                                current.clear()
                            }
                        } else if (child is PyStatement) {
                            current.add(child)
                        }
                    }
                    if (current.isNotEmpty()) segments.add(current.toList())
                    val lastCell = segments.last()
                    val start = lastCell.first().textOffset
                    val end = lastCell.last().textRange.endOffset
                    eelFileDiagnostics(pyFile).byElement.entries
                        .filter { (el, _) -> el.textOffset >= start && el.textRange.endOffset <= end }
                        .flatMap { it.value }.map { it.message }
                }

                if (expected == "ok") {
                    assertTrue("$name: expected ok, got $diags", diags.isEmpty())
                } else {
                    assertTrue("$name: expected error containing [$expected], got $diags", diags.any { expected in it })
                    if (regexStr != null) {
                        assertTrue("$name: regex $regexStr not matched in $diags", diags.any { Regex(regexStr).containsMatchIn(it) })
                    }
                }
            }
        }
    }
}
