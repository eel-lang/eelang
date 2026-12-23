package eel.ide

import com.intellij.jupyter.core.core.impl.file.BackedNotebookVirtualFile
import com.intellij.jupyter.core.executor.JupyterExecutionListener
import com.intellij.jupyter.core.executor.cell.JupyterCellTask
import com.intellij.jupyter.core.executor.task.JupyterExecutionTask
import com.intellij.jupyter.core.jupyter.connections.execution.JupyterTaskExecutorResult
import com.intellij.notebooks.visualization.NotebookIntervalPointer
import com.intellij.openapi.application.ApplicationManager
import com.intellij.openapi.extensions.ExtensionPointName
import com.intellij.openapi.fileEditor.FileDocumentManager
import com.intellij.openapi.vfs.VirtualFile
import com.intellij.testFramework.fixtures.BasePlatformTestCase
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.runBlocking

/** The Jupyter execution listener: a cell run first saves the current eel notebook. */
class EelJupyterExecutionListenerTest : BasePlatformTestCase() {
    fun test_the_listener_is_registered_as_a_jupyter_runtime_listener() {
        val listeners = ExtensionPointName.create<JupyterExecutionListener>(
            "com.intellij.jupyter.core.jupyterRuntimeListener",
        ).extensionList
        assertTrue(listeners.any { it is EelJupyterExecutionListener })
    }

    fun test_a_cell_execution_saves_an_unsaved_eel_notebook() {
        val before = notebookJson("eel", "x = 1")
        val after = notebookJson("eel", "x = 41")
        val file = myFixture.tempDirFixture.createFile("save-before-run.ipynb", before)
        val document = editDocument(file, after)
        assertTrue(FileDocumentManager.getInstance().isDocumentUnsaved(document))

        runBlocking {
            EelJupyterExecutionListener().taskSubmitted(cellTask(file))
        }

        assertFalse(FileDocumentManager.getInstance().isDocumentUnsaved(document))
        assertEquals(after, String(file.contentsToByteArray()))
    }

    fun test_a_service_task_does_not_save_the_notebook() {
        val before = notebookJson("eel", "x = 1")
        val file = myFixture.tempDirFixture.createFile(
            "service-task.ipynb", before,
        )
        val document = editDocument(file, notebookJson("eel", "x = 41"))

        runBlocking {
            EelJupyterExecutionListener().taskSubmitted(serviceTask(file))
        }

        assertTrue(FileDocumentManager.getInstance().isDocumentUnsaved(document))
        assertEquals(before, String(file.contentsToByteArray()))
        saveAll()
    }

    fun test_a_python_notebook_is_left_alone() {
        val before = notebookJson("python3", "x = 1")
        val file = myFixture.tempDirFixture.createFile("other-kernel.ipynb", before)
        val document = editDocument(file, notebookJson("python3", "x = 41"))

        runBlocking {
            EelJupyterExecutionListener().taskSubmitted(cellTask(file))
        }

        assertTrue(FileDocumentManager.getInstance().isDocumentUnsaved(document))
        assertEquals(before, String(file.contentsToByteArray()))
        saveAll()
    }

    fun test_a_cell_execution_saves_only_the_target_notebook() {
        try {
            val after1 = notebookJson("eel", "x = 41")
            val after2 = notebookJson("eel", "y = 99")
            val file1 = myFixture.tempDirFixture.createFile("target.ipynb", notebookJson("eel", "x = 1"))
            val file2 = myFixture.tempDirFixture.createFile("other.ipynb", notebookJson("eel", "y = 1"))
            val document1 = editDocument(file1, after1)
            val document2 = editDocument(file2, after2)

            runBlocking {
                EelJupyterExecutionListener().taskSubmitted(cellTask(file1))
            }

            assertFalse(FileDocumentManager.getInstance().isDocumentUnsaved(document1))
            assertEquals(after1, String(file1.contentsToByteArray()))
            assertTrue(FileDocumentManager.getInstance().isDocumentUnsaved(document2))
        } finally {
            saveAll()
        }
    }

    fun test_cancellation_is_not_swallowed() {
        var caught = false
        try {
            withNotebookSaveFallback(onError = { throw AssertionError("must not catch cancellation") }) {
                throw java.util.concurrent.CancellationException("cancelled")
            }
        } catch (e: java.util.concurrent.CancellationException) {
            caught = true
        }
        assertTrue(caught)

        var onErrorCalls = 0
        withNotebookSaveFallback(onError = { onErrorCalls += 1 }) {
            throw RuntimeException("boom")
        }
        assertEquals(1, onErrorCalls)
    }

    // ---- helpers -------------------------------------------------------------------------------

    private fun editDocument(file: VirtualFile, text: String) =
        ApplicationManager.getApplication().runWriteAction<com.intellij.openapi.editor.Document> {
            FileDocumentManager.getInstance().getDocument(file)!!.also { it.setText(text) }
        }

    private fun saveAll() {
        ApplicationManager.getApplication().invokeAndWait {
            FileDocumentManager.getInstance().saveAllDocuments()
        }
    }

    private fun cellTask(file: VirtualFile) =
        FakeCellTask(BackedNotebookVirtualFile.takeBackend(file), project)

    private fun serviceTask(file: VirtualFile) =
        FakeServiceTask(BackedNotebookVirtualFile.takeBackend(file), project)

    private class FakeServiceTask(
        notebook: BackedNotebookVirtualFile,
        project: com.intellij.openapi.project.Project,
    ) : JupyterExecutionTask(notebook, project) {
        override suspend fun doExecuteTask(
            scope: CoroutineScope,
        ): JupyterTaskExecutorResult = error("not executed in this test")
    }

    private class FakeCellTask(
        notebook: BackedNotebookVirtualFile,
        project: com.intellij.openapi.project.Project,
    ) : JupyterExecutionTask(notebook, project), JupyterCellTask {
        override val cellPointer: NotebookIntervalPointer
            get() = error("not used by the listener")

        override suspend fun doExecuteTask(
            scope: CoroutineScope,
        ): JupyterTaskExecutorResult = error("not executed in this test")
    }

    private fun notebookJson(kernel: String, code: String) =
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
}
