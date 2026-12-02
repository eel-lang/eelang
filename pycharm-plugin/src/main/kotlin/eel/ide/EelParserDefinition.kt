package eel.ide

import com.intellij.psi.FileViewProvider
import com.intellij.psi.PsiFile
import com.intellij.psi.tree.IFileElementType
import com.jetbrains.python.PythonParserDefinition
import com.jetbrains.python.psi.PyFileElementType
import com.jetbrains.python.psi.impl.PyFileImpl

/**
 * Parses an eel file with Python's own parser; only the identity differs — the file element type
 * belongs to [EelLanguage], and so does the [PyFileImpl] it creates.
 */
class EelParserDefinition : PythonParserDefinition() {
    override fun getFileNodeType(): IFileElementType = FILE

    override fun createFile(viewProvider: FileViewProvider): PsiFile = PyFileImpl(viewProvider, EelLanguage)

    private class EelFileElementType : PyFileElementType(EelLanguage) {
        // stubs are keyed by this id, so a dialect needs its own
        override fun getExternalId() = "eel.FILE"
    }

    companion object {
        val FILE: IFileElementType = EelFileElementType()
    }
}
