package com.quantummindnetwork.vaanisetu

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.OpenableColumns
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.ByteArrayOutputStream

class MainActivity : FlutterActivity() {
    companion object {
        private const val CHANNEL_NAME = "com.quantummindnetwork.vaanisetu/os_intents"
        private const val MAX_SHARED_BYTES = 15 * 1024 * 1024
    }

    private var intentChannel: MethodChannel? = null
    private var pendingIntentPayload: Map<String, Any?>? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (pendingIntentPayload == null) {
            pendingIntentPayload = extractSharePayload(intent)
        }
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        val channel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, CHANNEL_NAME)
        intentChannel = channel
        if (pendingIntentPayload == null) {
            pendingIntentPayload = extractSharePayload(intent)
        }
        channel.setMethodCallHandler { call, result ->
            when (call.method) {
                "consumeInitialIntent" -> {
                    val payload = pendingIntentPayload
                    pendingIntentPayload = null
                    result.success(payload)
                }
                else -> result.notImplemented()
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        val payload = extractSharePayload(intent) ?: return
        val channel = intentChannel
        if (channel != null) {
            channel.invokeMethod("onSharedIntent", payload)
        } else {
            pendingIntentPayload = payload
        }
    }

    private fun extractSharePayload(intent: Intent?): Map<String, Any?>? {
        if (intent == null) return null
        val action = intent.action ?: return null

        if (action == Intent.ACTION_PROCESS_TEXT) {
            val selectedText = intent.getCharSequenceExtra(Intent.EXTRA_PROCESS_TEXT)?.toString()?.trim()
            if (!selectedText.isNullOrEmpty()) {
                return mapOf(
                    "kind" to "text",
                    "mimeType" to "text/plain",
                    "filename" to "selected_text.txt",
                    "text" to selectedText
                )
            }
            return null
        }

        if (action != Intent.ACTION_SEND) return null

        val streamUri: Uri? = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            intent.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java)
        } else {
            @Suppress("DEPRECATION")
            intent.getParcelableExtra(Intent.EXTRA_STREAM)
        }

        if (streamUri != null) {
            val mime = (intent.type ?: contentResolver.getType(streamUri) ?: "application/octet-stream").lowercase()
            val filename = resolveDisplayName(streamUri, mime)
            val bytes = readBoundedUriBytes(streamUri) ?: return mapOf(
                "kind" to "error",
                "error" to "Shared file exceeds 15 MiB cap or permission expired."
            )
            val kind = when {
                mime.startsWith("audio/") ||
                    filename.endsWith(".wav") ||
                    filename.endsWith(".ogg") ||
                    filename.endsWith(".opus") ||
                    filename.endsWith(".mp3") ||
                    filename.endsWith(".m4a") ||
                    filename.endsWith(".webm") -> "audio"
                else -> "document"
            }
            return mapOf(
                "kind" to kind,
                "mimeType" to mime,
                "filename" to filename,
                "bytes" to bytes
            )
        }

        val sharedText = intent.getStringExtra(Intent.EXTRA_TEXT)?.trim()
        if (!sharedText.isNullOrEmpty()) {
            return mapOf(
                "kind" to "text",
                "mimeType" to "text/plain",
                "filename" to "shared_text.txt",
                "text" to sharedText
            )
        }

        return null
    }

    private fun resolveDisplayName(uri: Uri, mime: String): String {
        var resolved: String? = null
        try {
            contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { cursor ->
                if (cursor.moveToFirst()) {
                    val idx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                    if (idx >= 0) {
                        resolved = cursor.getString(idx)
                    }
                }
            }
        } catch (_: SecurityException) {
            resolved = null
        }
        val fallbackExt = when {
            mime == "application/pdf" -> "pdf"
            mime.startsWith("image/png") -> "png"
            mime.startsWith("image/") -> "jpg"
            mime.contains("ogg") || mime.contains("opus") -> "ogg"
            mime.contains("mpeg") || mime.contains("mp3") -> "mp3"
            mime.contains("mp4") || mime.contains("m4a") -> "m4a"
            mime.startsWith("audio/") -> "wav"
            else -> "bin"
        }
        val clean = (resolved ?: uri.lastPathSegment ?: "shared.$fallbackExt")
            .replace('/', '_')
            .replace('\\', '_')
            .trim()
        return if (clean.isEmpty()) "shared.$fallbackExt" else clean
    }

    private fun readBoundedUriBytes(uri: Uri): ByteArray? {
        return try {
            contentResolver.openInputStream(uri)?.use { input ->
                val out = ByteArrayOutputStream()
                val buf = ByteArray(16 * 1024)
                var total = 0
                while (true) {
                    val read = input.read(buf)
                    if (read <= 0) break
                    total += read
                    if (total > MAX_SHARED_BYTES) {
                        return null
                    }
                    out.write(buf, 0, read)
                }
                if (out.size() == 0) null else out.toByteArray()
            }
        } catch (_: Exception) {
            null
        }
    }
}
