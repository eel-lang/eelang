package eel.ide

import com.intellij.lang.Language
import com.jetbrains.python.PythonLanguage

/**
 * Eel, a dialect of Python: eel is Python syntax, so everything the Python plugin provides
 * (the parser, highlighting, completion, resolve) works on it unchanged.
 *
 * A Jupyter notebook cell is a dialect too (JupyterPyDialect), so the eel rules are registered
 * for Python itself and reach both through [isEel].
 */
object EelLanguage : Language(PythonLanguage.getInstance(), "Eel") {
    const val ID = "Eel"
}
