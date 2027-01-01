package io.github.ahmedadel1020.pulse

import java.util.Locale

/** [key] is from [filmKey], and [year] zero when the name has none. */
class Film<T>(val key: String, val title: String, val year: Int, val file: T) {
    val guess get() = TitleGuess(title, year)
}

/** How cameras and phones name their videos: "IMG_1995" is no film of that year. */
private val CAMERA_NAMES = setOf("img", "vid", "mov", "mvi", "dsc", "dscn", "dscf", "gopr", "pxl", "video", "clip", "recording", "screen recording")

/** The same for every file with this film. No show has such a key, because theirs have no gaps. The same as in model/films.blood, like all rules here. */
fun filmKey(g: TitleGuess): String {
    val name = simple(g.title)
    return if (g.episode > 0 || name.isEmpty()) "" else if (g.year > 0) "film $name ${g.year}" else "film $name"
}

/** Whether a video is a film, as far as its [name] and [length] tell, and not an episode or a video of the user's own. */
fun isFilm(name: String, g: TitleGuess, length: Long): Boolean {
    if (g.episode > 0 || simple(g.title).isEmpty() || g.title.lowercase() in CAMERA_NAMES) return false
    if (titleWords(plainName(name)).any { it == "sample" || it == "trailer" }) return false
    return g.year > 0 || isReleased(name, length)
}

/** What [Store.watched] holds for a video: the key of its episode or film, or nothing. */
fun watchKey(name: String, g: TitleGuess, length: Long) = if (g.episode > 0) episodeKey(g) else if (isFilm(name, g, length)) filmKey(g) else ""

/** The films by name. Of several files with the same film, the first one counts. */
fun <T> groupFilms(files: List<T>, name: (T) -> String, guess: (T) -> TitleGuess, length: (T) -> Long): List<Film<T>> =
    files.map { it to guess(it) }
        .filter { (file, g) -> isFilm(name(file), g, length(file)) }
        .map { (file, g) -> Film(filmKey(g), g.title, g.year, file) }
        .distinctBy { it.key }
        .sortedBy { it.key }

/** Whether it was begun and not finished. */
fun isUnfinished(position: Long, length: Long) = position >= 30_000 && length > 0 && !isWatchedAt(position, length)

/** "2021 · 2 h 35 min", as far as it is known. */
fun filmLine(year: Int, length: Long): String {
    val minutes = ((length + 30_000) / 60_000).toInt()
    val long = if (length < 60_000) "" else if (minutes < 60) "$minutes min" else if (minutes % 60 == 0) "${minutes / 60} h" else String.format(Locale.ROOT, "%d h %d min", minutes / 60, minutes % 60)
    return listOf(if (year > 0) "$year" else "", long).filter { it.isNotEmpty() }.joinToString(" · ")
}
