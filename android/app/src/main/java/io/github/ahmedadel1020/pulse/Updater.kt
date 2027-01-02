package io.github.ahmedadel1020.pulse

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings
import android.util.Log
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.SocketException
import java.net.SocketTimeoutException
import java.net.URL
import java.net.UnknownHostException
import java.security.MessageDigest
import kotlin.concurrent.thread

/** Looks for a newer Pulse on GitHub, downloads and checks it, and hands it to Android to install. */
object Updater {
    enum class State { IDLE, CHECKING, NEWEST, DOWNLOADING, READY, INSTALLING, FAILED }

    var state = State.IDLE
        private set
    var found = ""
        private set
    var percent = 0
        private set
    /** The user asked for the check, so its result is told even when there is nothing new. */
    var asked = false
        private set
    var onChange: (() -> Unit)? = null
    /** The screen that may show Android's question, while Pulse is in front. */
    var front: MainActivity? = null

    private var apk: File? = null
    private var checkedAt = 0L
    /** The last check failed without a connection, which often comes a moment after the phone wakes up. */
    private var offline = false
    private var retries = 0
    private val main = Handler(Looper.getMainLooper())

    val line get() = when (state) {
        State.IDLE -> "Pulse ${BuildConfig.VERSION_NAME}"
        State.CHECKING -> "Checking for updates…"
        State.NEWEST -> "Pulse ${BuildConfig.VERSION_NAME} is the newest version"
        State.DOWNLOADING -> "Downloading Pulse $found: $percent%"
        State.READY -> "Pulse $found is ready to install"
        State.INSTALLING -> "Installing Pulse $found…"
        State.FAILED -> "Could not check for or install an update"
    }

    /** Whether to look again by itself: now and then while Pulse stays open, and sooner after a failure. */
    fun due() = when (state) {
        State.IDLE -> true
        State.NEWEST -> SystemClock.elapsedRealtime() - checkedAt > 12 * 3600_000L
        State.FAILED -> SystemClock.elapsedRealtime() - checkedAt > if (offline) 5_000L else 30 * 60_000L
        else -> false
    }

    fun check(context: Context, byUser: Boolean) {
        asked = byUser
        checkedAt = SystemClock.elapsedRealtime()
        if (state == State.CHECKING || state == State.DOWNLOADING || state == State.READY || state == State.INSTALLING) return
        set(State.CHECKING)
        val folder = File(context.cacheDir, "updates")
        thread {
            var lost = false
            val end = try { fetch(folder) } catch (e: Exception) {
                if (BuildConfig.DEBUG) Log.d("PulseUpdate", "$e")
                lost = e is SocketException || e is SocketTimeoutException || e is UnknownHostException
                State.FAILED
            }
            main.post {
                offline = lost
                set(end)
                if (lost) tryAgain() else retries = 0
            }
        }
    }

    /** A few times while Pulse stays in front. After that, it looks again when the user comes back to it. */
    private fun tryAgain() {
        val wait = longArrayOf(10_000, 30_000, 120_000).getOrNull(retries++) ?: return
        main.postDelayed({
            val screen = front
            if (screen != null && state == State.FAILED && Store(screen).autoUpdate) check(screen, byUser = false)
        }, wait)
    }

    private fun set(next: State) {
        state = next
        onChange?.invoke()
    }

    private fun fetch(folder: File): State {
        val latest = open("${BuildConfig.RELEASES}/latest", follow = false).run {
            // This says when there is no connection. Asking for the header first would only say that there is none.
            responseCode
            val to = getHeaderField("Location").orEmpty()
            disconnect()
            Regex(Regex.escape("${BuildConfig.RELEASES}/tag/v") + """(\d{1,3}\.\d{1,3}\.\d{1,3})""").matchEntire(to)?.groupValues?.get(1)
        } ?: throw IOException("No release")
        if (number(latest) <= number(BuildConfig.VERSION_NAME)) {
            folder.deleteRecursively()
            return State.NEWEST
        }
        val name = "pulse-v$latest-android.apk"
        val release = "${BuildConfig.RELEASES}/download/v$latest"
        val want = read("$release/SHA256SUMS.txt").lines().firstOrNull { it.endsWith("  $name") }?.substringBefore(' ')
            ?: throw IOException("No Android file")
        folder.listFiles()?.forEach { if (it.name != name) it.delete() }
        folder.mkdirs()
        val file = File(folder, name)
        main.post { found = latest; percent = 0; set(State.DOWNLOADING) }
        if (!file.exists() || sha256(file) != want) {
            download("$release/$name", file)
            if (sha256(file) != want) { file.delete(); throw IOException("Wrong checksum") }
        }
        apk = file
        return State.READY
    }

