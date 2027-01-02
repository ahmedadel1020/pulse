package io.github.ahmedadel1020.pulse

/**
 * Which of [files], all in one folder, holds the episode after [name]. Of several releases, the most similar one.
 * The same rules as in model/next_episode.blood.
 */
fun nextEpisode(name: String, files: List<String>, folders: List<String> = emptyList()): String? {
    val now = guessTitle(name, folders)
    if (now.episode == 0) return null
    val last = lastEpisode(name, now.episode)
    val mine = titleWords(name)
    return files.filter { it != name }.mapNotNull { file ->
        val g = guessTitle(file, folders)
        val follows = g.season == now.season && g.episode == last + 1 || g.season == now.season + 1 && g.episode == 1
        if (!follows || simple(g.title) != simple(now.title)) null
        else file to (if (g.season == now.season) 1000 else 1) + titleWords(file).count { it in mine }
    }.maxByOrNull { it.second }?.first
}

/** The last episode in a file that holds several, such as "S04E10E11" or "S04E10-E11". */
private fun lastEpisode(name: String, first: Int): Int {
    val found = Regex("[sS]\\d{1,2}((?:-?[eE]\\d{1,3})+)").find(name) ?: return first
    var last = first
    for (n in Regex("\\d+").findAll(found.groupValues[1])) if (n.value.toInt() == last + 1) last++
    return last
}

/** Whether every word of [typed] is somewhere in [name]. */
fun nameFits(name: String, typed: String) = typed.isBlank() || wordsFit(searchText(name), titleWords(typed))

/** What [wordsFit] looks in. */
fun searchText(name: String) = titleWords(name).joinToString(" ")
fun wordsFit(text: String, typed: List<String>) = typed.all { it in text }
