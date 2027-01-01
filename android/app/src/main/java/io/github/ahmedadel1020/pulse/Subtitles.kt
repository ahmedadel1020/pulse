package io.github.ahmedadel1020.pulse

import android.content.Context
import android.net.Uri
import android.os.Looper
import androidx.annotation.OptIn
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.MimeTypes
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.DefaultRenderersFactory
import androidx.media3.exoplayer.ForwardingRenderer
import androidx.media3.exoplayer.Renderer
import androidx.media3.exoplayer.audio.AudioSink
import androidx.media3.exoplayer.audio.DefaultAudioSink
import androidx.media3.exoplayer.text.TextOutput
import java.io.File
import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.Charset

/** Shows subtitles [delayMs] later than the file says, or earlier when negative, and plays sound through [sound]. */
@OptIn(UnstableApi::class)
class PulseRenderers(context: Context) : DefaultRenderersFactory(context) {
    @Volatile var delayMs = 0L
    val sound = SoundShaper()

    override fun buildAudioSink(context: Context, enableFloatOutput: Boolean, enableAudioTrackPlaybackParams: Boolean): AudioSink =
        DefaultAudioSink.Builder(context).setAudioProcessors(arrayOf(SoundProcessor(sound))).build()

    override fun buildTextRenderers(context: Context, output: TextOutput, outputLooper: Looper, extensionRendererMode: Int, out: ArrayList<Renderer>) {
        val plain = ArrayList<Renderer>()
        super.buildTextRenderers(context, output, outputLooper, extensionRendererMode, plain)
        plain.mapTo(out) { renderer ->
            object : ForwardingRenderer(renderer) {
                override fun render(positionUs: Long, elapsedRealtimeUs: Long) = super.render(positionUs - delayMs * 1000, elapsedRealtimeUs)
                override fun resetPosition(positionUs: Long) = super.resetPosition(positionUs - delayMs * 1000)
            }
        }
    }
}

/** Copies a subtitle file as UTF-8, which is all the player reads. Null when it is not a known kind or is too large. */
fun loadSubtitle(context: Context, uri: Uri, name: String): MediaItem.SubtitleConfiguration? {
    val mime = when (name.substringAfterLast('.', "").lowercase()) {
        "srt" -> MimeTypes.APPLICATION_SUBRIP
        "vtt" -> MimeTypes.TEXT_VTT
        "ass", "ssa" -> MimeTypes.TEXT_SSA
        else -> return null
    }
    val bytes = context.contentResolver.openInputStream(uri)?.use { it.readBytes() } ?: return null
    if (bytes.isEmpty() || bytes.size > 8 shl 20) return null
    val file = File(context.cacheDir, "subtitle-${System.currentTimeMillis()}")
    context.cacheDir.listFiles()?.forEach { if (it.name.startsWith("subtitle-")) it.delete() }
    file.writeText(decode(bytes))
    return MediaItem.SubtitleConfiguration.Builder(Uri.fromFile(file))
        .setMimeType(mime).setLabel(name).setId(LOADED).setSelectionFlags(C.SELECTION_FLAG_DEFAULT).build()
}

const val LOADED = "loaded"

private fun decode(bytes: ByteArray): String {
    if (bytes.size > 1 && bytes[0] == 0xFF.toByte() && bytes[1] == 0xFE.toByte()) return String(bytes, Charsets.UTF_16)
    if (bytes.size > 1 && bytes[0] == 0xFE.toByte() && bytes[1] == 0xFF.toByte()) return String(bytes, Charsets.UTF_16)
    return try {
        Charsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(bytes)).toString().removePrefix("\uFEFF")
    } catch (_: CharacterCodingException) {
        // Older files: Arabic when most letters are in runs, as in words without Latin ones; else Western.
        val high = bytes.count { it < 0 }
        val latin = bytes.count { it in 'a'.code..'z'.code }
        String(bytes, Charset.forName(if (high > latin) "windows-1256" else "windows-1252"))
    }
}
