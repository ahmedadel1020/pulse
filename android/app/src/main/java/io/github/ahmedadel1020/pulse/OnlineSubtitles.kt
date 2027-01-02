package io.github.ahmedadel1020.pulse

import android.os.Handler
import android.os.Looper
import android.util.Log
import androidx.media3.common.text.Cue
import java.io.ByteArrayOutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.util.Locale
import kotlin.concurrent.thread
import org.json.JSONException
import org.json.JSONObject

/** Languages to choose from, with the codes that files and services use for them. */
private val CODES = ("Arabic ara ar,English eng en,French fre fra fr,German ger deu de,Spanish spa es,Italian ita it,Portuguese por pt pob pb," +
    "Turkish tur tr,Russian rus ru,Ukrainian ukr uk,Japanese jpn ja,Korean kor ko,Chinese chi zho zh zht zhe zhc,Hindi hin hi,Urdu urd ur," +
    "Persian per fas fa,Hebrew heb he iw,Dutch dut nld nl,Swedish swe sv,Norwegian nor nob no nb,Danish dan da,Finnish fin fi,Polish pol pl," +
    "Czech cze ces cs,Slovak slo slk sk,Hungarian hun hu,Romanian rum ron ro,Bulgarian bul bg,Greek gre ell el,Croatian hrv hr,Serbian srp sr," +
    "Indonesian ind id in,Malay may msa ms,Thai tha th,Vietnamese vie vi").split(',').map { it.split(' ') }

val LANGUAGES = CODES.map { it[0] }

/** The name in [LANGUAGES] for a code or a name. */
fun knownLanguage(tag: String?): String? {
    val plain = tag.orEmpty().trim().lowercase().substringBefore('-')
    return CODES.firstOrNull { codes -> codes.any { it.lowercase() == plain } }?.get(0)
}

/** A Stremio add-on that the user added. The address may hold a personal key, so it is never shown. */
class SubtitleAddon(val name: String, val url: String)

data class TitleMatch(val id: String, val name: String, val year: String)

/** [label] is the release that it was made for, or the name of the service. */
class OnlineSubtitle(val language: String, val label: String, val url: String, var score: Int) {
    /** Downloading it gave nothing that can be shown. */
    var failed = false
    var lines: CueTimeline<Cue>? = null
    /** Its lines start together with those in the film. */
    val fits get() = fit.percent >= GOOD_FIT
    var fit = LineFit()
    /** The whole file, as it came. */
    var bytes: ByteArray? = null

    /** Takes the downloaded file, with its times put right when it is known how. */
    fun take(got: Download, fit: LineFit) {
        this.fit = fit
        bytes = got.bytes
        lines = if (fits) got.lines.moved { fit.time(it / 1000) * 1000 } else got.lines
    }

    /** Moves the lines to where the speech of the film is. */
    fun move(by: SpeechFit) {
        fit = fit.then(by)
        lines = lines?.moved { maxOf(0, it / 1000 * by.rate / 1_000_000 + by.shift) * 1000 }
    }

    fun spans() = lines?.spans().orEmpty().map { (from, to) -> from / 1000 to if (to == Long.MAX_VALUE) from / 1000 + 3000 else to / 1000 }
}

class Download(val bytes: ByteArray, val lines: CueTimeline<Cue>)

fun titleQuery(g: TitleGuess) =
    "${BuildConfig.TITLES}/catalog/${if (g.episode > 0) "series" else "movie"}/top/search=${URLEncoder.encode(g.title, "UTF-8").replace("+", "%20")}.json"

fun subtitleQuery(service: String, g: TitleGuess, id: String) =
    if (g.episode > 0) "$service/subtitles/series/$id:${g.season}:${g.episode}.json" else "$service/subtitles/movie/$id.json"

/** The address of an add-on without "/manifest.json", from what its page gives to copy. */
fun cleanAddon(typed: String): String? {
    val link = cleanLink(typed.trim().replace(Regex("^stremio://"), "https://")) ?: return null
    return link.substringBefore("/manifest.json", "").ifEmpty { null }
}

/** A service that gives a link of their own to each user, on its page [setup]. [badge] stands for its picture. */
class SubtitleSite(val name: String, val badge: String, val color: Int, val setup: String, val host: String)

