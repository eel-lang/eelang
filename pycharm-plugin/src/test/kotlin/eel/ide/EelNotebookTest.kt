package eel.ide

import com.google.gson.JsonArray
import com.google.gson.JsonNull
import com.google.gson.JsonObject
import com.intellij.openapi.application.ApplicationManager
import com.intellij.openapi.vfs.VfsUtil
import com.intellij.openapi.vfs.VirtualFile
import com.intellij.psi.PsiManager
import com.intellij.psi.PsiFile
import com.intellij.testFramework.fixtures.BasePlatformTestCase
import com.jetbrains.python.psi.PyFile

/**
 * A Jupyter notebook counts as eel when its `metadata.kernelspec.name` is `eel` — what
 * `python -m eel install-kernel` writes. The platform sees a notebook as several PSI files over
 * one document; the one the Python plugin works on is the `JupyterPython` dialect.
 */
class EelNotebookTest : BasePlatformTestCase() {
    fun test_a_notebook_run_by_the_eel_kernel_is_eel() {
        val python = pythonViewOf(notebook("eel", "def f(xs):\\n    for x in xs:\\n        x\\n"))
        assertTrue(python.isEel())
        // a cell is a body, not a module: its top level is a function body
        assertFalse(python.isEelModule())
    }

    fun test_a_notebook_of_another_kernel_is_plain_python() {
        val python = pythonViewOf(notebook("python3", "x = 1\\n"))
        assertFalse(python.isEel())
    }

    fun test_eel_rules_reach_a_notebook_cell() {
        val python = pythonViewOf(notebook("eel", "x = 1\\nfor x in xs:\\n    x\\n"))
        val messages = annotatorMessages(python)
        assertEquals(listOf("loop For is forbidden — eel has no mutation"), messages)
    }

    fun test_cell_results_are_readable_and_underscore_stays_a_wildcard_in_patterns() {
        val python = pythonViewOf(
            twoCellNotebook("1 + 2\\n", "[_, __, _12, _ + 1]\\n(_, x) = (1, 2)\\nx\\n")
        )
        assertEquals(emptyList<String>(), annotatorMessages(python))
    }

    fun test_a_cell_is_a_body_so_return_belongs_in_its_tail() {
        // two cells: `return` is in tail position in each of them
        val python = pythonViewOf(twoCellNotebook("return 1\\n", "x = 2\\nreturn x\\n"))
        assertEquals(emptyList<String>(), annotatorMessages(python))
        // and inside one cell it is not: something follows it
        val sameCell = pythonViewOf(notebook("eel", "return 1\\n2\\n"))
        assertEquals(listOf("return is allowed only in tail position"), annotatorMessages(sameCell))
    }

    fun test_python_rules_reach_a_notebook_of_another_kernel() {
        val python = pythonViewOf(notebook("python3", "x = 1\\nfor x in xs:\\n    x\\n"))
        assertEquals(emptyList<String>(), annotatorMessages(python))
    }

    fun test_the_kernel_is_read_again_when_the_notebook_changes() {
        val vFile = notebook("python3", "x = 1\\n")
        assertFalse(pythonViewOf(vFile).isEel())
        ApplicationManager.getApplication().runWriteAction {
            VfsUtil.saveText(vFile, notebookJson("eel", "x = 1\\n"))
        }
        assertTrue(pythonViewOf(vFile).isEel())
    }

    fun test_a_python_file_is_not_eel() {
        assertFalse(myFixture.configureByText("a.py", "x = 1\n").isEel())
    }

    fun test_a_cell_top_level_import_is_an_eel_alias_for_other_cells() {
        val python = pythonViewOf(
            twoCellNotebook("from Lists import map\\n", "map(lambda x: x, [1, 2])\\n"),
        )
        assertEquals(emptyList<String>(), annotatorMessages(python))
    }

    fun test_a_cell_reads_names_from_cells_above_it_in_document_order() {
        assertEquals(emptyList<String>(), annotatorMessages(pythonViewOf(cellsNotebook("eel", "x = 1", "x"))))
        assertEquals(
            emptyList<String>(),
            annotatorMessages(pythonViewOf(cellsNotebook("eel", "def f(x):\n    x\n", "f(1)"))),
        )
    }

    fun test_a_cell_does_not_read_a_name_declared_only_in_a_cell_below() {
        assertEquals(
            listOf("name 'x' is not defined"),
            annotatorMessages(pythonViewOf(cellsNotebook("eel", "x", "x = 1"))),
        )
        assertEquals(
            listOf("name 'f' is not defined (function f/1)"),
            annotatorMessages(pythonViewOf(cellsNotebook("eel", "f(1)", "def f(x):\n    x"))),
        )
        assertEquals(
            listOf("name 'reverse' is not defined (function reverse/1)"),
            annotatorMessages(pythonViewOf(cellsNotebook("eel", "reverse([1, 2])", "from Lists import reverse"))),
        )
    }

