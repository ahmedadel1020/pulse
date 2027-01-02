package io.github.ahmedadel1020.pulse

import kotlin.math.abs

// How well subtitles fit a film, by comparing when their lines start with the lines of a track in the film itself.
// The same as in model/subtitle_fit.blood. Subtitles for the same film reach 60 to 100 percent, those for another one 10 to 20.

/** From here on, subtitles belong to the film. */
const val GOOD_FIT = 50
/** Good enough to look no further. */
const val SURE_FIT = 75
/** Fewer lines are only signs, or chapters, and say nothing. */
const val MIN_FILM_LINES = 50
private const val REACH = 60_000L
private const val STEP = 100L
private const val MOST_LINES = 4000
/** Films are also sold at 25 instead of 23.976 pictures a second. In millionths. */
private val RATES = longArrayOf(1_000_000, 1_042_709, 959_040)

/** [percent] of the lines start together with one of the film. Times are in milliseconds. */
data class LineFit(val percent: Int = 0, val shift: Long = 0, val rate: Long = 1_000_000) {
    fun time(ms: Long) = maxOf(0, ms * rate / 1_000_000 + shift)
}

/** The best shift and rate for [lines], both in order of time. */
fun fitLines(film: List<Long>, lines: List<Long>): LineFit {
    var best = LineFit()
    if (film.size !in MIN_FILM_LINES..MOST_LINES * 4 || lines.size < 2) return best
    for (rate in RATES) {
        val found = fitAtRate(film, lines, rate)
        // Another rate has to be clearly better, as it can fit by chance a little more often.
        if (found.percent > best.percent + if (rate == 1_000_000L) 0 else 5) best = found
    }
    return best
}

private fun fitAtRate(film: List<Long>, lines: List<Long>, rate: Long): LineFit {
    val times = (lines.indices step lines.size / MOST_LINES + 1).map { lines[it] * rate / 1_000_000 }
    // How often each shift would bring a line together with one of the film.
    val counts = IntArray((2 * REACH / STEP + 1).toInt())
    var low = 0
    for (t in times) {
        while (low < film.size && film[low] < t - REACH) low++
        var j = low
        while (j < film.size && film[j] <= t + REACH) counts[((film[j++] - t + REACH) / STEP).toInt()]++
    }
    val top = (1 until counts.size - 1).maxByOrNull { counts[it - 1] + counts[it] + counts[it + 1] }!!
    val shift = top * STEP - REACH + STEP / 2
    val apart = ArrayList<Long>()
    var inside = 0
    var near = 0
    for (t in times) {
        val at = t + shift
        if (at < film.first() - 2000 || at > film.last() + 2000) continue
        inside++
        while (near + 1 < film.size && abs(film[near + 1] - at) <= abs(film[near] - at)) near++
        if (abs(film[near] - at) <= 250) apart += film[near] - at
    }
    if (apart.isEmpty()) return LineFit(rate = rate)
    apart.sort()
    var exact = shift + apart[apart.size / 2]
    // Nobody notices that.
    if (rate == 1_000_000L && abs(exact) < 150) exact = 0
    // One of two parts covers only half of the film.
    val covered = ((times.last() - times.first()) * 100 / maxOf(film.last() - film.first(), 1)).coerceIn(0, 100).toInt()
    return LineFit(apart.size * covered / inside, exact, rate)
}

/** What is known about one of the results: [lines] are the start times, null when it was not downloaded or cannot be read. */
class Compared(val score: Int, val lines: List<Long>?)

/** The scores after the results were compared with the film, or with each other when nothing in the film says. */
fun fitScores(all: List<Compared>, film: List<Long>): List<Int> = all.map { one ->
    val lines = one.lines ?: return@map one.score
    if (film.size >= MIN_FILM_LINES) {
        val fit = fitLines(film, lines).percent
        one.score + if (fit >= GOOD_FIT) fit * 10 else -100
    } else {
        // Most of them are made for the common release, and the odd ones for another.
        one.score + 5 * all.count { other ->
            other !== one && other.lines != null && fitLines(other.lines, lines).let { it.percent >= GOOD_FIT && it.rate == 1_000_000L && abs(it.shift) < 400 }
        }
    }
}
