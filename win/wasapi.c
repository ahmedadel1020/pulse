// WASAPI PCM output for the pure-Blood FLAC and AC-3 decoders.
#include "kineto_internal.h"

#define COUNT_OF(a) (sizeof(a) / sizeof((a)[0]))

static const CLSID CLSID_MMDeviceEnum = {0xbcde0395, 0xe52f, 0x467c, {0x8e, 0x3d, 0xc4, 0x57, 0x92, 0x91, 0x69, 0x2e}};
static const IID IID_IMMDeviceEnum = {0xa95664d2, 0x9614, 0x4f35, {0xa7, 0x46, 0xde, 0x8d, 0xb6, 0x36, 0x17, 0xe6}};
static const IID IID_IAudioClient_ = {0x1cb9ad4c, 0xdbfa, 0x4c32, {0xb1, 0x78, 0xc2, 0xf5, 0x68, 0xa7, 0x03, 0xb2}};
static const IID IID_IAudioRenderClient_ = {0xf294acfc, 0x3146, 0x4483, {0xa7, 0xbf, 0xad, 0xdc, 0xa7, 0xc2, 0x60, 0xe2}};
static const IID IID_ISimpleAudioVolume_ = {0x87ce5498, 0x68d6, 0x44e5, {0x92, 0x15, 0x6d, 0xa4, 0x7e, 0xf8, 0x83, 0xd8}};

// Sends the current volume and mute to the open stream, if there is one.
void kw_apply_wasapi_volume(void) {
    if (!kw_ctx.wasapi_volume) return;
    ISimpleAudioVolume_SetMasterVolume(kw_ctx.wasapi_volume, kw_effective_volume(), NULL);
    ISimpleAudioVolume_SetMute(kw_ctx.wasapi_volume, kw_ctx.muted ? TRUE : FALSE, NULL);
}

void kineto_wasapi_close(void) {
    if (kw_ctx.audio_client) {
        IAudioClient_Stop(kw_ctx.audio_client);
    }
    if (kw_ctx.wasapi_volume) { ISimpleAudioVolume_Release(kw_ctx.wasapi_volume); kw_ctx.wasapi_volume = NULL; }
    if (kw_ctx.render_client) { IAudioRenderClient_Release(kw_ctx.render_client); kw_ctx.render_client = NULL; }
    if (kw_ctx.audio_client) { IAudioClient_Release(kw_ctx.audio_client); kw_ctx.audio_client = NULL; }
    if (kw_ctx.mm_device) { IMMDevice_Release(kw_ctx.mm_device); kw_ctx.mm_device = NULL; }
    if (kw_ctx.mm_enum) { IMMDeviceEnumerator_Release(kw_ctx.mm_enum); kw_ctx.mm_enum = NULL; }
    kw_ctx.wasapi_buf_frames = 0;
    kw_ctx.wasapi_frame_bytes = 0;
}

int32_t kineto_wasapi_open(uint32_t sample_rate, uint32_t channels, uint32_t bits_per_sample) {
    kw_ensure_init();
    kineto_wasapi_close();
    if (sample_rate == 0 || channels == 0 || bits_per_sample == 0) return -1;

    HRESULT hr = CoCreateInstance(
        &CLSID_MMDeviceEnum, NULL, CLSCTX_ALL, &IID_IMMDeviceEnum, (void **)&kw_ctx.mm_enum
    );
    if (FAILED(hr)) return -2;

    hr = IMMDeviceEnumerator_GetDefaultAudioEndpoint(kw_ctx.mm_enum, eRender, eConsole, &kw_ctx.mm_device);
    if (FAILED(hr)) { kineto_wasapi_close(); return -3; }

    hr = IMMDevice_Activate(kw_ctx.mm_device, &IID_IAudioClient_, CLSCTX_ALL, NULL, (void **)&kw_ctx.audio_client);
    if (FAILED(hr)) { kineto_wasapi_close(); return -4; }

    WAVEFORMATEX wfx = {0};
    wfx.wFormatTag = WAVE_FORMAT_PCM;
    wfx.nChannels = (WORD)channels;
    wfx.nSamplesPerSec = sample_rate;
    wfx.wBitsPerSample = (WORD)bits_per_sample;
    wfx.nBlockAlign = (WORD)(channels * ((bits_per_sample + 7) / 8));
    wfx.nAvgBytesPerSec = sample_rate * wfx.nBlockAlign;
    wfx.cbSize = 0;

    DWORD stream_flags = AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM | AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY;
    REFERENCE_TIME hns_buffer = 2000000; // 200ms
    hr = IAudioClient_Initialize(kw_ctx.audio_client, AUDCLNT_SHAREMODE_SHARED, stream_flags, hns_buffer, 0, &wfx, NULL);
    if (FAILED(hr)) { kineto_wasapi_close(); return -5; }

    hr = IAudioClient_GetBufferSize(kw_ctx.audio_client, &kw_ctx.wasapi_buf_frames);
    if (FAILED(hr)) { kineto_wasapi_close(); return -6; }

    hr = IAudioClient_GetService(kw_ctx.audio_client, &IID_IAudioRenderClient_, (void **)&kw_ctx.render_client);
    if (FAILED(hr)) { kineto_wasapi_close(); return -7; }

    // Without this service the stream still plays, at the volume Windows last used for the app.
    IAudioClient_GetService(kw_ctx.audio_client, &IID_ISimpleAudioVolume_, (void **)&kw_ctx.wasapi_volume);
    kw_apply_wasapi_volume();

    kw_ctx.wasapi_frame_bytes = wfx.nBlockAlign;
    kw_ctx.wasapi_rate = sample_rate;
    kw_ctx.wasapi_bits = bits_per_sample;
    kw_eq_start(&kw_ctx.wasapi_eq, (int)sample_rate, (int)channels);
    hr = IAudioClient_Start(kw_ctx.audio_client);
    if (FAILED(hr)) { kineto_wasapi_close(); return -8; }
    return 0;
}

