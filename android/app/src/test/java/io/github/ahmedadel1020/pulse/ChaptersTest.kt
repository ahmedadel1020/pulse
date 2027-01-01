package io.github.ahmedadel1020.pulse

import java.nio.ByteBuffer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ChaptersTest {
    private fun bytes(vararg all: Int) = ByteArray(all.size) { all[it].toByte() }
    /** With a size of four bytes. */
    private fun element(id: ByteArray, body: ByteArray) = id + ByteBuffer.allocate(4).putInt(0x10000000 + body.size).array() + body
    private fun chapter(start: ByteArray, name: String) =
        element(bytes(0xB6), element(bytes(0x91), start) + element(bytes(0x80), element(bytes(0x85), name.toByteArray())))
    private fun read(file: ByteArray) = readChapters(Bytes(file.size.toLong()) { at, count ->
        if (at >= file.size) ByteArray(0) else file.copyOfRange(at.toInt(), minOf(file.size, at.toInt() + count))
    })
    private fun mkv(segment: ByteArray) = element(bytes(0x1A, 0x45, 0xDF, 0xA3), ByteArray(0)) + element(bytes(0x18, 0x53, 0x80, 0x67), segment)

    @Test fun chaptersOfAnMkv() {
        val edition = element(bytes(0x45, 0xB9), chapter(bytes(0x3B, 0x9A, 0xCA, 0x00), "Opening") + chapter(bytes(0), "Recap"))
        val other = element(bytes(0x45, 0xB9), chapter(bytes(0), "Another cut"))
        val chapters = element(bytes(0x10, 0x43, 0xA7, 0x70), edition + other)
        val cluster = element(bytes(0x1F, 0x43, 0xB6, 0x75), bytes(0))
        // The seek head is 34 bytes long and the cluster 9.
        val seek = element(bytes(0x11, 0x4D, 0x9B, 0x74), element(bytes(0x4D, 0xBB),
            element(bytes(0x53, 0xAB), bytes(0x10, 0x43, 0xA7, 0x70)) + element(bytes(0x53, 0xAC), bytes(0, 0, 0, 43))))
        assertEquals(43, seek.size + cluster.size)
        val wanted = listOf(Chapter(0, name = "Recap"), Chapter(1000, name = "Opening"))
        assertEquals(wanted, read(mkv(chapters + cluster)))
        assertEquals(wanted, read(mkv(seek + cluster + chapters)))
        assertEquals(emptyList<Chapter>(), read(mkv(cluster)))
        assertEquals(emptyList<Chapter>(), read(bytes(0x1A, 0x45, 0xDF, 0xA3)))
    }

    private fun atom(name: String, body: ByteArray) = ByteBuffer.allocate(4).putInt(body.size + 8).array() + name.toByteArray() + body

    @Test fun chaptersOfAnMp4() {
        val list = bytes(1, 0, 0, 0, 0, 0, 0, 0, 2) + ByteArray(8) + bytes(5) + "Intro".toByteArray() +
            ByteBuffer.allocate(8).putLong(10_000_000).array() + bytes(4) + "Part".toByteArray()
        val file = atom("ftyp", bytes(0, 0)) + atom("moov", atom("mvhd", bytes(1)) + atom("udta", atom("meta", ByteArray(0)) + atom("chpl", list)))
        assertEquals(listOf(Chapter(0, name = "Intro"), Chapter(1000, name = "Part")), read(file))
        assertEquals(emptyList<Chapter>(), read(atom("moov", bytes(0, 0, 0, 3))))
        assertEquals(emptyList<Chapter>(), read(ByteArray(0)))
    }

    private fun named(vararg names: String) = names.mapIndexed { i, name -> Chapter(i * 60_000L, name = name) }

    @Test fun theIntroIsTheChapterWithItsName() {
        assertEquals(Intro(60_000, 120_000), introIn(named("Recap", "Opening Credits", "Part 1"), 900_000))
        assertEquals(Intro(60_000, 120_000), introIn(named("Prologue", "OP 2", "Part A"), 900_000))
        assertNull(introIn(named("Chapter 1", "Chapter 2"), 900_000))
        // A whole episode is no intro.
        assertNull(introIn(named("Intro"), 2_400_000))
        assertEquals(Intro(5000, 35_000), introIn(listOf(Chapter(5000, 35_000, "Intro"), Chapter(90_000, name = "A")), 900_000))
        assertEquals(showKey(guessTitle("Silo.S01E01.mkv")), showKey(guessTitle("silo.s02e05.1080p.mkv")))
        assertEquals("", showKey(guessTitle("Dune.2021.mkv")))
    }
}
