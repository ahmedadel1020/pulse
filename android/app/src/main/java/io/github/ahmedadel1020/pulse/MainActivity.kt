package io.github.ahmedadel1020.pulse

import android.Manifest
import android.annotation.SuppressLint
import android.annotation.TargetApi
import android.app.Activity
import android.app.AlertDialog
import android.app.PictureInPictureParams
import android.content.ActivityNotFoundException
import android.content.ClipboardManager
import android.content.ContentValues
import android.content.Intent
import android.content.pm.ActivityInfo
import android.content.pm.PackageManager
import android.content.res.ColorStateList
import android.content.res.Configuration
import android.database.ContentObserver
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.media.AudioManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.os.Process
import android.os.SystemClock
import android.provider.DocumentsContract
import android.provider.MediaStore
import android.provider.OpenableColumns
import android.provider.Settings
import android.text.Editable
import android.text.InputFilter
import android.text.InputType
import android.text.TextUtils
import android.text.TextWatcher
import android.util.Log
import android.util.Rational
import android.util.TypedValue
import android.view.GestureDetector
import android.view.Gravity
import android.view.MotionEvent
import android.view.PixelCopy
import android.view.ScaleGestureDetector
import android.view.SurfaceView
import android.view.View
import android.view.ViewGroup
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.view.WindowManager
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.AbsListView
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.GridView
import android.widget.HorizontalScrollView
import android.widget.ImageButton
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.SeekBar
import android.widget.TextView
import androidx.annotation.OptIn
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.Format
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.TrackSelectionOverride
import androidx.media3.common.Tracks
import androidx.media3.common.VideoSize
import androidx.media3.common.text.Cue
import androidx.media3.common.text.CueGroup
import androidx.media3.common.util.UnstableApi
import androidx.media3.common.util.Util
import androidx.media3.datasource.DefaultDataSource
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.PlayerMessage
import androidx.media3.exoplayer.SeekParameters
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.ui.AspectRatioFrameLayout
import androidx.media3.ui.CaptionStyleCompat
import androidx.media3.ui.PlayerView
import androidx.media3.ui.SubtitleView
import java.io.File
import java.io.FileInputStream
import java.nio.ByteBuffer
import java.util.Locale
import kotlin.concurrent.thread
import kotlin.math.abs
import kotlin.math.roundToInt

private val ACCENTS = listOf(0xE50914, 0xFF2E3B, 0x9B111E, 0xF43F5E, 0xF59E0B, 0x38BDF8, 0x10B981, 0xA855F7).map { it or (0xFF shl 24) }
private const val INK = 0xFFF5F5F5.toInt()
private const val MUTED = 0xFF9A9AA0.toInt()
private val SUBTITLE_COLORS = listOf("White" to 0xFFFFFF, "Yellow" to 0xFFE14D, "Cyan" to 0x6EE7FF, "Green" to 0x8CF08C, "Orange" to 0xFFB057, "Gray" to 0xC8C8C8,
    "Pink" to 0xFF9AD5, "Red" to 0xFF5C5C, "Blue" to 0x7AA7FF, "Black" to 0x000000)
private val SUBTITLE_BACK_COLORS = listOf("Black" to 0x000000, "Gray" to 0x3C3C42, "White" to 0xFFFFFF, "Navy" to 0x10235C, "Red" to 0x7A1018,
    "Green" to 0x0F4A26, "Purple" to 0x43206B, "Yellow" to 0xFFE14D)
/**
 * First those of the phone, with the names that Android has for them. Arabic letters look the same in all of these, and
 * some phones put a font of their own in place of each. The others come with Pulse.
 */
private val SUBTITLE_FONTS = listOf("Normal" to "sans-serif", "Narrow" to "sans-serif-condensed", "Serif" to "serif", "Mono" to "monospace",
    "Cairo" to "cairo", "Tajawal" to "tajawal", "Amiri" to "amiri")
private const val PHONE_FONTS = 4
private val SUBTITLE_EDGES = listOf("None" to CaptionStyleCompat.EDGE_TYPE_NONE, "Outline" to CaptionStyleCompat.EDGE_TYPE_OUTLINE, "Shadow" to CaptionStyleCompat.EDGE_TYPE_DROP_SHADOW)
/** How strong a background starts when its color is chosen while there is none. */
private const val SUBTITLE_BACK_START = 60
private const val PICK_MEDIA = 1
private const val PICK_SUBTITLE = 2
private const val PICK_MORE = 3
private const val ASK_VIDEOS = 4
private const val HIDE_AFTER_MS = 3500L
/** Long enough to reach for the phone. */
private const val NEXT_WAIT_MS = 8000L
/** Of the picture over the seek bar. */
private const val SCENE_WIDTH = 200
private const val CLOSE_PANEL_AFTER_MS = 5000L
private const val SAMPLE_HEIGHT = 72
/** There is more to read in it. */
private const val CLOSE_SETTINGS_AFTER_MS = 15000L

@OptIn(UnstableApi::class)
class MainActivity : Activity() {
    private enum class Panel { QUEUE, AUDIO, SUBTITLES, SETTINGS }
    private enum class Swipe { NONE, SEEK, BRIGHTNESS, VOLUME }

    private lateinit var store: Store
    private lateinit var renderers: PulseRenderers
    private lateinit var player: ExoPlayer
    private lateinit var video: PlayerView
    private lateinit var root: FrameLayout
    private lateinit var controls: FrameLayout
    private lateinit var title: TextView
    /** The main screen: the file from the last time, and the videos on this phone. */
    private lateinit var home: FrameLayout
    private lateinit var lastCard: LinearLayout
    private lateinit var updateCard: LinearLayout
    private lateinit var updateName: TextView
    private lateinit var lastName: TextView
    private lateinit var lastLabel: TextView
    private lateinit var lastTime: TextView
    private lateinit var notes: LinearLayout
    private lateinit var grid: GridView
    private lateinit var adapter: CardAdapter
    /** Switches between the videos, the shows, and the films, and turns the posters on. */
    private lateinit var tabs: LinearLayout
    /** The shows and films among the videos. */
    private var shows = emptyList<TvShow<PhoneVideo>>()
    private var films = emptyList<Film<PhoneVideo>>()
    private var tab = HomeTab.VIDEOS
    /** The key of the show or film whose page is open, or empty. */
    private var openPage = ""
    /** What no list shows, and whether the page with it is open. */
    private var hidden = emptyList<PhoneVideo>()
    private var privateOpen = false
    /** What was begun and not finished, to scroll sideways. */
    private lateinit var unfinished: LinearLayout
    private lateinit var unfinishedRow: View
    private val posters by lazy { Posters(applicationContext, store) {
        // Many come one after the other.
        ui.removeCallbacks(fillAgain)
        ui.postDelayed(fillAgain, 700)
    } }
    private val fillAgain = Runnable { if (atHome && !isDestroyed) fillHome() }
    private lateinit var search: EditText
    private lateinit var searchRow: LinearLayout
    /** Says which episode starts soon. */
    private lateinit var nextCard: LinearLayout
    private lateinit var nextWhen: TextView
    private lateinit var nextName: TextView
    private var nextUp: PhoneVideo? = null
    /** The button over the video while the intro plays, and what is known about the intro of the open file. */
    private lateinit var skip: TextView
    private var intro: Intro? = null
    private var introFile = ""
    /** From [showKey], so empty for a film. */
    private var introShow = ""
    /** From [watchKey]. Empty once it is marked as watched. */
    private var unwatched = ""
    private var introFromFile = false
    /** The start, while the end is not marked yet. */
    private var introMarked: Long? = null
    private var nextAt = 0L
    /** The sleep timer: 0 is off, 1 stops at the end of the file, and the rest are minutes until [sleepAt]. */
    private var sleepChoice = 0
    private var sleepAt = 0L
    private lateinit var seek: SeekBar
    /** The scene and the time where the finger is on the seek bar. */
    private lateinit var scene: LinearLayout
    private lateinit var scenePicture: ImageView
    private lateinit var sceneTime: TextView
    private val scenes by lazy { SeekPictures(this) { if (scene.visibility == View.VISIBLE) scenePicture.setImageBitmap(it) } }
    private lateinit var clock: TextView
    private lateinit var playButton: ImageButton
    private lateinit var notice: TextView
    private lateinit var unlock: TextView
    private lateinit var panel: ScrollView
    private lateinit var panelBody: LinearLayout
    private var updateLine: TextView? = null
    private var shownPanel: Panel? = null
    /** A file picker or Android's own page is in front, so the user is coming back. */
    private var away = false
    private var dragging = false
    private var atHome = false
    /** Null until they are read. */
    private var videos: List<PhoneVideo>? = null
    /** They are being read, and something has changed since. */
    private var reading = false
    private var readOnceMore = false
    /** How many of the videos that fit are in the list, and whether there are more. */
    private var listed = PAGE
    private var moreToList = false
    /** What [unfinished] shows. */
    private var unfinishedShown = ""
    /** Another app opened the file, so Back returns there. */
    private var fromOutside = false
    private var askedAt = 0L
    private var inFront = false
    /** Pulse shows as Android's small window. */
    private var small = false
    /** It did so and has not been in front since, so stopping now means that the user closed it. */
    private var wasSmall = false
    /** Subtitles were chosen for the open file, by the user or by [chooseSubtitles]. */
    private var subtitlesChosen = false
    /** The copied link that was tried last, so that one that fails is not tried again and again. */
    private var triedAddon = ""
    private val online: OnlineSearch by lazy {
        OnlineSearch(store, SavedSubtitles(File(filesDir, "subtitles")), { if (shownPanel == Panel.SUBTITLES) fillPanel() else if (shownPanel == Panel.SETTINGS) { fillPanel(); closeLater() } }, ::tell, ::filmTimes, ::filmSound, ::searchAgain, ::showOnline)
    }
    /** Subtitles from the internet that show instead of those in the file. */
    private var onlineShown: OnlineSubtitle? = null
    private var onlineDrawn: List<Cue>? = null
    /** Draws them over the video without opening the file again. */
    private val drawOnline = object : Runnable {
        override fun run() {
            val first = onlineShown?.lines
            val second = secondShown?.online?.lines
            if (first == null && second == null) return
            val now = first?.at((player.currentPosition - renderers.delayMs) * 1000)
            if (now != null && now != onlineDrawn) {
                onlineDrawn = now
                video.subtitleView?.setCues(now)
                logCues(now)
            }
            if (second != null) drawSecond(second.at((player.currentPosition - renderers.secondDelayMs) * 1000))
            ui.postDelayed(this, 50)
        }
    }
    private lateinit var tracks: PulseTracks
    /** Other subtitles above the first, and the strip they are in. */
    private var secondShown: Subtitles? = null
    private var secondDrawn = ""
    private lateinit var secondView: SubtitleView
    /** Shows in the menu how subtitles look. */
    private var sample: SubtitleView? = null
    /** The panel lists what to choose them from, and its delay buttons are for them. */
    private var choosingSecond = false
    private var timingSecond = false
    /** The panel shows lines to press the heard one in, the first of them from this time. */
    private var matchFrom: Long? = null
    /** The place of the audio track that the user chose for the open file. */
    private var audioChosen: Int? = null
    /** Touches do nothing but offer to unlock. */
    private var locked = false
    /** The part of the open file that repeats, once both are set. */
    private var loopFrom: Long? = null
    private var loopTo: Long? = null
    private var loopEnd: PlayerMessage? = null
    /** When the last jump was. Jumping to the end is not watching to the end. */
    private var jumpedAt = 0L
    private var ticks = 0
    private val ui = Handler(Looper.getMainLooper())
    /** For what other threads have found. Unlike those of [ui], these are kept while Pulse is not visible. */
    private val results = Handler(Looper.getMainLooper())
    private val hide = Runnable { if (runs() && shownPanel == null) showControls(false) }
    private val closePanel = Runnable { showPanel(null) }
    private lateinit var fillButton: ImageButton
    private val hideUnlock = Runnable { unlock.visibility = View.GONE }
    /** Counts down to the next episode. Anything else that plays meanwhile calls it off. */
    private val countDown = object : Runnable {
        override fun run() {
            val next = nextUp ?: return
            val left = nextAt - SystemClock.elapsedRealtime()
            if (player.playbackState != Player.STATE_ENDED || atHome) return forgetNext()
            if (left <= 0) return playNext(next)
            nextWhen.text = "Next episode in ${(left + 999) / 1000} s"
            ui.postDelayed(this, 200)
        }
    }
    private val hideNotice = Runnable { notice.visibility = View.GONE }
    private val readAgain = Runnable { if (atHome) readVideos() }
    /** Hears of new and deleted videos. Copying one file causes several calls. */
    private val newVideos = object : ContentObserver(ui) {
        override fun onChange(self: Boolean) {
            ui.removeCallbacks(readAgain)
            ui.postDelayed(readAgain, 500)
        }
    }
    private val tick = object : Runnable {
        override fun run() {
            showTime()
            val to = loopTo
            // The message at the end does not come after a seek past it.
            if (to != null && !dragging && player.isPlaying && player.currentPosition > to) loopFrom?.let(::loopBack)
            if (++ticks % 10 == 0) savePosition()
            searchByItself()
            watchSleep()
            watchIntro()
            ui.postDelayed(this, 500)
        }
    }

