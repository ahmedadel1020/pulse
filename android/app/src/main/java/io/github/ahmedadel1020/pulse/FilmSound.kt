package io.github.ahmedadel1020.pulse

import android.content.Context
import android.media.MediaCodec
import android.media.MediaExtractor
import android.media.MediaFormat
import android.net.Uri
import android.util.Log
import java.io.IOException
import java.nio.ByteOrder

/** Listens to audio track [track] of a film, counted from 0, apart from the player. Not for the main thread. */
class FilmSound(private val context: Context, private val uri: Uri, private val track: Int, private val duration: Long) {
    val levels = FloatArray((duration / 1000 * LEVELS_A_SECOND).toInt().coerceIn(0, 12 * 3600 * LEVELS_A_SECOND)) { UNHEARD - 1 }
    private val meter = SpeechMeter(levels)
    private var extractor: MediaExtractor? = null
    private var codec: MediaCodec? = null

    /** Hears one of the pieces of [speechPiece]. Returns false when the phone cannot decode the sound. */
    fun hear(piece: Int, stopped: () -> Boolean): Boolean = try {
        if (codec == null) open()
        val (from, to) = speechPiece(duration, piece)
        decode(extractor!!, codec!!, from * 1000, to * 1000, stopped)
        true
    } catch (e: IOException) { failed(e) } catch (e: RuntimeException) { failed(e) }

    private fun failed(e: Exception): Boolean {
        Log.w("PulseSpeech", e)
        return false
    }

    private fun open() {
        val from = MediaExtractor().also { extractor = it }
        from.setDataSource(context, uri, null)
        val sounds = (0 until from.trackCount).filter { from.getTrackFormat(it).getString(MediaFormat.KEY_MIME).orEmpty().startsWith("audio/") }
        val chosen = sounds.getOrNull(track) ?: throw IOException("no audio track $track")
        from.selectTrack(chosen)
        val format = from.getTrackFormat(chosen)
        codec = MediaCodec.createDecoderByType(format.getString(MediaFormat.KEY_MIME)!!).apply {
            configure(format, null, null, 0)
            start()
        }
    }

    private fun decode(from: MediaExtractor, codec: MediaCodec, start: Long, end: Long, stopped: () -> Boolean) {
        from.seekTo(start, MediaExtractor.SEEK_TO_PREVIOUS_SYNC)
        codec.flush()
        val info = MediaCodec.BufferInfo()
        var fed = false
        var samples = ShortArray(0)
        var quiet = 0
        // A decoder that gives nothing for this long is broken.
        while (!stopped() && quiet < 500) {
            if (!fed) {
                val into = codec.dequeueInputBuffer(0)
                if (into >= 0) {
                    val size = from.readSampleData(codec.getInputBuffer(into)!!, 0)
                    fed = size < 0 || from.sampleTime > end
                    if (fed) codec.queueInputBuffer(into, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM)
                    else codec.queueInputBuffer(into, 0, size, from.sampleTime, 0)
                    from.advance()
                }
            }
            val out = codec.dequeueOutputBuffer(info, 10_000)
            if (out < 0) { quiet++; continue }
            quiet = 0
            val format = codec.getOutputFormat(out)
            val sound = codec.getOutputBuffer(out)!!.order(ByteOrder.nativeOrder()).asShortBuffer()
            val size = info.size / 2
            if (samples.size < size) samples = ShortArray(size)
            sound.get(samples, 0, size)
            codec.releaseOutputBuffer(out, false)
            // The file may start a good deal before the piece.
            if (info.presentationTimeUs >= start - 1_000_000) meter.add(samples, size, format.getInteger(MediaFormat.KEY_CHANNEL_COUNT), format.getInteger(MediaFormat.KEY_SAMPLE_RATE), info.presentationTimeUs)
            if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) break
        }
        meter.finish()
    }

    fun close() {
        codec?.release()
        extractor?.release()
        codec = null
        extractor = null
    }
}
