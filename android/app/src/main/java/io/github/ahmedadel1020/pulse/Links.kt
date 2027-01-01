package io.github.ahmedadel1020.pulse

fun isLink(address: String) = address.startsWith("http://", ignoreCase = true) || address.startsWith("https://", ignoreCase = true)

/** The web address in what the user typed or pasted, or null. An address without a scheme gets https. */
fun cleanLink(typed: String): String? {
    val text = typed.trim()
    if (text.isEmpty() || text.any { it.isWhitespace() || it == '\\' }) return null
    val whole = Regex("^[A-Za-z][A-Za-z0-9+.-]*://").containsMatchIn(text)
    val link = if (whole) text else "https://$text"
    if (!isLink(link)) return null
    val host = link.substringAfter("://").takeWhile { it !in "/?#" }
    // At least "a.b/c", or a name on the home network with a port.
    return if (host.isEmpty() || !whole && '.' !in host && ':' !in host) null else link
}
