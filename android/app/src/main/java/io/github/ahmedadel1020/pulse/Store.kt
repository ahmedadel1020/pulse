package io.github.ahmedadel1020.pulse

import android.content.Context
import org.json.JSONObject

enum class PictureSize(val label: String) { FIT("Fit"), FILL("Fill"), STRETCH("Stretch") }

/** What happens to a playing file when the user goes to another app. */
enum class WhenLeaving(val label: String) { SMALL("Small player"), SOUND("Sound only"), PAUSE("Pause") }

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
    /** Of the audio track chosen last. Other files start with this language when they have it. */
    var audioLanguage: String
        get() = prefs.getString("audio_language", "")!!
        set(v) = prefs.edit().putString("audio_language", v).apply()
    /** In percent. */
    var boost: Int
        get() = prefs.getInt("boost", 100)
        set(v) = prefs.edit().putInt("boost", v).apply()
    /** An entry of SUBTITLE_COLORS. */
    var subtitleColor: Int
        get() = prefs.getInt("subtitle_color", 0)
        set(v) = prefs.edit().putInt("subtitle_color", v).apply()
    /** Percent of black behind the text. */
    var subtitleBackground: Int
        get() = prefs.getInt("subtitle_background", 0)
        set(v) = prefs.edit().putInt("subtitle_background", v).apply()
    var pictureSize: PictureSize
        get() = PictureSize.entries.getOrElse(prefs.getInt("picture_size", 0)) { PictureSize.FIT }
        set(v) = prefs.edit().putInt("picture_size", v.ordinal).apply()
    var whenLeaving: WhenLeaving
        get() = WhenLeaving.entries.getOrElse(prefs.getInt("when_leaving", 0)) { WhenLeaving.SMALL }
        set(v) = prefs.edit().putInt("when_leaving", v.ordinal).apply()
    var autoUpdate: Boolean
        get() = prefs.getBoolean("auto_update", true)
        set(v) = prefs.edit().putBoolean("auto_update", v).apply()

    private fun resume() = try { JSONObject(prefs.getString("resume", "{}")!!) } catch (_: Exception) { JSONObject() }

    fun position(id: String) = resume().optLong(id, 0)

    /** Zero forgets the file. The files left longest ago go first when there are many. */
    fun setPosition(id: String, ms: Long) {
        val all = resume()
        all.remove(id)
        if (ms > 0) all.put(id, ms)
        while (all.length() > 100) all.remove(all.keys().next())
        prefs.edit().putString("resume", all.toString()).apply()
    }
}
