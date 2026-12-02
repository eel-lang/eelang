package eel.ide

import com.intellij.psi.PsiFile
import com.jetbrains.python.psi.PyElementVisitor
import com.jetbrains.python.psi.PythonVisitorFilter
import com.jetbrains.python.validation.PyAssignTargetAnnotatorVisitor

/**
 * The Python annotators that read eel wrongly — [EelAnnotator] states eel's own rules instead.
 *
 *  - `PyAssignTargetAnnotatorVisitor` rejects a dictionary as an assignment target; in eel it is
 *    a pattern, the one form every other pattern is written through.
 *  - `PyPatternAnnotatorVisitor` reads `case Ok:` as a capture that makes the rest unreachable;
 *    in eel a capitalized name is a literal atom.
 *
 * Registered per dialect: the Python plugin looks the filters up by the file's exact language.
 */
class EelVisitorFilter : PythonVisitorFilter {
    override fun isSupported(visitorClass: Class<out PyElementVisitor>, file: PsiFile): Boolean {
        if (!file.isEel()) return true
        return visitorClass != PyAssignTargetAnnotatorVisitor::class.java &&
            visitorClass.name != PATTERN_ANNOTATOR
    }

    companion object {
        private const val PATTERN_ANNOTATOR = "com.jetbrains.python.validation.PyPatternAnnotatorVisitor"
    }
}