val SUBTITLE_SITES = listOf(
    SubtitleSite("SubSource", "SS", 0xFF1F7AE0.toInt(), BuildConfig.SUBSOURCE, hostOf(BuildConfig.SUBSOURCE)),
    SubtitleSite("SubDL", "DL", 0xFF5B45E0.toInt(), "https://stremio.subdl.com/configure", "subdl.com"),
)

private fun hostOf(url: String) = url.substringAfter("://", "").takeWhile { it !in "/?#" }

/** The entry of [SUBTITLE_SITES] that an address belongs to. */
fun siteOf(url: String) = hostOf(url).let { host -> SUBTITLE_SITES.firstOrNull { host == it.host || host.endsWith(".${it.host}") } }

/** The address of the add-on in a text that was copied, if it is a finished link of [site]. */
fun copiedAddon(text: String, site: SubtitleSite): String? {
    val scheme = site.setup.substringBefore("://") + "://"
    val url = cleanAddon(text.trim().replace(Regex("^stremio://"), scheme)) ?: return null
    // Without the user's settings in it, the service does not answer.
    return url.takeIf { it.startsWith(scheme) && siteOf(it) === site && '/' in it.removePrefix(scheme) }
}

/** The name of an add-on from its manifest, or null when it has no subtitles. */
fun readManifest(text: String): String? = try {
    val doc = JSONObject(text)
    val gives = doc.optJSONArray("resources")?.let { all -> (0 until all.length()).any { (all.optJSONObject(it)?.optString("name") ?: all.optString(it)) == "subtitles" } }
    doc.optString("name").trim().take(60).ifEmpty { null }.takeIf { gives == true }
} catch (_: JSONException) { null }

fun objects(text: String, name: String): List<JSONObject> = try {
    val all = JSONObject(text).optJSONArray(name)
    if (all == null) emptyList() else (0 until all.length()).mapNotNull { all.optJSONObject(it) }
} catch (_: JSONException) { emptyList() }

/** The titles that fit, the best one first. */
fun readMatches(text: String, g: TitleGuess): List<TitleMatch> = objects(text, "metas")
    .map { TitleMatch(it.optString("id"), it.optString("name"), it.optString("releaseInfo")) }.filter { it.id.startsWith("tt") }
    .sortedBy {
        val same = simple(it.name) == simple(g.title)
        val year = g.year > 0 && it.year.startsWith("${g.year}")
        if (same && (year || g.year == 0)) 0 else if (year) 1 else if (same) 2 else 3
    }.take(5)

/** To compare titles. */
fun simple(title: String) = titleWords(title).filter { it != "the" }.joinToString("")

private val QUOTES = Regex("['’]")
private val BETWEEN_WORDS = Regex("[^\\p{L}\\p{M}\\p{N}]+")

fun titleWords(text: String) = text.lowercase().replace(QUOTES, "").split(BETWEEN_WORDS).filter { it.isNotEmpty() }

/** The subtitles in [languages] from the answer of [service]. [file] is the name of the video. */
fun readListing(text: String, service: String, file: String, languages: List<String>): List<OnlineSubtitle> {
    val mine = titleWords(plainName(file))
    return objects(text, "subtitles").mapNotNull {
        val url = it.optString("url")
        val language = knownLanguage(it.optString("lang"))
        if (!isLink(url) || language == null || language !in languages) return@mapNotNull null
        val release = it.optString("subtitleFileName").ifEmpty { it.optString("title") }
        OnlineSubtitle(language, release.ifEmpty { service }, url, releaseScore(mine, titleWords(release)))
    }
}

/** How well a subtitle made for one release fits another: the lines are on time when both come from the same source. */
private fun releaseScore(mine: List<String>, theirs: List<String>): Int {
    val source = sourceOf(mine)
    val other = sourceOf(theirs)
    var score = if (source == null || other == null) 0 else if (source == other) 12 else -6
    // The last word is mostly the group that made the release.
    mine.forEachIndexed { i, word -> if (word in theirs) score += if (i == mine.size - 1) 8 else 1 }
    return score
}

private fun sourceOf(words: List<String>) = words.firstNotNullOfOrNull {
    when (it) {
        "bluray", "blu", "bdrip", "brrip", "remux", "bdremux", "bd" -> "disc"
        "web", "webrip", "webdl", "amzn", "nf", "atvp", "dsnp", "hmax" -> "web"
        "hdtv", "pdtv" -> "tv"
        "dvdrip", "dvd" -> "dvd"
        else -> null
    }
}

