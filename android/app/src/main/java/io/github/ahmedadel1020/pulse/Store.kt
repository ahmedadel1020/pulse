package io.github.ahmedadel1020.pulse

import android.content.Context
import org.json.JSONObject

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
