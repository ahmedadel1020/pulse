package io.github.ahmedadel1020.pulse

import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.sin
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SpeechFitTest {
    private class Dice(private var n: Long) {
        fun next(most: Long): Long {
            n = (n * 1103515245 + 12345) % 2147483648
            return n / 65536 % most
        }
    }

    /** Lines at odd places, for a film of 40 minutes, the same as in the tests for Windows. */
    private fun lines(seed: Long): List<Pair<Long, Long>> {
        val out = ArrayList<Pair<Long, Long>>()
        val dice = Dice(seed)
        var at = 5000L
        while (at < 2_300_000) {
            val end = at + 800 + dice.next(3000)
            out += at to end
            at = end + 400 + dice.next(6000)
        }
        return out
    }

    private fun heard(lines: List<Pair<Long, Long>>): FloatArray {
        val out = FloatArray(24_000) { -100f }
        val dice = Dice(7)
        for (piece in 0 until SPEECH_PIECES) {
            val (from, to) = speechPiece(2_400_000, piece)
            for (i in from / 100 until to / 100) out[i.toInt()] = -5f + dice.next(200) / 100f
        }
        for ((from, to) in lines) for (i in (from + 50) / 100 until (to + 50) / 100) if (i < out.size && out[i.toInt()] > UNHEARD) out[i.toInt()] += 1f
        return out
    }

    private fun List<Pair<Long, Long>>.by(fit: LineFit) = map { fit.time(it.first) to fit.time(it.second) }

    @Test fun speechShowsHowFarSubtitlesAreOff() {
        val lines = lines(1)
        val right = fitSpeech(heard(lines), lines)
        assertTrue("$right", right.score > SURE_SPEECH && right.shift == 0L && right.rate == 1_000_000L)
        val late = fitSpeech(heard(lines), lines.by(LineFit(shift = 4200)))
        assertTrue("$late", late.score > SURE_SPEECH && late.shift == -4200L)
        val slower = fitSpeech(heard(lines), lines.by(LineFit(rate = 1_042_709)))
        assertTrue("$slower", slower.score > SURE_SPEECH && slower.rate == 959_040L && abs(slower.shift) < 300)
    }

    @Test fun subtitlesOfAnotherFilmDoNotFitTheSpeech() {
        val levels = heard(lines(1))
        for (seed in 2L..5L) assertTrue(fitSpeech(levels, lines(seed)).score < SURE_SPEECH)
        assertEquals(0.0, fitSpeech(FloatArray(24_000) { -10f }, lines(1)).score, 0.0)
    }

    @Test fun smallDifferencesStayAndChangesAddUp() {
        assertFalse(SpeechFit(9.0, 200).worthMoving(asked = true))
        assertTrue(SpeechFit(9.0, -300).worthMoving(asked = true))
        assertFalse(SpeechFit(9.0, -300).worthMoving(asked = false))
        assertEquals(LineFit(80, 600, 1_042_709), LineFit(80, 1000, 1_042_709).then(SpeechFit(9.0, -400)))
        assertEquals(LineFit(GOOD_FIT, 500), LineFit(20, 9000).then(SpeechFit(9.0, 500)))
    }

    @Test fun onlyThePitchOfVoicesCounts() {
        fun level(pitch: Int): Float {
            val levels = FloatArray(30) { UNHEARD - 1 }
            val sound = ShortArray(48_000 * 2) { (sin(2 * PI * pitch * (it / 2) / 48_000) * 16_000).toInt().toShort() }
            SpeechMeter(levels).run { add(sound, sound.size, 2, 48_000, 1_000_000); finish() }
            assertTrue(levels[9] < UNHEARD && levels[20] < UNHEARD)
            return levels[15]
        }
        assertTrue(level(1000) > level(50) + 2 && level(1000) > level(12_000) + 1.5)
    }
}
