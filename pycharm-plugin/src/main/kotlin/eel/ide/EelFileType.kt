package eel.ide

import com.jetbrains.python.PythonFileType

/** A `.eel` source file. A [PythonFileType], so the encoding declaration and the icon are Python's. */
object EelFileType : PythonFileType(EelLanguage) {
    override fun getName() = "Eel"

    override fun getDescription() = "Eel"

    override fun getDefaultExtension() = "eel"
}
