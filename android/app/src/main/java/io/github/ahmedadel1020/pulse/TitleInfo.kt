package io.github.ahmedadel1020.pulse

import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/** What the page of a film or show says about it. The same as in model/title_info.blood. */
data class TitleInfo(val rating: String = "", val genres: String = "", val about: String = "", val cast: String = "", val director: String = "") {
    /** The rating is out of ten. */
    val line get() = listOf(if (rating.isEmpty()) "" else "★ $rating", genres).filter { it.isNotEmpty() }.joinToString("  ·  ")
    val lines get() = listOf(line, about, if (cast.isEmpty()) "" else "With $cast", if (director.isEmpty()) "" else "Directed by $director")
}

private const val MOST_ABOUT = 700

fun infoQuery(id: String, series: Boolean) = "${BuildConfig.TITLES}/meta/${if (series) "series" else "movie"}/$id.json"

/** Null when this is no answer about the title [id]. */
fun readTitleInfo(text: String, id: String): TitleInfo? {
    val meta = try { JSONObject(text).optJSONObject("meta") } catch (_: JSONException) { null } ?: return null
    fun word(key: String) = (meta.opt(key) as? String).orEmpty().trim()
    fun names(key: String, most: Int): String {
        val all = meta.opt(key) as? JSONArray ?: return ""
        return (0 until all.length()).mapNotNull { (all.opt(it) as? String)?.trim()?.ifEmpty { null } }.take(most).joinToString(", ")
    }
    if (word("id") != id) return null
    val rating = word("imdbRating").takeIf { it.length <= 4 && (it.toDoubleOrNull() ?: 0.0) in 0.1..10.0 }.orEmpty()
    return TitleInfo(rating, names("genres", 3).ifEmpty { names("genre", 3) }, shorten(word("description"), MOST_ABOUT), names("cast", 4), names("director", 2))
}

/** What [readTitleInfo] reads again, without the rest of the answer. */
fun keptInfo(id: String, info: TitleInfo): String {
    fun list(names: String) = JSONArray(listOf(names).filter { it.isNotEmpty() })
    val meta = JSONObject().put("id", id).put("imdbRating", info.rating).put("genres", list(info.genres))
        .put("description", info.about).put("cast", list(info.cast)).put("director", list(info.director))
    return JSONObject().put("meta", meta).toString()
}

/** Ends after a whole word when it is longer than [most]. */
fun shorten(text: String, most: Int): String {
    if (text.length <= most) return text
    val end = text.lastIndexOf(' ', most)
    return text.take(if (end > 0) end else most) + "…"
}
