package eel.ide

import com.google.gson.JsonParser
import com.intellij.openapi.util.Key
import com.intellij.openapi.vfs.VirtualFile
import com.intellij.psi.PsiFile
import com.jetbrains.python.PythonLanguage
import java.io.IOException

/**
 * Whether the Python plugin is looking at eel source.
 *
 * Eel is a dialect of Python, so an extension registered for Python reaches every Python file and
 * asks this first. Two things count as eel: a `.eel` file, and a notebook run by the eel kernel
 * (such a notebook carries `metadata.kernelspec.name = "eel"`, which `python -m eel install-kernel`
 * writes). The notebook's Python view is a dialect of Python too, so it lands in the `else` branch.
 */
fun PsiFile.isEel(): Boolean {
    val file = originalFile
    return when (file.language) {
        EelLanguage -> true
        PythonLanguage.getInstance() -> false
        else -> file.virtualFile?.runsEelKernel() == true
    }
}

/** A `.eel` module: at its top level only `def` and imports are allowed (a notebook cell is a function body). */
fun PsiFile.isEelModule(): Boolean = language == EelLanguage

// ---- the notebook's kernel ---------------------------------------------------------------------

private const val NOTEBOOK_EXTENSION = "ipynb"
private const val EEL_KERNEL = "eel"

/** The kernel of a notebook, remembered by the stamp of the text it was read from. */
private val KERNEL_KEY: Key<CachedKernel> = Key.create("eel.notebook.kernel")

private class CachedKernel(val stamp: Long, val name: String?)

/**
 * The kernelspec is in the notebook's JSON, while the editor of a notebook holds its cells: the
 * file on disk is the source. Reading it runs on every highlighting pass, so the answer is kept
 * by the file's modification stamp.
 */
private fun VirtualFile.runsEelKernel(): Boolean {
    if (extension != NOTEBOOK_EXTENSION) return false
    val cached = getUserData(KERNEL_KEY)
    if (cached != null && cached.stamp == modificationStamp) return cached.name == EEL_KERNEL
    val name = try {
        readKernelName(String(contentsToByteArray(), Charsets.UTF_8))
    } catch (e: IOException) {
        null
    }
    putUserData(KERNEL_KEY, CachedKernel(modificationStamp, name))
    return name == EEL_KERNEL
}

/** `metadata.kernelspec.name` of a notebook, `null` when it is not a notebook JSON at all. */
private fun readKernelName(text: String): String? = try {
    val metadata = JsonParser.parseString(text).asJsonObject.get("metadata")?.asJsonObject
    metadata?.get("kernelspec")?.asJsonObject?.get("name")?.asString
} catch (e: RuntimeException) {
    null
}
