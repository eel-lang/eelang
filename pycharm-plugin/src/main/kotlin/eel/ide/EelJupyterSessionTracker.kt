package eel.ide

import com.intellij.jupyter.core.core.impl.file.BackedNotebookVirtualFile
import com.intellij.jupyter.core.executor.JupyterExecutionListener
import com.intellij.jupyter.core.jupyter.connections.execution.core.JupyterNotebookSession
import com.intellij.openapi.vfs.VirtualFile
import java.util.concurrent.ConcurrentHashMap

/**
 * Remembers already-created Jupyter sessions per notebook [VirtualFile] from public
 * `JupyterExecutionListener` callbacks (spec.md §27.4). Never creates sessions or kernels
 * and never calls Kotlin `internal` methods of `JupyterRuntimeService`.
 */
class EelJupyterSessionTracker : JupyterExecutionListener {
    val sessions: ConcurrentHashMap<VirtualFile, JupyterNotebookSession>
        get() = sharedSessions

    override suspend fun sessionCreated(session: JupyterNotebookSession) {
        sharedSessions[session.virtualFile.file] = session
    }

    override suspend fun sessionDeleted(session: JupyterNotebookSession) {
        sharedSessions.remove(session.virtualFile.file, session)
    }

    override suspend fun sessionWillTerminate(notebookFile: BackedNotebookVirtualFile) {
        sharedSessions.remove(notebookFile.file)
    }

    companion object {
        private val sharedSessions = ConcurrentHashMap<VirtualFile, JupyterNotebookSession>()

        @JvmStatic
        fun sessionFor(file: VirtualFile?): JupyterNotebookSession? =
            if (file == null) null else sharedSessions[file]
    }
}
