package eel.ide

import com.intellij.openapi.fileTypes.FileType
import com.intellij.psi.FileViewProvider
import com.jetbrains.python.psi.impl.PyFileImpl

/**
 * A `.eel` module.
 *
 * [PyFileImpl] answers [PyFileImpl.getFileType] with the Python file type for any language but
 * Python's own, so a dialect needs a file class that knows its own type — as Cython's does.
 */
class EelFile(viewProvider: FileViewProvider) : PyFileImpl(viewProvider, EelLanguage) {
    override fun getFileType(): FileType = EelFileType
}
