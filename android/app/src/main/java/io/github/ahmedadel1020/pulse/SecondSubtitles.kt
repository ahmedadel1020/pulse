package io.github.ahmedadel1020.pulse

import android.content.Context
import androidx.annotation.OptIn
import androidx.media3.common.C
import androidx.media3.common.Format
import androidx.media3.common.MimeTypes
import androidx.media3.common.TrackGroup
import androidx.media3.common.Tracks
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.trackselection.DefaultTrackSelector
import androidx.media3.exoplayer.trackselection.ExoTrackSelection
import androidx.media3.exoplayer.trackselection.MappingTrackSelector

/** The player gives a renderer of this kind nothing by itself. See [PulseTracks]. */
const val SECOND_SUBTITLES = C.TRACK_TYPE_CUSTOM_BASE + 1

/** Chooses tracks as the player does, and one more subtitle track for the renderer of [SECOND_SUBTITLES]. */
@OptIn(UnstableApi::class)
class PulseTracks(context: Context) : DefaultTrackSelector(context) {
    @Volatile private var second: Pair<TrackGroup, Int>? = null

    fun showSecond(group: TrackGroup?, index: Int) {
        val wanted = group?.let { it to index }
        if (wanted == second) return
        second = wanted
        invalidate()
    }

    override fun selectAllTracks(
        mappedTrackInfo: MappingTrackSelector.MappedTrackInfo, rendererFormatSupports: Array<Array<IntArray>>, rendererMixedMimeTypeAdaptationSupports: IntArray, params: DefaultTrackSelector.Parameters,
    ): Array<ExoTrackSelection.Definition?> {
        val chosen = super.selectAllTracks(mappedTrackInfo, rendererFormatSupports, rendererMixedMimeTypeAdaptationSupports, params)
        val (group, index) = second ?: return chosen
        val renderers = 0 until mappedTrackInfo.rendererCount
        val place = renderers.firstOrNull { mappedTrackInfo.getRendererType(it) == SECOND_SUBTITLES } ?: return chosen
        // Another file, or the track that shows already: the player cannot read one track twice.
        if (renderers.none { mappedTrackInfo.getTrackGroups(it).indexOf(group) >= 0 }) return chosen
        val off = C.TRACK_TYPE_TEXT in params.disabledTrackTypes
        val first = params.overrides.values.firstOrNull { it.type == C.TRACK_TYPE_TEXT && it.trackIndices.isNotEmpty() && renderers.any { r -> mappedTrackInfo.getTrackGroups(r).indexOf(it.mediaTrackGroup) >= 0 } }
        val taken = if (off) false else if (first != null) first.mediaTrackGroup == group
            else renderers.any { mappedTrackInfo.getRendererType(it) == C.TRACK_TYPE_TEXT && chosen[it]?.group == group }
        if (!taken) chosen[place] = ExoTrackSelection.Definition(group, index)
        return chosen
    }
}

/** What shows as subtitles: a track of the file, or something found online. */
class Subtitles(val group: Tracks.Group?, val index: Int, val online: OnlineSubtitle?) {
    fun same(other: Subtitles?) = other != null && if (online != null) online === other.online
        else other.online == null && group?.mediaTrackGroup == other.group?.mediaTrackGroup && index == other.index

    /** To find the like in other files. */
    val language get() = online?.language ?: group?.getTrackFormat(index)?.let(::languageOf).orEmpty()
}

fun languageOf(format: Format) = knownLanguage(format.language) ?: format.language ?: format.label.orEmpty()

/** Pictures have a place of their own, where they could cover the first subtitles. */
@OptIn(UnstableApi::class)
fun canBeSecond(format: Format) = format.sampleMimeType == MimeTypes.APPLICATION_MEDIA3_CUES && !arePictures(format)

/** Such subtitles have no letters that could get another font or color. */
@OptIn(UnstableApi::class)
fun arePictures(format: Format) = format.codecs in setOf(MimeTypes.APPLICATION_PGS, MimeTypes.APPLICATION_VOBSUB, MimeTypes.APPLICATION_DVBSUBS)

const val SECOND_SIZE = 0.85f

/**
 * How far from the bottom the second subtitles are, as a part of the height. They are above two lines of the first, whose
 * letters are [size] high and end at [first]; or below when there is no room above.
 */
fun secondPlace(first: Float, size: Float): Float {
    val line = size * 1.2f
    val above = first + line * 2 + 0.02f
    val own = line * 2 * SECOND_SIZE
    return if (above + own <= 1f) above else maxOf(first - own - 0.02f, 0f)
}

/** A line to press at the moment it is heard. [at] is its time in the file, in milliseconds. */
data class HeardLine(val at: Long, val words: String)

/** How many of them the panel shows, and how many of those are before the current one at first. */
const val MATCH_LINES = 8
const val MATCH_BEFORE = 3
/** How long it takes to press after hearing a line start. */
const val REACTION_MS = 200L

/** The first [count] lines that start at [from] or later, without repeats. */
fun linesFrom(all: List<HeardLine>, from: Long, count: Int): List<HeardLine> {
    val out = ArrayList<HeardLine>()
    for (line in all.sortedBy { it.at }) {
        if (out.size == count) break
        if (line.at >= from && line.words != out.lastOrNull()?.words) out += line
    }
    return out
}

/** When the line starts that comes [count] lines before [at], or 0 when there are fewer. */
fun startBefore(all: List<HeardLine>, at: Long, count: Int): Long {
    val starts = all.map { it.at }.filter { it < at }.sorted()
    return if (starts.size < count) 0 else starts[starts.size - count]
}
