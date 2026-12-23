package eel.ide

import com.intellij.jupyter.core.executor.JupyterExecutionListener
import com.intellij.jupyter.core.executor.task.JupyterExecutionTask
import com.intellij.jupyter.core.executor.task.JupyterTaskPurpose
import com.intellij.openapi.application.ApplicationManager
import com.intellij.openapi.diagnostic.Logger
import com.intellij.openapi.fileEditor.FileDocumentManager
import java.util.concurrent.CancellationException

internal fun withNotebookSaveFallback(
    onError: (Exception) -> Unit,
    body: () -> Unit,
) {
    try {
        body()
    } catch (e: CancellationException) {
        throw e
    } catch (e: Exception) {
        onError(e)
    }
}

/**
 * Saves only the document of this eel notebook before its cell is submitted.
 * Other open unsaved files are left untouched. Absence of an IDE diagnostic here says
 * nothing about notebook ownership; `EEL_SAVE_WAIT` in the kernel still covers the
 * asynchronous Jupyter server upload race.
 */
class EelJupyterExecutionListener : JupyterExecutionListener {
    override suspend fun taskSubmitted(task: JupyterExecutionTask) {
        if (task.purpose != JupyterTaskPurpose.CELL_EXECUTION) return
        val file = task.notebookVirtualFile.file
        if (!file.runsEelKernel()) return
        withNotebookSaveFallback(
            onError = { e -> LOG.warn("eel: cannot save the notebook before executing a cell", e) },
        ) {
            ApplicationManager.getApplication().invokeAndWait {
                val manager = FileDocumentManager.getInstance()
                val doc = manager.getDocument(file)
                if (doc != null) manager.saveDocument(doc)
            }
        }
    }

    private companion object {
        private val LOG = Logger.getInstance(EelJupyterExecutionListener::class.java)
    }
}
