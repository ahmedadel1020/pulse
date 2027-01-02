package io.github.ahmedadel1020.pulse

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import android.view.View
import android.widget.FrameLayout

/**
 * Shows subtitles in the colors that the user chose. Some phones have a setting for text that is easier to read, and then
 * Android draws all text in black or white. It does not do that to shapes, so here each letter is drawn as one.
 */
class Letters(context: Context) : FrameLayout(context) {
    private var picture: Bitmap? = null

    init {
        // So that Android asks for all of it again when a line inside changes.
        setLayerType(LAYER_TYPE_SOFTWARE, null)
    }

    override fun dispatchDraw(canvas: Canvas) {
        if (width == 0 || height == 0) return
        val own = picture?.takeIf { it.width == width && it.height == height }
            ?: Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888).also { it.density = Bitmap.DENSITY_NONE; picture = it }
        own.eraseColor(0)
        super.dispatchDraw(ShapeCanvas(own))
        canvas.drawBitmap(own, 0f, 0f, null)
    }

    override fun onDetachedFromWindow() {
        super.onDetachedFromWindow()
        picture = null
    }

    companion object {
        fun around(view: View) = Letters(view.context).apply { addView(view, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT)) }
    }
}

private class ShapeCanvas(bitmap: Bitmap) : Canvas(bitmap) {
    private val shape = Path()

    /** False when the letters have no shape of one color, like emoji. */
    private fun draw(text: CharArray, x: Float, y: Float, paint: Paint): Boolean {
        if (text.any { it.isSurrogate() }) return false
        shape.rewind()
        paint.getTextPath(text, 0, text.size, x, y, shape)
        if (shape.isEmpty) return text.all { it.isWhitespace() }
        drawPath(shape, paint)
        return true
    }

    /** One direction goes through all of a run. The mark has no width, and says which, also when there is only a comma. */
    private fun run(text: CharArray, rtl: Boolean) = charArrayOf(if (rtl) '\u200F' else '\u200E') + text

    private fun part(text: CharSequence, start: Int, end: Int) = CharArray(end - start) { text[start + it] }

    override fun drawTextRun(text: CharArray, index: Int, count: Int, contextIndex: Int, contextCount: Int, x: Float, y: Float, isRtl: Boolean, paint: Paint) {
        if (!draw(run(text.copyOfRange(index, index + count), isRtl), x, y, paint)) super.drawTextRun(text, index, count, contextIndex, contextCount, x, y, isRtl, paint)
    }

    override fun drawTextRun(text: CharSequence, start: Int, end: Int, contextStart: Int, contextEnd: Int, x: Float, y: Float, isRtl: Boolean, paint: Paint) {
        if (!draw(run(part(text, start, end), isRtl), x, y, paint)) super.drawTextRun(text, start, end, contextStart, contextEnd, x, y, isRtl, paint)
    }

    override fun drawText(text: CharArray, index: Int, count: Int, x: Float, y: Float, paint: Paint) {
        if (!draw(text.copyOfRange(index, index + count), x, y, paint)) super.drawText(text, index, count, x, y, paint)
    }

    override fun drawText(text: CharSequence, start: Int, end: Int, x: Float, y: Float, paint: Paint) {
        if (!draw(part(text, start, end), x, y, paint)) super.drawText(text, start, end, x, y, paint)
    }

    override fun drawText(text: String, start: Int, end: Int, x: Float, y: Float, paint: Paint) {
        if (!draw(part(text, start, end), x, y, paint)) super.drawText(text, start, end, x, y, paint)
    }

    override fun drawText(text: String, x: Float, y: Float, paint: Paint) = drawText(text, 0, text.length, x, y, paint)
}
