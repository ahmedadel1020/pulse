package io.github.ahmedadel1020.pulse

import android.os.Handler
import android.os.Looper
import androidx.annotation.OptIn
import androidx.media3.common.C
import androidx.media3.common.Format
import androidx.media3.common.MimeTypes
import androidx.media3.common.text.Cue
import androidx.media3.common.text.CueGroup
import androidx.media3.common.util.UnstableApi
import androidx.media3.decoder.DecoderInputBuffer
import androidx.media3.exoplayer.BaseRenderer
import androidx.media3.exoplayer.Renderer
import androidx.media3.exoplayer.RendererCapabilities
import androidx.media3.exoplayer.source.MediaSource
import androidx.media3.exoplayer.text.TextOutput
import androidx.media3.extractor.text.CueDecoder

/**
 * Shows subtitles, with a delay that [DELAY] changes. The player's own renderer forgets each line
 * as soon as it has passed, so another delay would take a jump, which stops the picture and the sound. This
 * one keeps the lines of the last while, and a new delay shows at once.
 */
@OptIn(UnstableApi::class)
class CueRenderer(private val output: TextOutput, looper: Looper?, type: Int = C.TRACK_TYPE_TEXT) : BaseRenderer(type) {
    private val main = looper?.let { Handler(it) }
    private val buffer = DecoderInputBuffer(DecoderInputBuffer.BUFFER_REPLACEMENT_MODE_NORMAL)
    private val decoder = CueDecoder()
    private val timeline = CueTimeline<Cue>()
    /** Each line takes the place of the one before, as in most subtitles that are pictures. */
    private var alone = false
    private var ended = false
    private var delayUs = 0L
    @Volatile private var positionUs = 0L
    /** The files that were read from, usually one, and near its end the next one as well. */
    @Volatile private var streams = emptyList<CueStream>()
    private var shown: List<Cue> = emptyList()

    /** The lines of the file that plays, each with its time in that file. */
    fun lines() = linesOfFile(timeline.all(), streams, positionUs)

    override fun getName() = "CueRenderer"

    override fun supportsFormat(format: Format): Int = RendererCapabilities.create(
        when {
            // That one gets its track from PulseTracks.
            trackType == SECOND_SUBTITLES -> C.FORMAT_UNSUPPORTED_TYPE
            format.sampleMimeType != MimeTypes.APPLICATION_MEDIA3_CUES -> C.FORMAT_UNSUPPORTED_TYPE
            format.cryptoType != C.CRYPTO_TYPE_NONE -> C.FORMAT_UNSUPPORTED_DRM
            else -> C.FORMAT_HANDLED
        },
    )

    override fun onStreamChanged(formats: Array<Format>, startPositionUs: Long, offsetUs: Long, id: MediaSource.MediaPeriodId) {
        streams = streams.filter { it.zero != offsetUs } + CueStream(startPositionUs, offsetUs)
        alone = formats[0].cueReplacementBehavior == Format.CUE_REPLACEMENT_BEHAVIOR_REPLACE
        ended = false
    }

    override fun onPositionReset(positionUs: Long, joining: Boolean) {
        timeline.clear()
        ended = false
        this.positionUs = positionUs
        show(emptyList())
    }

    override fun onDisabled() {
        streams = emptyList()
        timeline.clear()
        show(emptyList())
    }

    override fun render(positionUs: Long, elapsedRealtimeUs: Long) {
        this.positionUs = positionUs
        // A whole subtitle file is there at once, and reading it all would hold up the picture.
        var left = 50
        while (!ended && left-- > 0) {
            buffer.clear()
            val read = readSource(formatHolder, buffer, 0)
            if (read == C.RESULT_NOTHING_READ) break
            if (read != C.RESULT_BUFFER_READ) continue
            ended = buffer.isEndOfStream
            if (ended) break
            buffer.flip()
            val data = buffer.data ?: continue
            val line = decoder.decode(buffer.timeUs, data.array(), data.arrayOffset(), data.limit())
            timeline.add(line.cues, line.startTimeUs, line.endTimeUs.takeIf { it != C.TIME_UNSET }, alone)
        }
        timeline.forgetBefore(positionUs - KEPT_US - maxOf(delayUs, 0))
        show(timeline.at(positionUs - delayUs))
    }

