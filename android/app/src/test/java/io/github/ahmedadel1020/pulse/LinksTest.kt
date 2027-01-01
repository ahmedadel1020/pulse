package io.github.ahmedadel1020.pulse

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class LinksTest {
    @Test fun completesAddresses() {
        assertEquals("https://example.com/a.mp4", cleanLink("  example.com/a.mp4 "))
        assertEquals("http://nas:8080/a.mkv", cleanLink("http://nas:8080/a.mkv"))
        assertEquals("https://nas:8080/a.mkv", cleanLink("nas:8080/a.mkv"))
        assertEquals("HTTPS://a.b/c.m3u8?x=1", cleanLink("HTTPS://a.b/c.m3u8?x=1"))
    }

    @Test fun refusesEverythingElse() {
        for (text in listOf("", "film", "two words.com", "C:\\a.mp4", "ftp://a.b/c.mp4", "file:///sdcard/a.mp4", "https://", "https:///a")) {
            assertNull(text, cleanLink(text))
        }
    }
}
