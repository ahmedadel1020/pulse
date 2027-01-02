package io.github.ahmedadel1020.pulse

import android.content.Context
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

enum class PictureSize(val label: String) { FIT("Fit"), FILL("Fill"), STRETCH("Stretch") }

/** What happens to a playing file when the user goes to another app. */
enum class WhenLeaving(val label: String) { SMALL("Small player"), SOUND("Sound only"), PAUSE("Pause") }

/** A file or web link. See MainActivity.id. */
class SavedFile(val uri: String, val id: String, val name: String)

class Playlist(val name: String, val files: List<SavedFile>)

/** Settings, the file opened last, and where each file was left. */
class Store(context: Context) {
    private val prefs = context.getSharedPreferences("pulse", Context.MODE_PRIVATE)

    var lastUri: String
        get() = prefs.getString("last_uri", "")!!
        set(v) = prefs.edit().putString("last_uri", v).apply()
    var accent: Int
        get() = prefs.getInt("accent", 0)
        set(v) = prefs.edit().putInt("accent", v).apply()
    var subtitleSize: Int
        get() = prefs.getInt("subtitle_size", 28)
        set(v) = prefs.edit().putInt("subtitle_size", v).apply()
    var subtitlePosition: Int
        get() = prefs.getInt("subtitle_position", 0)
        set(v) = prefs.edit().putInt("subtitle_position", v).apply()
    var subtitles: Boolean
        get() = prefs.getBoolean("subtitles", true)
        set(v) = prefs.edit().putBoolean("subtitles", v).apply()
    /** Of the subtitles chosen last. */
    var subtitleLanguage: String
        get() = prefs.getString("subtitle_language", "")!!
        set(v) = prefs.edit().putString("subtitle_language", v).apply()
    /** What to choose the second subtitles by, or nothing to show none. */
    var secondLanguage: String
        get() = prefs.getString("second_language", "")!!
        set(v) = prefs.edit().putString("second_language", v).apply()
    /** Names from LANGUAGES, the one to show first in front. */
    var subtitleLanguages: List<String>
        get() = prefs.getString("subtitle_languages", "")!!.split(',').filter { it in LANGUAGES }
        set(v) = prefs.edit().putString("subtitle_languages", v.joinToString(",")).apply()
    /** Search as soon as a video opens that has no subtitles in the first language. */
    var onlineAuto: Boolean
        get() = prefs.getBoolean("online_auto", true)
        set(v) = prefs.edit().putBoolean("online_auto", v).apply()
    var subtitleAddons: List<SubtitleAddon>
        get() = try {
            val all = JSONArray(prefs.getString("subtitle_addons", "[]")!!)
            // Older versions took links of other services, too.
            (0 until all.length()).map { all.getJSONObject(it) }.map { SubtitleAddon(it.getString("name"), it.getString("url")) }.filter { siteOf(it.url) != null }
        } catch (_: JSONException) { emptyList() }
        set(v) = prefs.edit().putString("subtitle_addons", JSONArray(v.map { JSONObject().put("name", it.name).put("url", it.url) }).toString()).apply()
    /** The name of the service whose setup page is open in the browser. Android may close Pulse meanwhile. After
     * half an hour it counts as given up. */
    var connecting: String
        get() = if (System.currentTimeMillis() - prefs.getLong("connecting_at", 0) in 0..30 * 60_000L) prefs.getString("connecting", "")!! else ""
        set(v) = prefs.edit().putString("connecting", v).putLong("connecting_at", System.currentTimeMillis()).apply()
    /** Of the audio track chosen last. Other files start with this language when they have it. */
    var audioLanguage: String
        get() = prefs.getString("audio_language", "")!!
        set(v) = prefs.edit().putString("audio_language", v).apply()
    /** In percent. */
    var boost: Int
        get() = prefs.getInt("boost", 100)
        set(v) = prefs.edit().putInt("boost", v).apply()
    /** Decibels for each of EQ_BANDS. */
    var equalizer: List<Float>
        get() = prefs.getString("equalizer", "")!!.split(',').mapNotNull { it.toFloatOrNull()?.coerceIn(-EQ_MOST.toFloat(), EQ_MOST.toFloat()) }
            .takeIf { it.size == EQ_BANDS.size } ?: EQ_PRESETS[0].second
        set(v) = prefs.edit().putString("equalizer", v.joinToString(",")).apply()
    /** An entry of SUBTITLE_COLORS. */
    var subtitleColor: Int
        get() = prefs.getInt("subtitle_color", 0)
        set(v) = prefs.edit().putInt("subtitle_color", v).apply()
    /** How much of the picture the color behind the text covers, in percent. */
    var subtitleBackground: Int
        get() = prefs.getInt("subtitle_background", 0)
        set(v) = prefs.edit().putInt("subtitle_background", v).apply()
    /** An entry of SUBTITLE_BACK_COLORS. */
    var subtitleBackColor: Int
        get() = prefs.getInt("subtitle_back_color", 0)
        set(v) = prefs.edit().putInt("subtitle_back_color", v).apply()
    /** An entry of SUBTITLE_FONTS. */
    var subtitleFont: Int
        get() = prefs.getInt("subtitle_font", 0)
        set(v) = prefs.edit().putInt("subtitle_font", v).apply()
    var subtitleBold: Boolean
        get() = prefs.getBoolean("subtitle_bold", false)
        set(v) = prefs.edit().putBoolean("subtitle_bold", v).apply()
    /** An entry of SUBTITLE_EDGES. */
    var subtitleEdge: Int
        get() = prefs.getInt("subtitle_edge", 1)
        set(v) = prefs.edit().putInt("subtitle_edge", v).apply()
    /** Pulse asks for the videos on this phone by itself only once. */
    var askedVideos: Boolean
        get() = prefs.getBoolean("asked_videos", false)
        set(v) = prefs.edit().putBoolean("asked_videos", v).apply()
    var pictureSize: PictureSize
        get() = PictureSize.entries.getOrElse(prefs.getInt("picture_size", 0)) { PictureSize.FIT }
        set(v) = prefs.edit().putInt("picture_size", v.ordinal).apply()
    var whenLeaving: WhenLeaving
        get() = WhenLeaving.entries.getOrElse(prefs.getInt("when_leaving", 0)) { WhenLeaving.SMALL }
        set(v) = prefs.edit().putInt("when_leaving", v.ordinal).apply()
    /** Go on with the next episode in the folder when the queue ends. */
    var autoNext: Boolean
        get() = prefs.getBoolean("auto_next", true)
        set(v) = prefs.edit().putBoolean("auto_next", v).apply()
    var autoUpdate: Boolean
        get() = prefs.getBoolean("auto_update", true)
        set(v) = prefs.edit().putBoolean("auto_update", v).apply()
    /** The user pressed Install and is on Android's page that allows it. Android may close Pulse meanwhile. */
    var installing: Boolean
        get() = System.currentTimeMillis() - prefs.getLong("installing_at", 0) in 0..5 * 60_000L
        set(v) = prefs.edit().putLong("installing_at", if (v) System.currentTimeMillis() else 0).apply()

