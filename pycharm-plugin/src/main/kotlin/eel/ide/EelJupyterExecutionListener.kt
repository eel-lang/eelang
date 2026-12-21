package eel.ide

import com.intellij.jupyter.core.executor.JupyterExecutionListener
import com.intellij.jupyter.core.executor.task.JupyterExecutionTask
import com.intellij.jupyter.core.executor.task.JupyterTaskPurpose
import com.intellij.openapi.application.ApplicationManager
import com.intellij.openapi.diagnostic.Logger
import com.intellij.openapi.fileEditor.FileDocumentManager

/**
 * Saves the notebook before an eel cell is submitted to the kernel.
 *
 * PyCharm sends no `metadata.cellId` in its execute requests and otherwise saves a notebook
 * lazily, after the cell has already been sent. The eel kernel has to identify such a cell by
 * its exact source in the saved `.ipynb`, so the stale document made an edited cell fail with
 * "cannot identify the executed cell". Saving here is the programmatic equivalent of Ctrl+S
 * before Shift+Enter and covers every cell-execution action, including Run All.
 *
 * Only cell executions of eel notebooks are affected; silent service tasks and notebooks of
 * other kernels are left alone. What is left is a small race with the Jupyter contents upload:
 * the kernel-side `EEL_SAVE_WAIT` grace period covers it.
 */
class EelJupyterExecutionListener : JupyterExecutionListener {
    override suspend fun taskSubmitted(task: JupyterExecutionTask) {
        if (task.purpose != JupyterTaskPurpose.CELL_EXECUTION) return
        if (!task.notebookVirtualFile.file.runsEelKernel()) return
        try {
            ApplicationManager.getApplication().invokeAndWait {
                FileDocumentManager.getInstance().saveAllDocuments()
            }
        } catch (e: Exception) {
            // Failing to save must not prevent the cell from running; the kernel waits for
            // the save as a fallback.
            LOG.warn("eel: cannot save the notebook before executing a cell", e)
        }
    }

    private companion object {
        private val LOG = Logger.getInstance(EelJupyterExecutionListener::class.java)
    }
}
