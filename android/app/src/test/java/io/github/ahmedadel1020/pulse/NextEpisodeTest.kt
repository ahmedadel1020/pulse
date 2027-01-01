package io.github.ahmedadel1020.pulse

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class NextEpisodeTest {
    @Test fun theNextEpisodeComesFromTheSameShow() {
        val files = listOf("Dark.S01E04.mkv", "Silo.S01E03.1080p.mkv", "Silo.S01E05.1080p.mkv", "Silo.S01E04.720p.mkv", "Silo.S01E04.1080p.mkv", "Silo.S02E01.1080p.mkv")
        assertEquals("Silo.S01E04.1080p.mkv", nextEpisode("Silo.S01E03.1080p.mkv", files))
        // A missing episode is not skipped silently, but the next season may follow.
        assertEquals("Silo.S02E01.1080p.mkv", nextEpisode("Silo.S01E01.1080p.mkv", files))
        assertNull(nextEpisode("Silo.S02E01.1080p.mkv", files))
    }

    @Test fun episodesWithoutATitleOrWithTwoInAFile() {
        assertEquals("S01E12.mkv", nextEpisode("S01E11.mkv", listOf("S01E11.mkv", "S01E12.mkv"), listOf("Frieren", "Movies")))
        assertEquals("[X] Frieren - 06 [1080p].mkv", nextEpisode("[X] Frieren - 05.mkv", listOf("[X] Frieren - 06 [1080p].mkv")))
        assertEquals("Who.S04E12.mkv", nextEpisode("Who.S04E10E11.mkv", listOf("Who.S04E11.mkv", "Who.S04E12.mkv")))
        assertEquals("Who.S04E12.mkv", nextEpisode("Who.S04E10-E11.mkv", listOf("Who.S04E12.mkv")))
    }

    @Test fun filmsHaveNoNextEpisode() = assertNull(nextEpisode("Dune.2021.mkv", listOf("Dune.Part.Two.2024.mkv")))

    @Test fun searchingIgnoresDotsAndCase() {
        assertTrue(nameFits("The.Silo.S01E03.mkv Movies", "silo s01"))
        assertTrue(nameFits("الفيلم الطويل.mkv", "طويل"))
        assertTrue(nameFits("anything", "  "))
        assertFalse(nameFits("The.Silo.S01E03.mkv", "silo dark"))
    }
}
