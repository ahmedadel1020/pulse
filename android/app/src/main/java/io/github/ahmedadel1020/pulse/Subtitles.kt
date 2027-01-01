package io.github.ahmedadel1020.pulse

import android.content.Context
import android.net.Uri
import android.os.Looper
import androidx.annotation.OptIn
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.MimeTypes
import androidx.media3.common.text.Cue
import androidx.media3.common.text.CueGroup
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.DefaultRenderersFactory
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.Renderer
import androidx.media3.exoplayer.audio.AudioSink
import androidx.media3.exoplayer.audio.DefaultAudioSink
import androidx.media3.exoplayer.text.TextOutput
import androidx.media3.extractor.text.SubtitleParser
import androidx.media3.extractor.text.subrip.SubripParser
import androidx.media3.extractor.text.webvtt.WebvttParser
import java.io.File
import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.Charset

/** Plays sound through [sound], and shows subtitles with a delay that can change at any time. [drawSecond] gets other ones. */
@OptIn(UnstableApi::class)
class PulseRenderers(context: Context, private val drawSecond: (List<Cue>) -> Unit) : DefaultRenderersFactory(context) {
    val sound = SoundShaper()
    private var cues: CueRenderer? = null
    private var second: CueRenderer? = null
    var delayMs = 0L
        private set
    var secondDelayMs = 0L
        private set
    /** What was read of the subtitles in the file, around the current place. */
    val lines get() = cues?.timeline
    val secondLines get() = second?.timeline

    override fun buildAudioSink(context: Context, enableFloatOutput: Boolean, enableAudioTrackPlaybackParams: Boolean): AudioSink =
        DefaultAudioSink.Builder(context).setAudioProcessors(arrayOf(SoundProcessor(sound))).build()

    override fun buildTextRenderers(context: Context, output: TextOutput, outputLooper: Looper, extensionRendererMode: Int, out: ArrayList<Renderer>) {
        // The first one that knows a format gets it. The player's own is left with the captions of TV streams.
        cues = CueRenderer(output, outputLooper).also { out.add(it) }
        val above = object : TextOutput {
            override fun onCues(group: CueGroup) = drawSecond(group.cues)
        }
        second = CueRenderer(above, outputLooper, SECOND_SUBTITLES).also { out.add(it) }
        super.buildTextRenderers(context, output, outputLooper, extensionRendererMode, out)
    }

    /** Shows subtitles [ms] later than the file says, or earlier when negative. */
    fun delaySubtitles(player: ExoPlayer, ms: Long) {
        delayMs = ms
        cues?.let { player.createMessage(it).setType(CueRenderer.DELAY).setPayload(ms).send() }
    }

    fun delaySecond(player: ExoPlayer, ms: Long) {
        secondDelayMs = ms
        second?.let { player.createMessage(it).setType(CueRenderer.DELAY).setPayload(ms).send() }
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

/** The lines of a downloaded .srt or .vtt file, in microseconds. Null when there are none. */
@OptIn(UnstableApi::class)
fun readCues(bytes: ByteArray): CueTimeline<Cue>? = try {
    val text = decode(bytes)
    val plain = text.toByteArray()
    val parser = if (text.startsWith("WEBVTT")) WebvttParser() else SubripParser()
    val lines = CueTimeline<Cue>()
    var any = false
    parser.parse(plain, 0, plain.size, SubtitleParser.OutputOptions.allCues()) {
        if (it.cues.isNotEmpty() && it.startTimeUs != C.TIME_UNSET) {
            any = true
            lines.add(it.cues, it.startTimeUs, it.endTimeUs.takeIf { end -> end != C.TIME_UNSET }, alone = false)
        }
    }
    lines.takeIf { any }
} catch (_: RuntimeException) { null }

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
