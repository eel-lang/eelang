package eel.ide

import com.fasterxml.jackson.databind.node.JsonNodeFactory
import com.intellij.jupyter.core.core.impl.file.BackedNotebookVirtualFile
import com.intellij.jupyter.core.jupyter.connections.execution.core.JupyterExecutionCallback
import com.intellij.jupyter.core.jupyter.connections.execution.core.JupyterNotebookSession
import com.intellij.jupyter.core.jupyter.connections.execution.message.JupyterMessage
import com.intellij.jupyter.core.jupyter.connections.execution.message.JupyterMessageBuilderBase
import com.intellij.jupyter.core.jupyter.connections.execution.message.JupyterMessageChannel
import com.intellij.jupyter.core.jupyter.connections.execution.message.JupyterMessageType
import com.intellij.jupyter.core.jupyter.connections.execution.message.createHeader
import com.intellij.jupyter.core.jupyter.connections.execution.message.createProtocolSchema
import com.intellij.notebooks.jupyter.core.jupyter.CellType
import com.intellij.notebooks.visualization.NotebookCellLines
import com.intellij.notebooks.visualization.NotebookCellLinesProvider
import com.intellij.openapi.application.ApplicationManager
import com.intellij.openapi.editor.Document
import com.intellij.openapi.fileEditor.FileDocumentManager
import com.intellij.openapi.project.Project
import com.intellij.openapi.util.TextRange
import com.intellij.openapi.vfs.VirtualFile
import com.intellij.psi.PsiDocumentManager
import com.intellij.psi.PsiElement
import com.intellij.psi.PsiFile
import com.intellij.psi.templateLanguages.OuterLanguageElement
import com.jetbrains.python.psi.PyStatement
import kotlinx.coroutines.runBlocking
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference

/**
 * Jupyter-facing part of hover value hints (spec.md §27.4). Loaded only by
 * `EelInspectDocumentationProvider` after `intellij.jupyter` availability is confirmed.
 */
object EelInspectBridge {
    /** Test seam replacing only the transport call; request building and callback run for real. */
    @Volatile
    internal var senderForTests:
        (suspend (JupyterNotebookSession, JupyterMessage, Array<JupyterExecutionCallback>) -> Unit)? = null

    private class CellRequest(
        val code: String,
        val offsetInCode: Int,
        val cellId: String?,
    )

    private class PreparedInspect(
        val session: JupyterNotebookSession,
        val code: String,
        val cursorPos: Int,
        val cellId: String?,
    )

    private data class LocatedInterval(
        val interval: NotebookCellLines.Interval,
        val contentRange: TextRange,
        val indexAmongCode: Int,
    )

    @JvmStatic
    fun generateInspectDoc(
        element: PsiElement,
        originalElement: PsiElement?,
        notebookFile: VirtualFile,
    ): String? {
        return try {
            val prepared = ApplicationManager.getApplication().runReadAction<PreparedInspect?> {
                prepareInspect(element, originalElement, notebookFile)
            } ?: return null
            // Send and wait outside the read action: never hold a model lock over IPC/latch waits.
            val plain = sendInspectAndAwait(
                prepared.session, prepared.code, prepared.cursorPos, prepared.cellId,
            ) ?: return null
            "<pre>" + escapeInspectHtml(plain) + "</pre>"
        } catch (t: Throwable) {
            null
        }
    }

    private fun prepareInspect(
        element: PsiElement,
        originalElement: PsiElement?,
        notebookFile: VirtualFile,
    ): PreparedInspect? {
        val target = originalElement ?: element
        val session = EelJupyterSessionTracker.sessionFor(notebookFile)
            ?: EelJupyterSessionTracker.sessionFor(resolveBackendFile(notebookFile))
            ?: return null
        val project = element.project
        val psiFile = element.containingFile ?: target.containingFile
        val document = findDocument(project, notebookFile, psiFile) ?: return null
        val cell = findCellRequest(
            project,
            document,
            notebookFile,
            target.textRange,
            element.textRange,
            psiFile,
        ) ?: return null
        if (cell.code.isEmpty()) return null
        val offset = cell.offsetInCode.coerceIn(0, cell.code.length - 1)
        val cursorPos = cell.code.codePointCount(0, offset)
        return PreparedInspect(session, cell.code, cursorPos, cell.cellId)
    }

    internal fun escapeInspectHtml(text: String): String {
        val sb = StringBuilder(text.length + 16)
        for (ch in text) {
            when (ch) {
                '&' -> sb.append("&amp;")
                '<' -> sb.append("&lt;")
                '>' -> sb.append("&gt;")
                '"' -> sb.append("&quot;")
                else -> sb.append(ch)
            }
        }
        return sb.toString()
    }