    var playlists: List<Playlist>
        get() = try {
            val all = JSONArray(prefs.getString("playlists", "[]")!!)
            (0 until all.length()).map { i ->
                val list = all.getJSONObject(i)
                val files = list.getJSONArray("files")
                Playlist(list.getString("name"), (0 until files.length()).map {
                    val file = files.getJSONObject(it)
                    SavedFile(file.getString("uri"), file.getString("id"), file.getString("name"))
                })
            }
        } catch (_: JSONException) { emptyList() }
        set(v) {
            val all = JSONArray()
            for (list in v) {
                val files = JSONArray()
                for (file in list.files) files.put(JSONObject().put("uri", file.uri).put("id", file.id).put("name", file.name))
                all.put(JSONObject().put("name", list.name).put("files", files))
            }
            prefs.edit().putString("playlists", all.toString()).apply()
        }

    private fun intros() = try { JSONObject(prefs.getString("intros", "{}")!!) } catch (_: JSONException) { JSONObject() }

    /** The intro that the user marked for a show. */
    fun intro(show: String): Intro? = intros().optJSONArray(show)?.let { Intro(it.optLong(0), it.optLong(1)) }

    /** Null forgets it. */
    fun setIntro(show: String, intro: Intro?) {
        val all = intros()
        if (intro == null) all.remove(show) else all.put(show, JSONArray(listOf(intro.from, intro.to)))
        prefs.edit().putString("intros", all.toString()).apply()
    }

    /** From [episodeKey]. */
    var watched: Set<String>
        get() = prefs.getStringSet("watched", emptySet())!!.toSet()
        set(v) = prefs.edit().putStringSet("watched", v).apply()
    /** Get posters from the internet, which tells the service the names of the shows and films. */
    var showPosters: Boolean
        get() = prefs.getBoolean("show_posters", false)
        set(v) = prefs.edit().putBoolean("show_posters", v).apply()

    /** See [isHidden]. */
    var private: Set<String>
        get() = prefs.getStringSet("private", emptySet())!!.toSet()
        set(v) = prefs.edit().putStringSet("private", v).apply()
    /** Null until the user has chosen a PIN. */
    var pin: PinLock?
        get() = prefs.getString("pin_hash", "")!!.takeIf { it.isNotEmpty() }?.let { PinLock(prefs.getString("pin_salt", "")!!, it) }
        set(v) = prefs.edit().putString("pin_salt", v?.salt.orEmpty()).putString("pin_hash", v?.hash.orEmpty()).apply()
    /** Wrong PINs in a row, and when the next one may be tried, so that closing Pulse does not help. */
    var pinMisses: Int
        get() = prefs.getInt("pin_misses", 0)
        set(v) = prefs.edit().putInt("pin_misses", v).apply()
    var pinWaitUntil: Long
        get() = prefs.getLong("pin_wait", 0)
        set(v) = prefs.edit().putLong("pin_wait", v).apply()

    /** Read only once, as the main screen asks for each show and film. */
    private val posters by lazy { try { JSONObject(prefs.getString("posters", "{}")!!) } catch (_: JSONException) { JSONObject() } }

    /** Null when it was not looked for yet. */
    fun poster(show: String): ShowPoster? = posters.optJSONArray(show)?.let { ShowPoster(it.optString(0), it.optString(1)) }

    fun setPoster(show: String, poster: ShowPoster) =
        prefs.edit().putString("posters", posters.put(show, JSONArray(listOf(poster.id, poster.url))).toString()).apply()

    private fun resume() = try { JSONObject(prefs.getString("resume", "{}")!!) } catch (_: Exception) { JSONObject() }

    fun position(id: String) = resume().optLong(id, 0)

    fun positions(): Map<String, Long> = resume().let { all -> all.keys().asSequence().associateWith { all.optLong(it, 0) } }

    /** Zero forgets the file. The files left longest ago go first when there are many. */
    fun setPosition(id: String, ms: Long) {
        val all = resume()
        all.remove(id)
        if (ms > 0) all.put(id, ms)
        while (all.length() > 100) all.remove(all.keys().next())
        prefs.edit().putString("resume", all.toString()).apply()
    }
}
