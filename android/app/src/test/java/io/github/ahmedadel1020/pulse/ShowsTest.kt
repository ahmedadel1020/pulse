package io.github.ahmedadel1020.pulse

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ShowsTest {
    private fun shows(vararg names: String) = groupShows(names.toList()) { guessTitle(it) }

    @Test fun episodesAreGroupedByShowAndPutInOrder() {
        val all = shows("Silo.S02E01.1080p.mkv", "Dark S01E02.mkv", "Silo.S01E10.mkv", "silo.s01e02.mkv", "Dune.2021.mkv", "Silo.S01E02.720p.mkv")
        assertEquals(listOf("Dark", "Silo"), all.map { it.title })
        assertEquals(listOf("silo.s01e02.mkv", "Silo.S01E10.mkv", "Silo.S02E01.1080p.mkv"), all[1].episodes.map { it.file })
        assertEquals("S1 E10", "${all[1].episodes[1]}")
        assertEquals("silo s1e2", all[1].episodes[0].key)
    }

    @Test fun whatToWatchNext() {
        val show = shows("Silo.S01E01.mkv", "Silo.S01E02.mkv", "Silo.S01E03.mkv")[0]
        val (one, two, three) = show.episodes
        assertEquals(one, nextToWatch(show, emptySet()) { false })
        assertEquals(two, nextToWatch(show, emptySet()) { it == two.file })
        assertEquals(three, nextToWatch(show, setOf(two.key)) { it == two.file })
        assertNull(nextToWatch(show, setOf(three.key)) { false })
        assertEquals("3 episodes", showLine(show, setOf("dark s1e1")))
        assertEquals("3 episodes, 1 watched", showLine(show, setOf(two.key)))
        assertEquals("3 episodes, all watched", showLine(show, setOf(one.key, two.key, three.key)))
        assertTrue(isWatchedAt(90, 100))
        assertFalse(isWatchedAt(89, 100) || isWatchedAt(0, 0))
    }

    @Test fun posterOnlyFromAShowWithTheSameName() {
        val at = BuildConfig.TITLES
        val silo = TitleGuess("Silo", 0, 1, 1)
        val dark = TitleGuess("Dark", 2017, 1, 1)
        val text = """{"metas":[{"id":"tt1","name":"Silos","poster":"$at/1"},{"id":"tt2","name":"The Silo","poster":"$at/2"}]}"""
        assertEquals("tt2", readPoster(text, silo)?.id)
        assertEquals("$at/2", readPoster(text, silo)?.url)
        assertEquals("", readPoster(text, dark)?.id)
        assertEquals("", readPoster("""{"metas":[{"id":"tt1/../x","name":"Dark","poster":"$at/1"}]}""", dark)?.id)
        assertEquals("", readPoster("""{"metas":[{"id":"tt1","name":"Dark","poster":"file:///1"}]}""", dark)?.id)
        assertNull(readPoster("<html>", dark))
    }
}
