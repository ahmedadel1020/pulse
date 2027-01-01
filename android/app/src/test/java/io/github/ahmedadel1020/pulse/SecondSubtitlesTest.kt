package io.github.ahmedadel1020.pulse

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class SecondSubtitlesTest {
    private val all = (0 until 30).map { HeardLine(it * 2000L + 1000, "Line ${it + 1}") }

    @Test fun theListStartsBeforeTheCurrentLine() {
        val from = startBefore(all, 21_501, MATCH_BEFORE + 1)
        val shown = linesFrom(all, from, MATCH_LINES)
        assertEquals("Line 8", shown[0].words)
        assertEquals("Line 11", shown[MATCH_BEFORE].words)
        assertEquals(MATCH_LINES, shown.size)
    }

    @Test fun theListHasEdges() {
        assertEquals(0, startBefore(all, 1000, 1))
        assertEquals(0, startBefore(all, 3001, 8))
        assertEquals(3000, startBefore(all, 3001, 1))
        assertEquals(emptyList<HeardLine>(), linesFrom(all, 90_000, 8))
        assertEquals(1, linesFrom(all, 59_000, 8).size)
    }

    @Test fun repeatsAreOneLine() {
        val karaoke = listOf(HeardLine(3, "la"), HeardLine(1, "one"), HeardLine(2, "la"))
        assertEquals(listOf(HeardLine(1, "one"), HeardLine(2, "la")), linesFrom(karaoke, 0, 8))
    }

    @Test fun theSecondIsAboveTheFirstOrBelowAtTheTop() {
        for (size in listOf(14, 28, 60)) for (place in 0..85 step 5) {
            val letters = size / 720f * 1.3f
            val first = 0.06f + place / 100f
            val second = secondPlace(first, letters)
            val two = letters * 1.2f * 2
            assertTrue("$size $place", second >= first + two || second + two * SECOND_SIZE <= first)
            assertTrue("$size $place", second >= 0 && second + two * SECOND_SIZE <= 1)
        }
    }
}
