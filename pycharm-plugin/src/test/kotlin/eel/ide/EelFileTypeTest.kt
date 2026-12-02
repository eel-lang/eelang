package eel.ide

import com.intellij.openapi.fileTypes.SyntaxHighlighterFactory
import com.intellij.util.PsiErrorElementUtil
import com.intellij.testFramework.fixtures.BasePlatformTestCase
import com.jetbrains.python.PythonFileType
import com.jetbrains.python.PythonLanguage
import com.jetbrains.python.highlighting.PyHighlighter
import com.jetbrains.python.psi.PyFile

class EelFileTypeTest : BasePlatformTestCase() {
    fun testEelFileIsAnEelDialectOfPython() {
        val file = myFixture.configureByText(EelFileType, "def hello():\n    'hi'\n")

        assertTrue(file is PyFile)
        assertEquals(EelLanguage, file.language)
        assertTrue(file.language.isKindOf(PythonLanguage.getInstance()))
        assertEquals(EelFileType, file.fileType)
        assertTrue(file.isEel())
    }

    fun testPythonParserParsesAnEelFile() {
        val file = myFixture.configureByText(EelFileType, "def hello():\n    'hi'\n")

        assertFalse(PsiErrorElementUtil.hasErrors(project, file.virtualFile))
        assertNotNull((file as PyFile).findTopLevelFunction("hello"))
    }

    fun testPythonFileIsNotEel() {
        val file = myFixture.configureByText(PythonFileType.INSTANCE, "x = 1\n")

        assertEquals(PythonLanguage.getInstance(), file.language)
        assertFalse(file.isEel())
    }

    fun testPythonHighlighterCoversEel() {
        val highlighter = SyntaxHighlighterFactory.getSyntaxHighlighter(EelLanguage, project, null)

        assertTrue(highlighter is PyHighlighter)
    }
}
