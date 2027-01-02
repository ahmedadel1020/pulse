package io.github.ahmedadel1020.pulse

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ZoomTest {
    @Test fun fillingLeavesNoBars() {
        val wide = 16f / 9
        assertEquals(1f, fillZoom(wide, 1920, 1080), 0.001f)
        val fill = fillZoom(wide, 1080, 2400)
        val (width, height) = fitSize(wide, 1080, 2400)
        assertEquals(1080f, width, 0.01f)
        assertEquals(2400f, height * fill, 0.1f)
        val (narrow, full) = fitSize(4f / 3, 2400, 1080)
        assertEquals(1440f, narrow, 0.1f)
        assertEquals(1080f, full, 0.1f)
        assertEquals(1f, fillZoom(0f, 1080, 2400), 0f)
    }

    @Test fun fingersFindFitAndFill() {
        assertEquals(PictureSize.FIT, nearSize(1.03f, 1.25f))
        assertEquals(PictureSize.FILL, nearSize(1.2f, 1.25f))
        assertNull(nearSize(1.5f, 1.25f))
        assertEquals(PictureSize.FIT, nearSize(2f, 3.9f, pinched = 0.5f))
        assertNull(nearSize(2f, 3.9f, pinched = 0.8f))
        // A picture with the shape of the screen has nothing to fill.
        assertNull(nearSize(1.07f, 1f))
        assertEquals(1f, limitZoom(0.5f, 1.2f), 0f)
        assertEquals(4f, limitZoom(9f, 1.2f), 0f)
        assertEquals(5f, limitZoom(9f, 5f), 0f)
    }

    @Test fun thePictureStaysOnTheScreen() {
        assertEquals(0f, limitMove(300f, 1f, 1080f, 1080), 0f)
        assertEquals(540f, limitMove(900f, 2f, 1080f, 1080), 0f)
        assertEquals(-540f, limitMove(-900f, 2f, 1080f, 1080), 0f)
        assertEquals(0f, limitMove(50f, 1.5f, 600f, 2400), 0f)
    }
}