/** In the order of [languages], the best first, and at most [each] for a language. */
fun sortListing(all: List<OnlineSubtitle>, languages: List<String>, each: Int) =
    languages.flatMap { language -> all.filter { it.language == language }.sortedByDescending { it.score }.take(each) }

/** A release name without the title, year, and episode, which are the same in all results. */
fun shortRelease(label: String, title: String): String {
    val known = titleWords(title)
    val words = nameWords(plainName(label)).dropWhile { word ->
        word == "-" || readEpisode(word.lowercase()) != null || word.length == 4 && (word.toIntOrNull() ?: 0) >= 1900 || titleWords(word).all { it in known }
    }
    return words.joinToString(" ").ifEmpty { label }
}

/** As many as are compared at most. */
private const val EACH_LANGUAGE = 6

/** Finds and downloads subtitles for one file. Everything here is called on the main thread, and answers there. */
class OnlineSearch(private val store: Store, private val saved: SavedSubtitles, private val changed: () -> Unit, private val tell: (String) -> Unit, private val film: () -> () -> List<Long>, private val sound: () -> FilmSound?, private val again: (any: Boolean, choseItself: Boolean) -> Unit, private val show: (OnlineSubtitle, Boolean) -> Unit) {
    /** The file that was looked at, whether or not it was searched for. */
    var file = ""
    var guess = TitleGuess()
        private set
    var matches = emptyList<TitleMatch>()
        private set
    var matchAt = 0
        private set
    var found = emptyList<OnlineSubtitle>()
        private set
    /** What goes on now, or nothing. */
    var busy = ""
        private set
    /** What came out of the last search, if that needs words. */
    var note = ""
        private set

    /** The file to search for even if subtitles are kept for it. */
    private var anew = ""
    /** What shows was not picked by the user. */
    private var choseItself = false
    private var name = ""
    /** Shows only languages before this place among the preferred ones, as the file itself has that one. */
    private var before = 0
    private var byItself = false
    private var turn = 0
    /** Changes when listening to the film has to stop. */
    @Volatile private var ear = 0
    /** How much of that is done, in percent, or null when nobody listens. */
    var heard: Int? = null
        private set
    /** What was heard of the open film before, and how many pieces of it. */
    private var levels: Pair<FloatArray, Int>? = null
    private val main = Handler(Looper.getMainLooper())

    fun forget() {
        turn++
        ear++
        heard = null
        levels = null
        file = ""
        guess = TitleGuess()
        matches = emptyList()
        found = emptyList()
        busy = ""
        note = ""
    }

    /** Shows the subtitles that were found for [file] before. Calls [orElse] when there are none, unless another file is open by then. */
    fun openKept(file: String, guess: TitleGuess, orElse: () -> Unit) {
        forget()
        this.file = file
        val search = anew == file
        anew = ""
        if (search) return orElse()
        val mine = ++turn
        val languages = store.subtitleLanguages
        thread(isDaemon = true) {
            val all = saved.read(file, languages).mapNotNull { one ->
                readCues(one.bytes)?.let { lines -> OnlineSubtitle(one.language, one.label, "", 0).apply { take(Download(one.bytes, lines), one.fit) } }
            }
            main.post {
                if (mine != turn) return@post
                if (all.isEmpty()) return@post orElse()
                this.guess = guess
                found = all
                byItself = true
                choseItself = true
                note = "Kept from the last time"
                present(all[0], false)
                changed()
            }
        }
    }

    private fun present(subtitle: OnlineSubtitle, second: Boolean) {
        show(subtitle, second)
        val bytes = subtitle.bytes ?: return
        val video = file
        val languages = store.subtitleLanguages
        // Also those that were kept, so that they count as used.
        thread(isDaemon = true) { saved.keep(video, languages, SavedSubtitle(subtitle.language, subtitle.label, subtitle.fit, bytes), first = !second) }
    }

    /** Shows the best result when it is found. [byItself] stays quiet when there is none. */
    fun search(file: String, name: String, guess: TitleGuess, before: Int, byItself: Boolean) {
        forget()
        this.file = file
        this.name = name
        this.guess = guess
        this.before = before
        this.byItself = byItself
        if (guess.title.isEmpty()) return end("The file name does not say which title this is")
        later("Searching…", { fetch(titleQuery(guess))?.let { readMatches(it.decodeToString(), guess) } }) {
            when {
                it == null -> end("No answer from the internet. Check your connection")
                it.isEmpty() -> end("Nothing is known with this title")
                else -> { matches = it; askServices(0) }
            }
        }
    }

