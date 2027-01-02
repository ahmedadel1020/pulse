package io.github.ahmedadel1020.pulse

import java.security.SecureRandom
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.PBEKeySpec

/** What stands for a private video wherever others may see it, such as in the notification and on the lock screen. */
const val PRIVATE_TITLE = "Private video"
/** After this many wrong PINs, the next one has to wait. */
const val MAX_PIN_MISSES = 5
const val PIN_WAIT_MS = 30_000L
private const val FOLDER = "folder:"
private const val ROUNDS = 100_000

/** What is saved of the PIN, in hexadecimal digits. */
class PinLock(val salt: String, val hash: String) {
    /** Slow on purpose, so that trying all PINs takes long. Not for the main thread. */
    fun opens(pin: String) = pinHash(pin, salt) == hash

    companion object {
        fun of(pin: String): PinLock {
            val salt = hex(ByteArray(16).also { SecureRandom().nextBytes(it) })
            return PinLock(salt, pinHash(pin, salt))
        }
    }
}

// The newer SHA-256 is missing before Android 8.
private fun pinHash(pin: String, salt: String) =
    hex(SecretKeyFactory.getInstance("PBKDF2WithHmacSHA1").generateSecret(PBEKeySpec(pin.toCharArray(), salt.toByteArray(), ROUNDS, 256)).encoded)

private fun hex(bytes: ByteArray) = bytes.joinToString("") { "%02x".format(it) }

fun isGoodPin(pin: String) = pin.length in 4..8 && pin.all { it in '0'..'9' }

fun privateFolder(path: String) = FOLDER + path

/** The private folders that hold a video from the folder [path]. */
fun foldersAround(private: Set<String>, path: String) =
    private.filter { it.startsWith(FOLDER) }.filter { entry -> entry.removePrefix(FOLDER).let { path == it || path.startsWith("$it/") } }

/** [private] has the ids of videos, and folders from [privateFolder]. */
fun isHidden(private: Set<String>, id: String, path: String) = id in private || foldersAround(private, path).isNotEmpty()
