package io.github.ahmedadel1020.pulse

import android.Manifest
import android.content.ContentUris
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.os.CancellationSignal
import android.os.Handler
import android.os.Looper
import android.os.Process
import android.provider.MediaStore
import android.text.TextUtils
import android.util.LruCache
import android.util.Size
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.ViewConfiguration
import android.view.ViewGroup
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.BaseAdapter
import android.widget.FrameLayout
import android.widget.GridView
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import java.util.concurrent.Executors
import kotlin.math.abs

/** A video that Android knows of. [id] is as in MainActivity.id, so that it continues where it was left. [path] is that of its folder. */
class PhoneVideo(val uri: Uri, val number: Long, val id: String, val name: String, val length: Long, val folder: String, val path: String) {
    /** The names of the folders that hold it, the nearest first. */
    val folders get() = path.split('/').filter { it.isNotEmpty() }.reversed()
    val guess by lazy(LazyThreadSafetyMode.PUBLICATION) { guessTitle(name, folders) }
    /** For [wordsFit]. */
    val words by lazy(LazyThreadSafetyMode.PUBLICATION) { searchText("$name $folder") }

    fun isSame(o: PhoneVideo) = id == o.id && name == o.name && length == o.length && folder == o.folder && path == o.path
}

/** How many videos the main screen shows at first, and how many more at its end. */
const val PAGE = 50

/** What the main screen lists. */
enum class HomeTab(val title: String) { VIDEOS("Videos"), SHOWS("Shows"), FILMS("Films") }

/** SOME are the videos that the user picked when Android asked. */
enum class Access { NONE, SOME, ALL }

/** The videos on this phone. */
object Library {
    val permissions: Array<String> = when {
        Build.VERSION.SDK_INT >= 34 -> arrayOf(Manifest.permission.READ_MEDIA_VIDEO, Manifest.permission.READ_MEDIA_VISUAL_USER_SELECTED)
        Build.VERSION.SDK_INT >= 33 -> arrayOf(Manifest.permission.READ_MEDIA_VIDEO)
        else -> arrayOf(Manifest.permission.READ_EXTERNAL_STORAGE)
    }

    fun access(context: Context): Access {
        val given = permissions.map { context.checkSelfPermission(it) == PackageManager.PERMISSION_GRANTED }
        return if (given[0]) Access.ALL else if (given.any { it }) Access.SOME else Access.NONE
    }

    /** From the last time, by number. They know their titles already. */
    @Volatile private var known = emptyMap<Long, PhoneVideo>()
    @Volatile private var stop = CancellationSignal()

    /** The newest first. Takes a moment, so not for the main thread. Gives the first [PAGE] to [first] when there are more. */
    fun read(context: Context, first: (List<PhoneVideo>) -> Unit = {}): List<PhoneVideo> {
        val all = MediaStore.Video.Media.EXTERNAL_CONTENT_URI
        val columns = arrayOf(MediaStore.Video.Media._ID, MediaStore.Video.Media.DISPLAY_NAME, MediaStore.Video.Media.SIZE,
            MediaStore.Video.Media.DURATION, MediaStore.Video.Media.BUCKET_DISPLAY_NAME,
            if (Build.VERSION.SDK_INT >= 29) MediaStore.Video.Media.RELATIVE_PATH else @Suppress("DEPRECATION") MediaStore.Video.Media.DATA)
        val found = ArrayList<PhoneVideo>()
        context.contentResolver.query(all, columns, null, null, "${MediaStore.Video.Media.DATE_ADDED} DESC")?.use {
            while (it.moveToNext()) {
                val uri = ContentUris.withAppendedId(all, it.getLong(0))
                val name = it.getString(1) ?: continue
                val size = it.getLong(2)
                val video = PhoneVideo(uri, it.getLong(0), if (size > 0) "$name|$size" else uri.toString(), name, it.getLong(3), it.getString(4).orEmpty(),
                    it.getString(5).orEmpty().substringBeforeLast('/', ""))
                found += known[video.number]?.takeIf(video::isSame) ?: video
                if (found.size == PAGE && !it.isLast) first(found.toList())
            }
        }
        known = found.associateBy { it.number }
        return found
    }

