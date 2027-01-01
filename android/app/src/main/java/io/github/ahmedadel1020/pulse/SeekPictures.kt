package io.github.ahmedadel1020.pulse

import android.content.Context
import android.graphics.Bitmap
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.util.Log
import java.util.concurrent.Executors

/** Scenes from other places in a file, for the seek bar. Only the newest wish counts. [show] is called on the main thread. */
class SeekPictures(private val context: Context, private val show: (Bitmap) -> Unit) {
    private class Wish(val uri: Uri, val at: Long)

    private val main = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadExecutor()
    @Volatile private var wish: Wish? = null
    // Only for the worker.
    private var reader: MediaMetadataRetriever? = null
    private var file: Uri? = null

    fun want(uri: Uri, at: Long) {
        wish = Wish(uri, at)
        worker.execute {
            val now = wish ?: return@execute
            wish = null
            val picture = picture(now) ?: return@execute
            if (BuildConfig.DEBUG) Log.d("PulseScene", "at ${now.at} ${picture.width}x${picture.height}")
            main.post { show(picture) }
        }
    }

    fun close() {
        wish = null
        worker.execute { letGo() }
        worker.shutdown()
    }

    private fun letGo() {
        try { reader?.release() } catch (_: Exception) {}
        reader = null
    }

    private fun picture(wish: Wish): Bitmap? = try {
        if (file != wish.uri) {
            letGo()
            // Set first, so that a file that cannot be read is not opened again and again.
            file = wish.uri
            reader = MediaMetadataRetriever().also { it.setDataSource(context, wish.uri) }
        }
        val how = MediaMetadataRetriever.OPTION_CLOSEST_SYNC
        if (Build.VERSION.SDK_INT >= 27) reader?.getScaledFrameAtTime(wish.at * 1000, how, 480, 270) else reader?.getFrameAtTime(wish.at * 1000, how)
    } catch (e: Exception) {
        Log.w("PulseScene", e)
        letGo()
        null
    }
}
