package io.github.ahmedadel1020.pulse

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TitleInfoTest {
    @Test fun theDetailsOfATitleAreRead() {
        val text = """{"meta":{"id":"tt2","name":"Dune","imdbRating":"8.0","genres":["Action","Adventure","Drama","Sci-Fi"],"description":" A desert. ","cast":["A B","C D"],"director":["E F"]}}"""
        val info = readTitleInfo(text, "tt2")
        assertEquals(TitleInfo("8.0", "Action, Adventure, Drama", "A desert.", "A B, C D", "E F"), info)
        assertEquals(listOf("★ 8.0  ·  Action, Adventure, Drama", "A desert.", "With A B, C D", "Directed by E F"), info?.lines)
        assertEquals(info, readTitleInfo(keptInfo("tt2", info!!), "tt2"))
        assertNull(readTitleInfo(text, "tt3"))
        assertNull(readTitleInfo("<html>", "tt2"))
        assertTrue(infoQuery("tt2", series = false).endsWith("/meta/movie/tt2.json"))
    }

    @Test fun missingAndOddDetailsAreLeftOut() {
        assertEquals(TitleInfo(genres = "Crime"), readTitleInfo("""{"meta":{"id":"tt2","imdbRating":null,"genre":["Crime"],"description":5,"cast":null,"director":"E F"}}""", "tt2"))
        assertTrue(readTitleInfo("""{"meta":{"id":"tt2","imdbRating":"N/A"}}""", "tt2")!!.lines.all { it.isEmpty() })
    }

    @Test fun longDescriptionsEndAfterAWord() {
        assertEquals("one two three", shorten("one two three", 20))
        assertEquals("one two…", shorten("one two three", 9))
    }
}
