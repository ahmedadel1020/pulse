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

private fun body(file: Bytes, part: Part, most: Long = MOST) = if (part.end - part.at > most) ByteArray(0) else file.read(part.at, (part.end - part.at).toInt())

private fun mkvChapters(file: Bytes) = mkvPart(file, CHAPTERS)?.let { parseMkvChapters(body(file, it)) }.orEmpty()

/** The part [id] of an MKV/WebM file. */
private fun mkvPart(file: Bytes, id: Long): Part? {
    val head = element(file, 0) ?: return null
    val segment = element(file, head.end)?.takeIf { it.id == SEGMENT } ?: return null
    var at = segment.at
    while (at < file.size) {
        val part = element(file, at) ?: break
        if (part.id == CLUSTER) break
        if (part.id == id) return part
        // It may come after the media data.
        if (part.id == SEEK_HEAD) for ((_, entry) in inside(body(file, part))) {
            val fields = inside(entry).toMap()
            if (number(fields[0x53AB] ?: continue) != id) continue
            val far = element(file, segment.at + number(fields[0x53AC] ?: continue))
            if (far?.id == id) return far
        }
        at = part.end
    }
    return null
}

/**
 * When the subtitle lines inside an MKV/WebM or MP4 file start, in the track with the most of them and whatever its
 * language. None when it has no subtitles, or does not list them. Those made of pictures count too. As in media/film_lines.blood.
 */
fun filmLineTimes(file: Bytes): List<Long> = try {
    val isMkv = file.read(0, 4).contentEquals(byteArrayOf(0x1A, 0x45, 0xDF.toByte(), 0xA3.toByte()))
    (if (isMkv) mkvLineTimes(file) else mp4LineTimes(file)).sorted()
} catch (_: RuntimeException) { emptyList() }

private fun mkvLineTimes(file: Bytes): List<Long> {
    val texts = HashMap<Long, ArrayList<Long>>()
    val pictures = HashMap<Long, ArrayList<Long>>()
    for ((id, track) in inside(body(file, mkvPart(file, 0x1654AE6B) ?: return emptyList()))) {
        if (id != 0xAEL) continue
        val fields = inside(track).toMap()
        val codec = fields[0x86]?.toString(Charsets.ISO_8859_1).orEmpty()
        // Forced ones hold only signs.
        if (!codec.startsWith("S_") || number(fields[0x55AA] ?: ByteArray(0)) == 1L) continue
        (if (codec.startsWith("S_TEXT")) texts else pictures)[number(fields[0xD7] ?: continue)] = ArrayList()
    }
    if (texts.isEmpty() && pictures.isEmpty()) return emptyList()
    val tick = mkvPart(file, 0x1549A966)?.let { inside(body(file, it)).toMap()[0x2AD7B1] }?.let(::number) ?: 1_000_000
    for ((id, point) in inside(body(file, mkvPart(file, 0x1C53BB6B) ?: return emptyList(), MOST * 4))) {
        if (id != 0xBBL) continue
        val fields = inside(point)
        val time = number(fields.firstOrNull { it.first == 0xB3L }?.second ?: continue) * tick / 1_000_000
        for ((kind, place) in fields) if (kind == 0xB7L) {
            val track = number(inside(place).firstOrNull { it.first == 0xF7L }?.second ?: continue)
            (texts[track] ?: pictures[track])?.add(time)
        }
    }
    // Pictures also have an entry where they go away.
    return texts.values.maxByOrNull { it.size }?.takeIf { it.size >= MIN_FILM_LINES } ?: pictures.values.maxByOrNull { it.size }.orEmpty()
}

private fun mp4LineTimes(file: Bytes): List<Long> {
    val movie = atom(file, 0, file.size, "moov") ?: return emptyList()
    var best = emptyList<Long>()
    var at = movie.at
    while (at < movie.end) {
        val track = atom(file, at, movie.end, "trak") ?: break
        at = track.end
        fun find(vararg path: String) = path.fold<String, Part?>(track) { part, name -> part?.let { atom(file, it.at, it.end, name) } }
        val kind = find("mdia", "hdlr")?.let { file.read(it.at + 8, 4).toString(Charsets.ISO_8859_1) }
        if (kind != "sbtl" && kind != "subt" && kind != "text") continue
        // Tracks in the format "text" are chapter names.
        if (find("mdia", "minf", "stbl", "stsd")?.let { file.read(it.at + 12, 4).toString(Charsets.ISO_8859_1) } == "text") continue
        val header = ByteBuffer.wrap(body(file, find("mdia", "mdhd") ?: continue))
        val scale = header.getInt(if (header.get(0).toInt() == 1) 20 else 12).toLong()
        val durations = ByteBuffer.wrap(body(file, find("mdia", "minf", "stbl", "stts") ?: continue))
        val sizes = ByteBuffer.wrap(body(file, find("mdia", "minf", "stbl", "stsz") ?: continue))
        if (scale <= 0 || sizes.getInt(4) != 0) continue
        val times = ArrayList<Long>()
        var time = 0L
        var sample = 0
        durations.position(8)
        while (durations.remaining() >= 8) {
            val count = durations.getInt()
            val length = durations.getInt()
            repeat(count) {
                // Two bytes are a pause between lines.
                if (sizes.getInt(12 + 4 * sample++) > 2) times += time * 1000 / scale
                time += length
            }
        }
        if (times.size > best.size) best = times
    }
    return best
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