    /** The episode after the video with this [id], from the same folder. A private one only follows another. Takes a moment, too. */
    fun next(context: Context, id: String, private: Set<String>): PhoneVideo? {
        if (access(context) == Access.NONE) return null
        val all = read(context)
        val now = all.firstOrNull { it.id == id } ?: return null
        val open = !isHidden(private, now.id, now.path)
        val near = all.filter { it.path == now.path && !(open && isHidden(private, it.id, it.path)) }
        val name = nextEpisode(now.name, near.map { it.name }, now.folders) ?: return null
        return near.first { it.name == name }
    }

    fun picture(context: Context, video: PhoneVideo): Bitmap? = try {
        if (Build.VERSION.SDK_INT >= 29) context.contentResolver.loadThumbnail(video.uri, Size(384, 216), stop)
        else @Suppress("DEPRECATION") MediaStore.Video.Thumbnails.getThumbnail(context.contentResolver, video.number, MediaStore.Video.Thumbnails.MINI_KIND, null)
    } catch (_: Exception) { null }

    /** Gives up the pictures that are being made, which takes the same parts of the phone as playing does. */
    fun stopPictures() {
        val old = stop
        stop = CancellationSignal()
        old.cancel()
    }
}

/** Android's grid takes a swipe to the side for a tap, which would open the video under the finger. */
class VideoGrid(context: Context) : GridView(context) {
    private val slop = ViewConfiguration.get(context).scaledTouchSlop
    private var x = 0f
    private var y = 0f
    private var decided = false
    private var sideways = false

    override fun onTouchEvent(e: MotionEvent): Boolean {
        if (e.actionMasked == MotionEvent.ACTION_DOWN) {
            x = e.x
            y = e.y
            decided = false
            sideways = false
        } else if (sideways) {
            return true
        } else if (e.actionMasked == MotionEvent.ACTION_MOVE && !decided) {
            decided = abs(e.y - y) > slop || abs(e.x - x) > slop
            sideways = decided && abs(e.x - x) > abs(e.y - y)
            if (sideways) {
                val cancel = MotionEvent.obtain(e).apply { action = MotionEvent.ACTION_CANCEL }
                super.onTouchEvent(cancel)
                cancel.recycle()
                return true
            }
        }
        return super.onTouchEvent(e)
    }
}

/** One place in the grid. [picture] has a name in [pictureKey] and takes a moment to read. [seen] is how much was watched, up to 1. */
class Card(val name: String, val note: String, val pictureKey: String, val picture: () -> Bitmap?, val length: String = "", val seen: Float = 0f,
    val tall: Boolean = false, val dim: Boolean = false, val hold: (() -> Unit)? = null, val open: () -> Unit)

/** Draws cards for a grid: a picture with the length and how far it was watched, the name, and a note. */
class CardAdapter(private val context: Context) : BaseAdapter() {
    private class Cell(val frame: Frame, val picture: ImageView, val length: TextView, val line: View, val seen: View, val rest: View, val name: TextView, val note: TextView)

    private class Frame(context: Context) : FrameLayout(context) {
        /** As a poster, and else as a video. */
        var tall = false
            set(v) { if (field != v) { field = v; requestLayout() } }
        override fun onMeasure(w: Int, h: Int) {
            val width = MeasureSpec.getSize(w)
            super.onMeasure(w, MeasureSpec.makeMeasureSpec(if (tall) width * 3 / 2 else width * 9 / 16, MeasureSpec.EXACTLY))
        }
    }

    private var cards = emptyList<Card>()
    private var accent = 0
    private val main = Handler(Looper.getMainLooper())
    private val workers = Executors.newFixedThreadPool(2) { work ->
        Thread {
            Process.setThreadPriority(Process.THREAD_PRIORITY_BACKGROUND)
            work.run()
        }
    }
    /** While a video plays, no pictures are made. Show the cards again afterwards. */
    @Volatile var paused = false
    private val pictures = object : LruCache<String, Bitmap>(24 shl 20) {
        override fun sizeOf(key: String, value: Bitmap) = value.byteCount
    }