    private val accent get() = ACCENTS[store.accent.coerceIn(0, ACCENTS.size - 1)]
    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        store = Store(this)
        if (Build.VERSION.SDK_INT >= 28) window.attributes = window.attributes.apply {
            layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
        }
        renderers = PulseRenderers(this, ::drawSecond)
        renderers.setEnableDecoderFallback(true)
        // Many links go on from http to https.
        val web = DefaultHttpDataSource.Factory().setAllowCrossProtocolRedirects(true)
        tracks = PulseTracks(this)
        player = ExoPlayer.Builder(this, renderers).setTrackSelector(tracks).setMediaSourceFactory(DefaultMediaSourceFactory(DefaultDataSource.Factory(this, web))).setSeekBackIncrementMs(10_000).setSeekForwardIncrementMs(10_000).build()
        player.setAudioAttributes(AudioAttributes.Builder().setUsage(C.USAGE_MEDIA).setContentType(C.AUDIO_CONTENT_TYPE_MOVIE).build(), true)
        player.setHandleAudioBecomingNoisy(true)
        player.setWakeMode(C.WAKE_MODE_NETWORK)
        player.addListener(events)
        renderers.sound.boost = store.boost / 100f
        renderers.sound.equalizer.bands = store.equalizer
        preferAudioLanguage()
        buildScreen()
        styleSubtitles()
        sizePicture()
        contentResolver.registerContentObserver(MediaStore.Video.Media.EXTERNAL_CONTENT_URI, true, newVideos)
        val addon = intent?.scheme == "stremio"
        if (addon || !openFrom(intent)) {
            restoreLast()
            showHome(true)
        }
        // Otherwise Android starts Pulse again with what it was started with before.
        if (addon && state == null) takeAddon(intent)
        Updater.onChange = ::showUpdate
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        lock(false)
        if (!takeAddon(intent)) openFrom(intent)
    }

    override fun onStart() {
        super.onStart()
        val picked = away
        away = false
        Updater.front = this
        // Whoever opens Pulse now may be somebody else.
        if (!picked && !runs() && isPrivate(player.currentMediaItem) && !atHome) showHome(true)
        showVideo(true)
        prepareSmall()
        notice.visibility = View.GONE
        ui.removeCallbacks(tick)
        ui.post(tick)
        ui.removeCallbacks(drawOnline)
        ui.post(drawOnline)
        showControls(true)
        if (shownPanel != null) showPanel(shownPanel)
        if (atHome && !reading) readVideos()
        if (store.autoUpdate && Updater.due()) Updater.check(this, byUser = false)
    }

    override fun onStop() {
        super.onStop()
        Updater.front = null
        ui.removeCallbacksAndMessages(null)
        forgetNext()
        if (goesOnWithoutPicture()) {
            showVideo(false)
            ui.post(tick)
        } else player.pause()
        savePosition()
        if (privateOpen && !isChangingConfigurations) closePage()
        // Installing closes Pulse, so it waits until the user has left.
        if (store.autoUpdate && !away && !runs() && !isChangingConfigurations && Build.VERSION.SDK_INT >= 31) Updater.install(this)
    }

    override fun onDestroy() {
        if (Updater.front == null) Updater.onChange = null
        ui.removeCallbacksAndMessages(null)
        savePosition()
        PulseService.stop(this)
        contentResolver.unregisterContentObserver(newVideos)
        adapter.close()
        posters.close()
        scenes.close()
        player.release()
        super.onDestroy()
    }

    override fun onResume() {
        super.onResume()
        inFront = true
        goOnInstalling()
        wasSmall = small
    }

    override fun onPause() {
        super.onPause()
        inFront = false
    }

    // Playing while another app is in front

    private fun hasVideo() = player.currentTracks.groups.any { it.type == C.TRACK_TYPE_VIDEO && it.isSupported }

    private fun canBeSmall() = Build.VERSION.SDK_INT >= 26 && packageManager.hasSystemFeature(PackageManager.FEATURE_PICTURE_IN_PICTURE)

    /** Call when Pulse is no longer visible. */
    private fun goesOnWithoutPicture() = runs() && !away && !wasSmall && when (store.whenLeaving) {
        WhenLeaving.SOUND -> true
        WhenLeaving.SMALL -> !hasVideo() || !canBeSmall()
        WhenLeaving.PAUSE -> false
    }

    /** The last file has played to its end. */
    private fun goOnAtEnd() {
        val item = player.currentMediaItem
        if (!store.autoNext || item == null || !player.playWhenReady || away || atHome || dragging || swipe != Swipe.NONE) return closeAtEnd()
        findNext(item) { next ->
            if (player.playbackState != Player.STATE_ENDED) return@findNext
            if (next == null) return@findNext closeAtEnd()
            // Where a card cannot be seen or used, there is nothing to wait for.
            if (!inFront || small || locked) return@findNext playNext(next)
            nextUp = next
            nextAt = SystemClock.elapsedRealtime() + NEXT_WAIT_MS
            nextName.text = next.name
            nextCard.visibility = View.VISIBLE
            countDown.run()
        }
    }

    /** Looks for the episode after [item], which is still the open file when [then] is called. */
    private fun findNext(item: MediaItem, then: (PhoneVideo?) -> Unit) {
        thread {
            val next = try { Library.next(applicationContext, item.mediaId, store.private) } catch (e: Exception) { Log.w("PulseNext", e); null }
            ui.post { if (!isDestroyed && player.currentMediaItem == item) then(next) }
        }
    }

    /** Puts it at the end of the queue and plays it. */
    private fun playNext(next: PhoneVideo) {
        forgetNext()
        savePosition()
        player.addMediaItem(item(next.uri, next.id, next.name))
        player.seekToDefaultPosition(player.mediaItemCount - 1)
        resumePlaying()
    }

    private fun forgetNext() {
        nextUp = null
        nextCard.visibility = View.GONE
    }

    /** Finds out where the intro is once a file is open, and shows the button while it plays. */
    private fun watchIntro() {
        val item = player.currentMediaItem ?: return showSkip()
        if (item.mediaId != introFile && player.duration > 0) {
            introFile = item.mediaId
            introMarked = null
            introFromFile = false
            val guess = guess(item)
            introShow = showKey(guess)
            unwatched = if (isLink(item.mediaId)) episodeKey(guess) else watchKey(title(item), guess, player.duration)
            intro = if (introShow.isEmpty()) null else store.intro(introShow)
            val length = player.duration
            val uri = uri(item)
            if (!isLink(uri.toString())) thread {
                val found = introIn(chapters(uri), length)
                if (BuildConfig.DEBUG) Log.d("PulseIntro", "$found")
                if (found != null) ui.post {
                    if (introFile == item.mediaId) { intro = found; introFromFile = true; showSkip() }
                }
            }
        }
        showSkip()
        // Moving over the end is not watching it.
        if (unwatched.isNotEmpty() && item.mediaId == introFile && player.isPlaying && !dragging && swipe == Swipe.NONE && isWatchedAt(player.currentPosition, player.duration)) {
            store.watched += unwatched
            unwatched = ""
        }
    }

    private fun chapters(uri: Uri) = opened(uri, ::readChapters).orEmpty()

    /** What [read] makes of the file, or null when it cannot be opened. */
    private fun <T> opened(uri: Uri, read: (Bytes) -> T): T? = try {
        contentResolver.openFileDescriptor(uri, "r")?.use { file ->
            FileInputStream(file.fileDescriptor).channel.use { channel ->
                read(Bytes(channel.size()) { at, count ->
                    val part = ByteBuffer.allocate(count)
                    while (part.hasRemaining() && channel.read(part, at + part.position()) > 0) {}
                    part.array().copyOf(part.position())
                })
            }
        }
    } catch (e: Exception) { Log.w("PulseFile", e); null }

    private fun showSkip() {
        val at = player.currentPosition
        val now = intro?.takeIf { player.currentMediaItem?.mediaId == introFile }
        // Shortly before the end, skipping is no use. Without the controls, it does not stay in the picture.
        val show = now != null && !atHome && !small && !locked && player.playbackState != Player.STATE_ENDED && at >= now.from && at + 1000 < now.to &&
            (controls.visibility == View.VISIBLE || at < now.from + 10_000)
        skip.visibility = if (show) View.VISIBLE else View.GONE
    }

    private fun skipIntro() {
        player.seekTo(intro?.to ?: return)
        skip.visibility = View.GONE
    }

    /** First marks the start here, then the end, and then forgets it. */
    private fun markIntro() {
        val at = player.currentPosition
        val from = introMarked
        if (intro != null) {
            intro = null
            store.setIntro(introShow, null)
        } else if (from != null && isIntro(from, at)) {
            introMarked = null
            intro = Intro(from, at).also { store.setIntro(introShow, it) }
            tell("Intro from ${time(from)} to ${time(at)}")
        } else {
            introMarked = at
            tell("The intro starts at ${time(at)}. Now go to its end")
        }
        showSkip()
        if (shownPanel == Panel.QUEUE) fillPanel()
    }

    private fun sleepAfter(choice: Int) {
        sleepChoice = choice
        sleepAt = if (choice > 1) SystemClock.elapsedRealtime() + choice * 60_000L else 0
        // Otherwise the next file in the queue would start.
        player.pauseAtEndOfMediaItems = choice == 1
    }

    private fun watchSleep() {
        if (sleepAt == 0L || SystemClock.elapsedRealtime() < sleepAt) return
        sleepAfter(0)
        forgetNext()
        if (!runs()) return
        player.pause()
        savePosition()
        tell("Paused by the sleep timer")
    }

    /** The last file has played to its end, so Pulse closes, unless the user is doing something in it. */
    private fun closeAtEnd(asleep: Boolean = false) {
        val jumped = SystemClock.elapsedRealtime() - jumpedAt < 1500
        if (!player.playWhenReady && !asleep || away || jumped || dragging || swipe != Swipe.NONE) return
        // Without the focus, a question is open.
        if (inFront && (atHome || shownPanel != null || !hasWindowFocus())) return
        finishAndRemoveTask()
    }

    /** Without a screen to show it on, decoding video only drains the battery. */
    private fun showVideo(show: Boolean) {
        val shown = C.TRACK_TYPE_VIDEO !in player.trackSelectionParameters.disabledTrackTypes
        if (show == shown) return
        player.trackSelectionParameters = player.trackSelectionParameters.buildUpon().setTrackTypeDisabled(C.TRACK_TYPE_VIDEO, !show).build()
    }

    private fun wantsSmall() = store.whenLeaving == WhenLeaving.SMALL && runs() && hasVideo() && !away && canBeSmall()

    /** Tells Android 12 and later in advance whether leaving leads to the small window. */
    private fun prepareSmall() {
        if (Build.VERSION.SDK_INT >= 31 && canBeSmall()) setPictureInPictureParams(smallParams())
    }

    @TargetApi(26)
    private fun smallParams(): PictureInPictureParams {
        val size = player.videoSize
        val shape = if (size.width > 0 && size.height > 0) size.width * size.pixelWidthHeightRatio / size.height else 16f / 9
        // Android refuses anything wider or taller.
        val params = PictureInPictureParams.Builder().setAspectRatio(Rational((shape.coerceIn(0.42f, 2.38f) * 1000).roundToInt(), 1000))
        if (Build.VERSION.SDK_INT >= 31) params.setAutoEnterEnabled(wantsSmall())
        return params.build()
    }

    override fun onUserLeaveHint() {
        super.onUserLeaveHint()
        if (Build.VERSION.SDK_INT in 26..30 && wantsSmall()) try { enterPictureInPictureMode(smallParams()) } catch (_: IllegalStateException) {}
    }

    override fun onPictureInPictureModeChanged(now: Boolean, config: Configuration) {
        super.onPictureInPictureModeChanged(now, config)
        small = now
        if (now) {
            wasSmall = true
            showPanel(null)
            notice.visibility = View.GONE
            unlock.visibility = View.GONE
        } else {
            // When the small window is closed, Pulse does not come to the front.
            if (inFront) wasSmall = false
            showControls(true)
        }
        sizePicture()
    }

    override fun onConfigurationChanged(config: Configuration) {
        super.onConfigurationChanged(config)
        sizePanel()
        if (atHome) fillHome()
    }

    @Deprecated("Still the simplest way back on every Android version")
    override fun onBackPressed() {
        // Finishing would release the player, and sound may go on.
        if (locked) offerUnlock() else if (shownPanel != null) showPanel(null) else if (atHome && onPage()) closePage() else if (atHome && search.text.isNotEmpty()) search.setText("") else if (atHome || fromOutside) moveTaskToBack(true) else showHome(true)
    }

    // Opening files

    private fun pick(code: Int) {
        away = true
        prepareSmall()
        val types = if (code != PICK_SUBTITLE) arrayOf("video/*", "audio/*", "application/x-matroska") else arrayOf("*/*")
        startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
            .putExtra(Intent.EXTRA_MIME_TYPES, types).putExtra(Intent.EXTRA_ALLOW_MULTIPLE, code != PICK_SUBTITLE), code)
    }

    @Deprecated("Still the simplest way without another library")
    override fun onActivityResult(request: Int, result: Int, data: Intent?) {
        if (result != RESULT_OK || data == null) return
        val clip = data.clipData
        val uris = if (clip != null) (0 until clip.itemCount).map { clip.getItemAt(it).uri } else listOfNotNull(data.data)
        if (uris.isEmpty()) return
        if (request != PICK_SUBTITLE) {
            for (uri in uris) try {
                contentResolver.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
            } catch (_: SecurityException) {}
            if (request == PICK_MORE) add(uris) else open(uris.map(::item), play = true)
        } else openSubtitle(uris[0])
    }

    private fun openFrom(intent: Intent?): Boolean {
        val uri = intent?.takeIf { it.action == Intent.ACTION_VIEW }?.data ?: return false
        open(listOf(item(uri)), play = true)
        fromOutside = true
        return true
    }

    private fun name(uri: Uri): String {
        if (isLink(uri.toString())) return uri.lastPathSegment?.ifEmpty { null } ?: uri.host ?: "Web link"
        try {
            contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use {
                if (it.moveToFirst()) it.getString(0)?.let { name -> return name }
            }
        } catch (_: Exception) {}
        return uri.lastPathSegment?.substringAfterLast('/') ?: "Video"
    }

    /** The same for a file however it was opened: each app that opens it here gives it another address. */
    private fun id(uri: Uri, name: String): String {
        if (isLink(uri.toString())) return uri.toString()
        val size = try {
            contentResolver.query(uri, arrayOf(OpenableColumns.SIZE), null, null, null)?.use { if (it.moveToFirst()) it.getLong(0) else 0 } ?: 0
        } catch (_: Exception) { 0L }
        return if (size > 0) "$name|$size" else uri.toString()
    }

    private fun item(uri: Uri): MediaItem {
        val name = name(uri)
        return item(uri, id(uri, name), name)
    }

    private fun item(uri: Uri, id: String, name: String) =
        MediaItem.Builder().setUri(uri).setMediaId(id).setMediaMetadata(MediaMetadata.Builder().setTitle(if (isPrivate(id)) PRIVATE_TITLE else name).build()).build()

    /** [connect] is false for a link that should wait for the user. */
    private fun open(items: List<MediaItem>, play: Boolean, connect: Boolean = true) {
        savePosition()
        fromOutside = false
        renderers.delaySubtitles(player, 0)
        forgetAudio()
        forgetSubtitles()
        forgetLoop()
        // Otherwise an unconnected link would connect by itself.
        if (!connect) player.stop()
        player.setMediaItems(items, 0, store.position(items[0].mediaId))
        if (connect) player.prepare()
        player.playWhenReady = play
        showFile()
        if (play) showHome(false)
        if (shownPanel == Panel.QUEUE) fillPanel()
    }

    private fun add(uris: List<Uri>) {
        if (player.mediaItemCount == 0) return open(uris.map(::item), play = true)
        player.addMediaItems(uris.map(::item))
        tell(if (uris.size == 1) "Added 1 file" else "Added ${uris.size} files")
        if (shownPanel == Panel.QUEUE) fillPanel()
    }

    /** Whether Android still lets Pulse read it after a restart. */
    private fun lasts(uri: Uri) = isLink(uri.toString()) || contentResolver.persistedUriPermissions.any { it.uri == uri && it.isReadPermission } || isInLibrary(uri)

    private fun isInLibrary(uri: Uri) = uri.authority == MediaStore.AUTHORITY && Library.access(this) != Access.NONE && try {
        contentResolver.openFileDescriptor(uri, "r")?.use { true } ?: false
    } catch (_: Exception) { false }

    private fun uri(item: MediaItem?) = item?.localConfiguration?.uri ?: Uri.EMPTY

    private fun askLink() = ask("Play a web link", "https://example.com/film.mp4", "", "Play") { typed ->
        val link = cleanLink(typed)
        if (link != null) open(listOf(item(Uri.parse(link))), play = true)
        if (link == null) "Use an address like https://example.com/film.mp4" else null
    }

    /** The file from the last time waits, paused where it was left. */
    private fun restoreLast() {
        val last = store.lastUri
        val uri = Uri.parse(last)
        if (last.isEmpty()) return showFile()
        // Android may take long to answer, and the screen would stay black.
        thread {
            val found = if (lasts(uri)) item(uri) else null
            results.post {
                if (isDestroyed || player.mediaItemCount > 0) return@post
                if (found == null || isPrivate(found)) showFile() else open(listOf(found), play = false, connect = !isLink(last))
            }
        }
    }

    private fun openSubtitle(uri: Uri) {
        val item = player.currentMediaItem ?: return
        val loaded = try { loadSubtitle(this, uri, name(uri)) } catch (_: Exception) { null }
        if (loaded == null) return tell("Choose an .srt, .vtt, .ass or .ssa file")
        val at = player.currentPosition
        val index = player.currentMediaItemIndex
        store.subtitles = true
        forgetSubtitles()
        // Replacing only this item would keep the open source, which has no such subtitles: the address is the same.
        val items = (0 until player.mediaItemCount).map { player.getMediaItemAt(it) }.toMutableList()
        items[index] = item.buildUpon().setSubtitleConfigurations(listOf(loaded)).build()
        player.setMediaItems(items, index, at)
        player.prepare()
        armLoop()
        tell("Subtitles: ${loaded.label}")
    }

    private fun preferAudioLanguage() {
        player.trackSelectionParameters = player.trackSelectionParameters.buildUpon().setPreferredAudioLanguage(store.audioLanguage.ifEmpty { null }).build()
    }

    private fun forgetAudio() {
        renderers.sound.delayMs = 0
        audioChosen = null
        player.trackSelectionParameters = player.trackSelectionParameters.buildUpon().clearOverridesOfType(C.TRACK_TYPE_AUDIO).build()
    }

    private fun audioTracks() = player.currentTracks.groups.filter { it.type == C.TRACK_TYPE_AUDIO }
        .flatMap { group -> (0 until group.length).filter { group.isTrackSupported(it) }.map { group to it } }

    /** Loading subtitles opens the file again, which forgets the chosen audio track. */
    private fun keepAudio() {
        val (group, index) = audioTracks().getOrNull(audioChosen ?: return) ?: return
        if (!group.isTrackSelected(index)) showAudio(group, index)
    }

    private fun showAudio(group: Tracks.Group, index: Int) {
        player.trackSelectionParameters = player.trackSelectionParameters.buildUpon()
            .setOverrideForType(TrackSelectionOverride(group.mediaTrackGroup, index)).build()
    }

    private fun forgetSubtitles() {
        subtitlesChosen = false
        matchFrom = null
        showSecond(null)
        online.forget()
        hideOnline()
        player.trackSelectionParameters = player.trackSelectionParameters.buildUpon()
            .clearOverridesOfType(C.TRACK_TYPE_TEXT).setTrackTypeDisabled(C.TRACK_TYPE_TEXT, !store.subtitles).build()
    }

    /**
     * Most files do not say which subtitles to show, and the player then shows none. Takes the loaded file first,
     * then the language chosen last, the phone's language, and what the file prefers.
     */
    private fun chooseSubtitles(tracks: Tracks) {
        val all = tracks.groups.filter { it.type == C.TRACK_TYPE_TEXT }
        if (subtitlesChosen || all.isEmpty()) return
        subtitlesChosen = true
        if (!store.subtitles) return
        val usable = all.flatMap { group -> (0 until group.length).filter { group.isTrackSupported(it) }.map { group to it } }
        if (usable.isEmpty()) return tell("This phone cannot show the subtitles in this file")
        val preferred = store.subtitleLanguages
        fun language(tag: String?) = tag?.let { Locale.forLanguageTag(it).language }.orEmpty()
        val wanted = listOf(language(store.subtitleLanguage), Locale.getDefault().language)
        val (group, index) = usable.minByOrNull { (group, i) ->
            val format = group.getTrackFormat(i)
            val spoken = wanted.indexOf(language(format.language))
            val place = preferred.indexOf(knownLanguage(format.language))
            val flags = format.selectionFlags
            when {
                isLoaded(format) -> 0
                // Only for signs and foreign speech, so it looks as if nothing works.
                flags and C.SELECTION_FLAG_FORCED != 0 -> 900
                place >= 0 -> 1 + place
                language(format.language).isNotEmpty() && spoken >= 0 -> 100 + spoken
                flags and C.SELECTION_FLAG_DEFAULT != 0 -> 200
                else -> 300
            }
        }!!
        showSubtitles(group, index)
        findSecond()
    }

    private fun firstShown(): Subtitles? {
        onlineShown?.let { return Subtitles(null, 0, it) }
        val wanted = player.trackSelectionParameters
        if (C.TRACK_TYPE_TEXT in wanted.disabledTrackTypes) return null
        val groups = player.currentTracks.groups.filter { it.type == C.TRACK_TYPE_TEXT }
        for (group in groups) wanted.overrides[group.mediaTrackGroup]?.trackIndices?.firstOrNull()?.let { return Subtitles(group, it, null) }
        for (group in groups) for (i in 0 until group.length) if (group.isTrackSelected(i)) return Subtitles(group, i, null)
        return null
    }

    /** What the user can choose above the first subtitles. */
    private fun secondChoices(): List<Subtitles> {
        val own = player.currentTracks.groups.filter { it.type == C.TRACK_TYPE_TEXT }
            .flatMap { group -> (0 until group.length).filter { group.isTrackSupported(it) && canBeSecond(group.getTrackFormat(it)) }.map { Subtitles(group, it, null) } }
        val first = firstShown()
        return (own + online.found.filter { !it.failed }.map { Subtitles(null, 0, it) }).filter { !it.same(first) }
    }

    /** Shows [what] as the first subtitles. When they were the second, the two change places. */
    private fun chooseFirst(what: Subtitles) {
        val old = firstShown()
        val wasSecond = what.same(secondShown)
        val delay = renderers.delayMs
        val secondDelay = renderers.secondDelayMs
        store.subtitles = true
        subtitlesChosen = true
        matchFrom = null
        if (wasSecond) showSecond(null)
        val found = what.online
        if (found != null) {
            onlineShown = found
            onlineDrawn = null
            player.trackSelectionParameters = player.trackSelectionParameters.buildUpon().setTrackTypeDisabled(C.TRACK_TYPE_TEXT, true).build()
            ui.removeCallbacks(drawOnline)
            ui.post(drawOnline)
        } else {
            hideOnline()
            showSubtitles(what.group!!, what.index)
        }
        if (!wasSecond || old == null || old.group != null && !canBeSecond(old.group.getTrackFormat(old.index))) return findSecond()
        chooseSecond(old)
        renderers.delaySubtitles(player, secondDelay)
        renderers.delaySecond(player, delay)
    }

    private fun chooseSecond(what: Subtitles) {
        store.secondLanguage = what.language
        showSecond(what)
    }

    private fun showSecond(what: Subtitles?) {
        secondShown = what
        drawSecond(emptyList())
        renderers.delaySecond(player, 0)
        tracks.showSecond(what?.group?.mediaTrackGroup, what?.index ?: 0)
        if (what?.online == null) return
        ui.removeCallbacks(drawOnline)
        ui.post(drawOnline)
    }

    /** Shows second subtitles in the language that they had last, when there are any. */
    private fun findSecond() {
        val language = store.secondLanguage
        if (secondShown != null || language.isEmpty() || !store.subtitles || firstShown() == null) return
        val found = secondChoices().firstOrNull {
            it.language == language && (it.group == null || it.group.getTrackFormat(it.index).selectionFlags and C.SELECTION_FLAG_FORCED == 0)
        } ?: return
        if (found.online != null) online.pick(found.online, second = true) else showSecond(found)
    }

    /** Only the words, because a place that the file gives them could be that of the first subtitles. */
    private fun drawSecond(cues: List<Cue>) {
        val now = if (secondShown == null) "" else cues.mapNotNull { it.text?.toString()?.trim() }.filter { it.isNotEmpty() }.joinToString("\n")
        if (now == secondDrawn) return
        secondDrawn = now
        secondView.setCues(if (now.isEmpty()) emptyList() else listOf(Cue.Builder().setText(now).build()))
        secondView.visibility = if (now.isEmpty()) View.INVISIBLE else View.VISIBLE
        if (BuildConfig.DEBUG) Log.d("PulseSecond", now.replace('\n', '|'))
    }

    private fun timesSecond() = timingSecond && secondShown != null

    private fun timedDelay() = if (timesSecond()) renderers.secondDelayMs else renderers.delayMs

    private fun delay(ms: Long) {
        val most = ms.coerceIn(-300_000, 300_000)
        if (timesSecond()) renderers.delaySecond(player, most) else renderers.delaySubtitles(player, most)
    }

    /** The lines whose timing is being set, as far as they are known. */
    private fun heardLines(): List<HeardLine> {
        val lines = if (timesSecond()) secondShown?.online?.lines?.all() ?: renderers.secondLines else onlineShown?.lines?.all() ?: renderers.lines
        return lines.orEmpty().mapNotNull { (from, cues) ->
            val words = cues.mapNotNull { it.text?.toString()?.trim() }.joinToString(" ").replace('\n', ' ')
            if (words.isBlank()) null else HeardLine(from / 1000, words)
        }
    }

    private fun showSubtitles(group: Tracks.Group, index: Int) {
        player.trackSelectionParameters = player.trackSelectionParameters.buildUpon().setTrackTypeDisabled(C.TRACK_TYPE_TEXT, false)
            .setOverrideForType(TrackSelectionOverride(group.mediaTrackGroup, index)).build()
    }

    /** The place among the preferred languages of the best one that the file itself has, or their number. */
    private fun ownPlace(): Int {
        val preferred = store.subtitleLanguages
        return player.currentTracks.groups.filter { it.type == C.TRACK_TYPE_TEXT }
            .flatMap { group -> (0 until group.length).filter { group.isTrackSupported(it) }.map { group.getTrackFormat(it) } }
            .filter { it.selectionFlags and C.SELECTION_FLAG_FORCED == 0 }
            .map { preferred.indexOf(knownLanguage(it.language)) }.filter { it >= 0 }.minOrNull() ?: preferred.size
    }

    /** The folders of a file, the nearest first, as far as Android tells. */
    private fun folders(uri: Uri): List<String> = try {
        val path = when {
            uri.authority == MediaStore.AUTHORITY && Build.VERSION.SDK_INT >= 29 ->
                contentResolver.query(uri, arrayOf(MediaStore.MediaColumns.RELATIVE_PATH), null, null, null)?.use { if (it.moveToFirst()) it.getString(0) else null }
            uri.authority == "com.android.externalstorage.documents" -> DocumentsContract.getDocumentId(uri).substringAfter(':').substringBeforeLast('/', "")
            else -> null
        }
        path.orEmpty().split('/').filter { it.isNotEmpty() }.reversed()
    } catch (_: Exception) { emptyList() }

    private fun title(item: MediaItem) = item.mediaMetadata.title.toString()

    private fun guess(item: MediaItem) = guessTitle(title(item), folders(uri(item)))

    /** Looks for subtitles for a video that has just opened, when it has none in the language preferred most. */
    private fun searchByItself() {
        val item = player.currentMediaItem ?: return
        if (atHome || !store.subtitles || store.subtitleLanguages.isEmpty() || online.file == item.mediaId) return
        if (!hasVideo() || player.duration <= 0 || item.localConfiguration?.subtitleConfigurations?.isNotEmpty() == true) return
        online.openKept(item.mediaId, guess(item)) {
            val place = ownPlace()
            // The name of a private video is not sent anywhere by itself.
            if (store.onlineAuto && !isPrivate(item) && place > 0 && isReleased(title(item), player.duration)) online.search(item.mediaId, title(item), guess(item), place, byItself = true)
        }
    }

    /** What reads the times of the lines in the open film, for another thread. */
    private fun filmTimes(): () -> List<Long> {
        val uri = uri(player.currentMediaItem)
        return { opened(uri, ::filmLineTimes).orEmpty() }
    }

    /** The sound of the open film, or null when it is too short to say anything about subtitles. */
    private fun filmSound(): FilmSound? {
        val uri = player.currentMediaItem?.let(::uri) ?: return null
        val track = audioTracks().indexOfFirst { (group, index) -> group.isTrackSelected(index) }
        if (track < 0 || player.duration < 600_000 || uri.scheme.orEmpty().startsWith("http")) return null
        return FilmSound(applicationContext, uri, track, player.duration)
    }

    private fun searchAgain(any: Boolean, choseItself: Boolean) {
        if (any && (onlineShown == null || !choseItself)) return
        online.file = ""
        searchByItself()
    }

    private fun findOnline(guess: TitleGuess? = null) {
        val item = player.currentMediaItem ?: return tell("Open a video first")
        if (store.subtitleLanguages.isEmpty()) return chooseLanguages()
        // A typed title is for what the file itself does not have.
        val before = if (guess == null) ownPlace() else store.subtitleLanguages.size
        if (onlineShown != null || !store.subtitles) {
            // Those in the file show again, in case that nothing better is found.
            store.subtitles = true
            forgetSubtitles()
            chooseSubtitles(player.currentTracks)
        }
        online.search(item.mediaId, title(item), guess ?: guess(item), before, byItself = false)
    }

    private fun showOnline(subtitle: OnlineSubtitle, second: Boolean) {
        val what = Subtitles(null, 0, subtitle)
        // It shows already, and was moved to where it belongs.
        if (!second && subtitle === onlineShown) renderers.delaySubtitles(player, 0)
        if (second) { if (!what.same(firstShown())) chooseSecond(what) } else chooseFirst(what)
        if (shownPanel == Panel.SUBTITLES) fillPanel()
        tell(if (subtitle.url.isEmpty()) "${subtitle.language} subtitles" else "${subtitle.language} subtitles found online")
    }

    private fun hideOnline() {
        if (onlineShown == null) return
        onlineShown = null
        video.subtitleView?.setCues(emptyList())
    }

    // The player puts the number of the source before the name given in loadSubtitle.
    private fun isLoaded(format: Format) = format.id?.substringAfterLast(':') == LOADED

    private fun savePosition() {
        val id = player.currentMediaItem?.mediaId ?: return
        val at = player.currentPosition
        val length = player.duration
        if (length == C.TIME_UNSET || player.isCurrentMediaItemLive) return
        store.setPosition(id, if (at < 5000 || at > length - 10_000) 0 else at)
    }

    private val events = object : Player.Listener {
        override fun onPlayWhenReadyChanged(now: Boolean, reason: Int) {
            showRunning()
            if (reason != Player.PLAY_WHEN_READY_CHANGE_REASON_END_OF_MEDIA_ITEM || sleepChoice != 1) return
            sleepAfter(0)
            savePosition()
            tell("Stopped by the sleep timer")
            closeAtEnd(asleep = true)
        }

        override fun onPlaybackSuppressionReasonChanged(reason: Int) = showRunning()

        override fun onIsPlayingChanged(playing: Boolean) {
            if (playing) PulseService.start(this@MainActivity, player)
            // Started from the notification or a headset.
            if (playing && atHome && hasVideo()) showHome(false)
            prepareSmall()
        }

        override fun onVideoSizeChanged(size: VideoSize) {
            prepareSmall()
            sizePicture()
        }

        override fun onMediaItemTransition(item: MediaItem?, reason: Int) {
            if (reason == Player.MEDIA_ITEM_TRANSITION_REASON_PLAYLIST_CHANGED) return showFile()
            renderers.delaySubtitles(player, 0)
            val delayed = renderers.sound.delayMs != 0L
            forgetAudio()
            forgetSubtitles()
            forgetLoop()
            val at = item?.let { store.position(it.mediaId) } ?: 0
            // The sound keeps its delay until the next seek.
            if (at > 0 || delayed) player.seekTo(at.coerceAtLeast(1))
            showFile()
            if (shownPanel == Panel.QUEUE) fillPanel()
        }

        override fun onPlaybackStateChanged(state: Int) {
            showRunning()
            val from = loopFrom
            if (state != Player.STATE_ENDED) return
            if (loopTo != null && from != null) loopBack(from) else goOnAtEnd()
        }

        override fun onPositionDiscontinuity(old: Player.PositionInfo, new: Player.PositionInfo, reason: Int) {
            if (reason != Player.DISCONTINUITY_REASON_SEEK) return
            jumpedAt = SystemClock.elapsedRealtime()
            if (BuildConfig.DEBUG) Log.d("PulseJump", "to ${new.positionMs}")
        }

        override fun onPlayerError(error: PlaybackException) {
            val link = isLink(uri(player.currentMediaItem).toString())
            tell(when (error.errorCode) {
                in 2000..2999 -> if (link) "The link did not open. Check the address and your connection" else "This file cannot be opened any more"
                in 3000..3999 -> if (link) "This link does not lead to a video or music file" else "This phone cannot play this file"
                else -> "This phone cannot play this file"
            })
        }

        override fun onTracksChanged(tracks: Tracks) {
            val sound = tracks.groups.filter { it.type == C.TRACK_TYPE_AUDIO }
            if (sound.isNotEmpty() && sound.none { it.isSupported }) {
                tell("No sound: this phone cannot play ${sound[0].getTrackFormat(0).sampleMimeType?.substringAfter('/') ?: "this"} audio")
            }
            keepAudio()
            chooseSubtitles(tracks)
            prepareSmall()
            if (BuildConfig.DEBUG) for ((group, i) in audioTracks()) if (group.isTrackSelected(i)) Log.d("PulseAudio", "track ${trackName(group.getTrackFormat(i), 0)}")
            if (shownPanel == Panel.SUBTITLES || shownPanel == Panel.AUDIO) fillPanel()
        }

        override fun onCues(cues: CueGroup) {
            // These have just replaced what was drawn.
            onlineDrawn = null
            if (onlineShown == null) logCues(cues.cues)
        }
    }

    /** For the emulator test, which cannot read text in the picture. */
    private fun logCues(cues: List<Cue>) {
        if (!BuildConfig.DEBUG) return
        val lines = cues.joinToString("|") { it.text ?: "picture" }
        Log.d("PulseCue", lines)
        Log.d("PulseCueAt", "${player.currentPosition} $lines")
    }

    // The screen

    @SuppressLint("ClickableViewAccessibility")
    private fun buildScreen() {
        root = FrameLayout(this).apply { setBackgroundColor(Color.BLACK) }
        // Pulse is dark already. Some phones would change its colors once more, and those of the subtitles.
        if (Build.VERSION.SDK_INT >= 29) root.isForceDarkAllowed = false
        video = PlayerView(this).apply {
            useController = false
            setShutterBackgroundColor(Color.BLACK)
            player = this@MainActivity.player
            // A zoomed picture is larger than its frame. The frame keeps its size, and so the subtitles stay on the screen.
            clipChildren = false
            (videoSurfaceView?.parent as? ViewGroup)?.clipChildren = false
            addOnLayoutChangeListener { _, left, top, right, bottom, oldLeft, oldTop, oldRight, oldBottom ->
                if (right - left != oldRight - oldLeft || bottom - top != oldBottom - oldTop) sizePicture()
            }
        }
        root.addView(video, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        secondView = SubtitleView(this).apply { visibility = View.INVISIBLE }
        // In the same frame, which has the shape of the picture.
        video.subtitleView?.let { first -> (first.parent as ViewGroup).apply { addView(secondView, indexOfChild(first) + 1, ViewGroup.LayoutParams(MATCH_PARENT, MATCH_PARENT)) } }
        video.subtitleView?.let(::keepColors)
        keepColors(secondView)
        val gestures = GestureDetector(this, object : GestureDetector.SimpleOnGestureListener() {
            /** The tap has already jumped, so it does not show or hide the controls. */
            private var jumped = false
            override fun onDown(e: MotionEvent) = true
            override fun onSingleTapUp(e: MotionEvent): Boolean {
                jumped = side(e.x) != 0 && side(e.x) == jumpSide && SystemClock.uptimeMillis() < jumpUntil
                if (jumped) jump(jumpSide)
                return true
            }
            override fun onSingleTapConfirmed(e: MotionEvent): Boolean {
                if (jumped) return true
                if (shownPanel != null) showPanel(null) else showControls(controls.visibility != View.VISIBLE)
                return true
            }
            override fun onDoubleTap(e: MotionEvent): Boolean {
                if (player.currentMediaItem == null) return true
                val side = side(e.x)
                if (side != 0 && player.duration > 0) { jump(side); return true }
                if (runs()) { player.pause(); tell("Paused") } else { resumePlaying(); tell("Playing") }
                return true
            }
            override fun onScroll(from: MotionEvent?, to: MotionEvent, dx: Float, dy: Float): Boolean {
                if (from == null || shownPanel != null || player.currentMediaItem == null) return true
                if (swipe == Swipe.NONE) {
                    // Swipes from the edges belong to Android: back, home, and its own bars.
                    val side = dp(24)
                    val end = dp(48)
                    if (from.x < side || from.x > root.width - side || from.y < end || from.y > root.height - end) return true
                    if (abs(to.x - from.x) >= abs(to.y - from.y)) {
                        if (player.duration <= 0) return true
                        startSwipe(to.x)
                    } else startLevel(if (from.x < root.width / 2) Swipe.BRIGHTNESS else Swipe.VOLUME, to.y)
                }
                if (swipe == Swipe.SEEK) moveSwipe(to.x) else moveLevel(to.y)
                return true
            }
        })
        // Otherwise holding a finger still first would end the gesture.
        gestures.setIsLongpressEnabled(false)
        val pinch = ScaleGestureDetector(this, object : ScaleGestureDetector.SimpleOnScaleGestureListener() {
            private var lastX = 0f
            private var lastY = 0f
            private var total = 1f
            override fun onScaleBegin(d: ScaleGestureDetector): Boolean {
                if (!hasVideo() || shownPanel != null) return false
                lastX = d.focusX
                lastY = d.focusY
                total = 1f
                return true
            }
            override fun onScale(d: ScaleGestureDetector): Boolean {
                total *= d.scaleFactor
                zoomBy(d.scaleFactor, d.focusX, d.focusY, d.focusX - lastX, d.focusY - lastY)
                lastX = d.focusX
                lastY = d.focusY
                return true
            }
            override fun onScaleEnd(d: ScaleGestureDetector) { nearSize(pictureZoom(), fillZoom(shape(), video.width, video.height), total)?.let(::choosePicture) }
        })
        // Otherwise a double tap that moves would zoom with one finger.
        pinch.isQuickScaleEnabled = false
        var pinching = false
        video.setOnTouchListener { _, e ->
            if (locked) {
                if (e.actionMasked == MotionEvent.ACTION_DOWN) offerUnlock()
                return@setOnTouchListener true
            }
            if (e.actionMasked == MotionEvent.ACTION_DOWN) pinching = false
            if (e.pointerCount > 1 && !pinching && swipe == Swipe.NONE) {
                // A second finger: what began as a tap or swipe is neither.
                pinching = true
                gestures.onTouchEvent(MotionEvent.obtain(e).apply { action = MotionEvent.ACTION_CANCEL })
            }
            if (swipe == Swipe.NONE) pinch.onTouchEvent(e)
            if (!pinching) gestures.onTouchEvent(e)
            if (e.actionMasked == MotionEvent.ACTION_UP || e.actionMasked == MotionEvent.ACTION_CANCEL) endSwipe()
            true
        }

        val homeBody = buildHome()

        controls = FrameLayout(this)
        title = text("", 16f, INK).apply { maxLines = 1; ellipsize = TextUtils.TruncateAt.END }
        val top = row().apply {
            background = shade(GradientDrawable.Orientation.TOP_BOTTOM)
            setPadding(dp(16), dp(8), dp(8), dp(20))
            addView(title, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            addView(icon(R.drawable.cc, "Subtitles") { togglePanel(Panel.SUBTITLES) })
            addView(icon(R.drawable.audio, "Audio") { togglePanel(Panel.AUDIO) })
            addView(icon(R.drawable.queue, "Queue") { togglePanel(Panel.QUEUE) })
            addView(icon(R.drawable.lock, "Lock screen") { if (player.currentMediaItem != null) lock(true) })
            addView(icon(R.drawable.settings, "Settings") { togglePanel(Panel.SETTINGS) })
        }
        controls.addView(top, FrameLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT, Gravity.TOP))

        seek = object : SeekBar(this) {
            private val mark = Paint().apply { color = Color.WHITE }
            /** Shows where the repeated part starts and ends. */
            override fun onDraw(canvas: Canvas) {
                super.onDraw(canvas)
                val length = player.duration
                if (length <= 0) return
                for (at in listOfNotNull(loopFrom, loopTo)) {
                    val x = paddingLeft + (width - paddingLeft - paddingRight) * (at.toFloat() / length)
                    canvas.drawRect(x - dp(1), height / 2f - dp(8), x + dp(1), height / 2f + dp(8), mark)
                }
            }
        }.apply {
            max = 1000
            contentDescription = "Position"
            setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onProgressChanged(bar: SeekBar, value: Int, byUser: Boolean) {
                    if (!byUser) return
                    val at = player.duration.coerceAtLeast(0) * value / 1000
                    clock.text = times(at)
                    showScene(at)
                }
                override fun onStartTrackingTouch(bar: SeekBar) { dragging = true; ui.removeCallbacks(hide) }
                override fun onStopTrackingTouch(bar: SeekBar) {
                    dragging = false
                    scene.visibility = View.GONE
                    player.seekTo(player.duration.coerceAtLeast(0) * bar.progress / 1000)
                    showControls(true)
                }
            })
        }
        clock = text("", 13f, INK)
        playButton = icon(R.drawable.play, "Play") { if (runs()) player.pause() else resumePlaying() }
        val bottom = column().apply {
            background = shade(GradientDrawable.Orientation.BOTTOM_TOP)
            setPadding(dp(8), dp(20), dp(8), dp(8))
            addView(seek, LinearLayout.LayoutParams(MATCH_PARENT, dp(32)))
            addView(FrameLayout(context).apply {
                addView(clock, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.START or Gravity.CENTER_VERTICAL).apply { marginStart = dp(12) })
                addView(row().apply {
                    addView(icon(R.drawable.prev, "Previous") { player.seekToPrevious(); afterError(); showControls(true) })
                    addView(playButton, LinearLayout.LayoutParams(dp(52), dp(52)).apply { marginStart = dp(8); marginEnd = dp(8) })
                    addView(icon(R.drawable.next, "Next") {
                        val item = player.currentMediaItem
                        if (!player.hasNextMediaItem() && item != null) findNext(item) { if (it != null) playNext(it) }
                        player.seekToNext(); afterError(); showControls(true)
                    })
                }, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.CENTER))
                addView(row().apply {
                    fillButton = icon(R.drawable.fill, "Fill the screen") { choosePicture(if (pictureZoom() > 1f) PictureSize.FIT else PictureSize.FILL); showControls(true) }
                    addView(fillButton)
                    addView(icon(R.drawable.rotate, "Rotate screen") { rotate() })
                }, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.END or Gravity.CENTER_VERTICAL))
            }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        }
        controls.addView(bottom, FrameLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT, Gravity.BOTTOM))
        root.addView(controls, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))

        scenePicture = ImageView(this).apply { setBackgroundColor(Color.BLACK); contentDescription = "Scene" }
        sceneTime = text("", 13f, INK).apply { gravity = Gravity.CENTER }
        scene = column().apply {
            background = round(0xF01C1C1F.toInt(), 8)
            setPadding(dp(4), dp(4), dp(4), dp(4))
            addView(scenePicture, LinearLayout.LayoutParams(MATCH_PARENT, dp(108)))
            addView(sceneTime, LinearLayout.LayoutParams(MATCH_PARENT, dp(24)))
            visibility = View.GONE
        }
        root.addView(scene, FrameLayout.LayoutParams(dp(SCENE_WIDTH), WRAP_CONTENT, Gravity.BOTTOM or Gravity.LEFT))

        notice = text("", 14f, INK).apply {
            background = round(0xE6141416.toInt(), 10)
            setPadding(dp(14), dp(9), dp(14), dp(9))
            visibility = View.GONE
        }
        root.addView(notice, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.TOP or Gravity.CENTER_HORIZONTAL))

        unlock = chip("Unlock", false) { lock(false) }.apply {
            setCompoundDrawablesRelativeWithIntrinsicBounds(R.drawable.lock, 0, 0, 0)
            compoundDrawablePadding = dp(8)
            setPadding(dp(18), 0, dp(20), 0)
            visibility = View.GONE
        }
        skip = chip("Skip intro", false) { skipIntro() }.apply {
            background = RippleDrawable(ColorStateList.valueOf(0x30FFFFFF), round(0xE61C1C1F.toInt(), 22).apply { setStroke(dp(1), 0xFF55555B.toInt()) }, null)
            setPadding(dp(20), 0, dp(20), 0)
            visibility = View.GONE
        }
        root.addView(skip, FrameLayout.LayoutParams(WRAP_CONTENT, dp(44), Gravity.BOTTOM or Gravity.END))

        nextWhen = text("", 13f, MUTED)
        nextName = text("", 15f, INK).apply { maxLines = 1; ellipsize = TextUtils.TruncateAt.END }
        nextCard = column().apply {
            background = round(0xF51C1C1F.toInt(), 14)
            setPadding(dp(16), dp(12), dp(16), dp(14))
            isClickable = true
            visibility = View.GONE
            addView(nextWhen)
            addView(nextName)
            addView(row().apply {
                addView(chip("Cancel", false) { forgetNext() }, LinearLayout.LayoutParams(0, dp(40), 1f).apply { marginEnd = dp(8) })
                addView(chip("Play now", false) { nextUp?.let(::playNext) }.apply { typeface = Typeface.DEFAULT_BOLD }, LinearLayout.LayoutParams(0, dp(40), 1f))
            }, line(40, 10))
        }
        root.addView(nextCard, FrameLayout.LayoutParams(dp(300), WRAP_CONTENT, Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL))

        root.addView(unlock, FrameLayout.LayoutParams(WRAP_CONTENT, dp(48), Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL).apply { bottomMargin = dp(72) })

        panelBody = column().apply { setPadding(dp(18), dp(18), dp(18), dp(18)) }
        // Every touch in the panel starts the wait again.
        panel = object : ScrollView(this) {
            override fun dispatchTouchEvent(e: MotionEvent): Boolean {
                ui.removeCallbacks(closePanel)
                if (e.actionMasked == MotionEvent.ACTION_UP || e.actionMasked == MotionEvent.ACTION_CANCEL) closeLater()
                return super.dispatchTouchEvent(e)
            }
        }.apply {
            setBackgroundColor(0xF5080809.toInt())
            isClickable = true
            visibility = View.GONE
            addView(panelBody)
        }
        root.addView(panel)
        sizePanel()
        setContentView(root)
        paintAccent()

        // Keep buttons clear of the camera hole and the system bars, but let the video use the whole screen.
        root.setOnApplyWindowInsetsListener { _, insets ->
            val edge = if (Build.VERSION.SDK_INT >= 30) {
                insets.getInsetsIgnoringVisibility(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout()).let { intArrayOf(it.left, it.top, it.right, it.bottom) }
            } else @Suppress("DEPRECATION") intArrayOf(insets.stableInsetLeft, insets.stableInsetTop, insets.stableInsetRight, insets.stableInsetBottom)
            top.setPadding(dp(16) + edge[0], dp(8) + edge[1], dp(8) + edge[2], dp(20))
            bottom.setPadding(dp(8) + edge[0], dp(20), dp(8) + edge[2], dp(8) + edge[3])
            homeBody.setPadding(dp(16) + edge[0], dp(8) + edge[1], dp(16) + edge[2], 0)
            grid.setPadding(0, 0, 0, dp(16) + edge[3])
            notice.layoutParams = (notice.layoutParams as FrameLayout.LayoutParams).apply { topMargin = dp(64) + edge[1] }
            skip.layoutParams = (skip.layoutParams as FrameLayout.LayoutParams).apply { bottomMargin = dp(128) + edge[3]; marginEnd = dp(20) + edge[2] }
            nextCard.layoutParams = (nextCard.layoutParams as FrameLayout.LayoutParams).apply { bottomMargin = dp(128) + edge[3] }
            panelBody.setPadding(dp(18), dp(18) + edge[1], dp(18) + edge[2], dp(18) + edge[3])
            insets
        }
    }

    // The main screen

    private fun buildHome(): LinearLayout {
        lastName = text("", 15f, INK).apply { maxLines = 1; ellipsize = TextUtils.TruncateAt.END }
        lastLabel = text("", 12f, MUTED)
        lastTime = text("", 12f, MUTED)
        lastCard = row().apply {
            background = RippleDrawable(ColorStateList.valueOf(0x30FFFFFF), round(0xFF18181B.toInt(), 12), null)
            setPadding(dp(14), dp(10), dp(14), dp(10))
            addView(ImageView(context).apply { setImageResource(R.drawable.play) }, LinearLayout.LayoutParams(dp(28), dp(28)).apply { marginEnd = dp(12) })
            addView(column().apply {
                addView(lastName)
                addView(row().apply {
                    addView(lastLabel, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { marginEnd = dp(8) })
                    addView(lastTime)
                })
            }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            setOnClickListener { resumePlaying() }
        }
        updateName = text("", 14f, INK)
        updateCard = row().apply {
            background = round(0xFF18181B.toInt(), 12)
            setPadding(dp(14), dp(10), dp(10), dp(10))
            visibility = View.GONE
            addView(updateName, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginEnd = dp(10) })
            addView(chip("Install", false) { useUpdate() }.apply {
                contentDescription = "Install update"
                typeface = Typeface.DEFAULT_BOLD
            }, LinearLayout.LayoutParams(dp(92), dp(40)))
        }
        notes = column().apply { gravity = Gravity.CENTER_HORIZONTAL }
        val clear = icon(R.drawable.close, "Clear search") { search.setText("") }.apply { visibility = View.GONE }
        search = EditText(this).apply {
            hint = "Search your videos"
            textSize = 15f
            setTextColor(INK)
            setHintTextColor(MUTED)
            background = null
            isSingleLine = true
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
            imeOptions = EditorInfo.IME_ACTION_SEARCH or EditorInfo.IME_FLAG_NO_EXTRACT_UI or EditorInfo.IME_FLAG_NO_FULLSCREEN
            setPadding(dp(14), 0, dp(8), 0)
            setOnEditorActionListener { _, _, _ -> leaveSearch(); true }
            addTextChangedListener(object : TextWatcher {
                override fun beforeTextChanged(s: CharSequence, at: Int, count: Int, after: Int) {}
                override fun onTextChanged(s: CharSequence, at: Int, before: Int, count: Int) {}
                override fun afterTextChanged(s: Editable) {
                    clear.visibility = if (s.isEmpty()) View.GONE else View.VISIBLE
                    listed = PAGE
                    fillHome()
                }
            })
        }
        searchRow = row().apply {
            background = round(0xFF18181B.toInt(), 12)
            visibility = View.GONE
            addView(search, LinearLayout.LayoutParams(0, MATCH_PARENT, 1f))
            addView(clear)
        }
        adapter = CardAdapter(this)
        grid = VideoGrid(this).apply {
            numColumns = GridView.AUTO_FIT
            columnWidth = dp(140)
            stretchMode = GridView.STRETCH_COLUMN_WIDTH
            horizontalSpacing = dp(12)
            verticalSpacing = dp(16)
            clipToPadding = false
            isVerticalScrollBarEnabled = false
            adapter = this@MainActivity.adapter
            setOnScrollListener(object : AbsListView.OnScrollListener {
                override fun onScrollStateChanged(view: AbsListView, state: Int) { if (state != AbsListView.OnScrollListener.SCROLL_STATE_IDLE) leaveSearch() }
                override fun onScroll(view: AbsListView, first: Int, shown: Int, all: Int) {
                    if (!moreToList || all == 0 || first + shown < all) return
                    moreToList = false
                    // Not while the list is being laid out.
                    view.post { if (atHome) { listed += PAGE; fillHome() } }
                }
            })
            setOnItemClickListener { _, _, i, _ -> this@MainActivity.adapter.getItem(i).open() }
            setOnItemLongClickListener { _, _, i, _ -> this@MainActivity.adapter.getItem(i).hold?.invoke() != null }
        }
        tabs = row()
        unfinished = row().apply { gravity = Gravity.TOP }
        unfinishedRow = column().apply {
            addView(text("Continue watching", 14f, INK).apply { setTypeface(typeface, Typeface.BOLD) })
            addView(HorizontalScrollView(context).apply {
                isHorizontalScrollBarEnabled = false
                addView(unfinished)
            }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(8) })
        }
        val body = column().apply {
            // Otherwise the search would be ready for typing from the start.
            isFocusableInTouchMode = true
            addView(row().apply {
                addView(text("Pulse", 22f, INK).apply { setTypeface(typeface, Typeface.BOLD) }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
                addView(icon(R.drawable.folder, "Open file") { pick(PICK_MEDIA) })
                addView(icon(R.drawable.queue, "Queue") { togglePanel(Panel.QUEUE) })
                addView(icon(R.drawable.lock, "Private videos") { if (!privateOpen) openPrivate() })
                addView(icon(R.drawable.settings, "Settings") { togglePanel(Panel.SETTINGS) })
            }, line(52, 0))
            addView(updateCard, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(4); bottomMargin = dp(8) })
            addView(lastCard, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(4) })
            addView(unfinishedRow, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(12) })
            addView(tabs, line(36, 12))
            addView(searchRow, line(44, 12))
            addView(notes, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
            addView(grid, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f).apply { topMargin = dp(16) })
        }
        home = object : FrameLayout(this) {
            /** A touch beside an open panel only closes it, as over a video. */
            override fun onInterceptTouchEvent(e: MotionEvent): Boolean {
                if (shownPanel == null) return false
                if (e.actionMasked == MotionEvent.ACTION_DOWN) showPanel(null)
                return true
            }
        }.apply {
            setBackgroundColor(0xFF0A0A0B.toInt())
            // Otherwise touches would reach the video behind it.
            isClickable = true
            visibility = View.GONE
            addView(body, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        }
        root.addView(home, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        return body
    }

    private fun showHome(show: Boolean) {
        if (!show && !atHome) return
        if (show) {
            if (hasVideo()) player.pause()
            savePosition()
            requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
        }
        if (!show) leaveSearch()
        adapter.paused = !show
        if (!show) Library.stopPictures()
        // Pictures may be missing that were not made while a video played.
        unfinishedShown = ""
        atHome = show
        home.visibility = if (show) View.VISIBLE else View.GONE
        showControls(true)
        if (!show) return
        readVideos()
        if (Library.access(this) == Access.NONE && !store.askedVideos) askForVideos(byUser = false)
    }

    private fun readVideos() {
        if (Library.access(this) == Access.NONE) {
            videos = null
            hidden = emptyList()
            shows = emptyList()
            films = emptyList()
        }
        fillHome()
        if (Library.access(this) == Access.NONE) return
        readOnceMore = reading
        if (reading) return
        reading = true
        thread {
            val found = try {
                Library.read(applicationContext) { page -> results.post { if (videos == null) showVideos(page) } }
            } catch (e: Exception) { Log.w("PulseVideos", e); emptyList() }
            results.post { showVideos(found) }
            // With many videos, finding the titles takes a while.
            Process.setThreadPriority(Process.THREAD_PRIORITY_BACKGROUND)
            val private = store.private
            val listed = found.filter { !isHidden(private, it.id, it.path) }
            val grouped = groupShows(listed) { it.guess }
            val single = groupFilms(listed, { it.name }, { it.guess }, { it.length })
            for (video in found) video.words
            results.post {
                reading = false
                shows = grouped
                films = single
                if (BuildConfig.DEBUG) Log.d("PulseVideos", "grouped ${found.size}")
                if (isDestroyed) return@post
                if (readOnceMore) readVideos() else if (atHome) fillHome()
            }
        }
    }

    private fun showVideos(found: List<PhoneVideo>) {
        if (isDestroyed || Library.access(this) == Access.NONE) return
        if (BuildConfig.DEBUG) Log.d("PulseVideos", "found ${found.size}")
        val private = store.private
        val (secret, open) = found.partition { isHidden(private, it.id, it.path) }
        if (open == videos && secret == hidden) return
        videos = open
        hidden = secret
        if (atHome) fillHome()
    }

    private fun fillHome() {
        keepSecret()
        showLast()
        moreToList = false
        val found = videos
        val typed = search.text.toString()
        val positions = store.positions()
        notes.removeAllViews()
        fillTabs(!onPage())
        fillUnfinished(found.orEmpty(), positions, !onPage() && typed.isBlank())
        searchRow.visibility = if (found.isNullOrEmpty() || onPage()) View.GONE else View.VISIBLE
        if (privateOpen) return fillPrivate(positions)
        show()?.let { return fillShow(it, positions) }
        film()?.let { return fillFilm(it, positions) }
        val shown = shownTab()
        search.hint = "Search your ${shown.title.lowercase()}"
        val watched = store.watched
        val cards = if (shown == HomeTab.SHOWS) {
            posters.want(shows.map { it.key to TitleGuess(it.title, 0, 1, 1) })
            shows.filter { nameFits(it.title, typed) }.map { showCard(it, watched) }
        } else if (shown == HomeTab.FILMS) {
            posters.want(films.map { it.key to it.guess })
            films.filter { nameFits("${it.title} ${it.year}", typed) }.map { filmCard(it, positions, watched) }
        } else {
            val words = titleWords(typed)
            val fitting = if (words.isEmpty()) found.orEmpty() else found.orEmpty().filter { wordsFit(it.words, words) }
            moreToList = fitting.size > listed
            fitting.take(listed).map { videoCard(it, it.name, it.folder, positions) { askHide(it.name, listOf(it)) } }
        }
        grid.columnWidth = dp(if (shown == HomeTab.VIDEOS) 140 else 104)
        adapter.show(cards, accent)
        fun button(label: String, main: Boolean, act: () -> Unit) =
            notes.addView(chip(label, main, act), LinearLayout.LayoutParams(dp(200), dp(44)).apply { topMargin = dp(10) })
        fun say(words: String) = notes.addView(text(words, 15f, INK).apply { gravity = Gravity.CENTER },
            LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { topMargin = dp(72); bottomMargin = dp(8) })
        if (!found.isNullOrEmpty() && cards.isEmpty()) say("No ${shown.title.lowercase().removeSuffix("s")} is called “${typed.trim()}”")
        when (Library.access(this)) {
            Access.NONE -> {
                say("Allow Pulse to show the videos on this phone here")
                button("Show my videos", true) { askForVideos(byUser = true) }
                button("Open file", false) { pick(PICK_MEDIA) }
            }
            Access.SOME -> {
                if (found != null && found.isEmpty()) say("You have not chosen any videos yet")
                button("Choose more videos", false) { askForVideos(byUser = true) }
            }
            Access.ALL -> if (found != null && found.isEmpty()) {
                say("No videos on this phone yet")
                button("Open file", true) { pick(PICK_MEDIA) }
                button("Web link", false) { askLink() }
            }
        }
    }

    private fun videoCard(video: PhoneVideo, name: String, note: String, positions: Map<String, Long>, watched: Boolean = false, hold: (() -> Unit)? = null) =
        Card(name, note, "video ${video.number}", { Library.picture(this, video) }, if (video.length > 0) time(video.length) else "",
            if (video.length > 0 && !watched) ((positions[video.id] ?: 0L).toFloat() / video.length).coerceIn(0f, 1f) else 0f, dim = watched, hold = hold) {
            open(listOf(item(video.uri, video.id, video.name)), play = true)
        }

    /** With its poster, or else a picture of its first episode. */
    private fun showCard(show: TvShow<PhoneVideo>, watched: Set<String>): Card {
        val (key, picture) = showPicture(show)
        return Card(show.title, showLine(show, watched), key, picture, tall = true, hold = { askHide(show.title, show.episodes.map { it.file }) }) {
            openPage(show.key)
        }
    }

    private fun openPage(key: String) {
        leaveSearch()
        openPage = key
        fillHome()
        grid.setSelection(0)
    }

    private fun filmCard(film: Film<PhoneVideo>, positions: Map<String, Long>, watched: Set<String>): Card {
        val (key, picture) = filmPicture(film)
        val seen = film.key in watched
        val at = if (seen || film.file.length <= 0) 0f else ((positions[film.file.id] ?: 0L).toFloat() / film.file.length).coerceIn(0f, 1f)
        return Card(film.title, if (seen) "Watched" else if (film.year > 0) "${film.year}" else "", key, picture, seen = at, tall = true, dim = seen, hold = { askHide(film.title, listOf(film.file)) }) { openPage(film.key) }
    }

    /** The poster, or else a picture of the film itself. */
    private fun filmPicture(film: Film<PhoneVideo>): Pair<String, () -> Bitmap?> {
        val poster = posters.file(film.key)
        return if (poster != null) Pair("poster ${poster.name}") { Posters.picture(poster) } else Pair("video ${film.file.number}") { Library.picture(this, film.file) }
    }

    /** What was begun last comes first. The file that is open has its own card. Screens that are not tall have no room for it. */
    private fun fillUnfinished(found: List<PhoneVideo>, positions: Map<String, Long>, visible: Boolean) {
        val open = player.currentMediaItem?.mediaId
        val watched = store.watched
        val byId = found.associateBy { it.id }
        val left = if (!visible || resources.configuration.screenHeightDp < 560) emptyList() else positions.keys.reversed().mapNotNull { byId[it] }
            .filter { it.id != open && isUnfinished(positions[it.id] ?: 0L, it.length) && watchKey(it.name, it.guess, it.length).let { key -> key.isEmpty() || key !in watched } }
        unfinishedRow.visibility = if (left.isEmpty()) View.GONE else View.VISIBLE
        val now = left.take(20).joinToString("\n", "$accent\n") { "${it.uri} ${positions[it.id]}" }
        if (now == unfinishedShown) return
        unfinishedShown = now
        unfinished.removeAllViews()
        for (video in left.take(20)) unfinished.addView(unfinishedCard(video, positions[video.id] ?: 0L), LinearLayout.LayoutParams(dp(136), WRAP_CONTENT).apply { marginEnd = dp(12) })
    }

    private fun unfinishedCard(video: PhoneVideo, at: Long) = column().apply {
        val name = if (watchKey(video.name, video.guess, video.length).isEmpty()) video.name else "${video.guess}"
        val picture = ImageView(context).apply { scaleType = ImageView.ScaleType.CENTER_CROP }
        addView(FrameLayout(context).apply {
            background = round(0xFF1C1C20.toInt(), 10)
            clipToOutline = true
            addView(picture, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
            addView(row().apply {
                setBackgroundColor(0x80000000.toInt())
                addView(View(context).apply { setBackgroundColor(accent) }, LinearLayout.LayoutParams(0, MATCH_PARENT, at.toFloat()))
                addView(View(context), LinearLayout.LayoutParams(0, MATCH_PARENT, (video.length - at).toFloat()))
            }, FrameLayout.LayoutParams(MATCH_PARENT, dp(3), Gravity.BOTTOM))
        }, LinearLayout.LayoutParams(MATCH_PARENT, dp(76)))
        addView(text(name, 12f, INK).apply { maxLines = 1; ellipsize = TextUtils.TruncateAt.END; setPadding(dp(2), dp(5), dp(2), 0) })
        addView(text("${time(video.length - at)} left", 11f, MUTED).apply { setPadding(dp(2), 0, dp(2), 0) })
        adapter.picture("video ${video.number}", { Library.picture(this@MainActivity, video) }) { picture.setImageBitmap(it) }
        contentDescription = "Go on with $name"
        setOnClickListener { open(listOf(item(video.uri, video.id, video.name)), play = true) }
        setOnLongClickListener {
            AlertDialog.Builder(context, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle(name)
                .setMessage("Take it off this list? The video stays on your phone, and starts from its beginning the next time.")
                .setPositiveButton("Take off") { _, _ -> store.setPosition(video.id, 0); fillHome() }
                .setNegativeButton("Cancel", null)
                .show()
            true
        }
    }

    private fun showPicture(show: TvShow<PhoneVideo>): Pair<String, () -> Bitmap?> {
        val poster = posters.file(show.key)
        val first = show.episodes[0].file
        return if (poster != null) Pair("poster ${poster.name}") { Posters.picture(poster) } else Pair("video ${first.number}") { Library.picture(this, first) }
    }

    /** The show whose page is open. */
    private fun show() = shows.firstOrNull { shownTab() == HomeTab.SHOWS && it.key == openPage }
    private fun film() = films.firstOrNull { shownTab() == HomeTab.FILMS && it.key == openPage }
    private fun onPage() = privateOpen || show() != null || film() != null

    /** The chosen tab, unless nothing is left in it. */
    private fun shownTab() = if (tab == HomeTab.SHOWS && shows.isEmpty() || tab == HomeTab.FILMS && films.isEmpty()) HomeTab.VIDEOS else tab

    private fun closePage() {
        privateOpen = false
        openPage = ""
        fillHome()
        grid.setSelection(0)
    }

    private fun fillTabs(visible: Boolean) {
        tabs.visibility = if (visible && (shows.isNotEmpty() || films.isNotEmpty())) View.VISIBLE else View.GONE
        tabs.removeAllViews()
        for (one in HomeTab.entries) {
            if (one == HomeTab.SHOWS && shows.isEmpty() || one == HomeTab.FILMS && films.isEmpty()) continue
            tabs.addView(chip(one.title, shownTab() == one) {
                tab = one
                listed = PAGE
                fillHome()
                grid.setSelection(0)
            }, LinearLayout.LayoutParams(dp(64), MATCH_PARENT).apply { marginEnd = dp(6) })
        }
        if (shownTab() == HomeTab.VIDEOS) return
        tabs.addView(View(this), LinearLayout.LayoutParams(0, 0, 1f))
        tabs.addView(chip(if (store.showPosters) "Posters: on" else "Posters: off", false) { togglePosters() }, LinearLayout.LayoutParams(dp(104), MATCH_PARENT))
    }

    private fun togglePosters() {
        if (store.showPosters) {
            store.showPosters = false
            return fillHome()
        }
        AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
            .setTitle("Show posters and details?")
            .setMessage("Pulse sends the names of your shows and films to Cinemeta, a public service that Pulse does not run, and keeps the posters and descriptions on this phone.")
            .setPositiveButton("Show posters") { _, _ -> store.showPosters = true; fillHome() }
            .setNegativeButton("Cancel", null)
            .show()
    }

    /** The page of a show. [notes] has its top, and the grid its episodes. */
    private fun fillShow(show: TvShow<PhoneVideo>, positions: Map<String, Long>) {
        val watched = store.watched
        fun begun(video: PhoneVideo) = (positions[video.id] ?: 0L) > 0
        val next = nextToWatch(show, watched, ::begun)
        val play = next ?: show.episodes[0]
        val word = if (next == null) "Watch again" else if (begun(play.file)) "Continue" else "Play"
        val (key, picture) = showPicture(show)
        val poster = ImageView(this).apply {
            scaleType = ImageView.ScaleType.CENTER_CROP
            background = round(0xFF1C1C20.toInt(), 8)
            clipToOutline = true
        }
        adapter.picture(key, picture) { poster.setImageBitmap(it) }
        notes.addView(row().apply {
            addView(icon(R.drawable.back, "All shows") { closePage() })
            addView(poster, LinearLayout.LayoutParams(dp(72), dp(108)).apply { marginStart = dp(4); marginEnd = dp(14) })
            addView(column().apply {
                addView(text(show.title, 18f, INK).apply { setTypeface(typeface, Typeface.BOLD); maxLines = 2; ellipsize = TextUtils.TruncateAt.END })
                addView(text(showLine(show, watched), 12f, MUTED))
                addView(chip("$word $play", true) { open(listOf(item(play.file.uri, play.file.id, play.file.name)), play = true) },
                    LinearLayout.LayoutParams(dp(180), dp(40)).apply { topMargin = dp(10) })
            }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
        }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(8) })
        fillAbout(show.key, series = true)
        notes.addView(text("Hold an episode to mark it as watched or not", 12f, MUTED), LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { topMargin = dp(12) })
        grid.columnWidth = dp(140)
        adapter.show(show.episodes.map { e ->
            val seen = e.key in watched
            videoCard(e.file, "$e", if (seen) "Watched" else e.file.name, positions, seen) {
                store.watched = if (seen) store.watched - e.key else store.watched + e.key
                fillHome()
            }
        }, accent)
    }

    /** What a film or show is about and who is in it, when that is known. */
    private fun fillAbout(key: String, series: Boolean) {
        val info = posters.info(key, series) ?: return
        info.lines.forEachIndexed { i, line ->
            if (line.isNotEmpty()) notes.addView(text(line, if (i < 2) 14f else 12f, if (i < 2) INK else MUTED), LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(if (i == 0) 14 else 8); marginStart = dp(12); marginEnd = dp(12) })
        }
    }

    /** The page of a film, all in [notes]. */
    private fun fillFilm(film: Film<PhoneVideo>, positions: Map<String, Long>) {
        val video = film.file
        val seen = film.key in store.watched
        val at = if (seen) 0L else positions[video.id] ?: 0L
        fun play(fromStart: Boolean) {
            open(listOf(item(video.uri, video.id, video.name)), play = true)
            if (fromStart) player.seekTo(0)
        }
        val (key, picture) = filmPicture(film)
        val poster = ImageView(this).apply {
            scaleType = ImageView.ScaleType.CENTER_CROP
            background = round(0xFF1C1C20.toInt(), 8)
            clipToOutline = true
        }
        adapter.picture(key, picture) { poster.setImageBitmap(it) }
        notes.addView(row().apply {
            addView(icon(R.drawable.back, "All films") { closePage() })
            addView(poster, LinearLayout.LayoutParams(dp(110), dp(165)).apply { marginStart = dp(4); marginEnd = dp(14) })
            addView(column().apply {
                addView(text(film.title, 18f, INK).apply { setTypeface(typeface, Typeface.BOLD); maxLines = 3; ellipsize = TextUtils.TruncateAt.END })
                addView(text(filmLine(film.year, video.length), 12f, MUTED))
                fun button(label: String, main: Boolean, act: () -> Unit) =
                    addView(chip(label, main, act), LinearLayout.LayoutParams(dp(170), dp(40)).apply { topMargin = dp(10) })
                button(if (at > 0) "Continue at ${time(at)}" else if (seen) "Watch again" else "Play", true) { play(fromStart = at == 0L) }
                if (at > 0) button("Start over", false) { play(fromStart = true) }
                button(if (seen) "Mark as not watched" else "Mark as watched", false) {
                    store.watched = if (seen) store.watched - film.key else store.watched + film.key
                    fillHome()
                }
            }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
        }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(8) })
        fillAbout(film.key, series = false)
        notes.addView(text(video.name, 12f, MUTED), LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(16); marginStart = dp(12) })
        adapter.show(emptyList(), accent)
    }

    /** Hides the keyboard. */
    private fun leaveSearch() {
        if (!search.hasFocus()) return
        (getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager).hideSoftInputFromWindow(search.windowToken, 0)
        (search.parent.parent as View).requestFocus()
    }

    /** The file that is open behind the main screen, which is the one from the last time after a start. */
    private fun showLast() {
        val item = player.currentMediaItem
        updateCard.visibility = if (Updater.state == Updater.State.READY && !onPage()) View.VISIBLE else View.GONE
        updateName.text = Updater.line
        lastCard.visibility = if (item == null || onPage() || isPrivate(item)) View.GONE else View.VISIBLE
        if (item == null) return
        val name = item.mediaMetadata.title.toString()
        val label = if (runs()) "Playing" else if (player.currentPosition > 0) "Continue" else "Play again"
        lastName.text = name
        lastLabel.text = label
        lastTime.text = if (player.duration > 0) times(player.currentPosition) else ""
        lastCard.contentDescription = "$label $name"
    }

    private var askedByUser = false

    private fun askForVideos(byUser: Boolean) {
        store.askedVideos = true
        askedByUser = byUser
        askedAt = SystemClock.elapsedRealtime()
        requestPermissions(Library.permissions, ASK_VIDEOS)
    }

    override fun onRequestPermissionsResult(request: Int, permissions: Array<out String>, results: IntArray) {
        super.onRequestPermissionsResult(request, permissions, results)
        if (request != ASK_VIDEOS) return
        readVideos()
        // After a second no, Android answers by itself and shows nothing. Then only its settings help.
        if (!askedByUser || Library.access(this) != Access.NONE || SystemClock.elapsedRealtime() - askedAt > 400) return
        away = true
        tell("Allow videos under Permissions")
        startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", packageName, null)))
    }

    /** Whether it plays as far as the user is concerned: also while it loads, as after each jump. */
    private fun runs() = !Util.shouldShowPlayButton(player)

    private var shownRunning = false

    private fun showRunning() {
        val runs = runs()
        if (runs == shownRunning) return
        shownRunning = runs
        playButton.setImageResource(if (runs) R.drawable.pause else R.drawable.play)
        playButton.contentDescription = if (runs) "Pause" else "Play"
        video.keepScreenOn = runs
        prepareSmall()
        showControls(true)
    }

    private fun resumePlaying() {
        showHome(false)
        if (player.playbackState == Player.STATE_IDLE) player.prepare()
        if (player.playbackState == Player.STATE_ENDED) player.seekToDefaultPosition()
        player.play()
    }

    /** A file that failed stops the player, also for the next one. */
    private fun afterError() { if (player.playerError != null) player.prepare() }

    // Repeating a part

    /** First sets the start, then the end, and then turns it off. */
    private fun cycleLoop() {
        val length = player.duration
        if (length <= 0) return tell("Play something first")
        // At the very end, the next file would start first.
        val at = player.currentPosition.coerceAtMost(length - 300).coerceAtLeast(0)
        val from = loopFrom
        if (loopTo != null) {
            forgetLoop()
            tell("Repeat off")
        } else if (from != null && at >= from + 500) {
            loopTo = at
            armLoop()
            tell("Repeating ${time(from)} to ${time(at)}")
        } else {
            loopFrom = at
            tell("Repeat from ${time(at)}. Now go to the end")
        }
        seek.invalidate()
        if (shownPanel == Panel.QUEUE) fillPanel()
    }

    private fun armLoop() {
        loopEnd?.cancel()
        loopEnd = null
        val from = loopFrom ?: return
        val to = loopTo ?: return
        loopEnd = player.createMessage { _, _ -> if (loopFrom == from && loopTo == to && !dragging) loopBack(from) }
            .setLooper(Looper.getMainLooper()).setPosition(player.currentMediaItemIndex, to).setDeleteAfterDelivery(false).send()
    }

    private fun loopBack(from: Long) {
        if (BuildConfig.DEBUG) Log.d("PulseLoop", "at ${player.currentPosition}")
        player.seekTo(from)
    }

    private fun forgetLoop() {
        loopFrom = null
        loopTo = null
        armLoop()
        seek.invalidate()
    }

    // Swiping over the video

    private var swipe = Swipe.NONE
    private var swipeFrom = 0L
    private var swipeTo = 0L
    private var swipeX = 0f
    private var swipeSeekAt = 0L

    /** Web links have no pictures, as each would load a part of the film. */
    private fun showScene(at: Long) {
        val uri = uri(player.currentMediaItem)
        if (player.duration <= 0 || isLink(uri.toString()) || player.videoSize.width == 0) return
        if (scene.visibility != View.VISIBLE) {
            scenePicture.setImageDrawable(null)
            scene.visibility = View.VISIBLE
        }
        sceneTime.text = time(at)
        val bar = IntArray(2).also { seek.getLocationInWindow(it) }
        val over = IntArray(2).also { root.getLocationInWindow(it) }
        val x = bar[0] - over[0] + seek.paddingLeft + (seek.width - seek.paddingLeft - seek.paddingRight) * (at.toFloat() / player.duration)
        scene.layoutParams = (scene.layoutParams as FrameLayout.LayoutParams).apply {
            leftMargin = (x - dp(SCENE_WIDTH) / 2f).toInt().coerceIn(dp(4), maxOf(dp(4), root.width - dp(SCENE_WIDTH) - dp(4)))
            bottomMargin = root.height - (bar[1] - over[1]) + dp(6)
        }
        scenes.want(uri, at)
    }

    private fun startSwipe(x: Float) {
        swipe = Swipe.SEEK
        swipeFrom = player.currentPosition
        swipeTo = swipeFrom
        swipeX = x
        dragging = true
        showControls(true)
        ui.removeCallbacks(hide)
        // Nearby full pictures show at once; the exact place follows when the finger lifts.
        player.setSeekParameters(SeekParameters.CLOSEST_SYNC)
    }

    private fun moveSwipe(x: Float) {
        // Across the screen is two minutes, or the whole file when it is shorter.
        val span = minOf(player.duration, 120_000L)
        swipeTo = (swipeFrom + ((x - swipeX) / root.width * span).toLong()).coerceIn(0, player.duration)
        seek.progress = (swipeTo * 1000 / player.duration).toInt()
        clock.text = times(swipeTo)
        val change = swipeTo - swipeFrom
        tell("${if (change < 0) "−" else "+"}${time(abs(change))}   ${time(swipeTo)}")
        val now = SystemClock.uptimeMillis()
        if (now - swipeSeekAt > 200) { swipeSeekAt = now; player.seekTo(swipeTo) }
    }

    private fun endSwipe() {
        val done = swipe
        swipe = Swipe.NONE
        if (done != Swipe.SEEK) return
        dragging = false
        player.setSeekParameters(SeekParameters.EXACT)
        player.seekTo(swipeTo)
        showControls(true)
    }

    private var jumpSide = 0
    private var jumpSeconds = 0
    private var jumpUntil = 0L

    /** -1 for the left third of the screen, 1 for the right one, and 0 between them. */
    private fun side(x: Float) = if (x < root.width / 3f) -1 else if (x > root.width * 2 / 3f) 1 else 0

    /** Jumps 5 seconds back or forward. Until [jumpUntil], each further tap on the same side does it once more. */
    private fun jump(side: Int) {
        val now = SystemClock.uptimeMillis()
        jumpSeconds = if (side == jumpSide && now < jumpUntil) jumpSeconds + 5 else 5
        jumpSide = side
        jumpUntil = now + 800
        val at = player.currentPosition
        // Not into the next file: the end still plays.
        val to = if (side < 0) (at - 5000).coerceAtLeast(0) else minOf(at + 5000, maxOf(at, player.duration - 2000))
        player.seekTo(to)
        showTime()
        tell("${if (side < 0) "−" else "+"}$jumpSeconds s   ${time(to)}")
    }

    private val audio get() = getSystemService(AUDIO_SERVICE) as AudioManager
    private var levelFrom = 0f
    private var levelY = 0f

    private fun startLevel(which: Swipe, y: Float) {
        swipe = which
        levelY = y
        levelFrom = if (which == Swipe.VOLUME) {
            audio.getStreamVolume(AudioManager.STREAM_MUSIC).toFloat() / audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
        } else window.attributes.screenBrightness.takeIf { it >= 0 } ?: try {
            // Not set for this app yet, so it starts at the phone's own.
            Settings.System.getInt(contentResolver, Settings.System.SCREEN_BRIGHTNESS) / 255f
        } catch (_: Settings.SettingNotFoundException) { 0.5f }
    }

    /** Most of the height of the screen goes from nothing to full. */
    private fun moveLevel(y: Float) {
        val level = (levelFrom + (levelY - y) / (root.height * 0.7f)).coerceIn(0f, 1f)
        if (swipe == Swipe.VOLUME) {
            val most = audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
            try { audio.setStreamVolume(AudioManager.STREAM_MUSIC, (level * most).roundToInt(), 0) } catch (_: SecurityException) {}
            tell("Volume ${audio.getStreamVolume(AudioManager.STREAM_MUSIC) * 100 / most}%")
        } else {
            window.attributes = window.attributes.apply { screenBrightness = level.coerceAtLeast(0.01f) }
            tell("Brightness ${(level * 100).roundToInt()}%")
        }
    }

    private fun lock(on: Boolean) {
        if (locked == on) return
        locked = on
        showPanel(null)
        if (on) {
            tell("Screen locked")
            offerUnlock()
        } else {
            ui.removeCallbacks(hideUnlock)
            unlock.visibility = View.GONE
        }
    }

    private fun offerUnlock() {
        unlock.visibility = View.VISIBLE
        ui.removeCallbacks(hideUnlock)
        ui.postDelayed(hideUnlock, 3000)
    }

    private fun rotate() {
        requestedOrientation = if (resources.configuration.orientation == Configuration.ORIENTATION_LANDSCAPE)
            ActivityInfo.SCREEN_ORIENTATION_SENSOR_PORTRAIT else ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
        showControls(true)
    }

    private fun showFile() {
        val item = player.currentMediaItem
        if (item?.mediaId.orEmpty() != zoomedFile) {
            zoomedFile = item?.mediaId.orEmpty()
            forgetZoom()
            sizePicture()
        }
        title.text = item?.mediaMetadata?.title ?: "Pulse"
        // Another start shows the last file, but not a private one.
        item?.localConfiguration?.let { store.lastUri = if (isPrivate(item)) "" else it.uri.toString() }
        keepSecret()
        showTime()
        if (atHome) fillHome()
    }

    private fun showTime() {
        if (atHome) showLast()
        if (dragging) return
        val length = player.duration.coerceAtLeast(0)
        seek.progress = if (length > 0) (player.currentPosition * 1000 / length).toInt() else 0
        clock.text = if (length > 0) times(player.currentPosition) else ""
    }

    private fun times(at: Long) = "${time(at)} / ${time(player.duration.coerceAtLeast(0))}"

    private fun time(ms: Long): String {
        val s = ms / 1000
        return if (s >= 3600) String.format(Locale.ROOT, "%d:%02d:%02d", s / 3600, s / 60 % 60, s % 60) else String.format(Locale.ROOT, "%02d:%02d", s / 60, s % 60)
    }

    private fun showControls(wanted: Boolean) {
        val show = wanted && !locked && !small
        val bars = show || atHome && !small
        controls.visibility = if (show && !atHome) View.VISIBLE else View.GONE
        ui.removeCallbacks(hide)
        if (show && runs()) ui.postDelayed(hide, HIDE_AFTER_MS)
        if (Build.VERSION.SDK_INT >= 30) {
            window.setDecorFitsSystemWindows(false)
            window.insetsController?.apply {
                systemBarsBehavior = WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
                if (bars) show(WindowInsets.Type.systemBars()) else hide(WindowInsets.Type.systemBars())
            }
        } else @Suppress("DEPRECATION") {
            val layout = View.SYSTEM_UI_FLAG_LAYOUT_STABLE or View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN or View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
            window.decorView.systemUiVisibility = if (bars) layout else layout or View.SYSTEM_UI_FLAG_FULLSCREEN or
                View.SYSTEM_UI_FLAG_HIDE_NAVIGATION or View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
        }
    }

    private fun tell(message: String) {
        // Messages are gone again before the emulator test can read the screen.
        if (BuildConfig.DEBUG) Log.d("PulseNotice", message)
        if (small) return
        notice.text = message
        notice.visibility = View.VISIBLE
        ui.removeCallbacks(hideNotice)
        ui.postDelayed(hideNotice, 3000)
    }

    /** Asks for one line of text. [act] returns what is wrong with it, or null when it is done. */
    private fun ask(title: String, example: String, value: String, yes: String, act: (String) -> String?) {
        ui.removeCallbacks(closePanel)
        val field = EditText(this).apply {
            hint = example
            inputType = InputType.TYPE_CLASS_TEXT or if (value.isEmpty()) InputType.TYPE_TEXT_VARIATION_URI else InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
            imeOptions = EditorInfo.IME_ACTION_DONE or EditorInfo.IME_FLAG_NO_EXTRACT_UI
            isSingleLine = true
            setText(value)
            selectAll()
        }
        // Android's own way to show an error covers the buttons.
        val wrong = text("", 13f, 0xFFF59E0B.toInt()).apply { visibility = View.GONE; setPadding(dp(4), dp(4), dp(4), 0) }
        val dialog = AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert).setTitle(title)
            .setView(column().apply { setPadding(dp(20), dp(8), dp(20), 0); addView(field); addView(wrong) })
            .setPositiveButton(yes, null).setNegativeButton("Cancel", null).create()
        fun done() {
            val problem = act(field.text.toString())
            if (problem == null) return dialog.dismiss()
            wrong.text = problem
            wrong.visibility = View.VISIBLE
        }
        field.setOnEditorActionListener { _, _, _ -> done(); true }
        dialog.window?.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE)
        dialog.setOnDismissListener { showPanel(shownPanel) }
        dialog.show()
        // Given to the builder instead, it would close the dialog whatever was typed.
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener { done() }
        field.requestFocus()
    }

    // Private videos

    private fun isPrivate(id: String) = id in store.private || hidden.any { it.id == id }
    private fun isPrivate(item: MediaItem?) = item != null && isPrivate(item.mediaId)

    /** Keeps private videos out of screenshots and the list of recent apps. */
    private fun keepSecret() {
        val secret = privateOpen || isPrivate(player.currentMediaItem)
        window.setFlags(if (secret) WindowManager.LayoutParams.FLAG_SECURE else 0, WindowManager.LayoutParams.FLAG_SECURE)
    }

    private fun openPrivate() {
        val lock = store.pin ?: return choosePin(::showPrivate)
        askPin("Private videos", "Type your PIN", "Open") { pin, answer ->
            val wait = store.pinWaitUntil - System.currentTimeMillis()
            // Never longer than it can be, in case the clock was changed.
            if (wait in 1..PIN_WAIT_MS) return@askPin answer("Too many wrong PINs. Try again in ${(wait + 999) / 1000} seconds")
            thread {
                val right = lock.opens(pin)
                results.post {
                    if (isDestroyed) return@post
                    store.pinMisses = if (right) 0 else store.pinMisses + 1
                    if (store.pinMisses >= MAX_PIN_MISSES) {
                        store.pinMisses = 0
                        store.pinWaitUntil = System.currentTimeMillis() + PIN_WAIT_MS
                    }
                    answer(if (right) null else "That is not the PIN")
                    if (right) showPrivate()
                }
            }
        }
    }

    private fun showPrivate() {
        leaveSearch()
        openPage = ""
        privateOpen = true
        fillHome()
        grid.setSelection(0)
    }

    private fun choosePin(then: () -> Unit) = askPin("Choose a PIN", "4 to 8 digits. Pulse cannot bring back a forgotten PIN.", "Next") { pin, answer ->
        if (!isGoodPin(pin)) return@askPin answer("Use 4 to 8 digits")
        answer(null)
        askPin("Type the PIN again", "So that no wrong digit got in", "Save") { again, done ->
            if (again != pin) return@askPin done("The two PINs are not the same")
            thread {
                val lock = PinLock.of(pin)
                results.post {
                    if (isDestroyed) return@post
                    store.pin = lock
                    store.pinMisses = 0
                    store.pinWaitUntil = 0
                    done(null)
                    then()
                }
            }
        }
    }

    /** Asks for digits. [act] answers with what is wrong with them, or with null when it is done. */
    private fun askPin(title: String, about: String, yes: String, act: (String, (String?) -> Unit) -> Unit) {
        ui.removeCallbacks(closePanel)
        val field = EditText(this).apply {
            hint = "PIN"
            inputType = InputType.TYPE_CLASS_NUMBER or InputType.TYPE_NUMBER_VARIATION_PASSWORD
            imeOptions = EditorInfo.IME_ACTION_DONE or EditorInfo.IME_FLAG_NO_EXTRACT_UI
            filters = arrayOf(InputFilter.LengthFilter(8))
            isSingleLine = true
        }
        val line = text(about, 13f, MUTED).apply { setPadding(dp(4), dp(4), dp(4), 0) }
        val dialog = AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert).setTitle(title)
            .setView(column().apply { setPadding(dp(20), dp(8), dp(20), 0); addView(field); addView(line) })
            .setPositiveButton(yes, null).setNegativeButton("Cancel", null).create()
        var busy = false
        fun done() {
            if (busy) return
            busy = true
            act(field.text.toString()) { problem ->
                busy = false
                if (problem == null) dialog.dismiss() else {
                    field.setText("")
                    line.text = problem
                    line.setTextColor(0xFFF59E0B.toInt())
                }
            }
        }
        field.setOnEditorActionListener { _, _, _ -> done(); true }
        dialog.window?.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE)
        dialog.setOnDismissListener { showPanel(shownPanel) }
        dialog.show()
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener { done() }
        field.requestFocus()
    }

    /** Offers to take [videos] off all lists, or everything in the folder of the first one. */
    private fun askHide(name: String, videos: List<PhoneVideo>) {
        leaveSearch()
        fun hide(entries: Set<String>) {
            if (store.pin == null) choosePin { setPrivate(store.private + entries) } else setPrivate(store.private + entries)
        }
        val path = videos[0].path
        AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert).setTitle("Keep $name private?")
            .setMessage("Pulse takes it off all its lists. To see it again, press the lock at the top and type your PIN.\n\nThe file stays where it is, so other apps still show it.")
            .setPositiveButton("Hide") { _, _ -> hide(videos.map { it.id }.toSet()) }
            .setNegativeButton("Cancel", null)
            .apply { if (path.isNotEmpty()) setNeutralButton("Hide folder ${videos[0].folder}") { _, _ -> hide(setOf(privateFolder(path))) } }
            .show()
    }

    private fun askShow(video: PhoneVideo) {
        val around = foldersAround(store.private, video.path)
        AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
            .setTitle(if (around.isEmpty()) "Show ${video.name} in the lists again?" else "Show the folder ${video.folder} in the lists again?")
            .setPositiveButton("Show") { _, _ -> setPrivate(store.private - around.toSet() - video.id) }
            .setNegativeButton("Cancel", null).show()
    }

    private fun setPrivate(entries: Set<String>) {
        store.private = entries
        val all = (videos.orEmpty() + hidden)
        hidden = all.filter { isHidden(entries, it.id, it.path) }
        // Not in the queue either, which everybody can open.
        savePosition()
        for (i in player.mediaItemCount - 1 downTo 0) if (isPrivate(player.getMediaItemAt(i))) player.removeMediaItem(i)
        if (player.mediaItemCount == 0) store.lastUri = ""
        showFile()
        // Until the phone was asked again, in the order it gives.
        videos = all.filter { !isHidden(entries, it.id, it.path) }
        shows = shows.map { TvShow(it.key, it.title, it.episodes.filter { e -> !isPrivate(e.file.id) }) }.filter { it.episodes.isNotEmpty() }
        films = films.filter { !isPrivate(it.file.id) }
        readVideos()
    }

    /** The page behind the PIN. [notes] has its top, and the grid its videos. */
    private fun fillPrivate(positions: Map<String, Long>) {
        notes.addView(row().apply {
            addView(icon(R.drawable.back, "All videos") { closePage() })
            addView(text("Private videos", 18f, INK).apply { setTypeface(typeface, Typeface.BOLD) }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = dp(4) })
            addView(chip("Change PIN", false) { choosePin { tell("The PIN is changed") } }, LinearLayout.LayoutParams(dp(112), dp(36)))
        }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(8) })
        notes.addView(text(if (hidden.isEmpty()) "Nothing here yet. Hold a video, show or film on the main screen to keep it private."
            else "Hold a video to show it in the lists again. Other apps still show these files.", 12f, MUTED),
            LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(8); marginStart = dp(12) })
        grid.columnWidth = dp(140)
        adapter.show(hidden.map { videoCard(it, it.name, it.folder, positions) { askShow(it) } }, accent)
    }

    // The side panel

    private fun togglePanel(which: Panel) = showPanel(if (shownPanel == which) null else which)

    private fun showPanel(which: Panel?) {
        shownPanel = which
        updateLine = null
        matchFrom = null
        ui.removeCallbacks(closePanel)
        panel.visibility = if (which == null) View.GONE else View.VISIBLE
        if (which != null) {
            fillPanel()
            panel.scrollTo(0, 0)
            closeLater()
        }
        showControls(true)
    }

    private fun closeLater() {
        ui.removeCallbacks(closePanel)
        // The line that the user waits for may be a while away.
        if (matchFrom == null && !(shownPanel == Panel.SETTINGS && store.connecting.isNotEmpty())) ui.postDelayed(closePanel, if (shownPanel == Panel.SETTINGS) CLOSE_SETTINGS_AFTER_MS else CLOSE_PANEL_AFTER_MS)
    }

    private fun sizePanel() {
        val screen = resources.displayMetrics.widthPixels
        panel.layoutParams = FrameLayout.LayoutParams(minOf(dp(420), screen * 92 / 100), MATCH_PARENT, Gravity.END)
    }

    private fun fillPanel() {
        panelBody.removeAllViews()
        sample = null
        when (shownPanel) {
            Panel.QUEUE -> fillQueue()
            Panel.AUDIO -> fillAudio()
            Panel.SUBTITLES -> fillSubtitles()
            Panel.SETTINGS -> fillSettings()
            null -> {}
        }
    }

    private fun fillQueue() {
        menuTitle("Queue")
        for (i in 0 until player.mediaItemCount) {
            choice(player.getMediaItemAt(i).mediaMetadata.title.toString(), i == player.currentMediaItemIndex) {
                if (i != player.currentMediaItemIndex) {
                    savePosition()
                    player.seekToDefaultPosition(i)
                }
                resumePlaying()
            }
        }
        if (player.mediaItemCount == 0) panelBody.addView(text("Nothing is open yet", 13f, MUTED), line(28, 0))
        panelBody.addView(row().apply {
            addView(chip("Add files", false) { pick(PICK_MORE) }, LinearLayout.LayoutParams(0, dp(40), 1f).apply { marginEnd = dp(6) })
            addView(chip("Web link", false) { askLink() }, LinearLayout.LayoutParams(0, dp(40), 1f))
        }, line(40, 12))
        if (player.duration > 0) {
            val from = loopFrom
            val to = loopTo
            heading("Repeat a part")
            panelBody.addView(text(if (from == null) "Go to its start, then tap Start here" else if (to == null) "Starts at ${time(from)}. Now go to its end"
                else "${time(from)} to ${time(to)}", 14f, INK))
            panelBody.addView(chip(if (from == null) "Start here" else if (to == null) "End here" else "Stop repeating", to != null) { cycleLoop() }, line(40, 8))
        }
        val found = intro
        if (player.duration > 0 && (introShow.isNotEmpty() || found != null)) {
            val from = introMarked
            heading("Intro")
            panelBody.addView(text(when {
                found != null -> "${time(found.from)} to ${time(found.to)}, " + if (introFromFile) "as the file says" else "in all episodes"
                from != null -> "Starts at ${time(from)}. Now go to its end"
                else -> "Mark it once for all episodes of this show"
            }, 14f, INK))
            if (!introFromFile) panelBody.addView(chip(if (found != null) "Forget the intro" else if (from != null) "Intro ends here" else "Intro starts here", false) { markIntro() }, line(40, 8))
        }
        heading("Playlists")
        for (list in store.playlists) panelBody.addView(row().apply {
            addView(chip("${list.name} · ${if (list.files.size == 1) "1 file" else "${list.files.size} files"}", false) { playList(list) }
                .apply { ellipsize = TextUtils.TruncateAt.END; setPadding(dp(10), 0, dp(10), 0) }, LinearLayout.LayoutParams(0, dp(40), 1f).apply { marginEnd = dp(6) })
            addView(chip("✕", false) { dropList(list) }.apply { contentDescription = "Delete ${list.name}" }, LinearLayout.LayoutParams(dp(44), dp(40)))
        }, line(40, 6))
        if (player.mediaItemCount > 0) panelBody.addView(chip("Save as playlist", false) { saveList() }, line(40, 8))
        else if (store.playlists.isEmpty()) panelBody.addView(text("Open files, then save them here as a playlist", 13f, MUTED))
    }

    private fun saveList() {
        val items = (0 until player.mediaItemCount).map { player.getMediaItemAt(it) }
        val files = items.filter { lasts(uri(it)) && !isPrivate(it) }.map { SavedFile(uri(it).toString(), it.mediaId, it.mediaMetadata.title.toString()) }
        if (files.isEmpty()) return tell("Android lets Pulse keep only files that you opened with its own folder button")
        val names = store.playlists.map { it.name.lowercase() }
        val free = generateSequence(1) { it + 1 }.map { "Playlist $it" }.first { it.lowercase() !in names }
        ask("Save as playlist", "Name", free, "Save") { typed ->
            val name = typed.trim().take(60)
            if (name.isEmpty()) return@ask "Type a name"
            val all = store.playlists.toMutableList()
            val at = all.indexOfFirst { it.name.equals(name, ignoreCase = true) }
            if (at >= 0) all[at] = Playlist(name, files) else all.add(Playlist(name, files))
            store.playlists = all
            val left = items.size - files.size
            tell((if (at >= 0) "Replaced the playlist $name" else "Saved the playlist $name") +
                if (left > 0) ", without $left that Android does not let Pulse keep" else "")
            null
        }
    }

    private fun playList(list: Playlist) {
        val open = list.files.filter { !isPrivate(it.id) }
        if (open.isEmpty()) return tell("Nothing in ${list.name} can be played from here")
        val files = open.filter { lasts(Uri.parse(it.uri)) }
        if (files.isEmpty()) return tell("Android does not let Pulse open the files in ${list.name} any more")
        open(files.map { item(Uri.parse(it.uri), it.id, it.name) }, play = true)
    }

    private fun dropList(list: Playlist) {
        ui.removeCallbacks(closePanel)
        AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert).setTitle("Delete ${list.name}?")
            .setMessage("Your files stay.").setNegativeButton("Keep", null)
            .setPositiveButton("Delete") { _, _ -> store.playlists = store.playlists.filter { it.name != list.name } }
            .setOnDismissListener { showPanel(shownPanel) }.show()
    }

    /** "English · Commentary", or "Track 2" when the file says nothing. */
    private fun trackName(format: Format, place: Int): String {
        val language = format.language?.takeIf { it != "und" }?.let { Locale.forLanguageTag(it).displayLanguage }
        return listOfNotNull(language, format.label).distinct().joinToString(" · ").ifEmpty { "Track ${place + 1}" }
    }

    private fun fillAudio() {
        menuTitle("Audio")
        heading("Audio track")
        val tracks = audioTracks()
        tracks.forEachIndexed { place, (group, i) ->
            val format = group.getTrackFormat(i)
            val channels = when (format.channelCount) { 6 -> " · 5.1"; 8 -> " · 7.1"; else -> "" }
            choice(trackName(format, place) + channels, group.isTrackSelected(i)) {
                audioChosen = place
                format.language?.takeIf { it != "und" }?.let { store.audioLanguage = it; preferAudioLanguage() }
                showAudio(group, i)
            }
        }
        if (tracks.isEmpty()) panelBody.addView(text(if (player.currentMediaItem == null) "Open a file to see its audio tracks" else "This file has no sound that plays here", 13f, MUTED), line(28, 0))
        slider("Volume boost", 100, 200, store.boost, "%") {
            store.boost = it
            renderers.sound.boost = it / 100f
        }
        val delay = renderers.sound.delayMs
        heading("Audio delay: ${if (delay > 0) "+" else ""}$delay ms")
        chips("−250" to { delayAudio(delay - 250) }, "−50" to { delayAudio(delay - 50) }, "0" to { delayAudio(0) }, "+50" to { delayAudio(delay + 50) }, "+250" to { delayAudio(delay + 250) })
        panelBody.addView(text("Use + when you hear words before the lips move", 12f, MUTED), line(24, 6))
        fillEqualizer()
    }

    private fun fillEqualizer() {
        heading("Equalizer")
        fun use(bands: List<Float>) {
            store.equalizer = bands
            renderers.sound.equalizer.bands = bands
        }
        for (some in EQ_PRESETS.chunked(3)) {
            panelBody.addView(row().apply {
                for ((name, bands) in some) addView(chip(name, store.equalizer == bands) { use(bands); fillPanel() }
                    .apply { textSize = 13f }, LinearLayout.LayoutParams(0, MATCH_PARENT, 1f).apply { marginEnd = dp(5) })
            }, line(38, if (some[0].first == EQ_PRESETS[0].first) 0 else 5))
        }
        // In halves of a decibel.
        EQ_BANDS.forEachIndexed { i, name ->
            slider(name, -EQ_MOST * 2, EQ_MOST * 2, (store.equalizer[i] * 2).roundToInt(), done = ::fillPanel, show = ::decibels) { v ->
                use(store.equalizer.mapIndexed { b, now -> if (b == i) v / 2f else now })
            }
        }
    }

    private fun decibels(halves: Int) = "${if (halves > 0) "+" else if (halves < 0) "−" else ""}${abs(halves) / 2}${if (halves % 2 != 0) ".5" else ""} dB"

    private fun delayAudio(ms: Long) {
        renderers.sound.delayMs = ms.coerceIn(-5000, 5000)
        // Starts the sound again. While paused, the player ignores a seek to the place where it is.
        player.seekTo(player.currentPosition + if (player.isPlaying) 0 else 1)
        fillPanel()
    }

    private fun fillOnline() {
        heading("Online")
        val languages = store.subtitleLanguages
        choice(if (languages.isEmpty()) "Choose your languages" else languages.joinToString(", "), false) { chooseLanguages() }
        val match = online.matches.getOrNull(online.matchAt)
        if (online.guess.title.isNotEmpty()) {
            val title = if (match == null) online.guess else online.guess.copy(title = match.name, year = match.year.take(4).toIntOrNull() ?: 0)
            panelBody.addView(text(title.toString(), 14f, INK).apply { maxLines = 1; ellipsize = TextUtils.TruncateAt.END }, line(22, 10))
        }
        for (subtitle in online.found) if (!subtitle.failed) {
            choice("${subtitle.language}${if (subtitle.fits) " · fits" else ""} · ${shortRelease(subtitle.label, match?.name.orEmpty())}", subtitle === onlineShown) { online.pick(subtitle, second = false) }
        }
        val words = online.busy.ifEmpty { online.note }
        if (words.isNotEmpty()) panelBody.addView(text(words, 13f, MUTED), line(24, 8))
        // Films of the same name.
        if (online.busy.isEmpty() && online.found.isEmpty() && online.matches.size > 1) online.matches.forEachIndexed { i, other ->
            if (i != online.matchAt) choice("${other.name} (${other.year})", false) { online.pickTitle(i) }
        }
        if (player.currentMediaItem != null && online.busy.isEmpty()) {
            panelBody.addView(row().apply {
                addView(chip(if (online.found.isEmpty()) "Find subtitles" else "Search again", false) { findOnline() }, LinearLayout.LayoutParams(0, dp(40), 1f).apply { marginEnd = dp(6) })
                addView(chip("Wrong title?", false) { askTitle() }, LinearLayout.LayoutParams(0, dp(40), 1f))
            }, line(40, 8))
        }
        choice(if (store.onlineAuto) "Search when a video opens: on" else "Search when a video opens: off", false) {
            store.onlineAuto = !store.onlineAuto
            // The open video may have no subtitles yet.
            if (store.onlineAuto && online.found.isEmpty() && online.busy.isEmpty()) online.file = ""
            fillPanel()
        }
        choice(if (store.subtitleAddons.isEmpty()) "Connect SubSource or SubDL" else "Change SubSource or SubDL", false) { showPanel(Panel.SETTINGS) }
        panelBody.addView(text("Sends only the title, and not for your own short videos", 12f, MUTED), LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(6) })
    }

    private fun chooseLanguages() {
        ui.removeCallbacks(closePanel)
        val before = store.subtitleLanguages
        val chosen = before.toMutableList()
        AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert).setTitle("Your languages, the preferred one first")
            .setMultiChoiceItems(LANGUAGES.toTypedArray(), BooleanArray(LANGUAGES.size) { LANGUAGES[it] in chosen }) { _, i, on ->
                if (on) chosen += LANGUAGES[i] else chosen -= LANGUAGES[i]
                store.subtitleLanguages = chosen
            }
            .setPositiveButton("Done", null)
            .setOnDismissListener {
                // Searches again with the new choice, unless something from the last one is in use.
                if (chosen != before && onlineShown == null) online.forget()
                showPanel(shownPanel)
            }.show()
    }

    private fun askTitle() {
        val item = player.currentMediaItem ?: return
        val old = guess(item)
        ask("Find subtitles for", "Silo S1E3", online.guess.title.ifEmpty { old.title }.ifEmpty { " " }, "Find") { typed ->
            val guess = guessTitle(typed.trim())
            if (guess.title.isEmpty()) return@ask "Type the title"
            // The episode stays when only the name was typed.
            findOnline(if (guess.episode == 0) guess.copy(season = old.season, episode = old.episode) else guess)
            null
        }
    }

    private fun fillServices() {
        heading("Online subtitles")
        val waiting = SUBTITLE_SITES.firstOrNull { it.name == store.connecting }
        panelBody.addView(row().apply {
            for (site in SUBTITLE_SITES) addView(serviceTile(site, site === waiting), LinearLayout.LayoutParams(0, dp(108), 1f).apply { marginEnd = dp(6) })
        })
        fun say(words: String) = panelBody.addView(text(words, 12f, MUTED), LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(8) })
        if (waiting == null) say("OpenSubtitles works without an account. Connect one of these to find more.") else {
            say("1. On the page in your browser, enter your free key from ${waiting.name} and choose your languages.")
            say("2. At the end, press Install there and choose Pulse. Or press Copy, and come back here.")
            panelBody.addView(row().apply {
                addView(chip("Paste link", true) { pasteAddon() }, LinearLayout.LayoutParams(0, dp(40), 1f).apply { marginEnd = dp(6) })
                addView(chip("Cancel", false) { store.connecting = ""; fillPanel(); closeLater() }, LinearLayout.LayoutParams(0, dp(40), 1f))
            }, line(40, 8))
        }
        if (waiting == null) for (site in SUBTITLE_SITES) if (store.subtitleAddons.any { siteOf(it.url) === site }) {
            choice("Disconnect ${site.name}", false) { store.subtitleAddons = store.subtitleAddons.filter { siteOf(it.url) !== site }; fillPanel() }
        }
    }

    private fun serviceTile(site: SubtitleSite, waiting: Boolean) = column().apply {
        val connected = store.subtitleAddons.any { siteOf(it.url) === site }
        gravity = Gravity.CENTER
        background = RippleDrawable(ColorStateList.valueOf(0x30FFFFFF), round(0xFF161618.toInt(), 11).apply { setStroke(dp(if (waiting) 2 else 1), if (waiting) accent else 0xFF2A2A2E.toInt()) }, null)
        contentDescription = if (connected) "${site.name}, connected" else "Connect ${site.name}"
        addView(text(site.badge, 15f, Color.WHITE).apply {
            gravity = Gravity.CENTER
            typeface = Typeface.DEFAULT_BOLD
            background = round(site.color, 10)
        }, LinearLayout.LayoutParams(dp(38), dp(38)))
        addView(text(site.name, 14f, INK).apply { gravity = Gravity.CENTER; setPadding(0, dp(6), 0, 0) })
        addView(text(if (waiting) "Waiting for the link" else if (connected) "Connected" else "Connect", 12f, if (connected && !waiting) 0xFF4ADE80.toInt() else MUTED).apply { gravity = Gravity.CENTER })
        setOnClickListener { connect(site) }
    }

    /** Opens the setup page. The link comes back through [takeAddon] or [takeCopiedAddon]. */
    private fun connect(site: SubtitleSite) {
        store.connecting = site.name
        away = true
        prepareSmall()
        try {
            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(site.setup)).addCategory(Intent.CATEGORY_BROWSABLE))
        } catch (_: ActivityNotFoundException) {
            store.connecting = ""
            tell("There is no browser to open ${site.name} with")
        }
        fillPanel()
    }

    /** The Install button of a setup page brings its link here. Any page can do that, so without a wait for it the user is asked. */
    private fun takeAddon(intent: Intent?): Boolean {
        val link = intent?.takeIf { it.action == Intent.ACTION_VIEW && it.scheme == "stremio" }?.dataString ?: return false
        val site = SUBTITLE_SITES.firstOrNull { copiedAddon(link, it) != null }
        val url = site?.let { copiedAddon(link, it) }
        if (site == null || url == null) tell("Pulse works only with SubSource and SubDL")
        else if (site.name == store.connecting) {
            showPanel(Panel.SETTINGS)
            online.addAddon(url)
        } else {
            AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert).setTitle("Use this link of ${site.name}?")
                .setMessage("Pulse will send ${site.name} the titles that you search subtitles for.")
                .setPositiveButton("Connect") { _, _ -> online.addAddon(url) }.setNegativeButton("Cancel", null).show()
        }
        return true
    }

    private fun copiedText(): String {
        val clipboard = getSystemService(ClipboardManager::class.java)
        if (clipboard.primaryClipDescription?.hasMimeType("text/*") != true) return ""
        return clipboard.primaryClip?.takeIf { it.itemCount > 0 }?.getItemAt(0)?.text?.toString().orEmpty()
    }

    /** Looks at what was copied only while the user sets up a service, and keeps only the link of that service. */
    private fun takeCopiedAddon() {
        val site = SUBTITLE_SITES.firstOrNull { it.name == store.connecting } ?: return
        val url = copiedAddon(copiedText(), site) ?: return
        if (url == triedAddon) return
        triedAddon = url
        showPanel(Panel.SETTINGS)
        online.addAddon(url)
    }

    private fun pasteAddon() {
        val site = SUBTITLE_SITES.firstOrNull { it.name == store.connecting } ?: return
        val url = copiedAddon(copiedText(), site)
        if (url != null) online.addAddon(url) else tell("Press Copy at the end of the ${site.name} page first")
    }

    /** Android hands over what was copied only to the app that is in front. */
    override fun onWindowFocusChanged(focused: Boolean) {
        super.onWindowFocusChanged(focused)
        if (focused) takeCopiedAddon()
    }

    private fun fillSubtitles() {
        matchFrom?.let { return fillMatch(it) }
        menuTitle("Subtitles")
        val groups = player.currentTracks.groups.filter { it.type == C.TRACK_TYPE_TEXT }
        val first = firstShown()
        choice("Off", first == null) {
            store.subtitles = false
            hideOnline()
            showSecond(null)
            player.trackSelectionParameters = player.trackSelectionParameters.buildUpon().setTrackTypeDisabled(C.TRACK_TYPE_TEXT, true).build()
            fillPanel()
        }
        for (group in groups) for (i in 0 until group.length) if (group.isTrackSupported(i)) {
            val format = group.getTrackFormat(i)
            val what = Subtitles(group, i, null)
            choice(trackName(format, groups.indexOf(group)), what.same(first)) {
                if (!isLoaded(format)) format.language?.let { store.subtitleLanguage = it }
                chooseFirst(what)
                fillPanel()
            }
        }
        if (groups.isEmpty() && player.currentMediaItem != null) panelBody.addView(text("This file has no subtitles of its own", 13f, MUTED), line(28, 8))
        if (player.currentMediaItem != null) panelBody.addView(chip("Load subtitle file", false) { pick(PICK_SUBTITLE) }, line(40, 8))
        fillOnline()
        if (first != null) fillTiming()
        slider("Size", 14, 60, store.subtitleSize) { store.subtitleSize = it; styleSubtitles() }
        slider("Position", 0, 85, store.subtitlePosition) { store.subtitlePosition = it; styleSubtitles() }
        if (first?.group?.let { arePictures(it.getTrackFormat(first.index)) } == true) panelBody.addView(
            text("These subtitles are pictures, so their font and colors stay as they are. They change for all other subtitles.", 13f, MUTED),
            LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(10) },
        )
        // The menu can cover the subtitles, and often there is no line to see.
        sample = SubtitleView(this).apply {
            setBackgroundColor(0xFF55555C.toInt())
            contentDescription = "Example of the subtitles"
            keepColors(this)
            setCues(listOf(Cue.Builder().setText("Example · \u0645\u062B\u0627\u0644").build()))
        }
        panelBody.addView(sample, line(SAMPLE_HEIGHT, 12))
        styleSubtitles()
        heading("Font")
        fun fonts(from: Int, to: Int) = oneOf(SUBTITLE_FONTS.subList(from, to).map { it.first }, store.subtitleFont - from) { store.subtitleFont = from + it; fillPanel() }
        fonts(PHONE_FONTS, SUBTITLE_FONTS.size)
        heading("Fonts of this phone")
        fonts(0, PHONE_FONTS)
        heading("Letters")
        oneOf(listOf("Regular", "Bold"), if (store.subtitleBold) 1 else 0) { store.subtitleBold = it == 1; styleSubtitles(); fillPanel() }
        heading("Edge")
        oneOf(SUBTITLE_EDGES.map { it.first }, store.subtitleEdge) { store.subtitleEdge = it; styleSubtitles(); fillPanel() }
        heading("Text color")
        swatches(SUBTITLE_COLORS.map { "${it.first} text" to (it.second or (0xFF shl 24)) }, store.subtitleColor) { store.subtitleColor = it; styleSubtitles() }
        heading("Background color")
        swatches(SUBTITLE_BACK_COLORS.map { "${it.first} background" to (it.second or (0xFF shl 24)) }, if (store.subtitleBackground > 0) store.subtitleBackColor else -1) {
            store.subtitleBackColor = it
            // Otherwise nothing would change on the video.
            if (store.subtitleBackground == 0) store.subtitleBackground = SUBTITLE_BACK_START
            styleSubtitles()
        }
        slider("Background strength", 0, 100, store.subtitleBackground, "%") { store.subtitleBackground = it; styleSubtitles() }
        if (first != null) fillSecond(groups)
    }

    private fun nameOf(what: Subtitles, groups: List<Tracks.Group>) =
        what.online?.let { "${it.language} · ${shortRelease(it.label, online.matches.getOrNull(online.matchAt)?.name.orEmpty())}" }
            ?: trackName(what.group!!.getTrackFormat(what.index), groups.indexOfFirst { it.mediaTrackGroup == what.group.mediaTrackGroup })

    private fun fillSecond(groups: List<Tracks.Group>) {
        val now = secondShown
        val all = secondChoices()
        if (all.isEmpty()) return
        heading("Second subtitles")
        if (!choosingSecond) {
            return panelBody.addView(chip(if (now == null) "Add another language above" else nameOf(now, groups), now != null) { choosingSecond = true; fillPanel() }
                .apply { contentDescription = "Choose second subtitles"; ellipsize = TextUtils.TruncateAt.END; setPadding(dp(10), 0, dp(10), 0) }, line(40, 0))
        }
        fun second(label: String, on: Boolean, act: () -> Unit) {
            choice(label, on) { choosingSecond = false; act(); fillPanel() }
            // The first subtitles have buttons of the same names.
            panelBody.getChildAt(panelBody.childCount - 1).contentDescription = "Second: $label"
        }
        second("None", now == null) { store.secondLanguage = ""; showSecond(null) }
        for (what in all) second(nameOf(what, groups), what.same(now)) {
            if (what.online != null) online.pick(what.online, second = true) else chooseSecond(what)
        }
    }

    private fun fillTiming() {
        fun label() = "Delay: ${String.format(Locale.ROOT, "%+.1f", timedDelay() / 1000f)} s"
        heading(label())
        val caption = panelBody.getChildAt(panelBody.childCount - 1) as TextView
        if (secondShown != null) {
            oneOf(listOf("First", "Second"), if (timingSecond) 1 else 0) { timingSecond = it == 1; fillPanel() }
            panelBody.addView(View(this), line(6, 0))
        }
        fun by(change: Long): () -> Unit = { delay(timedDelay() + change); caption.text = label() }
        chips("−0.5" to by(-500), "−0.1" to by(-100), "0" to { delay(0); caption.text = label() }, "+0.1" to by(100), "+0.5" to by(500))
        val shown = onlineShown
        val heard = online.heard
        if (heard != null) panelBody.addView(text("Listening to the film… $heard%", 13f, MUTED), line(24, 8))
        else if (shown != null && !timesSecond() && player.duration >= 600_000) panelBody.addView(chip("Match the speech", false) {
            online.listen(shown, asked = true)
            closeLater()
        }, line(40, 8))
        if (heardLines().isNotEmpty()) panelBody.addView(chip("Match a line I hear", false) {
            matchFrom = startBefore(heardLines(), player.currentPosition - timedDelay() + 1, MATCH_BEFORE + 1)
            fillPanel()
            panel.scrollTo(0, 0)
            closeLater()
        }, line(40, 8))
    }

    /** Lines around the current one. Pressing one sets the delay so that it shows now. */
    private fun fillMatch(from: Long) {
        fun stop() { matchFrom = null; fillPanel(); closeLater() }
        menuTitle(if (timesSecond()) "Match the second subtitles" else "Match a line")
        panelBody.addView(text("Tap a line at the moment you hear it", 13f, MUTED), line(24, 0))
        for (line in linesFrom(heardLines(), from, MATCH_LINES)) choice("${time(line.at)}  ${line.words}", false) {
            delay(player.currentPosition - REACTION_MS - line.at)
            stop()
        }
        panelBody.addView(row().apply {
            fun add(label: String, act: () -> Unit) = addView(chip(label, false, act), LinearLayout.LayoutParams(0, dp(40), 1f).apply { marginEnd = dp(6) })
            add("Earlier") { matchFrom = startBefore(heardLines(), from, MATCH_LINES); fillPanel() }
            add("Later") { linesFrom(heardLines(), from, MATCH_LINES + 1).getOrNull(MATCH_LINES)?.let { matchFrom = it.at; fillPanel() } }
            add("Cancel") { stop() }
        }, line(40, 8))
    }

    /** What two fingers chose for the open file, and how far they moved the picture. Null for the size in the settings. */
    private var zoom: Float? = null
    private var movedX = 0f
    private var movedY = 0f
    private var zoomedFile = ""

    private fun shape() = player.videoSize.let { if (it.width > 0 && it.height > 0) it.width * it.pixelWidthHeightRatio / it.height else 0f }

    /** 1 for the whole picture. */
    private fun pictureZoom() = when {
        // The small window has the shape of the video already.
        small -> 1f
        zoom != null -> zoom!!
        store.pictureSize == PictureSize.FILL -> fillZoom(shape(), video.width, video.height)
        else -> 1f
    }

    private fun sizePicture() {
        video.resizeMode = if (!small && zoom == null && store.pictureSize == PictureSize.STRETCH) AspectRatioFrameLayout.RESIZE_MODE_FILL
            else AspectRatioFrameLayout.RESIZE_MODE_FIT
        val now = pictureZoom()
        if (shape() > 0) {
            val (width, height) = fitSize(shape(), video.width, video.height)
            movedX = limitMove(movedX, now, width, video.width)
            movedY = limitMove(movedY, now, height, video.height)
            // At the bottom of what shows of the picture, and not in its middle.
            val down = (minOf(height * now, video.height.toFloat()) - height) / 2
            video.subtitleView?.translationY = down
            secondView.translationY = down
        }
        video.videoSurfaceView?.apply {
            scaleX = now
            scaleY = now
            translationX = if (small || zoom == null) 0f else movedX
            translationY = if (small || zoom == null) 0f else movedY
        }
        fillButton.contentDescription = if (now > 1f) "Fit to the screen" else "Fill the screen"
        if (BuildConfig.DEBUG) Log.d("PulseZoom", "$now")
    }

    /** What is between the fingers at [x] and [y] stays there. */
    private fun zoomBy(factor: Float, x: Float, y: Float, moveX: Float, moveY: Float) {
        val old = pictureZoom()
        val fill = fillZoom(shape(), video.width, video.height)
        val now = limitZoom(old * factor, fill)
        val fromX = x - moveX - video.width / 2f
        val fromY = y - moveY - video.height / 2f
        movedX = fromX + moveX - (fromX - movedX) * now / old
        movedY = fromY + moveY - (fromY - movedY) * now / old
        zoom = now
        sizePicture()
        tell(nearSize(now, fill)?.label ?: "Zoom ${(now * 10).roundToInt() / 10f}×")
    }

    private fun forgetZoom() {
        zoom = null
        movedX = 0f
        movedY = 0f
    }

    private fun choosePicture(size: PictureSize) {
        forgetZoom()
        store.pictureSize = size
        sizePicture()
        tell("Picture size: ${size.label}")
        if (shownPanel == Panel.SETTINGS) fillPanel()
    }

    /** Saves what the video shows, without subtitles and buttons, in the phone's pictures. */
    private fun savePicture() {
        val surface = video.videoSurfaceView as? SurfaceView
        val size = player.videoSize
        if (surface == null || !surface.holder.surface.isValid || size.width <= 0 || size.height <= 0) return tell("There is no picture to save")
        if (Build.VERSION.SDK_INT < 29 && checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE) != PackageManager.PERMISSION_GRANTED) {
            tell("Allow Pulse to save pictures, then try again")
            return requestPermissions(arrayOf(Manifest.permission.WRITE_EXTERNAL_STORAGE), 0)
        }
        val bitmap = Bitmap.createBitmap((size.width * size.pixelWidthHeightRatio).roundToInt(), size.height, Bitmap.Config.ARGB_8888)
        val film = player.currentMediaItem?.mediaMetadata?.title.toString().substringBeforeLast('.')
        val name = "${film.take(80)} ${time(player.currentPosition)}".replace(Regex("[\\x00-\\x1f<>:\"/\\\\|?*]"), "-")
        PixelCopy.request(surface, bitmap, { result ->
            if (result != PixelCopy.SUCCESS) tell("The picture could not be saved")
            else Thread {
                val saved = try { writePicture(bitmap, name) } catch (_: Exception) { false }
                runOnUiThread { if (!isDestroyed) tell(if (saved) "Saved in Pictures, in the folder Pulse" else "The picture could not be saved") }
            }.start()
        }, ui)
    }

    private fun writePicture(bitmap: Bitmap, name: String): Boolean {
        val about = ContentValues().apply {
            put(MediaStore.Images.Media.DISPLAY_NAME, "$name.png")
            put(MediaStore.Images.Media.MIME_TYPE, "image/png")
            if (Build.VERSION.SDK_INT >= 29) put(MediaStore.Images.Media.RELATIVE_PATH, "${Environment.DIRECTORY_PICTURES}/Pulse")
            else {
                @Suppress("DEPRECATION") val folder = File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_PICTURES), "Pulse")
                folder.mkdirs()
                @Suppress("DEPRECATION") put(MediaStore.Images.Media.DATA, File(folder, "$name ${System.currentTimeMillis()}.png").path)
            }
        }
        val uri = contentResolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, about) ?: return false
        val done = contentResolver.openOutputStream(uri)?.use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) } ?: false
        if (!done) contentResolver.delete(uri, null, null)
        return done
    }

    /**
     * Some phones have a setting for text that is easier to read, and then draw all letters in black or white. Android does
     * that only where the graphics chip draws them.
     */
    private fun keepColors(view: SubtitleView) = view.setLayerType(View.LAYER_TYPE_SOFTWARE, null)

    /** The one that was read last, because a slider asks for it at every step. */
    private var readFont: Pair<String, Typeface>? = null

    private fun subtitleFont(which: Int, bold: Boolean): Typeface {
        val name = SUBTITLE_FONTS[which].second
        val style = if (bold) Typeface.BOLD else Typeface.NORMAL
        if (which < PHONE_FONTS) return Typeface.create(name, style)
        readFont?.let { (key, font) -> if (key == "$name $style") return font }
        val font = when {
            name != "cairo" -> Typeface.createFromAsset(assets, if (bold) "fonts/$name-bold.ttf" else "fonts/$name.ttf")
            // One file with all weights, which older phones cannot choose from.
            Build.VERSION.SDK_INT >= 26 -> Typeface.Builder(assets, "fonts/$name.ttf").setFontVariationSettings("'wght' ${if (bold) 700 else 400}").build()
            else -> Typeface.create(Typeface.createFromAsset(assets, "fonts/$name.ttf"), style)
        } ?: Typeface.create("sans-serif", style)
        readFont = "$name $style" to font
        return font
    }

    private fun styleSubtitles() {
        val view = video.subtitleView ?: return
        view.setApplyEmbeddedStyles(false)
        view.setApplyEmbeddedFontSizes(false)
        fun <T> List<T>.at(i: Int) = this[i.coerceIn(indices)]
        val color = SUBTITLE_COLORS.at(store.subtitleColor).second or (0xFF shl 24)
        val back = SUBTITLE_BACK_COLORS.at(store.subtitleBackColor).second or ((store.subtitleBackground * 255 / 100) shl 24)
        // A black edge would not show on black letters.
        val edge = if (color == Color.BLACK) Color.WHITE else Color.BLACK
        val font = subtitleFont(store.subtitleFont.coerceIn(SUBTITLE_FONTS.indices), store.subtitleBold)
        val style = CaptionStyleCompat(color, back, Color.TRANSPARENT, SUBTITLE_EDGES.at(store.subtitleEdge).second, edge, font)
        val size = store.subtitleSize / 720f * 1.3f
        val place = 0.06f + store.subtitlePosition / 100f
        view.setStyle(style)
        view.setFractionalTextSize(size)
        view.setBottomPaddingFraction(place)
        secondView.setStyle(style)
        secondView.setFractionalTextSize(size * SECOND_SIZE)
        secondView.setBottomPaddingFraction(secondPlace(place, size))
        sample?.apply {
            setStyle(style)
            // Larger ones would not fit.
            setFixedTextSize(TypedValue.COMPLEX_UNIT_DIP, store.subtitleSize.coerceAtMost(SAMPLE_HEIGHT / 2).toFloat())
            setBottomPaddingFraction(0.2f)
        }
    }

    private fun fillSettings() {
        menuTitle("Settings")
        // What the user can do something about comes first.
        val waiting = Updater.state == Updater.State.READY
        if (waiting) fillUpdates()
        heading("Speed")
        val speeds = listOf(0.5f, 1f, 1.25f, 1.5f, 2f)
        val row = row()
        for (speed in speeds) row.addView(chip("${if (speed % 1 == 0f) speed.toInt() else speed}×", player.playbackParameters.speed == speed) {
            player.setPlaybackSpeed(speed)
            fillPanel()
        }, LinearLayout.LayoutParams(0, dp(38), 1f).apply { marginEnd = dp(5) })
        panelBody.addView(row)
        panelBody.addView(chip(if (store.autoNext) "Play the next episode: on" else "Play the next episode: off", false) {
            store.autoNext = !store.autoNext
            forgetNext()
            fillPanel()
        }, line(40, 8))
        heading("Picture size")
        oneOf(PictureSize.entries.map { it.label }, store.pictureSize.ordinal) { choosePicture(PictureSize.entries[it]) }
        panelBody.addView(chip("Save this picture", false) { savePicture() }, line(40, 8))
        heading("Sleep timer")
        val sleeps = listOf(0 to "Off", 15 to "15 min", 30 to "30 min", 60 to "1 hour", 1 to "At end")
        oneOf(sleeps.map { it.second }, sleeps.indexOfFirst { it.first == sleepChoice }) { sleepAfter(sleeps[it].first); fillPanel() }
        panelBody.addView(text(when (sleepChoice) {
            0 -> "Plays on until you stop it"
            1 -> "Stops when this file ends"
            else -> "Pauses in ${((sleepAt - SystemClock.elapsedRealtime()) / 60_000f).roundToInt().coerceAtLeast(1)} min"
        }, 12f, MUTED), line(24, 6))
        fillServices()
        heading("When you leave Pulse")
        oneOf(WhenLeaving.entries.map { it.label }, store.whenLeaving.ordinal) {
            store.whenLeaving = WhenLeaving.entries[it]
            prepareSmall()
            fillPanel()
        }
        heading("Color of buttons")
        swatches(ACCENTS.mapIndexed { i, color -> "Accent ${i + 1}" to color }, store.accent) { store.accent = it; paintAccent() }
        if (!waiting) fillUpdates()
    }

    private fun fillUpdates() {
        heading("Updates")
        updateLine = text(Updater.line, 14f, INK)
        panelBody.addView(updateLine)
        val ready = Updater.state == Updater.State.READY
        panelBody.addView(chip(if (ready) "Install update" else "Check for updates", ready) { useUpdate() }, line(40, 8))
        panelBody.addView(chip(if (store.autoUpdate) "Automatic updates: on" else "Automatic updates: off", false) {
            store.autoUpdate = !store.autoUpdate
            fillPanel()
        }, line(40, 8))
    }

    // Updates

    private fun useUpdate() {
        if (Updater.state != Updater.State.READY) return Updater.check(this, byUser = true)
        away = true
        if (Updater.allowed(this)) Updater.install(this) else {
            store.installing = true
            tell("Allow Pulse to install its updates")
            Updater.askPermission(this)
        }
    }

    /** Back from Android's page, where the user has allowed it. */
    private fun goOnInstalling() {
        if (Updater.state != Updater.State.READY || !inFront || !store.installing || !Updater.allowed(this)) return
        store.installing = false
        away = true
        Updater.install(this)
    }

    private var toldState = Updater.State.IDLE

    private fun showUpdate() {
        val state = Updater.state
        if (state != toldState) {
            toldState = state
            when (state) {
                Updater.State.READY -> tell("Pulse ${Updater.found} is ready. Install it in Settings")
                Updater.State.NEWEST -> if (Updater.asked) tell("You have the newest Pulse")
                Updater.State.FAILED -> if (Updater.asked) tell("Could not check for or install an update")
                else -> {}
            }
            if (shownPanel == Panel.SETTINGS) fillPanel()
            if (atHome) showLast()
            goOnInstalling()
        }
        updateLine?.text = Updater.line
    }

    // Small pieces

    private fun paintAccent() {
        val tint = ColorStateList.valueOf(accent)
        seek.progressTintList = tint
        seek.thumbTintList = tint
        playButton.background = RippleDrawable(ColorStateList.valueOf(0x40FFFFFF), round(accent, 26), null)
        fillHome()
    }

    private fun row() = LinearLayout(this).apply { gravity = Gravity.CENTER_VERTICAL }
    private fun column() = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
    private fun line(height: Int, top: Int) = LinearLayout.LayoutParams(MATCH_PARENT, dp(height)).apply { topMargin = dp(top) }
    private fun round(color: Int, radius: Int) = GradientDrawable().apply { setColor(color); cornerRadius = dp(radius).toFloat() }
    private fun shade(from: GradientDrawable.Orientation) = GradientDrawable(from, intArrayOf(0xC0000000.toInt(), 0))

    private fun text(value: String, size: Float, color: Int) = TextView(this).apply { text = value; textSize = size; setTextColor(color) }

    private fun icon(image: Int, label: String, act: () -> Unit) = ImageButton(this).apply {
        setImageResource(image)
        contentDescription = label
        background = RippleDrawable(ColorStateList.valueOf(0x40FFFFFF), null, round(Color.WHITE, 22))
        layoutParams = LinearLayout.LayoutParams(dp(44), dp(44))
        setOnClickListener { act() }
    }

    private fun chip(label: String, on: Boolean, act: () -> Unit) = text(label, 14f, INK).apply {
        gravity = Gravity.CENTER
        maxLines = 1
        val fill = round(if (on) accent else 0xFF161618.toInt(), 9)
        if (!on) fill.setStroke(dp(1), 0xFF2A2A2E.toInt())
        background = RippleDrawable(ColorStateList.valueOf(0x30FFFFFF), fill, null)
        setOnClickListener { act() }
    }

    private fun heading(label: String) = panelBody.addView(text(label, 13f, MUTED),
        LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { topMargin = dp(18); bottomMargin = dp(8) })

    /** The top of a menu. */
    private fun menuTitle(label: String) = panelBody.addView(row().apply {
        addView(text(label, 18f, INK).apply { setTypeface(typeface, Typeface.BOLD) }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
        addView(icon(R.drawable.close, "Close menu") { showPanel(null) })
    }, line(44, 0).apply { bottomMargin = dp(4) })

    private fun choice(label: String, on: Boolean, act: () -> Unit) =
        panelBody.addView(chip(label, on) { act() }.apply { ellipsize = TextUtils.TruncateAt.END; setPadding(dp(10), 0, dp(10), 0) }, line(40, 6))

    private fun oneOf(names: List<String>, chosen: Int, act: (Int) -> Unit) = panelBody.addView(row().apply {
        names.forEachIndexed { i, name ->
            addView(chip(name, i == chosen) { act(i) }.apply { textSize = 13f }, LinearLayout.LayoutParams(0, dp(38), 1f).apply { marginEnd = dp(5) })
        }
    })

    private fun swatches(colors: List<Pair<String, Int>>, chosen: Int, act: (Int) -> Unit) = panelBody.addView(row().apply {
        colors.forEachIndexed { i, (name, color) ->
            val dot = View(context).apply {
                background = GradientDrawable().apply {
                    shape = GradientDrawable.OVAL
                    setColor(color)
                    // White would not show on white, and black not on the panel.
                    if (i == chosen) setStroke(dp(3), if (color == Color.WHITE) accent else Color.WHITE) else setStroke(dp(1), 0xFF4A4A50.toInt())
                }
            }
            addView(FrameLayout(context).apply {
                addView(dot, FrameLayout.LayoutParams(dp(25), dp(25), Gravity.CENTER))
                contentDescription = name
                setOnClickListener { act(i); fillPanel() }
            }, LinearLayout.LayoutParams(0, dp(38), 1f))
        }
    })

    private fun chips(vararg all: Pair<String, () -> Unit>) = panelBody.addView(row().apply {
        for ((label, act) in all) addView(chip(label, false, act), LinearLayout.LayoutParams(0, dp(38), 1f).apply { marginEnd = dp(5) })
    })

    private fun slider(label: String, from: Int, to: Int, value: Int, unit: String = "", done: () -> Unit = {}, show: (Int) -> String = { "$it$unit" }, change: (Int) -> Unit) {
        heading("$label: ${show(value)}")
        val caption = panelBody.getChildAt(panelBody.childCount - 1) as TextView
        panelBody.addView(SeekBar(this).apply {
            max = to - from
            progress = value - from
            contentDescription = label
            progressTintList = ColorStateList.valueOf(accent)
            thumbTintList = ColorStateList.valueOf(accent)
            setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onProgressChanged(bar: SeekBar, v: Int, byUser: Boolean) {
                    if (byUser) { caption.text = "$label: ${show(v + from)}"; change(v + from) }
                }
                override fun onStartTrackingTouch(bar: SeekBar) {}
                override fun onStopTrackingTouch(bar: SeekBar) = done()
            })
        }, line(36, 0))
    }
}
