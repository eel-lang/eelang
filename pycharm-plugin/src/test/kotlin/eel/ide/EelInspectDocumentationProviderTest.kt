package eel.ide

import com.fasterxml.jackson.databind.node.JsonNodeFactory
import com.google.gson.GsonBuilder
import com.google.gson.JsonArray
import com.google.gson.JsonNull
import com.google.gson.JsonObject
import com.intellij.jupyter.core.core.impl.file.BackedNotebookVirtualFile
import com.intellij.jupyter.core.executor.JupyterExecutionListener
import com.intellij.jupyter.core.jupyter.connections.execution.core.JupyterExecutionCallback
import com.intellij.jupyter.core.jupyter.connections.execution.core.JupyterNotebookSession
import com.intellij.jupyter.core.jupyter.connections.execution.message.JupyterMessage
import com.intellij.jupyter.core.jupyter.connections.execution.message.JupyterMessageBuilderBase
import com.intellij.jupyter.core.jupyter.connections.execution.message.JupyterMessageChannel
import com.intellij.jupyter.core.jupyter.connections.execution.message.JupyterMessageHeaderBuilderBase
import com.intellij.jupyter.core.jupyter.connections.execution.message.JupyterMessageId
import com.intellij.jupyter.core.jupyter.connections.execution.message.JupyterMessageType
import com.intellij.jupyter.core.jupyter.connections.execution.message.createProtocolSchema
import com.intellij.lang.LanguageDocumentation
import com.intellij.lang.documentation.CompositeDocumentationProvider
import com.intellij.lang.documentation.DocumentationProvider
import com.intellij.codeInsight.documentation.DocumentationManager
import com.jetbrains.python.PythonLanguage
import com.intellij.openapi.application.ApplicationManager
import com.intellij.openapi.extensions.ExtensionPointName
import com.intellij.openapi.vfs.VirtualFile
import com.intellij.psi.PsiElement
import com.intellij.psi.PsiManager
import com.intellij.testFramework.fixtures.BasePlatformTestCase
import com.jetbrains.python.psi.PyFile
import kotlinx.coroutines.runBlocking
import java.util.concurrent.TimeUnit
import javax.xml.parsers.DocumentBuilderFactory

class EelInspectDocumentationProviderTest : BasePlatformTestCase() {
    private val tracker = EelJupyterSessionTracker()
    private val provider = EelInspectDocumentationProvider()

    override fun tearDown() {
        try {
            EelInspectBridge.senderForTests = null
            tracker.sessions.clear()
        } finally {
            super.tearDown()
        }
    }

    // ---- registration and descriptors --------------------------------------------------

    fun test_provider_is_registered_for_python_and_listener_is_registered() {
        val stream = EelInspectDocumentationProvider::class.java.classLoader
            .getResourceAsStream("META-INF/plugin.xml")
            ?: error("plugin.xml not found on classpath")
        stream.use { input ->
            val doc = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(input)
            val nodes = doc.getElementsByTagName("documentationProvider")
            var found = false
            for (i in 0 until nodes.length) {
                val el = nodes.item(i)
                if (el.attributes.getNamedItem("language")?.nodeValue == "Python" &&
                    el.attributes.getNamedItem("implementationClass")?.nodeValue ==
                    "eel.ide.EelInspectDocumentationProvider"
                ) {
                    found = true
                }
            }
            assertTrue("documentationProvider for language=Python must be in plugin.xml", found)
        }

        assertTrue(
            DocumentationProvider.EP_NAME.extensionList.any {
                it is EelInspectDocumentationProvider
            },
        )

        // the EP PyCharm's hover / Quick Doc actually queries per language (LanguageDocumentation)
        val byLanguage = LanguageDocumentation.INSTANCE.forLanguage(PythonLanguage.getInstance())
        assertNotNull(byLanguage)
        if (byLanguage is CompositeDocumentationProvider) {
            val all = byLanguage.allProviders
            val idx = all.indexOfFirst { it is EelInspectDocumentationProvider }
            assertTrue("EelInspectDocumentationProvider must be in Python LanguageDocumentation: $all", idx >= 0)
            assertEquals("our provider must run before Python's default documentation", 0, idx)
        } else {
            assertTrue(byLanguage is EelInspectDocumentationProvider)
        }
        val listeners = ExtensionPointName.create<JupyterExecutionListener>(
            "com.intellij.jupyter.core.jupyterRuntimeListener",
        ).extensionList
        assertTrue(listeners.any { it is EelJupyterSessionTracker })
        assertTrue(listeners.any { it is EelJupyterExecutionListener })
    }

