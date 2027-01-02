package io.github.ahmedadel1020.pulse

import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

private const val MOST = 4f

/** How much larger than the whole picture, which is 1, a picture of this [shape] (width by height) fills the screen. */
fun fillZoom(shape: Float, width: Int, height: Int): Float {
    if (shape <= 0 || width <= 0 || height <= 0) return 1f
    val screen = width.toFloat() / height
    return max(shape / screen, screen / shape)
}

fun limitZoom(zoom: Float, fill: Float) = zoom.coerceIn(1f, max(MOST, fill))

/**
 * What two fingers mean when they end close to one of the sizes, or null for a zoom of its own. [pinched] is how far they
 * closed. Android needs some space between them, so from a full portrait screen they could not reach the whole picture.
 */
fun nearSize(zoom: Float, fill: Float, pinched: Float = 1f) = when {
    zoom < 1.06f || pinched < 0.6f -> PictureSize.FIT
    fill > 1.02f && abs(zoom / fill - 1) < 0.07f -> PictureSize.FILL
    else -> null
}

/** Keeps the edges of the picture at or outside of the screen. Without a zoom, the picture stays in the middle. */
fun limitMove(move: Float, zoom: Float, picture: Float, screen: Int) = max(0f, (picture * zoom - screen) / 2).let { move.coerceIn(-it, it) }

/** Width and height of the whole picture on the screen. */
fun fitSize(shape: Float, width: Int, height: Int) = min(width.toFloat(), height * shape).let { it to it / shape }
