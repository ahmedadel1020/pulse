package io.github.ahmedadel1020.pulse

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class FilmsTest {
    private fun films(vararg names: String, long: String = "") =
        groupFilms(names.toList(), { it }, { guessTitle(it) }, { if (it == long) 5_400_000L else 60_000L })

    @Test fun filmsAreToldFromEpisodesAndTheUsersOwnVideos() {
        val all = films("Dune.2021.2160p.mkv", "Silo.S01E02.mkv", "IMG_2044.mp4", "VID-20240102-WA0003.mp4", "Heat (1995).mp4", "Dune 2021 720p.mkv",
            "Dune.1984.1080p.mkv", "Dune.2021.Sample.mkv", "holiday.mp4", "Long one.mkv", long = "Long one.mkv")
        assertEquals(listOf("film dune 1984", "film dune 2021", "film heat 1995", "film longone"), all.map { it.key })
        assertEquals("Dune.2021.2160p.mkv", all[1].file)
        assertEquals("Dune (2021)", "${all[1].guess}")
    }

    @Test fun whatWasBegunAndNotFinished() {
        assertTrue(isUnfinished(60_000, 200_000))
        assertFalse(isUnfinished(2_000, 200_000) || isUnfinished(190_000, 200_000) || isUnfinished(60_000, 0))
        assertEquals("silo s1e2", watchKey("Silo.S01E02.mkv", guessTitle("Silo.S01E02.mkv"), 0))
        assertEquals("film heat 1995", watchKey("Heat.1995.mkv", guessTitle("Heat.1995.mkv"), 0))
        assertEquals("", watchKey("holiday.mp4", guessTitle("holiday.mp4"), 200_000))
    }

    @Test fun theLineBelowTheTitle() {
        assertEquals("2021 · 2 h 35 min", filmLine(2021, 9_300_000))
        assertEquals("1 h", filmLine(0, 3_600_000))
        assertEquals("1995 · 50 min", filmLine(1995, 3_000_000))
        assertEquals("", filmLine(0, 0))
    }

    @Test fun thePosterComesFromTheFilmOfThatYear() {
        val at = BuildConfig.TITLES
        val text = """{"metas":[{"id":"tt1","name":"Dune","releaseInfo":"1984","poster":"$at/1"},{"id":"tt3","name":"Dune","releaseInfo":"2020","poster":"$at/3"},{"id":"tt2","name":"Dune","releaseInfo":"2021","poster":"$at/2"}]}"""
        assertEquals("tt2", readPoster(text, TitleGuess("Dune", 2021))?.id)
        // Services do not always agree on the year.
        assertEquals("tt1", readPoster(text, TitleGuess("Dune", 1985))?.id)
        assertEquals("tt1", readPoster(text, TitleGuess("Dune"))?.id)
        assertEquals("", readPoster(text, TitleGuess("Dune", 2000))?.id)
    }
}