    fun test_provider_descriptors_reference_no_jupyter_types() {
        val cls = EelInspectDocumentationProvider::class.java
        assertFalse(cls.superclass.name.startsWith("com.intellij.jupyter"))
        for (itf in cls.interfaces) {
            assertFalse(itf.name.startsWith("com.intellij.jupyter"))
        }
        for (f in cls.declaredFields) {
            assertFalse("field type ${f.type.name}", f.type.name.startsWith("com.intellij.jupyter"))
        }
        for (m in cls.declaredMethods) {
            assertFalse("return type of $m", m.returnType.name.startsWith("com.intellij.jupyter"))
            for (p in m.parameterTypes) {
                assertFalse("param type of $m: ${p.name}", p.name.startsWith("com.intellij.jupyter"))
            }
            for (ex in m.exceptionTypes) {
                assertFalse("throws of $m: ${ex.name}", ex.name.startsWith("com.intellij.jupyter"))
            }
        }
        assertNotNull(cls.getMethod("generateDoc", PsiElement::class.java, PsiElement::class.java))
    }

    // ---- context, session, EDT and availability filtering ------------------------------

    fun test_null_for_eel_module_and_non_eel_notebook() {
        val eelPsi = myFixture.configureByText("module.eel", "x = 1\n")
        val eelLeaf = eelPsi.findElementAt(0)!!
        assertNull(runOffEdt { provider.generateDoc(eelLeaf, eelLeaf) })

        val pyNb = notebookFile("plain.ipynb", "python3", "c1", "x = 1")
        val pyLeaf = elementAtOffset(pyNb, nbTextIndex(pyNb, "x"))
        assertNull(runOffEdt { provider.generateDoc(pyLeaf, pyLeaf) })
    }

    fun test_null_when_session_absent_from_tracker_map_and_sender_not_called() {
        val nb = notebookFile("eel.ipynb", "eel", "c1", "y = x + 1")
        registerSession(nb) // then remove it: map must be empty
        tracker.sessions.clear()

        var senderCalled = false
        EelInspectBridge.senderForTests = { _, _, _ -> senderCalled = true }
        val el = elementAt(nb, "x")
        assertNull(runOffEdt { provider.generateDoc(el, el) })
        assertFalse(senderCalled)
    }

