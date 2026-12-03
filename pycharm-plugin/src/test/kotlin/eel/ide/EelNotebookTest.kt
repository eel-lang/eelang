package eel.ide

import com.intellij.codeInsight.daemon.impl.AnnotationHolderImpl
import com.intellij.codeInsight.daemon.impl.AnnotationSessionImpl
import com.intellij.openapi.application.ApplicationManager
import com.intellij.openapi.vfs.VfsUtil
import com.intellij.openapi.vfs.VirtualFile
import com.intellij.psi.PsiManager
import com.intellij.psi.util.PsiTreeUtil
import com.intellij.psi.PsiFile
import com.intellij.testFramework.fixtures.BasePlatformTestCase
import com.jetbrains.python.psi.PyFile

/**
 * A Juptyer notebook counts as eel when its `metadata.kernelspec.name` is `eel` — what
 * `python -m eel install-kernel` writes. The platform sees a notebook as several PSI files over
 * one document; the one the Python plugin works on is the `JupyterPython` dialect.
 */
class EelNotebookTest : BasePlatformTestCase() {
    fun test_a_notebook_run_by_the_eel_kernel_is_eel() {
        val python = pythonViewOf(notebook("eel", "def f(xs):\\n    for x in xs:\\n        x\\n"))
        assertTrue(python.isEel())
        // a cell is a body, not a module: its top level is a function body
        assertFalse(python.isEelModule())
    }

    fun test_a_notebook_of_another_kernel_is_plain_python() {
        val python = pythonViewOf(notebook("python3", "x = 1\\n"))
        assertFalse(python.isEel())
    }

    fun test_eel_rules_reach_a_notebook_cell() {
        val python = pythonViewOf(notebook("eel", "x = 1\\nfor x in xs:\\n    x\\n"))
        val messages = messagesOf(python)
        assertEquals(listOf("loop for is forbidden — eel has no mutation"), messages)
    }

    fun test_a_cell_is_a_body_so_return_belongs_in_its_tail() {
        // two cells: `return` is in tail position in each of them
        val python = pythonViewOf(twoCellNotebook("return 1\\n", "x = 2\\nreturn x\\n"))
        assertEquals(emptyList<String>(), messagesOf(python))
        // and inside one cell it is not: something follows it
        val sameCell = pythonViewOf(notebook("eel", "return 1\\n2\\n"))
        assertEquals(listOf("return is allowed only in tail position"), messagesOf(sameCell))
    }

    fun test_python_rules_reach_a_notebook_of_another_kernel() {
        val python = pythonViewOf(notebook("python3", "x = 1\\nfor x in xs:\\n    x\\n"))
        assertEquals(emptyList<String>(), messagesOf(python))
    }

    fun test_the_kernel_is_read_again_when_the_notebook_changes() {
        val vFile = notebook("python3", "x = 1\\n")
        assertFalse(pythonViewOf(vFile).isEel())
        ApplicationManager.getApplication().runWriteAction {
            VfsUtil.saveText(vFile, notebookJson("eel", "x = 1\\n"))
        }
        assertTrue(pythonViewOf(vFile).isEel())
    }

    fun test_a_python_file_is_not_eel() {
        assertFalse(myFixture.configureByText("a.py", "x = 1\n").isEel())
    }

    // ---- helpers -------------------------------------------------------------------------------

    private fun notebookJson(kernel: String, code: String): String =
        """
        {
         "cells": [
          {
           "cell_type": "code",
           "execution_count": null,
           "id": "1",
           "metadata": {},
           "outputs": [],
           "source": ["$code"]
          }
         ],
         "metadata": {"kernelspec": {"display_name": "$kernel", "language": "python", "name": "$kernel"}},
         "nbformat": 4,
         "nbformat_minor": 5
        }
        """.trimIndent()

    private fun twoCellNotebook(first: String, second: String): VirtualFile =
        myFixture.tempDirFixture.createFile(
            "two.ipynb",
            """
            {
             "cells": [
              {
               "cell_type": "code",
               "execution_count": null,
               "id": "1",
               "metadata": {},
               "outputs": [],
               "source": ["$first"]
              },
              {
               "cell_type": "code",
               "execution_count": null,
               "id": "2",
               "metadata": {},
               "outputs": [],
               "source": ["$second"]
              }
             ],
             "metadata": {"kernelspec": {"display_name": "eel", "language": "python", "name": "eel"}},
             "nbformat": 4,
             "nbformat_minor": 5
            }
            """.trimIndent(),
        )

    private fun notebook(kernel: String, code: String): VirtualFile =
        myFixture.tempDirFixture.createFile("nb.ipynb", notebookJson(kernel, code))

    /** The Python plugin's view of a notebook: the whole notebook as cells of a Python dialect. */
    private fun pythonViewOf(vFile: VirtualFile): PsiFile {
        val files = PsiManager.getInstance(project).findViewProvider(vFile)?.allFiles
            ?: error("no view provider for $vFile")
        return files.filterIsInstance<PyFile>().single()
    }

    /** What [EelAnnotator] says about the file — the platform runs it once per element. */
    @Suppress("DEPRECATION")
    private fun messagesOf(file: PsiFile): List<String> {
        val annotator = EelAnnotator()
        return AnnotationSessionImpl.computeWithSession(file, true, annotator) { holder ->
            val annotations = holder as AnnotationHolderImpl
            PsiTreeUtil.collectElements(file) { true }.forEach { annotations.runAnnotatorWithContext(it, annotator) }
            annotations.assertAllAnnotationsCreated()
            annotations.mapNotNull { it.message }
        }
    }
}
