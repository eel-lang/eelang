package eel.ide

import com.intellij.codeInsight.daemon.impl.AnnotationHolderImpl
import com.intellij.codeInsight.daemon.impl.AnnotationSessionImpl
import com.intellij.codeInspection.InspectionManager
import com.intellij.codeInspection.LocalInspectionToolSession
import com.intellij.codeInspection.ProblemsHolder
import com.intellij.lang.annotation.HighlightSeverity
import com.intellij.openapi.Disposable
import com.intellij.openapi.extensions.LoadingOrder
import com.intellij.openapi.progress.EmptyProgressIndicator
import com.intellij.openapi.progress.ProgressManager
import com.intellij.psi.PsiFile
import com.intellij.psi.util.PsiTreeUtil
import com.jetbrains.python.inspections.PyInspectionExtension
import com.jetbrains.python.inspections.unresolvedReference.PyUnresolvedReferencesInspection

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

/**
 * Runs PyCharm's `PyUnresolvedReferencesInspection` on [file] the way it runs in an IDE with a
 * Python SDK. Without a project SDK `PyUnresolvedReferenceDefaultInspectionExtension` (`order="last"`)
 * switches that inspection off; the stand-in below (default order, before `order="last"`) returns
 * `true` when no earlier extension — `EelInspectionExtension` among them — has decided already.
 */
internal fun pythonUnresolvedReferenceMessages(file: PsiFile, disposable: Disposable): List<String> {
    PyInspectionExtension.EP_NAME.point.registerExtension(
        object : PyInspectionExtension() {
            override fun overrideUnresolvedReferenceInspection(target: PsiFile): Boolean? = true
        },
        LoadingOrder.readOrder(""),
        disposable,
    )
    val holder = ProblemsHolder(InspectionManager.getInstance(file.project), file, true)
    val session = LocalInspectionToolSession(
        file, file.textRange, file.textRange, HighlightSeverity.WARNING,
    )
    val visitor = PyUnresolvedReferencesInspection().buildVisitor(holder, true, session)
    ProgressManager.getInstance().runProcess(
        Runnable {
            PsiTreeUtil.collectElements(file) { true }.forEach { it.accept(visitor) }
        },
        EmptyProgressIndicator(),
    )
    return holder.results.map { it.descriptionTemplate }
}
