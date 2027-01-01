package io.github.ahmedadel1020.pulse

import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.log10
import kotlin.math.sin
import kotlin.math.sqrt

// Whether subtitles are on time, by comparing when their lines show with when somebody speaks. The same as in
// model/speech_fit.blood and win/speech.c. For a film of its own, subtitles stand out from other shifts by 6 to 37 standard
// deviations, and those for another film by less than 5.

const val LEVELS_A_SECOND = 10
/** Below this, nothing was heard. */
const val UNHEARD = -99f
const val SURE_SPEECH = 6.0
/** Pieces of the film to listen to at first, and when that does not say enough. */
const val SPEECH_PIECES = 10
const val SPEECH_MORE_PIECES = 20
private const val PIECE_MS = 120_000L
private const val REACH = 600
/** Shifts next to the best one are nearly as good, and say nothing against it. */
private const val NEAR = 20
/** Loud and quiet scenes are measured against the half minute around. */
private const val AROUND = 150
private const val MOST_LINES = 4000
private const val LONGEST_LINE_MS = 7000L
private const val EACH_MS = 1000L / LEVELS_A_SECOND

/** By how many standard deviations the best shift stands out, that shift in milliseconds, and the rate in millionths. */
data class SpeechFit(val score: Double = 0.0, val shift: Long = 0, val rate: Long = 1_000_000) {
    /** Nobody notices less. Without being [asked], only what is clearly off moves. */
    fun worthMoving(asked: Boolean) = rate != 1_000_000L || abs(shift) >= if (asked) 250 else 400
}

/** From and to where piece [at] of the film goes. After the first ten, they lie between those. */
fun speechPiece(duration: Long, at: Int): Pair<Long, Long> {
    // Nobody speaks in the first and last part, or only in songs.
    val room = duration * 22 / 25
    val long = minOf(PIECE_MS, room / SPEECH_PIECES)
    val step = (room - long) / (SPEECH_PIECES - 1)
    val from = duration / 25 + step * (at % SPEECH_PIECES) + if (at >= SPEECH_PIECES) step / 2 else 0
    return from to minOf(from + long, duration)
}

/** The best shift and rate for [lines], which are when each one starts and ends, in milliseconds. */
fun fitSpeech(levels: FloatArray, lines: List<Pair<Long, Long>>): SpeechFit {
    var best = SpeechFit()
    if (lines.size < 20 || levels.isEmpty()) return best
    val sums = sums(levels)
    for (rate in FIT_RATES) {
        val found = atRate(sums, lines, rate)
        // Another rate has to be clearly better.
        if (found.score > best.score + if (rate == 1_000_000L) 0.0 else 1.0) best = found
    }
    return best
}

/** For each place, the sum of the levels before it, each against those around it. */
private fun sums(levels: FloatArray): DoubleArray {
    val out = DoubleArray(levels.size + 1)
    var at = 0
    while (at < levels.size) {
        var end = at
        while (end < levels.size && levels[end] > UNHEARD) end++
        if (end > at) {
            val before = DoubleArray(end - at + 1)
            for (i in at until end) before[i - at + 1] = before[i - at] + levels[i]
            var total = 0.0
            for (i in 0 until end - at) {
                val from = maxOf(0, i - AROUND)
                val to = minOf(i + AROUND + 1, end - at)
                val value = (levels[at + i] - (before[to] - before[from]) / (to - from)).coerceIn(-1.5, 1.5)
                out[at + i + 1] = value
                total += value
            }
            for (i in at + 1..end) out[i] -= total / (end - at)
        }
        at = end + 1
    }
    for (i in 1 until out.size) out[i] += out[i - 1]
    return out
}

