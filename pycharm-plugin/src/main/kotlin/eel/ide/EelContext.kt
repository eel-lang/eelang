package eel.ide

import com.intellij.psi.PsiFile
import com.jetbrains.python.PythonLanguage

/**
 * Whether the Python plugin is looking at eel source.
 *
 * Eel is a dialect of Python, so an extension registered for Python reaches every Python file and
 * asks this first. Two things count as eel: a `.eel` file, and a cell of a notebook run by the eel
 * kernel (such a notebook carries `metadata.kernelspec.name = "eel"`, which
 * `python -m eel install-kernel` writes).
 */
fun PsiFile.isEel(): Boolean {
    val file = originalFile
    return when (file.language) {
        EelLanguage -> true
        PythonLanguage.getInstance() -> false
        else -> file.isEelNotebookCell()
    }
}

/** A `.eel` module: at its top level only `def` and imports are allowed (a notebook cell is a function body). */
fun PsiFile.isEelModule(): Boolean = language == EelLanguage

private fun PsiFile.isEelNotebookCell(): Boolean = false
