package eel.ide

import com.intellij.ide.plugins.PluginManagerCore
import com.intellij.lang.documentation.DocumentationProvider
import com.intellij.openapi.application.ApplicationManager
import com.intellij.openapi.extensions.PluginId
import com.intellij.openapi.vfs.VirtualFile
import com.intellij.psi.PsiElement

/**
 * Value hints on hover and Quick Documentation for eel notebooks (spec.md §27.4).
 *
 * Deliberately references no `com.intellij.jupyter.*` types in its signatures, fields,
 * supertypes or bytecode calls: the bridge that talks to Jupyter is reached by reflection
 * only after EDT, eel-notebook and `intellij.jupyter` availability checks pass, so PyCharm
 * Community without Jupyter can never fail with `NoClassDefFoundError`.
 */
open class EelInspectDocumentationProvider : DocumentationProvider {
    override fun generateDoc(element: PsiElement, originalElement: PsiElement?): String? {
        val app = ApplicationManager.getApplication()
        if (app != null && app.isDispatchThread) return null
        return try {
            val notebookFile = app.runReadAction<VirtualFile?> {
                findEelNotebookVirtualFile(element, originalElement)
            } ?: return null
            if (!isJupyterPluginAvailable()) return null
            invokeBridge(element, originalElement, notebookFile)
        } catch (t: Throwable) {
            null
        }
    }

    @Suppress("DEPRECATION")
    open fun isJupyterPluginAvailable(): Boolean {
        return try {
            val descriptor = PluginManagerCore.getPlugin(PluginId.getId(JUPYTER_PLUGIN_ID))
            if (descriptor != null && !descriptor.isEnabled) {
                false
            } else {
                Class.forName(
                    JUPYTER_SESSION_CLASS,
                    false,
                    EelInspectDocumentationProvider::class.java.classLoader,
                )
                true
            }
        } catch (t: Throwable) {
            false
        }
    }

    private fun findEelNotebookVirtualFile(
        element: PsiElement,
        originalElement: PsiElement?,
    ): VirtualFile? {
        val files = listOfNotNull(element.containingFile, originalElement?.containingFile)
        for (psiFile in files) {
            val candidates = listOfNotNull(psiFile.virtualFile, psiFile.originalFile.virtualFile)
            for (vf in candidates) {
                if (vf.extension == "ipynb" && vf.runsEelKernel()) return vf
            }
        }
        return null
    }

    private fun invokeBridge(
        element: PsiElement,
        originalElement: PsiElement?,
        notebookFile: VirtualFile,
    ): String? {
        return try {
            val bridgeClass = Class.forName(
                BRIDGE_CLASS_NAME,
                false,
                EelInspectDocumentationProvider::class.java.classLoader,
            )
            val method = bridgeClass.getMethod(
                "generateInspectDoc",
                PsiElement::class.java,
                PsiElement::class.java,
                VirtualFile::class.java,
            )
            method.invoke(null, element, originalElement, notebookFile) as String?
        } catch (t: Throwable) {
            null
        }
    }

    private companion object {
        const val JUPYTER_PLUGIN_ID = "intellij.jupyter"
        const val JUPYTER_SESSION_CLASS =
            "com.intellij.jupyter.core.jupyter.connections.execution.core.JupyterNotebookSession"
        const val BRIDGE_CLASS_NAME = "eel.ide.EelInspectBridge"
    }
}