    /** Searches again under another of [matches]. */
    fun pickTitle(at: Int) {
        byItself = false
        askServices(at)
    }

    private fun askServices(at: Int) {
        matchAt = at
        found = emptyList()
        val languages = store.subtitleLanguages
        val services = listOf(SubtitleAddon("OpenSubtitles", BuildConfig.SUBTITLES)) + store.subtitleAddons
        later("Searching…", { services.map { it to fetch(subtitleQuery(it.url, guess, matches[at].id)) } }) { answers ->
            found = sortListing(answers.flatMap { (service, answer) -> answer?.let { readListing(it.decodeToString(), service.name, name, languages) }.orEmpty() }, languages, EACH_LANGUAGE)
            val silent = answers.firstOrNull { it.second == null }?.first
            if (silent != null) note = "${silent.name} did not answer"
            if (found.isNotEmpty()) return@later showBest()
            if (byItself && silent == null && before == languages.size) tell("No subtitles found online for this video")
            end(note.ifEmpty { "No subtitles in your languages" })
        }
    }

    /** Compares the results in the best language with the film, puts the one that fits best first, and shows it. */
    private fun showBest() {
        val languages = store.subtitleLanguages
        val language = found.firstOrNull { !it.failed }?.language ?: return end("The subtitles could not be downloaded")
        if (languages.indexOf(language) >= before) return
        val all = found.filter { it.language == language && !it.failed }
        val film = film()
        later("Finding the best one…", { compare(film(), all.map { it.url }) }) { (times, lines) ->
            val starts = lines.map { it?.lines?.starts() }
            val scores = fitScores(all.mapIndexed { i, one -> Compared(one.score, starts.getOrNull(i)) }, times)
            lines.forEachIndexed { i, got ->
                val fit = starts[i]?.let { fitLines(times, it) } ?: LineFit()
                if (got != null) all[i].take(got, fit)
                all[i].failed = got == null
                all[i].score = scores[i]
            }
            found = sortListing(found, languages, EACH_LANGUAGE)
            val best = found.firstOrNull { it.language == language && it.lines != null }
            if (best == null) showBest() else {
                choseItself = true
                present(best, false)
                if (times.size >= MIN_FILM_LINES && !best.fits) tell("$language subtitles found, but they may not be on time")
                // Nothing in the film says whether they are on time, so its speech has to.
                if (times.size < MIN_FILM_LINES) listen(best, asked = false)
            }
        }
    }

    /** The [times] in the film, and the lines at [urls]. Every download counts for the user's limit at the service, so it ends at the first that surely fits. Without times none ever does, and a few are enough. */
    private fun compare(times: List<Long>, urls: List<String>): Pair<List<Long>, List<Download?>> {
        val lines = ArrayList<Download?>()
        for (url in urls) {
            lines += download(url)
            if (times.size < MIN_FILM_LINES && lines.count { it != null } >= 4) break
            if (fitLines(times, lines.last()?.lines?.starts().orEmpty()).percent >= SURE_FIT) break
        }
        return times to lines
    }

    private fun download(url: String) = fetch(url)?.let { bytes -> readCues(bytes)?.let { Download(bytes, it) } }

    private fun CueTimeline<Cue>.starts() = all().map { it.first / 1000 }

    /** With [second], it shows above the first subtitles. */
    fun pick(subtitle: OnlineSubtitle, second: Boolean) {
        if (!second) {
            choseItself = false
            ear++
            heard = null
        }
        if (subtitle.lines != null) return present(subtitle, second)
        val film = film()
        later("Downloading…", { download(subtitle.url)?.let { got -> got to fitLines(film(), got.lines.starts()) } }) { got ->
            subtitle.failed = got == null
            if (got == null) return@later tell("These subtitles could not be downloaded")
            subtitle.take(got.first, got.second)
            present(subtitle, second)
        }
    }

