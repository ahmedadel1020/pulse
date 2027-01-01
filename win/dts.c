// Decodes DTS sound, which Windows cannot, with the dcadec library in vendor/dcadec.
#include "kineto_internal.h"
#include "../vendor/dcadec/dca_context.h"
#include <math.h>

// Larger than any packet: a core frame has at most 16 KB, and an extension 1 MB.
#define DTS_PACKET_MAX (1100 * 1024)
#define DTS_SPEAKERS 11

// One plays, and the other listens for speech somewhere else in the film.
typedef struct {
    struct dcadec_context *decoder;
    // Only the core, which nearly every stream has. The extensions add what two speakers cannot tell apart.
    int core_only;
    uint32_t packet[(DTS_PACKET_MAX + DCADEC_BUFFER_PADDING) / 4 + 1];
} DtsDecoder;

static DtsDecoder decoders[2];

// How loud each speaker is in the left and the right one, by its bit in a channel mask. The bass speaker is
// left out, as for Dolby.
static const float k_dts_left[DTS_SPEAKERS] = { 1, 0, 0.7071f, 0, 0.7071f, 0, 0.9239f, 0.3827f, 0.5f, 0.7071f, 0 };
static const float k_dts_right[DTS_SPEAKERS] = { 0, 1, 0.7071f, 0, 0, 0.7071f, 0.3827f, 0.9239f, 0.5f, 0, 0.7071f };

static int16_t to_16_bit(float v) {
    return (int16_t)(v >= 32767.0f ? 32767 : v <= -32768.0f ? -32768 : lrintf(v));
}

// Decodes one packet to 16-bit stereo and returns its number of bytes, or -1 when it cannot. `fresh` is for a
// packet that does not follow the last one.
int32_t kineto_dts_decode(const uint8_t *data, size_t len, int32_t fresh, int32_t which, uint8_t *out, size_t cap, uint32_t *out_rate) {
    DtsDecoder *dts = &decoders[which ? 1 : 0];
    if (!data || len < 4 || len > DTS_PACKET_MAX || !out || !out_rate) return -1;
    int core_only = data[0] == 0x7F && data[1] == 0xFE && data[2] == 0x80 && data[3] == 0x01;
    if (dts->decoder && dts->core_only != core_only) {
        dcadec_context_destroy(dts->decoder);
        dts->decoder = NULL;
    }
    if (!dts->decoder) {
        dts->decoder = dcadec_context_create(core_only ? DCADEC_FLAG_CORE_ONLY : 0);
        dts->core_only = core_only;
        if (!dts->decoder) return -1;
    } else if (fresh) {
        dcadec_context_clear(dts->decoder);
    }
    memcpy(dts->packet, data, len);
    memset((uint8_t *)dts->packet + len, 0, DCADEC_BUFFER_PADDING);
    int **planes = NULL;
    int frames = 0, mask = 0, rate = 0, bits = 0, profile = 0;
    if (dcadec_context_parse(dts->decoder, (uint8_t *)dts->packet, len) < 0) return -1;
    if (dcadec_context_filter(dts->decoder, &planes, &frames, &mask, &rate, &bits, &profile) < 0) return -1;
    if (!planes || frames <= 0 || rate <= 0 || bits < 8 || bits > 32 || (size_t)frames > cap / 4) return -1;

    const int *from[32];
    float left[32], right[32], left_sum = 0, right_sum = 0;
    int used = 0, plane = 0;
    for (int bit = 0; bit < 32; bit++) {
        if (!((uint32_t)mask >> bit & 1)) continue;
        const int *samples = planes[plane++];
        if (bit >= DTS_SPEAKERS || (k_dts_left[bit] == 0 && k_dts_right[bit] == 0)) continue;
        from[used] = samples;
        left[used] = k_dts_left[bit];
        right[used] = k_dts_right[bit];
        left_sum += left[used];
        right_sum += right[used++];
    }
    if (used == 0) return -1;
    // All speakers at full volume still fit.
    float most = left_sum > right_sum ? left_sum : right_sum;
    if (most < 1) most = 1;
    float scale = 32768.0f / (float)(1u << (bits - 1)) / most;
    int16_t *to = (int16_t *)(void *)out;
    for (int i = 0; i < frames; i++) {
        float l = 0, r = 0;
        for (int k = 0; k < used; k++) {
            l += (float)from[k][i] * left[k];
            r += (float)from[k][i] * right[k];
        }
        to[i * 2] = to_16_bit(l * scale);
        to[i * 2 + 1] = to_16_bit(r * scale);
    }
    *out_rate = (uint32_t)rate;
    return frames * 4;
}
