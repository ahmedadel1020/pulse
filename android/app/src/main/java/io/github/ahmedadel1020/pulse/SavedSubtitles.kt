package io.github.ahmedadel1020.pulse

import java.io.ByteArrayOutputStream
import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.File
import java.io.IOException
import java.security.MessageDigest

/** One subtitle file from the internet, as it came. Its address is not kept, as it may hold the user's key. */
class SavedSubtitle(val language: String, val label: String, val fit: LineFit, val bytes: ByteArray)

/**
 * Keeps subtitles from the internet in [folder], so that a video that was played before has them at once and without a
 * connection. The same rules as in model/saved_subtitles.blood. Not for the main thread.
 */
class SavedSubtitles(private val folder: File, private val most: Int = 200) {
    private fun place(video: String) =
        File(folder, MessageDigest.getInstance("SHA-1").digest(video.toByteArray()).joinToString("") { "%02x".format(it) })

    /** Those shown for [video], the first ones in front. Empty when [languages] are not those that were wanted then. */
    @Synchronized fun read(video: String, languages: List<String>): List<SavedSubtitle> = try {
        DataInputStream(place(video).readBytes().inputStream()).run {
            if (readInt() != KIND || readUTF() != languages.joinToString(",")) emptyList()
            else List(readInt()) { SavedSubtitle(readUTF(), readUTF(), LineFit(readInt(), readLong(), readLong()), ByteArray(readInt()).also(::readFully)) }
        }
    } catch (_: IOException) { emptyList() }

    /** Takes the place of another one in its language. With [first], it is the one to show. */
    @Synchronized fun keep(video: String, languages: List<String>, one: SavedSubtitle, first: Boolean) {
        val rest = read(video, languages).filter { it.language != one.language }
        val all = if (first) listOf(one) + rest else rest + one
        val out = ByteArrayOutputStream()
        DataOutputStream(out).run {
            writeInt(KIND)
            writeUTF(languages.joinToString(","))
            writeInt(all.size)
            for (s in all) {
                writeUTF(s.language)
                writeUTF(s.label)
                writeInt(s.fit.percent)
                writeLong(s.fit.shift)
                writeLong(s.fit.rate)
                writeInt(s.bytes.size)
                write(s.bytes)
            }
        }
        try {
            folder.mkdirs()
            // Not seen half written.
            val part = File(folder, "part")
            part.writeBytes(out.toByteArray())
            part.renameTo(place(video))
            folder.listFiles()?.sortedByDescending { it.lastModified() }?.drop(most)?.forEach { it.delete() }
        } catch (_: IOException) {}
    }

    private companion object { const val KIND = 0x50535331 }
}