// Copies `frames` frames to the stream through the equalizer.
static void copy_equalized(BYTE *dst, const uint8_t *src, size_t frames) {
    float mixed[1024];
    size_t bytes = kw_ctx.wasapi_bits / 8, channels = (size_t)kw_ctx.wasapi_eq.channels;
    size_t step = COUNT_OF(mixed) / channels;
    float scale = bytes == 2 ? 32768.0f : 8388608.0f;
    while (frames > 0) {
        size_t n = frames < step ? frames : step;
        for (size_t i = 0; i < n * channels; i++, src += bytes) {
            int32_t v = bytes == 2 ? (int16_t)(src[0] | src[1] << 8) : (int32_t)((uint32_t)src[0] << 8 | (uint32_t)src[1] << 16 | (uint32_t)src[2] << 24) >> 8;
            mixed[i] = (float)v / scale;
        }
        kw_eq_process(&kw_ctx.wasapi_eq, mixed, n);
        for (size_t i = 0; i < n * channels; i++, dst += bytes) {
            float x = mixed[i] * scale;
            int32_t v = (int32_t)(x < 0 ? x - 0.5f : x + 0.5f);
            if (v > (int32_t)scale - 1) v = (int32_t)scale - 1;
            if (v < -(int32_t)scale) v = -(int32_t)scale;
            dst[0] = (BYTE)v;
            dst[1] = (BYTE)(v >> 8);
            if (bytes == 3) dst[2] = (BYTE)(v >> 16);
        }
        frames -= n;
    }
}

// Frames that can be queued now without waiting, or -1 when no stream is usable.
int32_t kineto_wasapi_free_frames(void) {
    UINT32 padding = 0;
    if (!kw_ctx.audio_client || FAILED(IAudioClient_GetCurrentPadding(kw_ctx.audio_client, &padding))) return -1;
    return kw_ctx.wasapi_buf_frames > padding ? (int32_t)(kw_ctx.wasapi_buf_frames - padding) : 0;
}

// Milliseconds of sound queued but not yet played.
int32_t kineto_wasapi_queued_ms(void) {
    UINT32 padding = 0;
    if (!kw_ctx.audio_client || kw_ctx.wasapi_rate == 0) return 0;
    if (FAILED(IAudioClient_GetCurrentPadding(kw_ctx.audio_client, &padding))) return 0;
    return (int32_t)((uint64_t)padding * 1000 / kw_ctx.wasapi_rate);
}

// Queues all of `pcm_ptr`, waiting for playback to make room when the buffer is full.
int32_t kineto_wasapi_write(const uint8_t *pcm_ptr, size_t pcm_len) {
    if (!kw_ctx.audio_client || !kw_ctx.render_client || kw_ctx.wasapi_frame_bytes == 0) return -1;
    if (!pcm_ptr || pcm_len == 0) return 0;

    size_t frame_bytes = kw_ctx.wasapi_frame_bytes;
    size_t total_frames = pcm_len / frame_bytes;
    size_t written = 0;
    int equalize = (kw_ctx.wasapi_bits == 16 || kw_ctx.wasapi_bits == 24) && kw_ctx.wasapi_eq.channels <= KINETO_EQ_CHANNELS;
    while (written < total_frames) {
        UINT32 padding = 0;
        if (FAILED(IAudioClient_GetCurrentPadding(kw_ctx.audio_client, &padding))) return -2;
        UINT32 avail = kw_ctx.wasapi_buf_frames > padding ? kw_ctx.wasapi_buf_frames - padding : 0;
        if (avail == 0) {
            Sleep(5);
            continue;
        }
        size_t remain = total_frames - written;
        UINT32 chunk = (UINT32)(remain < avail ? remain : avail);
        BYTE *dst = NULL;
        if (FAILED(IAudioRenderClient_GetBuffer(kw_ctx.render_client, chunk, &dst))) return -3;
        const uint8_t *src = pcm_ptr + written * frame_bytes;
        if (equalize) {
            copy_equalized(dst, src, chunk);
        } else {
            memcpy(dst, src, (size_t)chunk * frame_bytes);
        }
        IAudioRenderClient_ReleaseBuffer(kw_ctx.render_client, chunk, 0);
        written += chunk;
    }
    return (int32_t)(written * frame_bytes);
}
