package eel.ide

import com.intellij.openapi.fileTypes.FileTypeManager
import com.intellij.psi.PsiElement
import com.intellij.psi.PsiFile
import com.intellij.testFramework.fixtures.BasePlatformTestCase
import com.jetbrains.python.inspections.PyInspectionExtension

/** Prints how the platform sees eel files: not a test, a look. Output lands in the test report's system-out. */
class DiagnosticsTest : BasePlatformTestCase() {
    fun testPrintFacts() {
        val ftm = FileTypeManager.getInstance()
        diag("fileTypeByFileName(a.eel) = " + ftm.getFileTypeByFileName("a.eel"))
        diag("fileTypeByFileName(a.py)  = " + ftm.getFileTypeByFileName("a.py"))
        diag("findFileTypeByName(Eel)    = " + ftm.findFileTypeByName("Eel"))
        diag("EelFileType.defaultExtension = " + EelFileType.defaultExtension)
        val extensions = PyInspectionExtension.EP_NAME.extensions.map { it.javaClass.name }
        diag("inspection extensions: count=" + extensions.size + " eel=" + extensions.count { it.startsWith("eel.") })
        diag("python-ish registered file types = " + ftm.registeredFileTypes.filter { it.name.contains("ython") || it.name.contains("Eel") })

        val file = myFixture.configureByText(EelFileType, "x = 1\n")
        val vFile = file.virtualFile
        diag("configured file: psi=" + file.javaClass.name + " language=" + file.language + " fileType=" + file.fileType)
        diag("virtualFile: " + vFile.javaClass.name + " name=" + vFile.name + " fileType=" + vFile.fileType + " fs=" + vFile.fileSystem.javaClass.name)
        val copy = file.copy() as PsiFile
        diag(
            "copy: psi=" + copy.javaClass.name + " language=" + copy.language + " fileType=" + copy.fileType +
                " virtualFile=" + copy.virtualFile + " viewProvider=" + copy.viewProvider.javaClass.name +
                " originalLanguage=" + copy.originalFile.language + " nodeType=" + copy.node.elementType,
        )

        dump("x = 1\ny = [h, *t]\nz = Ok\n")
        dump("def f(xs):\n    for x in xs:\n        x\n    a |= xs\n    g(*xs)\n    g(**xs)\n    ~a\n    return 1\n    2\n")
    }

    private fun dump(code: String) {
        val file = myFixture.configureByText(EelFileType, code)
        diag("---- PSI of:\n$code")
        val builder = StringBuilder()
        fun walk(element: PsiElement, depth: Int) {
            val text = element.text.replace("\n", "\\n").take(30)
            builder.appendLine("  ".repeat(depth) + element.javaClass.simpleName + " [" + element.node.elementType.toString() + "] '" + text + "'")
            element.children.forEach { walk(it, depth + 1) }
        }
        walk(file, 0)
        diag(builder.toString())
    }

    private fun diag(message: String) = println("DIAG $message")
}
