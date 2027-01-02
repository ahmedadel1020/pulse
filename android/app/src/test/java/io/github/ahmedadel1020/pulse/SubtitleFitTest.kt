package io.github.ahmedadel1020.pulse

import kotlin.math.abs
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class SubtitleFitTest {
    /** A film with lines at uneven times, the same as in the tests for Windows. */
    private fun film(count: Int, seed: Long): List<Long> {
        var at = 30_000L
        var x = seed
        return List(count) {
            x = (x * 1103 + 12345) % 65536
            at += 1500 + x % 6000
            at
        }
    }
    private val film = film(400, 7)

    @Test fun subtitlesForTheSameFilmFitWithTheirShift() {
        assertEquals(LineFit(100), fitLines(film, film))
        // A translation leaves out some lines.
        val fit = fitLines(film, film.filterIndexed { i, _ -> i % 5 != 0 }.map { it + 2300 })
        assertTrue("$fit", fit.percent >= 95 && fit.shift == -2300L && fit.rate == 1_000_000L)
        assertEquals(30_000L, fit.time(32_300))
        assertEquals(0L, fit.time(100))
    }

    @Test fun anotherSpeedOfTheFilmIsPutRight() {
        val fast = film.map { it * 959_040 / 1_000_000 }
        val fit = fitLines(film, fast)
        assertTrue("$fit", fit.percent >= 90 && fit.rate == 1_042_709L)
        assertTrue(film.indices.all { abs(fit.time(fast[it]) - film[it]) < 120 })
    }

    @Test fun anotherFilmOrHalfOfItDoesNotFit() {
        assertTrue(fitLines(film, film(400, 99)).percent < GOOD_FIT)
        assertTrue(fitLines(film, film.take(180)).percent < GOOD_FIT)
        assertEquals(0, fitLines(film.take(30), film).percent)
        assertEquals(0, fitLines(film, emptyList()).percent)
    }

    @Test fun theBestFitWinsOverTheBetterName() {
        val all = listOf(Compared(30, film(400, 99)), Compared(1, film.map { it + 3000 }), Compared(0, null))
        val scores = fitScores(all, film)
        assertEquals(listOf(1, 2, 0), scores.indices.sortedByDescending { scores[it] })
        // With nothing in the film, those that agree with each other win.
        val without = fitScores(listOf(Compared(3, film(400, 99)), Compared(2, film), Compared(1, film)), emptyList())
        assertEquals(listOf(3, 7, 6), without)
    }
}
