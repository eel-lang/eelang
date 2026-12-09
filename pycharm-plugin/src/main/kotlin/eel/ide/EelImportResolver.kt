package eel.ide

import com.intellij.openapi.roots.ProjectRootManager
import com.intellij.psi.PsiElement
import com.intellij.psi.util.QualifiedName
import com.jetbrains.python.psi.impl.PyImportResolver
import com.jetbrains.python.psi.resolve.PyQualifiedNameResolveContext

/**
 * `from a.b.c import f` → the file `src/a/b/c.eel` of the project the import is written in.
 *
 * A module is the path of its file under `src/` with `/` spelled `@` (`src/a/b/c.eel` → `a@b@c`),
 * and an import writes the dotted form, so `a.b.c` maps to `src/a/b/c.eel`. Returning the file
 * hands the rest to the Python plugin's own machinery — it resolves `f` inside that module, which
 * is what lets the annotator's arity and value checks reach across modules. It answers only for
 * eel files; a plain `.py` import is left to Python.
 */
class EelImportResolver : PyImportResolver {
    override fun resolveImportReference(
        qName: QualifiedName,
        context: PyQualifiedNameResolveContext,
        withRoots: Boolean,
    ): PsiElement? {
        val foothold = context.getFootholdFile() ?: return null
        if (!foothold.isEel()) return null
        val relative = qName.components.joinToString("/") + ".eel"
        val psiManager = context.getPsiManager()
        for (root in ProjectRootManager.getInstance(context.getProject()).contentRoots) {
            val file = root.findFileByRelativePath("src/$relative") ?: continue
            psiManager.findFile(file)?.takeIf { it.isEel() }?.let { return it }
        }
        return null
    }
}