    fun test_null_on_edt_without_waiting_for_session() {
        assertTrue(ApplicationManager.getApplication().isDispatchThread)
        val nb = notebookFile("eel.ipynb", "eel", "c1", "y = x + 1")
        registerSession(nb)
        val el = elementAt(nb, "x")

        var senderCalled = false
        EelInspectBridge.senderForTests = { _, _, _ -> senderCalled = true }

        val start = System.nanoTime()
        val result = provider.generateDoc(el, el)
        val elapsedMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - start)
        assertNull(result)
        assertFalse(senderCalled)
        assertTrue("EDT call took too long: $elapsedMs ms", elapsedMs < 1000)
    }

    fun test_unavailable_jupyter_returns_null_without_touching_bridge() {
        val nb = notebookFile("eel.ipynb", "eel", "c1", "y = x + 1")
        registerSession(nb)
        val el = elementAt(nb, "x")

        var senderCalled = false
        val sentinel: suspend (
            JupyterNotebookSession,
            JupyterMessage,
            Array<JupyterExecutionCallback>,
        ) -> Unit = { _, _, _ -> senderCalled = true }
        EelInspectBridge.senderForTests = sentinel

        val unavailableProvider = object : EelInspectDocumentationProvider() {
            override fun isJupyterPluginAvailable(): Boolean = false
        }
        assertNull(runOffEdt { unavailableProvider.generateDoc(el, el) })
        assertFalse(senderCalled)
        assertTrue(EelInspectBridge.senderForTests === sentinel)
    }

    // ---- request contents, cursor_pos, cellId, callbacks, escaping ---------------------

    fun test_inspect_request_payload_and_reply_formatting() {
        val code = "label = '😀'\nout = label + x\n"
        val nb = notebookFileWithCells(
            name = "two.ipynb",
            cells = listOf(
                Triple("md-0", "markdown", "# header\n"),
                Triple("cell-a", "code", "x = 1\n"),
                Triple("cell-b", "code", code),
            ),
        )
        registerSession(nb)

        var seenCode: String? = null
        var seenCursor = -1
        var seenCellId: String? = null
        var seenDetail = -1
        var seenOmitIsArray = false
        var seenChannel: JupyterMessageChannel? = null

        EelInspectBridge.senderForTests = { _, msg, callbacks ->
            val c = msg.messageContent
            seenCode = c.get("code").asText()
            seenCursor = c.get("cursor_pos").asInt()
            seenCellId = c.get("metadata")?.get("cellId")?.asText()
            seenDetail = c.get("detail_level").asInt()
            seenOmitIsArray = c.get("omit_sections")?.isArray == true
            seenChannel = msg.channel
            callbacks.single().onInspectReply(
                inspectReply(parent = msg, text = "x = '<a&b>\"'  (In [1])"),
            )
        }

        val xOffset = nbTextIndex(nb, "out = label + x") + "out = label + ".length
        val xElement = elementAtOffset(nb, xOffset)
        assertEquals("x", xElement.text)

        val html = runOffEdt { provider.generateDoc(xElement, xElement) }
        assertNotNull(html)
        assertEquals("<pre>x = '&lt;a&amp;b&gt;&quot;'  (In [1])</pre>", html)
        assertFalse(html!!.contains("<a"))
        assertFalse(html.contains("&b"))
        assertTrue(html.startsWith("<pre>") && html.endsWith("</pre>"))

        assertEquals(code, seenCode)
        val xIdxInCode = code.lastIndexOf('x')
        assertEquals(code.codePointCount(0, xIdxInCode), seenCursor)
        assertEquals(xIdxInCode - 1, seenCursor) // emoji makes codePointCount differ from UTF-16 index
        assertEquals("cell-b", seenCellId)
        assertEquals(0, seenDetail)
        assertTrue(seenOmitIsArray)
        assertEquals(JupyterMessageChannel.SHELL, seenChannel)

        val hover = runOffEdt { provider.generateHoverDoc(xElement, xElement) }
        val quick = runOffEdt { provider.generateDoc(xElement, xElement) }
        assertEquals(hover, quick)
        assertEquals(html, hover)
    }

    fun test_hover_selection_pipeline_picks_our_doc_over_python_default() {
        val nb = notebookFileWithCells(
            name = "pipeline.ipynb",
            cells = listOf(
                Triple("a", "code", "x = 1\n"),
                Triple("b", "code", "y = x + 1\n"),
            ),
        )
        registerSession(nb)

        EelInspectBridge.senderForTests = { _, msg, callbacks ->
            callbacks.single().onInspectReply(
                inspectReply(parent = msg, text = "x = 1  (In [2])"),
            )
        }

        val xOffset = nbTextIndex(nb, "y = x") + "y = ".length
        val el = elementAtOffset(nb, xOffset)
        assertEquals("x", el.text)

        val providerFromPipeline = DocumentationManager.getProviderFromElement(el, el)
        assertNotNull(providerFromPipeline)
        val docText = runOffEdtString {
            providerFromPipeline.getDocumentationParts(el, el)?.doc
        }
        assertEquals("<pre>x = 1  (In [2])</pre>", docText)
    }

    fun test_found_false_missing_text_and_non_textual_values_return_null() {
        val nb = notebookFile("eel.ipynb", "eel", "c1", "y = x + 1")
        registerSession(nb)
        val el = elementAtOffset(nb, nbTextIndex(nb, "x"))

        EelInspectBridge.senderForTests = { _, msg, callbacks ->
            val content = JsonNodeFactory.instance.objectNode()
            content.put("found", false)
            content.putObject("data")
            callbacks.single().onInspectReply(rawInspectReply(msg, content))
        }
        assertNull(runOffEdt { provider.generateDoc(el, el) })

        EelInspectBridge.senderForTests = { _, msg, callbacks ->
            val content = JsonNodeFactory.instance.objectNode()
            content.put("found", true)
            content.putObject("data") // no text/plain
            callbacks.single().onInspectReply(rawInspectReply(msg, content))
        }
        assertNull(runOffEdt { provider.generateDoc(el, el) })

        EelInspectBridge.senderForTests = { _, msg, callbacks ->
            val content = JsonNodeFactory.instance.objectNode()
            content.put("found", true)
            content.putObject("data").put("text/plain", 12345) // not textual
            callbacks.single().onInspectReply(rawInspectReply(msg, content))
        }
        assertNull(runOffEdt { provider.generateDoc(el, el) })
    }

    fun test_foreign_parent_header_or_wrong_type_does_not_release_latch() {
        val nb = notebookFile("eel.ipynb", "eel", "c1", "y = x + 1")
        registerSession(nb)
        val el = elementAtOffset(nb, nbTextIndex(nb, "x"))

        EelInspectBridge.senderForTests = { _, msg, callbacks ->
            callbacks.single().onInspectReply(
                inspectReply(parent = null, text = "wrong = 1", foreignParentId = "foreign-msg-id"),
            )
            callbacks.single().onInspectReply(
                rawInspectReply(
                    msg,
                    JsonNodeFactory.instance.objectNode().apply {
                        put("found", true)
                        putObject("data").put("text/plain", "wrong_type = 2")
                    },
                    headerType = JupyterMessageType.EXECUTE_REPLY,
                ),
            )
        }
        val (timeoutResult, elapsed) = measureOffEdt { provider.generateDoc(el, el) }
        assertNull(timeoutResult)
        assertTrue("timeout took too long: ${elapsed}ms", elapsed < 3000)
        assertTrue("latch was released early by a foreign reply: ${elapsed}ms", elapsed >= 400)

        EelInspectBridge.senderForTests = { _, msg, callbacks ->
            callbacks.single().onInspectReply(
                inspectReply(parent = null, text = "wrong = 1", foreignParentId = "foreign-msg-id"),
            )
            callbacks.single().onInspectReply(
                inspectReply(parent = msg, text = "x = 42  (In [3])"),
            )
        }
        val (okResult, okElapsed) = measureOffEdt { provider.generateDoc(el, el) }
        assertEquals("<pre>x = 42  (In [3])</pre>", okResult)
        assertTrue("valid reply should not wait for timeout: ${okElapsed}ms", okElapsed < 400)
    }

    fun test_timeout_on_silent_sender_is_half_second() {
        val nb = notebookFile("eel.ipynb", "eel", "c1", "y = x + 1")
        registerSession(nb)
        val el = elementAtOffset(nb, nbTextIndex(nb, "x"))

        EelInspectBridge.senderForTests = { _, _, _ -> /* never calls onInspectReply */ }
        val (result, elapsed) = measureOffEdt { provider.generateDoc(el, el) }
        assertNull(result)
        assertTrue("expected >= 400 ms wait, got $elapsed", elapsed >= 400)
        assertTrue("expected < 3000 ms total, got $elapsed", elapsed < 3000)
    }

    // ---- session tracker map -------------------------------------------------------------

    fun test_tracker_session_lifecycle_map_updates() {
        val f1 = notebookFile("t1.ipynb", "eel", "a", "x = 1")
        val f2 = notebookFile("t2.ipynb", "eel", "b", "y = 2")
        val s1 = mockSession(f1)
        val s2 = mockSession(f2)
        val s1Replacement = mockSession(f1)

        runBlocking {
            tracker.sessionCreated(s1)
            tracker.sessionCreated(s2)
            assertTrue(tracker.sessions[f1] === s1)
            assertTrue(tracker.sessions[f2] === s2)

            tracker.sessionCreated(s1Replacement)
            assertTrue(tracker.sessions[f1] === s1Replacement)
            assertTrue(tracker.sessions[f2] === s2)

            // deleting the OLD session instance must not remove the replacement
            tracker.sessionDeleted(s1)
            assertTrue(tracker.sessions[f1] === s1Replacement)

            tracker.sessionDeleted(s2)
            assertNull(tracker.sessions[f2])
            assertTrue(tracker.sessions[f1] === s1Replacement)

            tracker.sessionWillTerminate(BackedNotebookVirtualFile.takeBackend(f1))
            assertNull(tracker.sessions[f1])
        }
    }

    // ---- helpers -------------------------------------------------------------------------

    private fun runOffEdtString(block: () -> String?): String? = runOffEdt(block)

    private fun runOffEdt(block: () -> String?): String? = measureOffEdt(block).first

    private fun measureOffEdt(block: () -> String?): Pair<String?, Long> {
        var result: String? = null
        var thrown: Throwable? = null
        var elapsedMs = -1L
        val t = Thread {
            val start = System.nanoTime()
            try {
                result = block()
            } catch (e: Throwable) {
                thrown = e
            } finally {
                elapsedMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - start)
            }
        }
        t.start()
        t.join(10_000)
        assertFalse("generateDoc did not finish within 10 s", t.isAlive)
        thrown?.let { throw AssertionError("generateDoc threw on background thread", it) }
        return result to elapsedMs
    }

    private fun registerSession(file: VirtualFile): JupyterNotebookSession {
        val session = mockSession(file)
        runBlocking { tracker.sessionCreated(session) }
        return session
    }

    private fun mockSession(file: VirtualFile): JupyterNotebookSession {
        val unsafeClass = Class.forName("sun.misc.Unsafe")
        val theUnsafe = unsafeClass.getDeclaredField("theUnsafe").apply { isAccessible = true }.get(null)
        val instance = unsafeClass.getMethod("allocateInstance", Class::class.java)
            .invoke(theUnsafe, JupyterNotebookSession::class.java)
        setField(instance, "virtualFile", BackedNotebookVirtualFile.takeBackend(file))
        setField(instance, "sessionId", "test-session-id")
        return instance as JupyterNotebookSession
    }

    private fun setField(target: Any, name: String, value: Any?) {
        val f = target.javaClass.getDeclaredField(name)
        f.isAccessible = true
        f.set(target, value)
    }

    private fun inspectReply(
        parent: JupyterMessage?,
        text: String,
        foreignParentId: String? = null,
    ): JupyterMessage {
        val content = JsonNodeFactory.instance.objectNode()
        content.put("found", true)
        content.putObject("data").put("text/plain", text)
        val schema = createProtocolSchema()
        val parentHeader = when {
            parent != null -> parent.header
            foreignParentId != null -> JupyterMessageHeaderBuilderBase(
                messageId = JupyterMessageId(foreignParentId),
                messageType = JupyterMessageType.INSPECT_REQUEST,
                schema = schema,
            ).build()
            else -> null
        }
        return JupyterMessageBuilderBase(
            JupyterMessageHeaderBuilderBase(
                messageId = JupyterMessageId("reply-" + System.nanoTime()),
                messageType = JupyterMessageType.INSPECT_REPLY,
                schema = schema,
            ).build(),
            parentHeader,
            emptyList(),
            content,
            JupyterMessageChannel.SHELL,
            schema,
        ).build()
    }

    private fun rawInspectReply(
        request: JupyterMessage,
        content: com.fasterxml.jackson.databind.node.ObjectNode,
        headerType: JupyterMessageType = JupyterMessageType.INSPECT_REPLY,
    ): JupyterMessage {
        val schema = createProtocolSchema()
        return JupyterMessageBuilderBase(
            JupyterMessageHeaderBuilderBase(
                messageId = JupyterMessageId("raw-reply-" + System.nanoTime()),
                messageType = headerType,
                schema = schema,
            ).build(),
            request.header,
            emptyList(),
            content,
            JupyterMessageChannel.SHELL,
            schema,
        ).build()
    }

    private fun notebookFile(
        name: String,
        kernel: String,
        cellId: String,
        code: String,
    ): VirtualFile = notebookFileWithCells(
        name,
        listOf(Triple(cellId, "code", code)),
        kernel = kernel,
    )

    private fun notebookFileWithCells(
        name: String,
        cells: List<Triple<String, String, String>>,
        kernel: String = "eel",
    ): VirtualFile {
        val root = JsonObject()
        val arr = JsonArray()
        for ((id, type, src) in cells) {
            val c = JsonObject()
            c.addProperty("cell_type", type)
            if (type == "code") {
                c.add("execution_count", JsonNull.INSTANCE)
                c.add("outputs", JsonArray())
            }
            c.addProperty("id", id)
            c.add("metadata", JsonObject())
            val s = JsonArray()
            s.add(src)
            c.add("source", s)
            arr.add(c)
        }
        root.add("cells", arr)
        val meta = JsonObject()
        val ks = JsonObject()
        ks.addProperty("display_name", kernel)
        ks.addProperty("language", "python")
        ks.addProperty("name", kernel)
        meta.add("kernelspec", ks)
        root.add("metadata", meta)
        root.addProperty("nbformat", 4)
        root.addProperty("nbformat_minor", 5)
        return myFixture.tempDirFixture.createFile(
            name, GsonBuilder().setPrettyPrinting().create().toJson(root),
        )
    }

    private fun pythonViewOf(vFile: VirtualFile): PyFile {
        val files = PsiManager.getInstance(project).findViewProvider(vFile)?.allFiles
            ?: error("no view provider for $vFile")
        return files.filterIsInstance<PyFile>().single()
    }

    private fun nbTextIndex(nb: VirtualFile, needle: String): Int {
        val text = pythonViewOf(nb).text
        val idx = text.indexOf(needle)
        assertTrue("needle $needle not found in notebook text: $text", idx >= 0)
        return idx
    }

    private fun elementAt(nb: VirtualFile, needle: String): PsiElement =
        elementAtOffset(nb, nbTextIndex(nb, needle))

    private fun elementAtOffset(nb: VirtualFile, offset: Int): PsiElement =
        pythonViewOf(nb).findElementAt(offset) ?: error("no element at offset $offset")
}
