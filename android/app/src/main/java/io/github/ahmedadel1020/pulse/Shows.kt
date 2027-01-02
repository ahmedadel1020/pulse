package io.github.ahmedadel1020.pulse

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.Handler
import android.os.Looper
import android.util.Log
import java.io.File
import java.io.IOException
import java.util.concurrent.Executors
import kotlin.math.abs

/** [key] is from [episodeKey]. */
class Episode<T>(val file: T, val season: Int, val number: Int, val key: String) {
    override fun toString() = "S$season E$number"
}

/** [key] is from [showKey]. */
class TvShow<T>(val key: String, val title: String, val episodes: List<Episode<T>>)

/** The id and address are empty when it was looked for and there is none. */
class ShowPoster(val id: String, val url: String)

/** The same for every file with this episode, so that another release of it stays watched. Empty for a film. */
fun episodeKey(g: TitleGuess) = showKey(g).let { if (it.isEmpty()) "" else "$it s${g.season}e${g.episode}" }

/** The shows by name, with their episodes in order. Of several files with the same episode, the first one counts. The same as in model/shows.blood. */
fun <T> groupShows(files: List<T>, guess: (T) -> TitleGuess): List<TvShow<T>> = files.map { it to guess(it) }
    .filter { (_, g) -> showKey(g).isNotEmpty() }
    .distinctBy { (_, g) -> episodeKey(g) }
    .groupBy { (_, g) -> showKey(g) }
    .map { (key, all) ->
        TvShow(key, all[0].second.title, all.map { (file, g) -> Episode(file, g.season, g.episode, episodeKey(g)) }.sortedWith(compareBy({ it.season }, { it.number })))
    }.sortedBy { it.key }

/** The last episode that was begun, or the one after it when it was watched, or the first one. Null when the last one of all was watched. */
fun <T> nextToWatch(show: TvShow<T>, watched: Set<String>, begun: (T) -> Boolean): Episode<T>? {
    var next = 0
    show.episodes.forEachIndexed { i, e -> if (e.key in watched) next = i + 1 else if (begun(e.file)) next = i }
    return show.episodes.getOrNull(next)
}

/** An episode counts as watched once only the credits are left. */
fun isWatchedAt(position: Long, length: Long) = length > 0 && position * 10 >= length * 9

fun <T> showLine(show: TvShow<T>, watched: Set<String>): String {
    val all = if (show.episodes.size == 1) "1 episode" else "${show.episodes.size} episodes"
    val seen = show.episodes.count { it.key in watched }
    return if (seen == 0) all else if (seen == show.episodes.size) "$all, all watched" else "$all, $seen watched"
}

/** The poster of the first result with the same name, and for a film of the same year. Null when this is no answer of the service. */
fun readPoster(text: String, title: TitleGuess): ShowPoster? {
    if (!text.contains("\"metas\"")) return null
    // Pictures come as safely as the titles do.
    val safe = BuildConfig.TITLES.substringBefore("://") + "://"
    val name = simple(title.title)
    val found = objects(text, "metas").filter { simple(it.optString("name")) == name }
        .map { (it.optString("releaseInfo").take(4).toIntOrNull() ?: 0) to ShowPoster(it.optString("id"), it.optString("poster")) }
        // The id becomes the name of a file.
        .filter { (_, p) -> p.id.matches(Regex("tt\\d{1,18}")) && p.url.startsWith(safe) }
    val best = if (title.episode > 0 || title.year == 0) found.firstOrNull()
        else found.firstOrNull { it.first == title.year } ?: found.firstOrNull { abs(it.first - title.year) == 1 }
    return best?.second ?: ShowPoster("", "")
}

/** Gets posters and keeps them on the phone. Call it on the main thread. */
class Posters(context: Context, private val store: Store, private val changed: () -> Unit) {
    private val folder = File(context.filesDir, "posters")
    private val worker = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())
    /** Asked for since the app started. What failed is not tried again until the next start. */
    private val asked = HashSet<String>()

    fun file(show: String): File? = if (!store.showPosters) null else store.poster(show)?.id?.takeIf { it.isNotEmpty() }?.let { File(folder, it) }?.takeIf { it.exists() }

    private val infos = HashMap<String, TitleInfo>()

    private fun keptDetails(id: String) = try { readTitleInfo(File(folder, "$id.json").readText(), id) } catch (_: IOException) { null }

    private fun details(id: String, series: Boolean): TitleInfo? {
        // Turned off meanwhile.
        if (!store.showPosters) return null
        val info = fetch(infoQuery(id, series))?.let { readTitleInfo(it.decodeToString(), id) } ?: return null
        try {
            folder.mkdirs()
            val part = File(folder, "$id.json.part")
            part.writeText(keptInfo(id, info))
            part.renameTo(File(folder, "$id.json"))
        } catch (e: IOException) { Log.w("PulsePoster", e) }
        return info
    }

    /** What is known about a show or film. Otherwise it is looked up, and [changed] is called when it came. */
    fun info(key: String, series: Boolean): TitleInfo? {
        if (!store.showPosters) return null
        val id = store.poster(key)?.id.orEmpty()
        if (id.isEmpty()) return null
        infos[id]?.let { return it }
        if (!asked.add("about $id")) return null
        worker.execute {
            val info = keptDetails(id) ?: details(id, series)
            main.post {
                if (info != null) {
                    infos[id] = info
                    changed()
                }
            }
        }
        return null
    }

    /** Takes the keys of shows or films, with their titles. */
    fun want(titles: List<Pair<String, TitleGuess>>) {
        if (!store.showPosters) return
        for ((key, title) in titles) {
            val known = store.poster(key)
            if (known?.id == "" || file(key) != null || !asked.add(key)) continue
            worker.execute { get(key, title, known) }
        }
    }

    private fun get(show: String, title: TitleGuess, known: ShowPoster?) {
        // Turned off meanwhile.
        if (!store.showPosters) {
            main.post { asked.remove(show) }
            return
        }
        val poster = known ?: fetch(titleQuery(title))?.let { readPoster(it.decodeToString(), title) } ?: return
        if (known == null) main.post { store.setPoster(show, poster) }
        if (poster.id.isEmpty()) return
        val picture = fetch(poster.url) ?: return
        try {
            folder.mkdirs()
            // Not seen half written.
            val part = File(folder, "${poster.id}.part")
            part.writeBytes(picture)
            if (!part.renameTo(File(folder, poster.id))) return
        } catch (e: Exception) { Log.w("PulsePoster", e); return }
        if (BuildConfig.DEBUG) Log.d("PulsePoster", "${poster.id} ${title.title}")
        main.post(changed)
    }

    fun close() { worker.shutdownNow() }

    companion object {
        fun picture(file: File): Bitmap? = BitmapFactory.decodeFile(file.path)
    }
}