    private fun number(version: String) = version.split(".").fold(0) { n, part -> n * 1000 + part.toInt() }

    private fun open(url: String, follow: Boolean) = (URL(url).openConnection() as HttpURLConnection).apply {
        connectTimeout = 15000
        readTimeout = 30000
        instanceFollowRedirects = follow
    }

    private fun read(url: String): String = open(url, true).run {
        if (responseCode != 200) throw IOException("$responseCode")
        inputStream.use { it.readBytes().decodeToString() }
    }

    private fun download(url: String, to: File) = open(url, true).run {
        if (responseCode != 200) throw IOException("$responseCode")
        val total = contentLength
        inputStream.use { from -> to.outputStream().use { out ->
            val buffer = ByteArray(1 shl 16)
            var sum = 0L
            while (true) {
                val n = from.read(buffer)
                if (n < 0) break
                out.write(buffer, 0, n)
                sum += n
                val now = if (total > 0) (sum * 100 / total).toInt() else 0
                if (now != percent) main.post { percent = now; onChange?.invoke() }
            }
        } }
    }

    private fun sha256(file: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { from ->
            val buffer = ByteArray(1 shl 16)
            while (true) { val n = from.read(buffer); if (n < 0) break; digest.update(buffer, 0, n) }
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }

    fun allowed(context: Context) = Build.VERSION.SDK_INT < 26 || context.packageManager.canRequestPackageInstalls()

    /** Android's page where the user lets Pulse install its updates. */
    fun askPermission(context: Context) {
        if (Build.VERSION.SDK_INT >= 26) context.startActivity(
            Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}")))
    }

    /** Android only accepts the file when it is signed with the same key as this Pulse. */
    fun install(context: Context) {
        val file = apk ?: return
        if (state != State.READY || !allowed(context)) return
        set(State.INSTALLING)
        val app = context.applicationContext
        thread {
            try {
                val installer = app.packageManager.packageInstaller
                val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
                params.setAppPackageName(app.packageName)
                if (Build.VERSION.SDK_INT >= 31) params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
                val id = installer.createSession(params)
                installer.openSession(id).use { session ->
                    session.openWrite("pulse", 0, file.length()).use { out ->
                        file.inputStream().use { it.copyTo(out) }
                        session.fsync(out)
                    }
                    val flags = PendingIntent.FLAG_UPDATE_CURRENT or if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0
                    session.commit(PendingIntent.getBroadcast(app, id, Intent(app, InstallResult::class.java), flags).intentSender)
                }
            } catch (_: Exception) {
                main.post { set(State.FAILED) }
            }
        }
    }

    internal fun installed(status: Int, question: Intent?, session: Int, context: Context) {
        val screen = front
        when {
            status == PackageInstaller.STATUS_SUCCESS -> set(State.NEWEST)
            status == PackageInstaller.STATUS_PENDING_USER_ACTION && question != null && screen != null -> {
                set(State.READY)
                screen.startActivity(question)
            }
            // Nobody is there to answer, so the user gets the button next time.
            status == PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                try { context.packageManager.packageInstaller.abandonSession(session) } catch (_: Exception) {}
                set(State.READY)
            }
            status == PackageInstaller.STATUS_FAILURE_ABORTED -> set(State.READY)
            else -> set(State.FAILED)
        }
    }
}

class InstallResult : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        @Suppress("DEPRECATION") val question = intent.getParcelableExtra<Intent>(Intent.EXTRA_INTENT)
        Updater.installed(
            intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE), question,
            intent.getIntExtra(PackageInstaller.EXTRA_SESSION_ID, 0), context)
    }
}