    fun test_python_unresolved_reference_inspection_does_not_duplicate_eel_diagnostics() {
        // Like a Python notebook, `x` above `x = 14` is undefined in document order, and
        // `y = x + 5` below `x = 14` resolves. Each undefined name is reported once by eel.
        val three = pythonViewOf(cellsNotebook("eel", "x", "x = 14", "y = x + 5"))
        assertEquals(listOf("name 'x' is not defined"), annotatorMessages(three))
        assertEquals(emptyList<String>(), pythonUnresolvedReferenceMessages(three, testRootDisposable))

        val declaredAbove = pythonViewOf(cellsNotebook("eel", "x = 14", "x", "y = x + 5"))
        assertEquals(emptyList<String>(), annotatorMessages(declaredAbove))
        assertEquals(emptyList<String>(), pythonUnresolvedReferenceMessages(declaredAbove, testRootDisposable))
    }

    fun test_unknown_names_in_an_eel_notebook_are_reported_by_eel_not_python() {
        val python = pythonViewOf(notebook("eel", "missing_var + missing_fn(1)"))
        assertEquals(emptyList<String>(), pythonUnresolvedReferenceMessages(python, testRootDisposable))
        assertEquals(
            listOf("name 'missing_var' is not defined", "name 'missing_fn' is not defined (function missing_fn/1)"),
            annotatorMessages(python),
        )
    }

    fun test_python_unresolved_reference_inspection_stays_on_in_a_python_notebook() {
        val python = pythonViewOf(notebook("python3", "missing_name"))
        assertEquals(
            listOf("Unresolved reference 'missing_name'"),
            pythonUnresolvedReferenceMessages(python, testRootDisposable),
        )
    }

    fun test_two_cells_may_declare_the_same_name() {
        val python = pythonViewOf(twoCellNotebook("x = 1", "x = 2"))
        assertEquals(emptyList<String>(), annotatorMessages(python))
    }

    fun test_a_cell_that_declares_a_name_does_not_read_another_cells_value() {
        val python = pythonViewOf(twoCellNotebook("x = 1", "x = x + 1"))
        assertEquals(listOf("name 'x' is not defined"), annotatorMessages(python))
    }

    fun test_an_import_alias_from_another_cell_is_not_a_language_collision() {
        val python = pythonViewOf(
            twoCellNotebook("from Lists import map", "map = 1"),
        )
        assertEquals(emptyList<String>(), annotatorMessages(python))
    }

    fun test_a_cell_import_alias_collides_with_its_own_variable() {
        val python = pythonViewOf(
            notebook("eel", "from Lists import map; map = 1"),
        )
        assertEquals(
            listOf("name 'map' is an imported function and cannot be used as a variable"),
            annotatorMessages(python),
        )
    }

    fun test_defs_in_two_cells_are_both_valid_and_keep_their_own_arities() {
        val python = pythonViewOf(
            twoCellNotebook("def f(x):\\n    x\\n", "def f(x):\\n    x + 1\\nf(1)\\n"),
        )
        assertEquals(emptyList<String>(), annotatorMessages(python))
    }

    fun test_a_redefinition_replaces_the_old_arity() {
        val python = pythonViewOf(
            twoCellNotebook("def f(x):\\n    x\\n", "def f(x, y):\\n    x + y\\nf/1\\n"),
        )
        assertEquals(
            listOf("function f/1 is not defined (nested f/2)"),
            annotatorMessages(python),
        )
    }

    fun test_a_redefining_cell_does_not_see_the_old_value_before_the_def() {
        val python = pythonViewOf(
            twoCellNotebook("def f(x):\\n    x\\n", "f(1)\\ndef f(x):\\n    x + 1\\n"),
        )
        assertEquals(
            listOf("name 'f' is not defined (function f/1)"),
            annotatorMessages(python),
        )
    }

    fun test_a_def_inside_a_branch_of_another_cell_is_not_an_ide_error() {
        val python = pythonViewOf(
            twoCellNotebook("def f(x):\\n    x\\n", "if True:\\n    def f(x):\\n        x + 1\\n"),
        )
        assertEquals(emptyList<String>(), annotatorMessages(python))
    }

    fun test_cross_cell_name_ownership_conflicts_are_kernel_errors_not_ide_errors() {
        // The kernel rejects the second `x = 2` at execution time; the IDE reports nothing.
        val python = pythonViewOf(twoCellNotebook("x = 1", "x = 2"))
        assertEquals(emptyList<String>(), annotatorMessages(python))
    }

    fun test_a_branch_def_over_another_cells_name_is_not_an_ide_error() {
        val python = pythonViewOf(twoCellNotebook("x = 1", "if True:\\n    def x():\\n        1"))
        assertFalse(annotatorMessages(python).any { "already defined" in it })
    }

