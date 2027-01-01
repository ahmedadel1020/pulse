package io.github.ahmedadel1020.pulse

import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.log10
import kotlin.math.sin
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class SoundShaperTest {
    private val rate = 48000

    /** Plays stereo [sound] in pieces, as the player does, and returns the left side of what comes out. */
    private fun play(shaper: SoundShaper, sound: ShortArray, start: Boolean = true): List<Int> {
        if (start) shaper.start(rate, 2)
        val out = ArrayList<Int>()
        val input = ByteBuffer.allocate(sound.size * 4).order(ByteOrder.nativeOrder())
        for (v in sound) { input.putShort(v); input.putShort(v) }
        input.flip()
        while (input.hasRemaining()) {
            val piece = input.duplicate().order(ByteOrder.nativeOrder())
            piece.limit(minOf(input.limit(), input.position() + 4000))
            var made: ByteBuffer? = null
            shaper.process(piece) { size -> ByteBuffer.allocate(size).order(ByteOrder.nativeOrder()).also { made = it } }
            input.position(piece.position())
            made?.let { while (it.hasRemaining()) { out.add(it.getShort().toInt()); it.getShort() } }
        }
        return out
    }

    private fun tone(size: Int, level: Double) = ShortArray(size) { (level * sin(2 * PI * 440 * it / rate)).toInt().toShort() }
    private val steps = ShortArray(48000) { (it % 30000 + 1).toShort() }

    @Test fun leavesSoundAlone() = assertEquals(steps.map { it.toInt() }, play(SoundShaper(), steps))

    @Test fun laterSoundStartsWithSilence() {
        val out = play(SoundShaper().apply { delayMs = 250 }, steps)
        assertTrue(out.take(12000).all { it == 0 })
        assertEquals(steps.map { it.toInt() }, out.drop(12000))
    }

    @Test fun earlierSoundLeavesOutTheStart() {
        val out = play(SoundShaper().apply { delayMs = -250 }, steps)
        assertEquals(steps.drop(12000).map { it.toInt() }, out)
    }

    @Test fun aNewDelayWaitsForTheNextStart() {
        val shaper = SoundShaper()
        play(shaper, steps)
        shaper.delayMs = 250
        assertEquals(1, play(shaper, steps, start = false)[0])
        assertEquals(0, play(shaper, steps)[0])
    }

    @Test fun boostDoublesQuietSound() {
        val out = play(SoundShaper().apply { boost = 2f }, tone(48000, 5000.0))
        assertEquals(10000.0, out.maxOf { abs(it) }.toDouble(), 20.0)
    }

    @Test fun boostDoesNotCutOffLoudSound() {
        val out = play(SoundShaper().apply { boost = 2f }, tone(48000, 32000.0))
        val peak = out.maxOf { abs(it) }
        assertTrue("$peak", peak in 30000..32100)
        // Cut off, the top of each wave would stay at one level.
        assertTrue(out.drop(24000).count { abs(it) >= peak - 5 } < 2000)
    }

    @Test fun boostChangesInSmallSteps() {
        val shaper = SoundShaper()
        val flat = ShortArray(4800) { 10000 }
        play(shaper, flat)
        shaper.boost = 2f
        val out = play(shaper, flat, start = false)
        assertTrue(out.zipWithNext().all { (a, b) -> abs(b - a) <= 4 })
        assertEquals(15000, shaper.let { shaper.boost = 1.5f; play(shaper, flat, start = false).last() })
    }

    private fun tuned(hz: Int, bands: List<Float>): Double {
        val sound = ShortArray(24000) { (4000 * sin(2 * PI * hz * it / rate)).toInt().toShort() }
        val out = play(SoundShaper().apply { equalizer.bands = bands }, sound).drop(12000)
        return 20 * log10(out.maxOf { abs(it) } / 4000.0)
    }

    @Test fun theEqualizerChangesItsBands() {
        for ((band, hz) in listOf(60, 230, 910, 4000, 14000).withIndex()) for (db in listOf(6f, -6f)) {
            val bands = List(5) { if (it == band) db else 0f }
            assertEquals("$hz Hz", db.toDouble(), tuned(hz, bands), 0.8)
            // Far away from it, nothing changes.
            assertEquals("beside $hz Hz", 0.0, tuned(if (band < 3) 14000 else 60, bands), 0.5)
        }
    }

    @Test fun theEqualizerChangesInSmallStepsAndGoesBackToNothing() {
        val shaper = SoundShaper()
        play(shaper, steps)
        shaper.equalizer.bands = EQ_PRESETS[1].second
        val quiet = tone(48000, 3000.0)
        val out = play(shaper, quiet, start = false)
        assertTrue(out.zipWithNext().all { (a, b) -> abs(b - a) < 500 })
        shaper.equalizer.bands = EQ_PRESETS[0].second
        play(shaper, quiet, start = false)
        assertEquals(steps.map { it.toInt() }, play(shaper, steps, start = false))
    }
}