    private fun resolveBackendFile(vf: VirtualFile): VirtualFile =
        try {
            BackedNotebookVirtualFile.takeIfBacked(vf)?.file ?: vf
        } catch (t: Throwable) {
            vf
        }

    private fun findDocument(
        project: Project,
        notebookFile: VirtualFile,
        psiFile: PsiFile?,
    ): Document? {
        val manager = FileDocumentManager.getInstance()
        val psiDoc = psiFile?.let {
            runCatching { PsiDocumentManager.getInstance(project).getDocument(it) }.getOrNull()
        }
        if (psiDoc != null) return psiDoc
        val candidates = listOfNotNull(
            runCatching { manager.getDocument(notebookFile) }.getOrNull(),
            psiFile?.virtualFile?.let { vf ->
                runCatching { manager.getDocument(vf) }.getOrNull()
            },
        )
        return candidates.firstOrNull()
    }

    private fun findCellRequest(
        project: Project,
        document: Document,
        notebookFile: VirtualFile,
        targetRange: TextRange?,
        elementRange: TextRange?,
        psiFile: PsiFile?,
    ): CellRequest? {
        val fromLines = findCellRequestFromCellLines(project, document, notebookFile, targetRange, elementRange)
        if (fromLines != null) return fromLines
        return findCellRequestFromPsi(document, notebookFile, psiFile, targetRange ?: elementRange)
    }

    private fun findCellRequestFromCellLines(
        project: Project,
        document: Document,
        notebookFile: VirtualFile,
        targetRange: TextRange?,
        elementRange: TextRange?,
    ): CellRequest? {
        val cellLines = try {
            val companion = NotebookCellLines.Companion
            if (!companion.hasSupport(document)) {
                NotebookCellLinesProvider.Companion.install(project, document)
            }
            if (!companion.hasSupport(document)) return null
            companion.get(document)
        } catch (t: Throwable) {
            null
        } ?: return null

        val intervals = try {
            cellLines.intervals.filter { it.type == CellType.CODE }
        } catch (t: Throwable) {
            return null
        }
        if (intervals.isEmpty()) return null

        val located = mutableListOf<LocatedInterval>()
        for ((idx, interval) in intervals.withIndex()) {
            try {
                if (interval.contentLines.isEmpty()) continue
                val range = interval.getContentRange(document)
                located += LocatedInterval(interval, range, idx)
            } catch (t: Throwable) {
                continue
            }
        }

        val anchorOffsets = listOfNotNull(targetRange?.startOffset, elementRange?.startOffset)
        val hit = anchorOffsets.firstNotNullOfOrNull { off ->
            located.firstOrNull { off >= it.contentRange.startOffset && off <= it.contentRange.endOffset }
        } ?: return null

        val code = try {
            hit.interval.getContentText(document).toString()
        } catch (t: Throwable) {
            return null
        }
        if (code.isEmpty()) return null

        val rangeAtOffset = targetRange ?: elementRange
        val startRel = ((rangeAtOffset?.startOffset ?: hit.contentRange.startOffset) - hit.contentRange.startOffset)
            .coerceIn(0, code.length)
        val endRel = ((rangeAtOffset?.endOffset ?: hit.contentRange.endOffset) - hit.contentRange.startOffset)
            .coerceIn(0, code.length)
        val offsetInCode = if (endRel > startRel) {
            minOf(startRel + 1, endRel - 1).coerceIn(0, code.length - 1)
        } else {
            minOf(startRel, maxOf(0, code.length - 1))
        }

        val cellId = resolveCellId(notebookFile, hit.indexAmongCode)
        return CellRequest(code, offsetInCode, cellId)
    }

    private fun resolveCellId(
        notebookFile: VirtualFile,
        codeIndexAmongCodeCells: Int,
    ): String? {
        return try {
            val ids = readCodeCellIds(notebookFile)
            ids.getOrNull(codeIndexAmongCodeCells)?.takeIf { !it.isNullOrEmpty() }
        } catch (t: Throwable) {
            null
        }
    }

