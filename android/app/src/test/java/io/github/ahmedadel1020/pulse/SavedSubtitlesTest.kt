package io.github.ahmedadel1020.pulse

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class SavedSubtitlesTest {
    @get:Rule val folder = TemporaryFolder()
    private val wanted = listOf("Arabic", "English")
    private fun one(language: String, label: String) = SavedSubtitle(language, label, LineFit(80, -1800, 1_042_709), "$label سطر".toByteArray())

    @Test fun comesBackAsItWasShown() {
        val saved = SavedSubtitles(File(folder.root, "subtitles"))
        saved.keep("Dune.mkv|5", wanted, one("Arabic", "disc"), first = true)
        saved.keep("Dune.mkv|5", wanted, one("English", "web"), first = false)
        val back = saved.read("Dune.mkv|5", wanted)
        assertEquals(listOf("Arabic", "English"), back.map { it.language })
        assertEquals(LineFit(80, -1800, 1_042_709), back[0].fit)
        assertEquals("disc سطر", back[0].bytes.decodeToString())
    }

    @Test fun aNewOneTakesThePlaceOfItsLanguage() {
        val saved = SavedSubtitles(folder.root)
        saved.keep("a", wanted, one("Arabic", "old"), first = true)
        saved.keep("a", wanted, one("English", "other"), first = false)
        saved.keep("a", wanted, one("English", "new"), first = true)
        assertEquals(listOf("new", "old"), saved.read("a", wanted).map { it.label })
    }

    @Test fun otherLanguagesOrVideosSearchAgain() {
        val saved = SavedSubtitles(folder.root)
        saved.keep("a", wanted, one("Arabic", "x"), first = true)
        assertTrue(saved.read("a", listOf("English", "Arabic")).isEmpty())
        assertTrue(saved.read("b", wanted).isEmpty())
        folder.root.listFiles()!!.forEach { it.writeText("broken") }
        assertTrue(saved.read("a", wanted).isEmpty())
    }

    @Test fun keepsOnlySoMany() {
        val saved = SavedSubtitles(folder.root, most = 3)
        for (i in 1..6) saved.keep("video $i", wanted, one("Arabic", "$i"), first = true)
        assertEquals(3, folder.root.listFiles()!!.size)
    }
}
