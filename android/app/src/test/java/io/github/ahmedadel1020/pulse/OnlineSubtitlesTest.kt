package io.github.ahmedadel1020.pulse

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test

/** The same cases as in model/title_guess_tests.blood and model/online_subtitles_tests.blood. */
class OnlineSubtitlesTest {
    private fun guessed(name: String, vararg folders: String) = guessTitle(name, folders.toList()).run { "$title|$year|$season|$episode" }
    private val file = "Silo.S01E03.Machines.2160p.ATVP.WEB-DL.HEVC-Vyndros.mkv"

    @Test fun titlesAreReadFromFileNames() {
        for ((name, want) in listOf(
            "Silo.S01E03.Machines.2160p.10bit.ATVP.WEB-DL.DDP5.1.HEVC-Vyndros.mkv" to "Silo|0|1|3",
            "Mr.Robot.S01E01.eps1.0_hellofriend.mov.1080p.10bit.BluRay.6CH.x265.HEVC-PSA.mkv" to "Mr Robot|0|1|1",
            "The Office (2005) - 2x07 - The Client.avi" to "The Office|2005|2|7",
            "Show Name S02 E11 720p.mkv" to "Show Name|0|2|11",
            "Doctor.Who.2005.S04E10E11.mkv" to "Doctor Who|2005|4|10",
            "[SubsPlease] Sousou no Frieren - 05 (1080p) [ABCD1234].mkv" to "Sousou no Frieren|0|1|5",
            "[Group] One Piece - 1071v2 [720p].mkv" to "One Piece|0|1|1071",
            "Dune.Part.Two.2024.2160p.4K.WEB.x265.10bit.AAC5.1-[YTS.MX].mkv" to "Dune Part Two|2024|0|0",
            "Blade Runner 2049 (2017) 1080p.mkv" to "Blade Runner 2049|2017|0|0",
            "2001 A Space Odyssey 1968 BluRay.mkv" to "2001 A Space Odyssey|1968|0|0",
            "1917.2019.1080p.mkv" to "1917|2019|0|0",
            "Your Name.mp4" to "Your Name|0|0|0",
            "\u0639\u0645\u0627\u0631\u0629 \u064a\u0639\u0642\u0648\u0628\u064a\u0627\u0646 2006.mp4" to "\u0639\u0645\u0627\u0631\u0629 \u064a\u0639\u0642\u0648\u0628\u064a\u0627\u0646|2006|0|0",
        )) assertEquals(want, guessed(name))
    }

    @Test fun aFileWithoutATitleTakesThatOfItsFolder() {
        assertEquals("Frieren|0|1|11", guessed("S01E11.mkv", "Frieren", "Movies"))
        assertEquals("Dark|2017|2|3", guessed("E03.mkv", "Season 2", "Dark (2017)"))
        assertEquals("|0|1|11", guessed("S01E11.mkv", "Download", "Someone"))
    }

    @Test fun onlyReleasedVideosAreSearchedForByThemselves() {
        assertTrue(isReleased("Silo.S01E03.mkv", 0) && isReleased("Dune.2021.1080p.mkv", 0) && isReleased("Your Name.mp4", 6_400_000))
        for (own in listOf("Birthday 2023.mp4", "VID_20240101_120000.mp4", "PXL_20240101_120000123.mp4", "WhatsApp Video 2024-01-05 at 10.11.12.mp4")) {
            assertFalse(own, isReleased(own, 600_000))
        }
    }

    @Test fun languagesAreKnownByCodeAndName() {
        for (tag in listOf("ara", "ar", "ar-EG", "Arabic")) assertEquals("Arabic", knownLanguage(tag))
        assertEquals("Portuguese", knownLanguage("pob"))
        assertNull(knownLanguage("tlh"))
        assertNull(knownLanguage(null))
    }

    @Test fun theServicesAreAskedWithEscapedTitles() {
        assertTrue(titleQuery(guessTitle("Dune Part Two 2024.mkv")).endsWith("/catalog/movie/top/search=Dune%20Part%20Two.json"))
        assertEquals("https://a.b/subtitles/series/tt1:1:3.json", subtitleQuery("https://a.b", guessTitle(file), "tt1"))
    }

