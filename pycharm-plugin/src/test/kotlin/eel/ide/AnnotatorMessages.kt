package eel.ide

import com.intellij.codeInsight.daemon.impl.AnnotationHolderImpl
import com.intellij.codeInsight.daemon.impl.AnnotationSessionImpl
import com.intellij.psi.PsiFile
import com.intellij.psi.util.PsiTreeUtil

/**
 * What [EelAnnotator] says about a file. The platform runs an annotator once per element, so this
 * does too: `PsiElementVisitor.visitElement` does not walk into children on its own.
 */
@Suppress("DEPRECATION")
internal fun annotatorMessages(file: PsiFile): List<String> {
    val annotator = EelAnnotator()
    return AnnotationSessionImpl.computeWithSession(file, true, annotator) { holder ->
        val annotations = holder as AnnotationHolderImpl
        PsiTreeUtil.collectElements(file) { true }.forEach { annotations.runAnnotatorWithContext(it, annotator) }
        annotations.assertAllAnnotationsCreated()
        annotations.mapNotNull { it.message }
    }
}
