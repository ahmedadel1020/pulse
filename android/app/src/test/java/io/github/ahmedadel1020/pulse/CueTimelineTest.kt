package io.github.ahmedadel1020.pulse

import org.junit.Assert.assertEquals
import org.junit.Test

class CueTimelineTest {
    private val timeline = CueTimeline<String>()

    @Test fun linesComeAndGoInBothDirections() {
        timeline.add(listOf("one"), 1000, 3000, alone = false)
        timeline.add(listOf("two"), 4000, 5000, alone = false)
        for ((time, shown) in listOf(999 to "", 1000 to "one", 2999 to "one", 3000 to "", 4500 to "two", 5000 to "", 1500 to "one")) {
            assertEquals("at $time", shown, timeline.at(time.toLong()).joinToString())
        }
    }

    @Test fun linesOverlapInOrder() {
        timeline.add(listOf("late"), 2000, 4000, alone = false)
        timeline.add(listOf("early"), 1000, 3000, alone = false)
        assertEquals(listOf("early", "late"), timeline.at(2500))
        assertEquals(listOf("late"), timeline.at(3500))
    }

    @Test fun someStayUntilTheNext() {
        timeline.add(listOf("one"), 1000, null, alone = true)
        assertEquals(listOf("one"), timeline.at(9000))
        timeline.add(emptyList(), 2000, null, alone = true)
        timeline.add(listOf("three"), 3000, null, alone = true)
        assertEquals(listOf("one"), timeline.at(1999))
        assertEquals(emptyList<String>(), timeline.at(2500))
        assertEquals(listOf("three"), timeline.at(9000))
    }

    @Test fun oldLinesAreForgotten() {
        timeline.add(listOf("one"), 1000, 3000, alone = false)
        timeline.add(listOf("two"), 4000, 5000, alone = false)
        timeline.forgetBefore(3000)
        assertEquals(listOf("one"), timeline.at(2000))
        timeline.forgetBefore(4500)
        assertEquals(emptyList<String>(), timeline.at(2000))
        assertEquals(listOf("two"), timeline.at(4500))
    }
}
