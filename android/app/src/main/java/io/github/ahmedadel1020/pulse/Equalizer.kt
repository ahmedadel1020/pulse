package io.github.ahmedadel1020.pulse

import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.pow
import kotlin.math.sign
import kotlin.math.sin
import kotlin.math.sqrt

val EQ_BANDS = listOf("60 Hz", "230 Hz", "910 Hz", "4 kHz", "14 kHz")
const val EQ_MOST = 12

/** In decibels for each band. The same as in model/adjust.blood. */
val EQ_PRESETS = listOf(
    "Flat" to listOf(0f, 0f, 0f, 0f, 0f),
    "Bass" to listOf(7f, 3f, 0f, 0f, 0f),
    "Voice" to listOf(-6f, -2f, 3f, 5f, 0f),
    "Treble" to listOf(0f, 0f, 0f, 3f, 6f),
    "Music" to listOf(4f, 1f, -1.5f, 2f, 4f),
    "Night" to listOf(-10f, -4f, 1f, 2f, 0f),
)

/** Five filters, as in win/equalizer.c: shelves for the outer bands and peaks between them. */
class Equalizer {
    /** Decibels for each band. Replaced as a whole, from any thread. */
    @Volatile var bands = EQ_PRESETS[0].second

    private val db = FloatArray(FREQUENCIES.size)
    private val coef = Array(db.size) { DoubleArray(5) }
    private var past = Array(db.size) { DoubleArray(0) }
    private var rate = 0
    private var frames = 0
    /** Whether sound has to pass through here. */
    val works get() = db.any { it != 0f } || bands.any { it != 0f }

    fun start(rate: Int, channels: Int) {
        this.rate = rate
        frames = 0
        past = Array(db.size) { DoubleArray(channels * 2) }
        val wanted = bands
        for (b in db.indices) { db[b] = wanted[b]; design(b) }
    }

    /** Changes one sample of each channel. */
    fun process(frame: FloatArray) {
        if (frames++ % BLOCK == 0) step()
        for (b in db.indices) {
            if (db[b] == 0f || FREQUENCIES[b] > 0.45 * rate) continue
            val c = coef[b]
            val z = past[b]
            for (ch in frame.indices) {
                val x = frame[ch].toDouble()
                val y = c[0] * x + z[ch * 2]
                z[ch * 2] = c[1] * x - c[3] * y + z[ch * 2 + 1]
                z[ch * 2 + 1] = c[2] * x - c[4] * y
                frame[ch] = y.toFloat()
            }
        }
    }

    /** Small steps towards new settings. Larger ones can be heard as clicks. */
    private fun step() {
        val wanted = bands
        for (b in db.indices) {
            if (db[b] != wanted[b]) {
                val d = wanted[b] - db[b]
                db[b] = if (abs(d) <= DB_STEP) wanted[b] else db[b] + sign(d) * DB_STEP
                design(b)
            }
            if (db[b] == 0f) past[b].fill(0.0)
        }
    }

    /** The filters of the Audio EQ Cookbook. */
    private fun design(b: Int) {
        val w = 2 * PI * FREQUENCIES[b] / rate
        val a = 10.0.pow(db[b] / 40.0)
        val cs = cos(w)
        val sn = sin(w)
        val all = if (b == 0 || b == db.size - 1) {
            val side = if (b == 0) 1.0 else -1.0
            val r = sn * sqrt(a) * sqrt(2.0)
            val p = a + 1
            val m = a - 1
            doubleArrayOf(a * (p - side * m * cs + r), side * 2 * a * (m - side * p * cs), a * (p - side * m * cs - r),
                p + side * m * cs + r, side * -2 * (m + side * p * cs), p + side * m * cs - r)
        } else {
            val alpha = sn / (2 * 0.8)
            doubleArrayOf(1 + alpha * a, -2 * cs, 1 - alpha * a, 1 + alpha / a, -2 * cs, 1 - alpha / a)
        }
        for ((i, at) in intArrayOf(0, 1, 2, 4, 5).withIndex()) coef[b][i] = all[at] / all[3]
    }

    private companion object {
        /** The outer two are where a shelf is half way up, so that it is nearly all the way up at 60 and 14000 Hz. */
        val FREQUENCIES = doubleArrayOf(110.0, 230.0, 910.0, 4000.0, 8500.0)
        const val BLOCK = 256
        const val DB_STEP = 0.25f
    }
}
