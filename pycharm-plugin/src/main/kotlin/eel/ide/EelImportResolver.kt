package eel.ide

import com.intellij.openapi.roots.ProjectRootManager
import com.intellij.psi.PsiElement
import com.intellij.psi.util.QualifiedName
import com.jetbrains.python.psi.impl.PyImportResolver
import com.jetbrains.python.psi.resolve.PyQualifiedNameResolveContext

/**
 * `from Lists import map` → the file `src/lists.eel` of the project the import is written in.
 *
 * New-era modules are flat: the canonical `CapWords` name maps to the lowercase snake-case file
 * name (`HttpServer` → `src/http_server.eel`). Returning the file hands the rest to the Python
 * plugin's own machinery — it resolves `map` inside that module. It answers only for eel files;
 * a plain `.py` import is left to Python.
 */
class EelImportResolver : PyImportResolver {
    override fun resolveImportReference(
        qName: QualifiedName,
        context: PyQualifiedNameResolveContext,
        withRoots: Boolean,
    ): PsiElement? {
        val foothold = context.getFootholdFile() ?: return null
        if (!foothold.isEel()) return null
        val components = qName.components
        if (components.size != 1) return null
        val module = components[0]
        if (EelNames.moduleNameError(module) != null) return null
        val relative = EelNames.snakeCase(module) + ".eel"
        val psiManager = context.getPsiManager()
        for (root in ProjectRootManager.getInstance(context.getProject()).contentRoots) {
            val file = root.findFileByRelativePath("src/$relative") ?: continue
            psiManager.findFile(file)?.takeIf { it.isEel() }?.let { return it }
        }
        return null
    }
}
