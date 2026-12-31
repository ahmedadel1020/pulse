package io.github.ahmedadel1020.pulse

import android.content.Context
import org.json.JSONObject

/** Settings, the file opened last, and where each file was left. */
class Store(context: Context) {
    private val prefs = context.getSharedPreferences("pulse", Context.MODE_PRIVATE)

    var lastUri: String
        get() = prefs.getString("last_uri", "")!!
        set(v) = prefs.edit().putString("last_uri", v).apply()
    var lastTitle: String
        get() = prefs.getString("last_title", "")!!
        set(v) = prefs.edit().putString("last_title", v).apply()
    var accent: Int
        get() = prefs.getInt("accent", 0)
        set(v) = prefs.edit().putInt("accent", v).apply()
    var subtitleSize: Int
        get() = prefs.getInt("subtitle_size", 28)
        set(v) = prefs.edit().putInt("subtitle_size", v).apply()
    var subtitlePosition: Int
        get() = prefs.getInt("subtitle_position", 0)
        set(v) = prefs.edit().putInt("subtitle_position", v).apply()
    var autoUpdate: Boolean
        get() = prefs.getBoolean("auto_update", true)
        set(v) = prefs.edit().putBoolean("auto_update", v).apply()

    private fun resume() = try { JSONObject(prefs.getString("resume", "{}")!!) } catch (_: Exception) { JSONObject() }

    fun position(uri: String) = resume().optLong(uri, 0)

    /** Zero forgets the file. The files left longest ago go first when there are many. */
    fun setPosition(uri: String, ms: Long) {
        val all = resume()
        all.remove(uri)
        if (ms > 0) all.put(uri, ms)
        while (all.length() > 100) all.remove(all.keys().next())
        prefs.edit().putString("resume", all.toString()).apply()
    }
}