private fun atRate(sums: DoubleArray, lines: List<Pair<Long, Long>>, rate: Long): SpeechFit {
    fun place(ms: Long) = ((ms * rate / 1_000_000 + EACH_MS / 2) / EACH_MS).toInt()
    val some = lines.indices step lines.size / MOST_LINES + 1
    val from = some.map { place(lines[it].first) }.toIntArray()
    val to = some.map { place(minOf(lines[it].second, lines[it].first + LONGEST_LINE_MS)) }.toIntArray()
    val last = sums.size - 1
    val scores = DoubleArray(2 * REACH + 1) { k ->
        var sum = 0.0
        for (i in from.indices) sum += sums[(to[i] + k - REACH).coerceIn(0, last)] - sums[(from[i] + k - REACH).coerceIn(0, last)]
        sum
    }
    val top = scores.indices.maxByOrNull { scores[it] }!!
    val others = scores.filterIndexed { k, _ -> abs(k - top) > NEAR }
    val mean = others.average()
    val spread = others.sumOf { (it - mean) * (it - mean) } / others.size
    if (spread <= 0.000001) return SpeechFit()
    return SpeechFit((scores[top] - mean) / sqrt(spread), (top - REACH) * EACH_MS, rate)
}

/** One change after the other, as a single one. */
fun LineFit.then(next: SpeechFit): LineFit {
    val was = if (percent >= GOOD_FIT) this else LineFit()
    return LineFit(maxOf(percent, GOOD_FIT), was.shift * next.rate / 1_000_000 + next.shift, was.rate * next.rate / 1_000_000)
}

/** Keeps only the pitch of voices, and writes how loud it is into [levels]. */
class SpeechMeter(private val levels: FloatArray) {
    private var rate = 0
    private val high = DoubleArray(5)
    private val low = DoubleArray(5)
    private var x1 = 0.0
    private var x2 = 0.0
    private var y1 = 0.0
    private var y2 = 0.0
    private var z1 = 0.0
    private var z2 = 0.0
    private var next = 0L
    private var frame = -1L
    private var sum = 0.0
    private var count = 0

    private fun tune(to: Int) {
        rate = to
        x1 = 0.0; x2 = 0.0; y1 = 0.0; y2 = 0.0; z1 = 0.0; z2 = 0.0
        frame = -1
        for ((i, b) in listOf(high, low).withIndex()) {
            val w = 2 * PI * minOf(if (i == 0) 250.0 else 3400.0, to * 0.45) / to
            val c = cos(w)
            val a = sin(w) / (2 * 0.7071)
            b[0] = (if (i == 0) 1 + c else 1 - c) / 2 / (1 + a)
            b[1] = (if (i == 0) -(1 + c) else 1 - c) / (1 + a)
            b[2] = b[0]
            b[3] = -2 * c / (1 + a)
            b[4] = (1 - a) / (1 + a)
        }
    }

    /** Ends a piece. A moment that was cut off says little. */
    fun finish() {
        if (frame in levels.indices && count > rate / LEVELS_A_SECOND / 2) levels[frame.toInt()] = log10(sum / count + 1e-10).toFloat()
        sum = 0.0
        count = 0
    }

    /** [sound] has [channels] samples for each moment, and starts at [time] in microseconds. */
    fun add(sound: ShortArray, size: Int, channels: Int, rate: Int, time: Long) {
        if (rate < 4000 || channels < 1) return
        if (rate != this.rate || abs(time - next) > 50_000) {
            finish()
            tune(rate)
            next = time
        }
        val moments = size / channels
        for (i in 0 until moments) {
            val at = i * channels
            var x = sound[at].toDouble()
            if (channels > 1) x = (x + sound[at + 1]) * if (channels > 2) 0.2 else 0.5
            // The third one is in front, where the voices are.
            if (channels > 2) x += 0.6 * sound[at + 2]
            x /= 32768
            val y = high[0] * x + high[1] * x1 + high[2] * x2 - high[3] * y1 - high[4] * y2
            val z = low[0] * y + low[1] * y1 + low[2] * y2 - low[3] * z1 - low[4] * z2
            x2 = x1; x1 = x; y2 = y1; y1 = y; z2 = z1; z1 = z
            val now = (next + i * 1_000_000L / rate) / (EACH_MS * 1000)
            if (now != frame) {
                finish()
                frame = now
            }
            sum += z * z
            count++
        }
        next += moments * 1_000_000L / rate
    }
}