    override fun handleMessage(type: Int, message: Any?) {
        if (type != DELAY) return super.handleMessage(type, message)
        delayUs = (message as Long) * 1000
        // While paused, the player renders only once a second.
        if (state != Renderer.STATE_DISABLED) show(timeline.at(positionUs - delayUs))
    }

    /** Subtitles never hold up the picture or the next file. */
    override fun isReady() = true
    override fun isEnded() = true

    private fun show(cues: List<Cue>) {
        if (cues == shown) return
        shown = cues
        val group = CueGroup(cues, positionUs)
        if (main == null) tell(group) else main.post { tell(group) }
    }

    @Suppress("DEPRECATION")
    private fun tell(group: CueGroup) {
        output.onCues(group.cues)
        output.onCues(group)
    }

    companion object {
        /** A message with the delay as a [Long]. */
        const val DELAY = Renderer.MSG_CUSTOM_BASE + 7
        /** More than anyone corrects at once. */
        private const val KEPT_US = 30_000_000L
    }
}

/** A file in the player's own time, which goes on over all files and does not begin at zero: it is read from [from], and its beginning is at [zero]. */
class CueStream(val from: Long, val zero: Long)

/** Those of [all] that belong to the file that plays at [now], with their times in that file. */
fun <T> linesOfFile(all: List<Pair<Long, T>>, streams: List<CueStream>, now: Long): List<Pair<Long, T>> {
    // Before the place where the first one was opened, it is still that one.
    val i = streams.indexOfLast { it.from <= now }.coerceAtLeast(0)
    val file = streams.getOrNull(i) ?: return emptyList()
    val end = streams.getOrNull(i + 1)?.zero ?: Long.MAX_VALUE
    return all.filter { it.first in file.zero until end }.map { it.first - file.zero to it.second }
}

/** The subtitle lines of a file that were read, in the order of their times. The player reads on a thread of its own. */
class CueTimeline<T> {
    private class Line<T>(val content: List<T>, val from: Long, var to: Long)

    private val lines = ArrayList<Line<T>>()

    /** When each line starts, and what it is. */
    @Synchronized fun all(): List<Pair<Long, List<T>>> = lines.map { it.from to it.content }

    /** When each line starts and ends. */
    @Synchronized fun spans(): List<Pair<Long, Long>> = lines.map { it.from to it.to }

    /** [to] is null for a line that stays. With [alone], the line before it goes when this one comes. */
    @Synchronized fun add(content: List<T>, from: Long, to: Long?, alone: Boolean) {
        var place = lines.size
        while (place > 0 && lines[place - 1].from > from) place--
        if (alone && place > 0) lines[place - 1].to = minOf(lines[place - 1].to, from)
        lines.add(place, Line(content, from, to ?: Long.MAX_VALUE))
    }

    @Synchronized fun clear() = lines.clear()

    /** The same lines at other times. */
    @Synchronized fun moved(time: (Long) -> Long): CueTimeline<T> {
        val out = CueTimeline<T>()
        for (line in lines) out.lines += Line(line.content, time(line.from), if (line.to == Long.MAX_VALUE) line.to else time(line.to))
        return out
    }

    @Synchronized fun at(time: Long): List<T> {
        val shown = ArrayList<T>()
        for (line in lines) {
            if (line.from > time) break
            if (time < line.to) shown += line.content
        }
        return shown
    }

    /** Forgets the first lines, as far as they were over before [time]. */
    @Synchronized fun forgetBefore(time: Long) {
        while (lines.isNotEmpty() && lines[0].to < time) lines.removeAt(0)
    }
}
