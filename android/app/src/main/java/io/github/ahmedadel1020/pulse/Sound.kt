package io.github.ahmedadel1020.pulse

import android.util.Log
import androidx.annotation.OptIn
import androidx.media3.common.C
import androidx.media3.common.audio.AudioProcessor.AudioFormat
import androidx.media3.common.audio.AudioProcessor.UnhandledAudioFormatException
import androidx.media3.common.audio.BaseAudioProcessor
import androidx.media3.common.util.UnstableApi
import java.nio.ByteBuffer
import kotlin.math.abs
import kotlin.math.exp
import kotlin.math.max

/**
 * Delays 16-bit sound, changes its tone, and makes it louder. The player counts what comes out of here as time that has passed, so
 * silence at the start makes the sound late, and leaving out the start makes it early.
 */
class SoundShaper {
    /** Above zero, sound plays later. Takes effect at the next [start], which every seek brings. */
    @Volatile var delayMs = 0L
    /** 1 for the loudness of the file. */
    @Volatile var boost = 1f
    val equalizer = Equalizer()

    private var channels = 1
    private var silence = 0L
    private var skip = 0L
    private var gain = 1f
    private var limit = 1f
    private var release = 0f
    private var frame = FloatArray(1)

    fun start(rate: Int, channels: Int) {
        this.channels = channels
        val bytes = abs(delayMs) * rate / 1000 * channels * 2
        silence = if (delayMs > 0) bytes else 0
        skip = if (delayMs < 0) bytes else 0
        gain = boost
        limit = 1f
        frame = FloatArray(channels)
        equalizer.start(rate, channels)
        release = 1 - exp(-1f / (0.15f * rate))
    }

    /** Takes some of [input], and writes to a buffer of the size that it asks [output] for. */
    fun process(input: ByteBuffer, output: (Int) -> ByteBuffer) {
        if (!input.hasRemaining()) return
        if (silence > 0) {
            val n = minOf(silence, 16384L / (channels * 2) * (channels * 2)).toInt()
            val out = output(n)
            repeat(n) { out.put(0) }
            out.flip()
            silence -= n
            return
        }
        if (skip > 0) {
            val n = minOf(skip, input.remaining().toLong()).toInt()
            input.position(input.position() + n)
            skip -= n
            if (!input.hasRemaining()) return
        }
        val out = output(input.remaining())
        val target = boost
        val tuned = equalizer.works
        if (target == 1f && gain == 1f && limit > 0.9999f && !tuned) out.put(input) else while (input.remaining() >= channels * 2) {
            // Small steps, which cannot be heard as clicks.
            gain = if (abs(target - gain) < STEP) target else if (target > gain) gain + STEP else gain - STEP
            var peak = 0f
            for (c in 0 until channels) frame[c] = input.getShort().toFloat()
            if (tuned) equalizer.process(frame)
            for (c in 0 until channels) peak = max(peak, abs(frame[c] * gain))
            limit += (1 - limit) * release
            // Turns loud moments down instead of cutting them off.
            if (peak * limit > CEILING) limit = CEILING / peak
            for (c in 0 until channels) out.putShort((frame[c] * gain * limit).toInt().toShort())
        }
        out.flip()
    }

    private companion object {
        const val STEP = 0.0002f
        const val CEILING = 32100f
    }
}

@OptIn(UnstableApi::class)
class SoundProcessor(private val shaper: SoundShaper) : BaseAudioProcessor() {
    override fun onConfigure(format: AudioFormat): AudioFormat {
        if (format.encoding != C.ENCODING_PCM_16BIT) throw UnhandledAudioFormatException(format)
        return format
    }

    override fun queueInput(input: ByteBuffer) = shaper.process(input) { replaceOutputBuffer(it) }

    override fun onFlush() {
        if (inputAudioFormat == AudioFormat.NOT_SET) return
        shaper.start(inputAudioFormat.sampleRate, inputAudioFormat.channelCount)
        // For the emulator test, which cannot hear.
        if (BuildConfig.DEBUG) Log.d("PulseSound", "delay ${shaper.delayMs} boost ${shaper.boost}")
    }
}
