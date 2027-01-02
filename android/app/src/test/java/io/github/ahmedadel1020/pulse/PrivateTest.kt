package io.github.ahmedadel1020.pulse

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class PrivateTest {
    @Test fun aPrivateFolderCoversWhatIsInIt() {
        val private = setOf("a.mp4|12", privateFolder("Movies/Ours"))
        assertTrue(isHidden(private, "a.mp4|12", "DCIM"))
        assertTrue(isHidden(private, "b.mp4|1", "Movies/Ours"))
        assertTrue(isHidden(private, "b.mp4|1", "Movies/Ours/2020"))
        assertFalse(isHidden(private, "b.mp4|1", "Movies/Ours too"))
        assertFalse(isHidden(private, "a.mp4|13", "Movies"))
        assertEquals(listOf(privateFolder("Movies/Ours")), foldersAround(private, "Movies/Ours/2020"))
    }

    @Test fun onlyTheSamePinOpens() {
        val lock = PinLock.of("1234")
        assertTrue(lock.opens("1234"))
        assertFalse(lock.opens("1235"))
        assertFalse("1234" in lock.hash)
        assertNotEquals(lock.hash, PinLock.of("1234").hash)
        assertTrue(isGoodPin("12345678"))
        for (bad in listOf("123", "123456789", "12a4", "")) assertFalse(isGoodPin(bad))
    }
}