    private fun readCodeCellIds(vf: VirtualFile): List<String?> {
        val result = mutableListOf<String?>()
        val reader = com.google.gson.stream.JsonReader(
            java.io.InputStreamReader(vf.inputStream, Charsets.UTF_8),
        ).apply { strictness = com.google.gson.Strictness.LENIENT }
        reader.use { r ->
            if (r.peek() != com.google.gson.stream.JsonToken.BEGIN_OBJECT) return emptyList()
            r.beginObject()
            while (r.hasNext()) {
                if (r.nextName() != "cells") {
                    r.skipValue()
                    continue
                }
                if (r.peek() != com.google.gson.stream.JsonToken.BEGIN_ARRAY) {
                    r.skipValue()
                    continue
                }
                r.beginArray()
                while (r.hasNext()) {
                    var cellType: String? = null
                    var cellId: String? = null
                    if (r.peek() == com.google.gson.stream.JsonToken.BEGIN_OBJECT) {
                        r.beginObject()
                        while (r.hasNext()) {
                            when (r.nextName()) {
                                "cell_type" ->
                                    if (r.peek() == com.google.gson.stream.JsonToken.STRING) {
                                        cellType = r.nextString()
                                    } else r.skipValue()
                                "id" ->
                                    if (r.peek() == com.google.gson.stream.JsonToken.STRING) {
                                        cellId = r.nextString()
                                    } else r.skipValue()
                                else -> r.skipValue()
                            }
                        }
                        r.endObject()
                    } else {
                        r.skipValue()
                    }
                    if (cellType == "code") result += cellId
                }
                r.endArray()
            }
            r.endObject()
        }
        return result
    }

    private fun findCellRequestFromPsi(
        document: Document,
        notebookFile: VirtualFile,
        psiFile: PsiFile?,
        targetRange: TextRange?,
    ): CellRequest? {
        val file = psiFile ?: return null
        val anchor = targetRange?.startOffset ?: return null
        val cellStatements = mutableListOf<MutableList<PsiElement>>()
        var current = mutableListOf<PsiElement>()
        for (child in file.children) {
            if (child is OuterLanguageElement) {
                if (current.isNotEmpty()) {
                    cellStatements += current
                    current = mutableListOf()
                }
            } else if (child is PyStatement) {
                current += child
            }
        }
        if (current.isNotEmpty()) cellStatements += current

        for ((idx, stmts) in cellStatements.withIndex()) {
            val first = stmts.first()
            val last = stmts.last()
            val lineFirst = document.getLineNumber(first.textRange.startOffset)
            val lineLast = document.getLineNumber(last.textRange.endOffset)
            val start = document.getLineStartOffset(lineFirst)
            val end = document.getLineEndOffset(lineLast)
            if (anchor !in start..end) continue
            val code = document.getText(TextRange(start, end))
            if (code.isEmpty()) return null
            val s = (targetRange.startOffset - start).coerceIn(0, code.length)
            val e = (targetRange.endOffset - start).coerceIn(0, code.length)
            val offsetInCode = if (e > s) {
                minOf(s + 1, e - 1).coerceIn(0, code.length - 1)
            } else {
                minOf(s, maxOf(0, code.length - 1))
            }
            return CellRequest(code, offsetInCode, resolveCellId(notebookFile, idx))
        }
        return null
    }

    private fun sendInspectAndAwait(
        session: JupyterNotebookSession,
        code: String,
        cursorPos: Int,
        cellId: String?,
    ): String? {
        val schema = createProtocolSchema()
        val header = createHeader(session.sessionId, JupyterMessageType.INSPECT_REQUEST, schema)
        val ourMsgId = header.messageId.id

        val content = JsonNodeFactory.instance.objectNode()
        content.put("code", code)
        content.put("cursor_pos", cursorPos)
        content.put("detail_level", 0)
        content.putArray("omit_sections")
        val metadata = content.putObject("metadata")
        if (!cellId.isNullOrEmpty()) metadata.put("cellId", cellId)

        val message = JupyterMessageBuilderBase(
            header,
            null,
            emptyList(),
            content,
            JupyterMessageChannel.SHELL,
            schema,
        ).build()

        val latch = CountDownLatch(1)
        val result = AtomicReference<JupyterMessage?>(null)
        val callback = object : JupyterExecutionCallback {
            override fun onInspectReply(message: JupyterMessage) {
                try {
                    if (message.header.messageType != JupyterMessageType.INSPECT_REPLY) return
                    val parentHeader = message.parentHeader ?: return
                    if (parentHeader.messageId.id != ourMsgId) return
                    if (result.compareAndSet(null, message)) {
                        latch.countDown()
                    }
                } catch (t: Throwable) {
                    // malformed callbacks are ignored; the latch simply times out
                }
            }
        }

        runBlocking {
            val overrideSender = senderForTests
            if (overrideSender != null) {
                overrideSender(session, message, arrayOf(callback))
            } else {
                session.sendMessage(message, *arrayOf(callback))
            }
        }

        if (!latch.await(500, TimeUnit.MILLISECONDS)) return null
        val reply = result.get() ?: return null
        val replyContent = reply.messageContent
        if (replyContent.get("found")?.asBoolean(false) != true) return null
        val data = replyContent.get("data") ?: return null
        if (!data.isObject) return null
        val plain = data.get("text/plain") ?: return null
        if (!plain.isTextual) return null
        return plain.asText()
    }
}
