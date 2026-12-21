package eel.ide

import com.google.gson.stream.JsonReader
import com.google.gson.stream.JsonToken
import com.intellij.openapi.util.Key
import com.intellij.openapi.vfs.VirtualFile
import com.intellij.psi.PsiFile
import com.jetbrains.python.PythonLanguage
import java.io.IOException
import java.io.InputStreamReader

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
internal fun VirtualFile.runsEelKernel(): Boolean {
    if (extension != NOTEBOOK_EXTENSION) return false
    val cached = getUserData(KERNEL_KEY)
    if (cached != null && cached.stamp == modificationStamp) return cached.name == EEL_KERNEL
    val name = try {
        inputStream.use { stream -> readKernelName(JsonReader(InputStreamReader(stream, Charsets.UTF_8))) }
    } catch (e: IOException) {
        null
    }
    putUserData(KERNEL_KEY, CachedKernel(modificationStamp, name))
    return name == EEL_KERNEL
}

/**
 * `metadata.kernelspec.name` of a notebook, read by stream: the cells — the part that is large —
 * are skipped without being materialized. `null` when the file is not a notebook object.
 */
private fun readKernelName(reader: JsonReader): String? {
    reader.setStrictness(com.google.gson.Strictness.LENIENT)
    if (reader.peek() != JsonToken.BEGIN_OBJECT) return null
    reader.beginObject()
    while (reader.hasNext()) {
        if (reader.nextName() == "metadata") return readKernelspecName(reader)
        reader.skipValue()
    }
    reader.endObject()
    return null
}

private fun readKernelspecName(reader: JsonReader): String? {
    if (reader.peek() != JsonToken.BEGIN_OBJECT) {
        reader.skipValue()
        return null
    }
    reader.beginObject()
    while (reader.hasNext()) {
        if (reader.nextName() == "kernelspec") return readNameField(reader)
        reader.skipValue()
    }
    reader.endObject()
    return null
}

private fun readNameField(reader: JsonReader): String? {
    if (reader.peek() != JsonToken.BEGIN_OBJECT) {
        reader.skipValue()
        return null
    }
    reader.beginObject()
    while (reader.hasNext()) {
        if (reader.nextName() == "name") {
            return if (reader.peek() == JsonToken.STRING) reader.nextString() else {
                reader.skipValue()
                null
            }
        }
        reader.skipValue()
    }
    reader.endObject()
    return null
}
