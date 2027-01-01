package io.github.ahmedadel1020.pulse

import java.nio.ByteBuffer

/** [to] is zero when the file does not say. Times are in milliseconds. */
data class Chapter(val from: Long, val to: Long = 0, val name: String = "")

data class Intro(val from: Long, val to: Long)

/** Any part of a file. Returns what there is, which is less at its end. */
class Bytes(val size: Long, val read: (at: Long, count: Int) -> ByteArray)

/** The chapters of an MKV/WebM or MP4 file by time, none when it has none that can be read. As in media/chapters.blood. */
fun readChapters(file: Bytes): List<Chapter> = try {
    val isMkv = file.read(0, 4).contentEquals(byteArrayOf(0x1A, 0x45, 0xDF.toByte(), 0xA3.toByte()))
    (if (isMkv) mkvChapters(file) else mp4Chapters(file)).sortedBy { it.from }
} catch (_: RuntimeException) { emptyList() }

private const val SEGMENT = 0x18538067L
private const val SEEK_HEAD = 0x114D9B74L
private const val CLUSTER = 0x1F43B675L
private const val CHAPTERS = 0x1043A770L
private const val MOST = 4L shl 20

/** An EBML element or MP4 atom: its content goes from [at] to [end]. */
private class Part(val id: Long, val at: Long, val end: Long)

private fun number(bytes: ByteArray): Long = if (bytes.size > 8) 0 else bytes.fold(0L) { n, b -> n shl 8 or (b.toLong() and 0xFF) }

private fun element(file: Bytes, at: Long): Part? {
    val b = file.read(at, 12)
    if (b.size < 2) return null
    val idSize = Integer.numberOfLeadingZeros(b[0].toInt() and 0xFF) - 23
    if (idSize > 4 || b.size <= idSize) return null
    val first = b[idSize].toInt() and 0xFF
    val sizeSize = Integer.numberOfLeadingZeros(first) - 23
    if (sizeSize > 8 || b.size < idSize + sizeSize) return null
    val rest = number(b.copyOfRange(idSize + 1, idSize + sizeSize))
    val size = ((first and (0xFF shr sizeSize)).toLong() shl 8 * (sizeSize - 1)) or rest
    val start = at + idSize + sizeSize
    // All ones: the size is not known, and it goes on to the end.
    val unknown = size == (1L shl 7 * sizeSize) - 1
    return Part(number(b.copyOf(idSize)), start, if (unknown || size > file.size - start) file.size else start + size)
}

private fun inside(bytes: ByteArray): List<Pair<Long, ByteArray>> {
    val file = Bytes(bytes.size.toLong()) { at, count -> bytes.copyOfRange(at.toInt(), minOf(bytes.size, at.toInt() + count)) }
    val all = ArrayList<Pair<Long, ByteArray>>()
    var at = 0L
    while (at < file.size) {
        val part = element(file, at) ?: break
        all += part.id to bytes.copyOfRange(part.at.toInt(), part.end.toInt())
        at = part.end
    }
    return all
}

private fun body(file: Bytes, part: Part) = if (part.end - part.at > MOST) ByteArray(0) else file.read(part.at, (part.end - part.at).toInt())

private fun mkvChapters(file: Bytes): List<Chapter> {
    val head = element(file, 0) ?: return emptyList()
    val segment = element(file, head.end)?.takeIf { it.id == SEGMENT } ?: return emptyList()
    var at = segment.at
    while (at < file.size) {
        val part = element(file, at) ?: break
        if (part.id == CLUSTER) break
        if (part.id == CHAPTERS) return parseMkvChapters(body(file, part))
        // They may come after the media data.
        if (part.id == SEEK_HEAD) for ((_, entry) in inside(body(file, part))) {
            val fields = inside(entry).toMap()
            if (number(fields[0x53AB] ?: continue) != CHAPTERS) continue
            val far = element(file, segment.at + number(fields[0x53AC] ?: continue))
            if (far?.id == CHAPTERS) return parseMkvChapters(body(file, far))
        }
        at = part.end
    }
    return emptyList()
}

/** Those of the first edition. The others are different cuts of the same film. */
private fun parseMkvChapters(bytes: ByteArray): List<Chapter> {
    val edition = inside(bytes).firstOrNull { it.first == 0x45B9L }?.second ?: return emptyList()
    return inside(edition).filter { it.first == 0xB6L }.map { (_, atom) ->
        val fields = inside(atom)
        fun time(id: Long) = fields.firstOrNull { it.first == id }?.let { number(it.second) / 1_000_000 } ?: 0
        val shown = fields.firstOrNull { it.first == 0x80L }?.second ?: ByteArray(0)
        Chapter(time(0x91), time(0x92), inside(shown).firstOrNull { it.first == 0x85L }?.second?.toString(Charsets.UTF_8).orEmpty())
    }
}

/** The list in moov/udta/chpl, which most programs write beside a chapter track. */
private fun mp4Chapters(file: Bytes): List<Chapter> {
    var from = 0L
    var to = file.size
    for (name in listOf("moov", "udta", "chpl")) {
        val found = atom(file, from, to, name) ?: return emptyList()
        from = found.at
        to = found.end
    }
    if (to - from > 65536) return emptyList()
    val list = ByteBuffer.wrap(file.read(from, (to - from).toInt()))
    val all = ArrayList<Chapter>()
    // Later versions have four more bytes before the number of chapters.
    list.position(if (list.get(0).toInt() == 0) 5 else 9)
    while (list.remaining() >= 9) {
        val at = list.getLong() / 10_000
        val name = ByteArray(list.get().toInt() and 0xFF)
        if (name.size > list.remaining()) break
        list.get(name)
        all += Chapter(at, name = name.toString(Charsets.UTF_8))
    }
    return all
}

private fun atom(file: Bytes, from: Long, to: Long, name: String): Part? {
    var at = from
    while (at + 8 <= to) {
        val b = file.read(at, 16)
        if (b.size < 8) return null
        var size = number(b.copyOf(4))
        var head = 8
        if (size == 1L && b.size == 16) { size = number(b.copyOfRange(8, 16)); head = 16 }
        if (size == 0L) size = to - at
        if (size < head || size > to - at) return null
        if (String(b, 4, 4, Charsets.ISO_8859_1) == name) return Part(0, at + head, at + size)
        at += size
    }
    return null
}

// Which of them is the intro. The same rules as in model/intro.blood.

private val INTRO_NAMES = setOf("intro", "introduction", "opening", "op", "opening credits", "opening theme", "opening song", "opening titles",
    "title sequence", "titles", "main title", "main titles", "theme song", "ncop")

fun isIntro(from: Long, to: Long) = to - from in 5_000..300_000

/** The chapter with the intro, from files that name theirs. */
fun introIn(chapters: List<Chapter>, length: Long): Intro? = chapters.withIndex().firstNotNullOfOrNull { (i, c) ->
    // "Opening 2"
    val name = titleWords(c.name).filter { it[0] !in '0'..'9' }.joinToString(" ")
    val to = if (c.to > c.from) c.to else chapters.getOrNull(i + 1)?.from ?: length
    if (name in INTRO_NAMES && isIntro(c.from, to)) Intro(c.from, to) else null
}

/** The same for every episode of a show. Empty for a film. */
fun showKey(g: TitleGuess) = if (g.episode > 0) simple(g.title) else ""