    fun show(cards: List<Card>, accent: Int) {
        this.cards = cards
        this.accent = accent
        notifyDataSetChanged()
    }

    fun close() { workers.shutdownNow() }

    override fun getCount() = cards.size
    override fun getItem(i: Int) = cards[i]
    override fun getItemId(i: Int) = i.toLong()

    override fun getView(i: Int, old: View?, parent: ViewGroup): View {
        val view = old ?: build()
        val cell = view.tag as Cell
        val card = cards[i]
        cell.frame.tall = card.tall
        cell.name.text = card.name
        cell.note.text = card.note
        cell.length.text = card.length
        cell.length.visibility = if (card.length.isNotEmpty()) View.VISIBLE else View.GONE
        cell.line.visibility = if (card.seen > 0) View.VISIBLE else View.GONE
        cell.seen.setBackgroundColor(accent)
        cell.seen.layoutParams = LinearLayout.LayoutParams(0, MATCH_PARENT, card.seen)
        cell.rest.layoutParams = LinearLayout.LayoutParams(0, MATCH_PARENT, 1 - card.seen)
        cell.picture.alpha = if (card.dim) 0.45f else 1f
        cell.picture.tag = card.pictureKey
        cell.picture.setImageBitmap(null)
        // Not when it has scrolled away meanwhile.
        picture(card.pictureKey, card.picture, { cell.picture.tag == card.pictureKey }) { cell.picture.setImageBitmap(it) }
        return view
    }

    /** Gives the picture to [then], at once when it was read before. */
    fun picture(key: String, read: () -> Bitmap?, wanted: () -> Boolean = { true }, then: (Bitmap) -> Unit) {
        val known = pictures.get(key)
        if (known != null) return then(known)
        workers.execute {
            if (paused || !wanted()) return@execute
            val picture = read() ?: return@execute
            main.post {
                pictures.put(key, picture)
                if (wanted()) then(picture)
            }
        }
    }

    private fun dp(v: Int) = (v * context.resources.displayMetrics.density).toInt()
    private fun round(color: Int, radius: Int) = GradientDrawable().apply { setColor(color); cornerRadius = dp(radius).toFloat() }
    private fun text(size: Float, color: Int, lines: Int) = TextView(context).apply {
        textSize = size
        setTextColor(color)
        maxLines = lines
        ellipsize = TextUtils.TruncateAt.END
    }

    private fun build(): View {
        val picture = ImageView(context).apply { scaleType = ImageView.ScaleType.CENTER_CROP }
        val length = text(11f, Color.WHITE, 1).apply {
            background = round(0xB0000000.toInt(), 4)
            setPadding(dp(5), dp(1), dp(5), dp(1))
        }
        val seen = View(context)
        val rest = View(context)
        val line = LinearLayout(context).apply {
            setBackgroundColor(0x80000000.toInt())
            addView(seen)
            addView(rest)
        }
        val frame = Frame(context).apply {
            background = round(0xFF1C1C20.toInt(), 10)
            clipToOutline = true
            addView(picture, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
            addView(length, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.BOTTOM or Gravity.END).apply { setMargins(0, 0, dp(6), dp(8)) })
            addView(line, FrameLayout.LayoutParams(MATCH_PARENT, dp(3), Gravity.BOTTOM))
        }
        val name = text(13f, 0xFFF5F5F5.toInt(), 2).apply { setTypeface(typeface, Typeface.BOLD); setPadding(dp(2), dp(6), dp(2), 0) }
        val note = text(11f, 0xFF9A9AA0.toInt(), 1).apply { setPadding(dp(2), dp(1), dp(2), 0) }
        return LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            addView(frame, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
            addView(name, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
            addView(note, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
            tag = Cell(frame, picture, length, line, seen, rest, name, note)
        }
    }
}
