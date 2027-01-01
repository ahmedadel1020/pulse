package io.github.ahmedadel1020.pulse

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.Handler
import android.os.Looper
import android.util.Log
import java.io.File
import java.util.concurrent.Executors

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

/** The poster of the first result with the same name. Null when this is no answer of the service. */
fun readPoster(text: String, show: String): ShowPoster? {
    if (!text.contains("\"metas\"")) return null
    // Pictures come as safely as the titles do.
    val safe = BuildConfig.TITLES.substringBefore("://") + "://"
    return objects(text, "metas").map { it.optString("name") to ShowPoster(it.optString("id"), it.optString("poster")) }
        // The id becomes the name of a file.
        .firstOrNull { (name, p) -> simple(name) == show && p.id.matches(Regex("tt\\d{1,18}")) && p.url.startsWith(safe) }?.second ?: ShowPoster("", "")
}

/** Gets posters and keeps them on the phone. Call it on the main thread. */
class Posters(context: Context, private val store: Store, private val changed: () -> Unit) {
    private val folder = File(context.filesDir, "posters")
    private val worker = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())
    /** Asked for since the app started. What failed is not tried again until the next start. */
    private val asked = HashSet<String>()

    fun file(show: String): File? = if (!store.showPosters) null else store.poster(show)?.id?.takeIf { it.isNotEmpty() }?.let { File(folder, it) }?.takeIf { it.exists() }

    fun want(shows: List<TvShow<PhoneVideo>>) {
        if (!store.showPosters) return
        for (show in shows) {
            val known = store.poster(show.key)
            if (known?.id == "" || file(show.key) != null || !asked.add(show.key)) continue
            worker.execute { get(show.key, show.title, known) }
        }
    }

    private fun get(show: String, title: String, known: ShowPoster?) {
        // Turned off meanwhile.
        if (!store.showPosters) {
            main.post { asked.remove(show) }
            return
        }
        val poster = known ?: fetch(titleQuery(TitleGuess(title, 0, 1, 1)))?.let { readPoster(it.decodeToString(), show) } ?: return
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
        if (BuildConfig.DEBUG) Log.d("PulsePoster", "${poster.id} $title")
        main.post(changed)
    }

    fun close() { worker.shutdownNow() }

    companion object {
        fun picture(file: File): Bitmap? = BitmapFactory.decodeFile(file.path)
    }
}