    fun test_a_branch_def_over_a_local_name_in_the_same_cell_is_reported() {
        val python = pythonViewOf(
            twoCellNotebook("y = 0", "x = 1\\nif x:\\n    def x():\\n        1\\nx"),
        )
        assertTrue(annotatorMessages(python).any { "name 'x' is already defined" in it })
    }

    fun test_an_unknown_lowercase_name_in_a_notebook_is_reported() {
        val python = pythonViewOf(notebook("eel", "definitely_missing_name\\n"))
        assertEquals(listOf("name 'definitely_missing_name' is not defined"), annotatorMessages(python))
    }

    fun test_a_name_bound_in_one_branch_does_not_leave_its_cell() {
        val python = pythonViewOf(
            twoCellNotebook("if True:\\n    z = 1\\n", "z\\n"),
        )
        assertEquals(listOf("name 'z' is not defined"), annotatorMessages(python))
    }

    fun test_a_decorated_recursive_cell_def_is_reported_as_a_cell_function() {
        // the compiler rejects it with this message: a cell-level def is a local one,
        // but the user wrote a cell function, so the message says where to move it
        val python = pythonViewOf(
            twoCellNotebook(
                "def dec(f):\\n    f\\n",
                "@dec\\ndef fact(n):\\n    fact(n - 1)\\n",
            ),
        )
        assertEquals(
            listOf(
                "a decorated function cannot be recursive in a cell — recursion would " +
                    "bypass its decorators; move it to a module",
            ),
            annotatorMessages(python),
        )
    }

    fun test_a_decorated_recursive_def_inside_a_cell_function_keeps_the_local_message() {
        val python = pythonViewOf(
            twoCellNotebook(
                "def dec(f):\\n    f\\n",
                "def outer():\\n    @dec\\n    def fact(n):\\n        fact(n - 1)\\n    0\\n",
            ),
        )
        assertEquals(
            listOf(
                "decorated local function cannot be recursive — recursion would bypass its decorators",
            ),
            annotatorMessages(python),
        )
    }

    // ---- helpers -------------------------------------------------------------------------------

    private fun notebookJson(kernel: String, code: String): String =
        """
        {
         "cells": [
          {
           "cell_type": "code",
           "execution_count": null,
           "id": "1",
           "metadata": {},
           "outputs": [],
           "source": ["$code"]
          }
         ],
         "metadata": {"kernelspec": {"display_name": "$kernel", "language": "python", "name": "$kernel"}},
         "nbformat": 4,
         "nbformat_minor": 5
        }
        """.trimIndent()

    private fun twoCellNotebook(first: String, second: String): VirtualFile =
        myFixture.tempDirFixture.createFile(
            "two.ipynb",
            """
            {
             "cells": [
              {
               "cell_type": "code",
               "execution_count": null,
               "id": "1",
               "metadata": {},
               "outputs": [],
               "source": ["$first"]
              },
              {
               "cell_type": "code",
               "execution_count": null,
               "id": "2",
               "metadata": {},
               "outputs": [],
               "source": ["$second"]
              }
             ],
             "metadata": {"kernelspec": {"display_name": "eel", "language": "python", "name": "eel"}},
             "nbformat": 4,
             "nbformat_minor": 5
            }
            """.trimIndent(),
        )

    private var cellNotebookSeq = 0

    private fun cellsNotebook(kernel: String, vararg sources: String): VirtualFile {
        val cells = JsonArray()
        sources.forEachIndexed { index, source ->
            val cell = JsonObject()
            cell.addProperty("cell_type", "code")
            cell.add("execution_count", JsonNull.INSTANCE)
            cell.addProperty("id", "${index + 1}")
            cell.add("metadata", JsonObject())
            cell.add("outputs", JsonArray())
            cell.add("source", JsonArray().apply { add(source) })
            cells.add(cell)
        }
        val kernelspec = JsonObject().apply {
            addProperty("display_name", kernel)
            addProperty("language", "python")
            addProperty("name", kernel)
        }
        val root = JsonObject().apply {
            add("cells", cells)
            add("metadata", JsonObject().apply { add("kernelspec", kernelspec) })
            addProperty("nbformat", 4)
            addProperty("nbformat_minor", 5)
        }
        return myFixture.tempDirFixture.createFile("cells-${++cellNotebookSeq}.ipynb", root.toString())
    }

    private fun notebook(kernel: String, code: String): VirtualFile =
        myFixture.tempDirFixture.createFile("nb.ipynb", notebookJson(kernel, code))

    /** The Python plugin's view of a notebook: the whole notebook as cells of a Python dialect. */
    private fun pythonViewOf(vFile: VirtualFile): PsiFile {
        val files = PsiManager.getInstance(project).findViewProvider(vFile)?.allFiles
            ?: error("no view provider for $vFile")
        return files.filterIsInstance<PyFile>().single()
    }

}
