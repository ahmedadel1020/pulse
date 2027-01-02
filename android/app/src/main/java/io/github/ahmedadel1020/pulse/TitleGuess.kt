package io.github.ahmedadel1020.pulse

/** Which film or episode a file holds. [season] and [episode] are both zero for a film. */
data class TitleGuess(val title: String = "", val year: Int = 0, val season: Int = 0, val episode: Int = 0) {
    override fun toString() = if (episode > 0) "$title · S$season E$episode" else if (year > 0) "$title ($year)" else title
}

/** What release names put after the title. The same as in model/title_guess.blood, like all rules here. */
private val RELEASE_WORDS = ("2160p 1440p 1080p 1080i 720p 576p 540p 480p 360p 4k 8k uhd fhd " +
    "bluray blu bdrip brrip bdremux remux web webrip webdl hdtv hdrip dvdrip dvd hdcam cam " +
    "x264 x265 h264 h265 hevc avc xvid divx av1 10bit 8bit hdr hdr10 dv sdr aac ac3 eac3 ddp5 dd5 dts flac atmos truehd " +
    "proper repack extended unrated remastered imax multi dual dubbed subbed complete amzn nf atvp dsnp hmax").split(' ').toSet()

// Kept, because making one takes longer than using it, and a phone may hold thousands of videos.
private val ENDING = Regex("\\.(?!\\d+$)[A-Za-z0-9]{2,4}$")
private val NUMBERED = listOf("", "e", "ep").associateWith { Regex("$it([0-9]{1,4})(v[0-9])?") }
private val EPISODES = listOf(Regex("s([0-9]{1,2})(?:e([0-9]{1,4})(?![0-9]).*)?"), Regex("([0-9]{1,2})x([0-9]{1,2})(?![0-9]).*"))

private val COMMON_FOLDERS = setOf("download", "downloads", "movie", "movies", "film", "films", "video", "videos", "desktop", "documents", "pictures",
    "music", "media", "dcim", "camera", "tv", "tv shows", "shows", "series", "anime", "new folder", "telegram", "telegram video", "whatsapp video", "0")

/** [folders] are the names of the folders that hold the file, the nearest first, for a file named only "S01E02". */
fun guessTitle(name: String, folders: List<String> = emptyList()): TitleGuess {
    var guess = readName(plainName(name))
    if (guess.title.isEmpty()) for (folder in folders.take(2)) {
        if (folder.lowercase() in COMMON_FOLDERS) break
        val from = readName(folder)
        if (guess.season == 0) guess = guess.copy(season = from.season)
        if (from.title.isEmpty()) continue
        guess = guess.copy(title = from.title, year = if (guess.year == 0) from.year else guess.year)
        break
    }
    // Anime is numbered without seasons.
    return if (guess.episode > 0 && guess.season == 0) guess.copy(season = 1) else guess
}

/** Whether the file is a film or an episode and not a video of the user's own, whose name is nobody's business. */
fun isReleased(name: String, lengthMs: Long) = guessTitle(name).episode > 0 || lengthMs >= 40 * 60_000 ||
    nameWords(plainName(name)).any { isReleaseWord(it.lowercase()) }

/** Without the ending, such as ".mkv". */
fun plainName(name: String) = name.replace(ENDING, "")

private fun readName(name: String): TitleGuess {
    val words = nameWords(name)
    var season = 0
    var episode = 0
    var end = words.size
    for (i in words.indices) {
        val word = words[i].lowercase()
        val next = words.getOrNull(i + 1)?.lowercase()
        val found = readEpisode(word)
        if (found != null) {
            season = found.first
            // "S01 E02"
            episode = if (found.second > 0) found.second else next?.let { numbered(it, "e", "ep") } ?: 0
            end = i
            break
        }
        val alone = numbered(word, "e", "ep")
        if (alone != null) {
            episode = alone
            end = i
            break
        }
        if (next != null && word in setOf("season", "episode", "ep", "-")) {
            // "Title - 05", as anime is named, but not "Title - 2013".
            val n = numbered(next, "")
            if (n != null && n in 1..1899) {
                if (word == "season") season = n else episode = n
                end = minOf(end, i)
                if (word != "season") break
            }
        }
        if (i > 0 && isReleaseWord(word)) {
            end = minOf(end, i)
            break
        }
    }
    // The last year, because a title may hold one too: "Blade Runner 2049 2017".
    val yearAt = (1 until end).lastOrNull { isYear(words[it]) }
    if (yearAt != null) end = yearAt
    while (end > 0 && words[end - 1] == "-") end--
    return TitleGuess(words.take(end).joinToString(" "), yearAt?.let { words[it].toInt() } ?: 0, season, episode)
}

private fun isYear(word: String) = word.length == 4 && word.all { it in '0'..'9' } && word.toInt() in 1900..2099

/** What stands in brackets goes, except for a year. */
fun nameWords(name: String): List<String> {
    val plain = StringBuilder()
    val inside = StringBuilder()
    var depth = 0
    for (c in name) when {
        c in "[({" -> { depth++; inside.clear() }
        c in "])}" && depth > 0 -> { depth--; plain.append(if (isYear(inside.trim().toString())) " ${inside.trim()} " else " ") }
        depth > 0 -> inside.append(c)
        else -> plain.append(if (c == '.' || c == '_') ' ' else c)
    }
    return plain.split(' ').filter { it.isNotEmpty() }
}

private fun isReleaseWord(word: String) = word.substringBefore('-') in RELEASE_WORDS

/** The number in "e05" or "05v2", after one of [starts]. */
private fun numbered(word: String, vararg starts: String) = starts.firstNotNullOfOrNull {
    NUMBERED.getValue(it).matchEntire(word)?.groupValues?.get(1)?.toInt()
}

/** Season and episode in "s01e02", "s01e02e03", "s01e02-e03", "1x02", or "s01", which has no episode. "1x264" is none. */
fun readEpisode(word: String): Pair<Int, Int>? {
    val m = EPISODES.firstNotNullOfOrNull { it.matchEntire(word) } ?: return null
    return m.groupValues[1].toInt() to (m.groupValues[2].toIntOrNull() ?: 0)
}