    /** Listens to the film, and moves [subtitle] to where the speech is. When it does not belong to the film, looks for one that does. */
    fun listen(subtitle: OnlineSubtitle, asked: Boolean) {
        if (heard != null) return
        val film = sound() ?: return if (asked) tell("This video is too short to compare with its speech") else Unit
        val before = levels
        before?.first?.copyInto(film.levels)
        val others = if (choseItself) found.filter { it !== subtitle && it.language == subtitle.language && !it.failed }.take(3) else emptyList()
        val mine = ++ear
        heard = 0
        changed()
        thread(isDaemon = true) {
            var pieces = before?.second ?: 0
            var can = true
            var right: OnlineSubtitle? = null
            var fit = SpeechFit()
            for (goal in listOf(SPEECH_PIECES, SPEECH_MORE_PIECES)) {
                while (can && pieces < goal && mine == ear) {
                    can = film.hear(pieces) { mine != ear }
                    pieces++
                    val percent = pieces * 100 / goal
                    main.post { if (mine == ear) { heard = percent; changed() } }
                }
                if (!can || mine != ear) break
                fit = fitSpeech(film.levels, subtitle.spans())
                if (BuildConfig.DEBUG) Log.d("PulseSpeech", "$pieces pieces: $fit")
                if (fit.score >= SURE_SPEECH) { right = subtitle; break }
            }
            film.close()
            val got = HashMap<OnlineSubtitle, Download>()
            if (right == null && can) for (other in others) {
                if (mine != ear) break
                if (other.lines == null) got[other] = download(other.url) ?: continue
                fit = fitSpeech(film.levels, got[other]?.let { OnlineSubtitle("", "", "", 0).apply { take(it, LineFit()) } }?.spans() ?: other.spans())
                if (fit.score >= SURE_SPEECH) { right = other; break }
            }
            val done = pieces
            main.post {
                if (mine != ear) return@post
                heard = null
                if (can) levels = film.levels to done
                for ((one, file) in got) one.take(file, LineFit())
                val it = right
                when {
                    it != null -> moveTo(it, fit, it !== subtitle, asked)
                    asked -> tell(if (can) "The speech does not say where these subtitles belong" else "This phone cannot compare the sound of this video")
                }
                changed()
            }
        }
    }

    private fun moveTo(subtitle: OnlineSubtitle, fit: SpeechFit, other: Boolean, asked: Boolean) {
        val worth = fit.worthMoving(asked)
        if (worth) subtitle.move(fit)
        if (worth || other || asked) present(subtitle, false)
        if (worth) tell(if (fit.rate == 1_000_000L) "Subtitles moved by ${String.format(Locale.ROOT, "%+.1f", fit.shift / 1000f)} s to match the speech" else "Subtitles now match the speech")
        else if (asked) tell("The subtitles are on time")
    }

    private fun end(why: String) {
        note = why
        if (!byItself) tell(why)
    }

    private fun <T> later(doing: String, work: () -> T, then: (T) -> Unit) {
        val mine = ++turn
        busy = doing
        note = ""
        changed()
        thread(isDaemon = true) {
            val result = work()
            main.post {
                if (mine == turn) {
                    busy = ""
                    then(result)
                    changed()
                }
            }
        }
    }

    fun addAddon(url: String) {
        val site = siteOf(url)
        thread(isDaemon = true) {
            val answer = fetch("$url/manifest.json")
            main.post {
                val name = answer?.let { readManifest(it.decodeToString()) }
                if (name != null) {
                    // The same one again has new settings or a new key.
                    store.subtitleAddons = store.subtitleAddons.filter { it.name != name && (site == null || siteOf(it.url) !== site) } + SubtitleAddon(name, url)
                    if (site?.name == store.connecting) store.connecting = ""
                }
                changed()
                // A new service may know better subtitles for the open film. What the user picked stays.
                if (name != null && guess.title.isNotEmpty()) anew = file
                if (name != null && guess.title.isNotEmpty()) again(found.any { it.lines != null }, choseItself)
                tell(if (name != null) "${site?.name ?: name} is connected" else if (answer == null) "The add-on did not answer. Check its link" else "This link is not an add-on for subtitles")
            }
        }
    }
}

/** Null when it fails or is larger than any subtitle file or poster. */
fun fetch(url: String): ByteArray? = try {
    (URL(url).openConnection() as HttpURLConnection).run {
        connectTimeout = 8000
        readTimeout = 15000
        // Android's own text names the model of the phone.
        setRequestProperty("User-Agent", "Pulse")
        if (responseCode != 200) null else inputStream.use { from ->
            val out = ByteArrayOutputStream()
            val buffer = ByteArray(1 shl 16)
            var n = from.read(buffer)
            while (n >= 0 && out.size() <= 4 shl 20) {
                out.write(buffer, 0, n)
                n = from.read(buffer)
            }
            if (n >= 0) null else out.toByteArray()
        }
    }
} catch (_: Exception) { null }
