package io.github.ahmedadel1020.pulse

import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import androidx.annotation.OptIn
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.session.MediaSession
import androidx.media3.session.MediaSessionService

/**
 * Keeps Android from stopping the sound while another app is in front, and shows the playing file in the
 * notifications, on the lock screen, and to headset buttons. The player itself belongs to [MainActivity].
 */
@OptIn(UnstableApi::class)
class PulseService : MediaSessionService() {
    override fun onCreate() {
        super.onCreate()
        val player = player ?: return stopSelf()
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        session = MediaSession.Builder(this, player).setSessionActivity(open).build().also { addSession(it) }
    }

    override fun onGetSession(controller: MediaSession.ControllerInfo) = session

    /** Pulse was swiped away from the recent apps. */
    override fun onTaskRemoved(rootIntent: Intent?) {
        player?.pause()
        stopSelf()
    }

    override fun onDestroy() {
        endSession()
        super.onDestroy()
    }

    companion object {
        private var player: Player? = null
        private var session: MediaSession? = null

        /** Call when something starts to play while Pulse is in front. */
        fun start(context: Context, player: Player) {
            this.player = player
            if (session == null) try {
                context.startService(Intent(context, PulseService::class.java))
            } catch (_: IllegalStateException) {
                // Android does not allow it from behind another app. Playing goes on without it.
            }
        }

        /** Call before the player is released. */
        fun stop(context: Context) {
            endSession()
            player = null
            context.stopService(Intent(context, PulseService::class.java))
        }

        private fun endSession() {
            session?.release()
            session = null
        }
    }
}