    @Test fun theTitleWithTheSameNameAndYearComesFirst() {
        val text = """{"metas":[{"id":"tt1160419","name":"Dune","releaseInfo":"2021"},{"id":"kitsu:1","name":"Dune"},
            {"id":"tt0087182","name":"Dune","releaseInfo":"1984"},{"id":"tt9","name":"Duna"}]}"""
        assertEquals(listOf("tt0087182", "tt1160419", "tt9"), readMatches(text, guessTitle("Dune.1984.mkv")).map { it.id })
        assertEquals("tt1", readMatches("""{"metas":[{"id":"tt2","name":"Matrix Reloaded"},{"id":"tt1","name":"The Matrix"}]}""", guessTitle("Matrix.mkv"))[0].id)
        assertTrue(readMatches("no answer", guessTitle(file)).isEmpty())
    }

    @Test fun subtitlesComeInThePreferredOrderWithTheSameReleaseFirst() {
        val text = """{"subtitles":[{"id":"1","url":"https://x/1","lang":"eng","subtitleFileName":"Silo.S01E03.WEB-DL-Other.srt"},
            {"id":"2","url":"https://x/2","lang":"ara","subtitleFileName":"Silo.S01E03.BluRay.srt"},
            {"id":"3","url":"https://x/3","lang":"ara","subtitleFileName":"Silo.S01E03.Machines.ATVP.WEB-DL.Vyndros.srt"},
            {"id":"4","url":"file:///c","lang":"ara"},{"id":"5","url":"https://x/5","lang":"fre"},{"id":6,"url":"https://x/6","lang":"Arabic"}]}"""
        val languages = listOf("Arabic", "English")
        val all = readListing(text, "Mine", file, languages)
        assertEquals("Mine", all.last().label)
        assertEquals(listOf("https://x/3", "https://x/6", "https://x/1"), sortListing(all, languages, 2).map { it.url })
    }

    @Test fun resultsAreNamedByWhatDiffers() {
        assertEquals("1080p WEB-DL-Group", shortRelease("Dune.Part.Two.2024.1080p.WEB-DL-Group.srt", "Dune: Part Two"))
        assertEquals("Machines ATVP", shortRelease("Silo.S01E03.Machines.ATVP.srt", "Silo"))
        assertEquals("Silo.S01E03.srt", shortRelease("Silo.S01E03.srt", "Silo"))
    }

    @Test fun anAddonIsKnownByTheAddressThatItsPageGives() {
        assertEquals("https://sub.example/abc=", cleanAddon(" stremio://sub.example/abc=/manifest.json "))
        assertEquals("https://sub.example", cleanAddon("https://sub.example/manifest.json"))
        assertNull(cleanAddon("https://sub.example/configure"))
        assertEquals("SubSource", readManifest("""{"name":"SubSource","resources":["subtitles"]}"""))
        assertEquals("SubDL", readManifest("""{"name":"SubDL","resources":[{"name":"subtitles","types":["movie"]}]}"""))
        assertNull(readManifest("""{"name":"Films","resources":["stream"]}"""))
        assertNull(readManifest("<html>"))
    }

    @Test fun aCopiedLinkCountsOnlyWhenItIsAFinishedOneOfTheService() {
        val subdl = SUBTITLE_SITES[1]
        assertEquals("https://stremio.subdl.com/e1.abc", copiedAddon("stremio://stremio.subdl.com/e1.abc/manifest.json\n", subdl))
        assertEquals("https://stremio.subdl.com/e1.abc", copiedAddon("https://stremio.subdl.com/e1.abc/manifest.json", subdl))
        for (other in listOf("https://stremio.subdl.com/manifest.json", "https://evil.example/subdl.com/manifest.json", "https://notsubdl.com/abc/manifest.json",
            "https://evil.example?.subdl.com/manifest.json", "http://stremio.subdl.com/abc/manifest.json", "my secret key", "")) assertNull(other, copiedAddon(other, subdl))
        val site = SUBTITLE_SITES[0]
        val scheme = site.setup.substringBefore("://")
        assertEquals("$scheme://${site.host}/a/b", copiedAddon("stremio://${site.host}/a/b/manifest.json", site))
        assertNull(copiedAddon("$scheme://${site.host}/a/b/manifest.json", subdl))
        for (each in SUBTITLE_SITES) assertSame(each, siteOf(each.setup))
    }
}
