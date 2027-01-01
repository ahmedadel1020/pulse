// How loud the voices of a film are, for each tenth of a second, to see whether subtitles are on time. The sound
// comes from a reader of its own on a worker thread, or from Pulse's own decoders through kineto_speech_add.
#include "kineto_internal.h"
#include <math.h>

#define RELEASE(p) do { if (p) { IUnknown_Release((IUnknown *)(p)); (p) = NULL; } } while (0)
#define FRAMES_A_SECOND 10
#define MOST_FRAMES (12 * 3600 * FRAMES_A_SECOND)
#define UNHEARD -100.0f
#define PI 3.14159265358979

static SRWLOCK lock = SRWLOCK_INIT; // Guards everything up to `state`.
static HANDLE wake, worker;
static float *levels;
static int frames;
static LONG run;     // Changes with every new film, to end work for the last one.
static int wanted;
static int track;    // Counted from 1, or 0 for the first.
static uint64_t from_ms, to_ms;
static int state = 1; // 0 = listening, 1 = done, -1 = the sound cannot be read.

// Keeps only the pitch of voices, and measures it.
typedef struct {
    double rate;
    double high[3], high_a[2], low[3], low_a[2]; // Filters.
    double x1, x2, y1, y2, z1, z2;
    LONGLONG next; // The time that the next sample should have, in 100 ns.
    LONGLONG frame;
    double sum;
    int count;
} Meter;

static void tune(Meter *m, double rate) {
    memset(m, 0, sizeof(*m));
    m->rate = rate;
    m->frame = -1;
    for (int i = 0; i < 2; i++) {
        double w = 2 * PI * min(i ? 3400 : 250, rate * 0.45) / rate, c = cos(w), a = sin(w) / (2 * 0.7071), a0 = 1 + a;
        double *b = i ? m->low : m->high, *d = i ? m->low_a : m->high_a;
        b[0] = b[2] = (i ? 1 - c : 1 + c) / 2 / a0;
        b[1] = (i ? 1 - c : -(1 + c)) / a0;
        d[0] = -2 * c / a0;
        d[1] = (1 - a) / a0;
    }
}

static void keep_frame(Meter *m, LONG mine) {
    // A frame that was cut off says little.
    if (m->frame >= 0 && m->count > m->rate / FRAMES_A_SECOND / 2) {
        AcquireSRWLockExclusive(&lock);
        if (mine == run && m->frame < frames) levels[m->frame] = (float)log10(m->sum / m->count + 1e-10);
        ReleaseSRWLockExclusive(&lock);
    }
    m->sum = 0;
    m->count = 0;
}

static float sample_at(const uint8_t *at, int bits, int is_float) {
    if (is_float) return *(const float *)(const void *)at;
    if (bits == 16) return (float)*(const int16_t *)(const void *)at / 32768.0f;
    if (bits == 24) return (float)((int32_t)((uint32_t)at[0] << 8 | (uint32_t)at[1] << 16 | (uint32_t)at[2] << 24)) / 2147483648.0f;
    return (float)*(const int32_t *)(const void *)at / 2147483648.0f;
}

// `time` is that of the first sample, in 100 ns.
static void measure(Meter *m, LONG mine, const uint8_t *pcm, size_t len, double rate, int channels, int bits, int is_float, LONGLONG time) {
    size_t step = (size_t)channels * (size_t)(bits / 8);
    if (rate < 4000 || channels < 1 || step == 0 || (bits != 16 && bits != 24 && bits != 32)) return;
    if (m->rate != rate || llabs(time - m->next) > 500000) {
        keep_frame(m, mine);
        tune(m, rate);
        m->next = time;
    }
    size_t count = len / step;
    for (size_t i = 0; i < count; i++) {
        const uint8_t *at = pcm + i * step;
        double x = sample_at(at, bits, is_float);
        if (channels > 1) x = (x + sample_at(at + bits / 8, bits, is_float)) * (channels > 2 ? 0.2 : 0.5);
        // The third one is in front, where the voices are.
        if (channels > 2) x += 0.6 * sample_at(at + bits / 4, bits, is_float);
        double y = m->high[0] * x + m->high[1] * m->x1 + m->high[2] * m->x2 - m->high_a[0] * m->y1 - m->high_a[1] * m->y2;
        double z = m->low[0] * y + m->low[1] * m->y1 + m->low[2] * m->y2 - m->low_a[0] * m->z1 - m->low_a[1] * m->z2;
        m->x2 = m->x1; m->x1 = x; m->y2 = m->y1; m->y1 = y; m->z2 = m->z1; m->z1 = z;
        LONGLONG frame = (m->next + (LONGLONG)((double)i * 1e7 / rate)) / (10000000 / FRAMES_A_SECOND);
        if (frame != m->frame) {
            keep_frame(m, mine);
            m->frame = frame;
        }
        m->sum += z * z;
        m->count++;
    }
    m->next += (LONGLONG)((double)count * 1e7 / rate);
}

static int stale(LONG mine) {
    AcquireSRWLockShared(&lock);
    int is = mine != run;
    ReleaseSRWLockShared(&lock);
    return is;
}

// Opens audio track `number` of the open film alone. Returns its stream, or -1.
static int open_sound(IMFSourceReader **out, int number) {
    wchar_t *from = NULL;
    uint8_t *copy = NULL;
    HeaderPatch patch = {0};
    IMFMediaSource *source = NULL;
    IMFSourceReader *reader = NULL;
    int stream = -1, seen = 0;
    if (!kw_copy_open_file(&from, &patch, &copy)) return -1;
    HRESULT hr = kw_resolve_file(from, &patch, &source);
    if (SUCCEEDED(hr)) hr = MFCreateSourceReaderFromMediaSource(source, NULL, &reader);
    if (FAILED(hr) && source) IMFMediaSource_Shutdown(source);
    free(from);
    free(copy);
    for (DWORD i = 0; SUCCEEDED(hr) && stream < 0; i++) {
        IMFMediaType *type = NULL;
        GUID major = {0};
        if (FAILED(IMFSourceReader_GetNativeMediaType(reader, i, 0, &type))) break;
        IMFMediaType_GetGUID(type, &MF_MT_MAJOR_TYPE, &major);
        IMFMediaType_Release(type);
        if (IsEqualGUID(&major, &MFMediaType_Audio) && ++seen >= number) stream = (int)i;
    }
    if (stream >= 0) {
        IMFSourceReader_SetStreamSelection(reader, (DWORD)MF_SOURCE_READER_ALL_STREAMS, FALSE);
        hr = IMFSourceReader_SetStreamSelection(reader, (DWORD)stream, TRUE);
        const GUID *forms[2] = { &MFAudioFormat_PCM, &MFAudioFormat_Float };
        HRESULT set = E_FAIL;
        for (int i = 0; i < 2 && FAILED(set); i++) {
            IMFMediaType *type = NULL;
            if (FAILED(MFCreateMediaType(&type))) break;
            IMFMediaType_SetGUID(type, &MF_MT_MAJOR_TYPE, &MFMediaType_Audio);
            IMFMediaType_SetGUID(type, &MF_MT_SUBTYPE, forms[i]);
            set = IMFSourceReader_SetCurrentMediaType(reader, (DWORD)stream, NULL, type);
            IMFMediaType_Release(type);
        }
        if (FAILED(hr) || FAILED(set)) stream = -1;
    }
    RELEASE(source);
    if (stream < 0) RELEASE(reader);
    *out = reader;
    return stream;
}

// Measures one piece of the film. Returns whether there was sound.
static int listen(IMFSourceReader *reader, DWORD stream, LONG mine, uint64_t from, uint64_t to) {
    static Meter meter;
    PROPVARIANT at;
    UINT32 rate = 0, channels = 0, bits = 0;
    int is_float = 0, any = 0, format = 1;
    PropVariantInit(&at);
    at.vt = VT_I8;
    at.hVal.QuadPart = (LONGLONG)(from * 10000);
    if (FAILED(IMFSourceReader_SetCurrentPosition(reader, &GUID_NULL, &at))) return 0;
    memset(&meter, 0, sizeof(meter));
    meter.frame = -1;
    for (int i = 0; !stale(mine); i++) {
        DWORD got = 0, flags = 0;
        LONGLONG time = 0;
        IMFSample *sample = NULL;
        IMFMediaBuffer *buffer = NULL;
        BYTE *bytes = NULL;
        DWORD size = 0;
        if (FAILED(IMFSourceReader_ReadSample(reader, stream, 0, &got, &flags, &time, &sample))) break;
        if (flags & MF_SOURCE_READERF_CURRENTMEDIATYPECHANGED) format = 1;
        if (format) {
            IMFMediaType *type = NULL;
            GUID sub = {0};
            if (SUCCEEDED(IMFSourceReader_GetCurrentMediaType(reader, stream, &type))) {
                IMFMediaType_GetUINT32(type, &MF_MT_AUDIO_SAMPLES_PER_SECOND, &rate);
                IMFMediaType_GetUINT32(type, &MF_MT_AUDIO_NUM_CHANNELS, &channels);
                IMFMediaType_GetUINT32(type, &MF_MT_AUDIO_BITS_PER_SAMPLE, &bits);
                IMFMediaType_GetGUID(type, &MF_MT_SUBTYPE, &sub);
                is_float = IsEqualGUID(&sub, &MFAudioFormat_Float) && bits == 32;
                IMFMediaType_Release(type);
            }
            format = 0;
        }
        if (sample && SUCCEEDED(IMFSample_ConvertToContiguousBuffer(sample, &buffer)) && SUCCEEDED(IMFMediaBuffer_Lock(buffer, &bytes, NULL, &size))) {
            measure(&meter, mine, bytes, size, rate, (int)channels, (int)bits, is_float, time);
            IMFMediaBuffer_Unlock(buffer);
            any = 1;
        }
        RELEASE(buffer);
        RELEASE(sample);
        if (flags & (MF_SOURCE_READERF_ENDOFSTREAM | MF_SOURCE_READERF_ERROR) || time > (LONGLONG)(to * 10000)) break;
        // Leaves the disk and the processor to the film.
        if (i % 50 == 49) Sleep(1);
    }
    keep_frame(&meter, mine);
    return any;
}

static DWORD WINAPI work(LPVOID unused) {
    (void)unused;
    IMFSourceReader *reader = NULL;
    LONG opened = 0;
    int stream = -1;
    CoInitializeEx(NULL, COINIT_MULTITHREADED);
    for (;;) {
        WaitForSingleObject(wake, reader ? 5000 : INFINITE);
        AcquireSRWLockExclusive(&lock);
        int go = wanted, number = track;
        LONG mine = run;
        uint64_t from = from_ms, to = to_ms;
        wanted = 0;
        ReleaseSRWLockExclusive(&lock);
        if (reader && (!go || opened != mine)) RELEASE(reader);
        if (!go) continue;
        if (!reader) {
            stream = open_sound(&reader, number);
            opened = mine;
        }
        int ok = reader && stream >= 0 && listen(reader, (DWORD)stream, mine, from, to);
        AcquireSRWLockExclusive(&lock);
        if (mine == run) state = ok ? 1 : -1;
        ReleaseSRWLockExclusive(&lock);
    }
}

// Forgets what was heard, and gets ready for a film of this length. 0 stops listening.
void kineto_speech_reset(uint64_t duration_ms) {
    uint64_t count = duration_ms / (1000 / FRAMES_A_SECOND);
    AcquireSRWLockExclusive(&lock);
    run++;
    wanted = 0;
    state = 1;
    free(levels);
    frames = (int)min(count, MOST_FRAMES);
    levels = frames ? malloc((size_t)frames * sizeof(float)) : NULL;
    if (!levels) frames = 0;
    for (int i = 0; i < frames; i++) levels[i] = UNHEARD;
    ReleaseSRWLockExclusive(&lock);
    if (wake) SetEvent(wake);
}

// Starts to listen to audio track `number`, counted from 1, or the first one with 0.
void kineto_speech_listen(int32_t number, uint64_t from, uint64_t to) {
    if (!worker) {
        if (!wake) wake = CreateEventW(NULL, FALSE, FALSE, NULL);
        worker = wake ? CreateThread(NULL, 0, work, NULL, 0, NULL) : NULL;
        if (worker) SetThreadPriority(worker, THREAD_PRIORITY_BELOW_NORMAL);
    }
    AcquireSRWLockExclusive(&lock);
    track = number;
    from_ms = from;
    to_ms = to;
    wanted = worker != NULL;
    state = worker ? 0 : -1;
    ReleaseSRWLockExclusive(&lock);
    if (wake) SetEvent(wake);
}

int32_t kineto_speech_state(void) {
    AcquireSRWLockShared(&lock);
    int32_t now = state;
    ReleaseSRWLockShared(&lock);
    return now;
}

// Measures 16-bit sound that was decoded elsewhere.
void kineto_speech_add(const uint8_t *pcm, size_t len, uint32_t rate, uint32_t channels, uint64_t at_ms) {
    static Meter meter;
    static LONG last;
    if (last != run) {
        memset(&meter, 0, sizeof(meter));
        meter.frame = -1;
        last = run;
    }
    measure(&meter, run, pcm, len, rate, (int)channels, 16, 0, (LONGLONG)(at_ms * 10000));
}

// Copies the levels, which are below -99 where nothing was heard. Returns how many there are.
int32_t kineto_speech_levels(float *out, size_t cap) {
    AcquireSRWLockShared(&lock);
    int32_t count = (int32_t)min(cap, (size_t)frames);
    if (count) memcpy(out, levels, (size_t)count * sizeof(float));
    ReleaseSRWLockShared(&lock);
    return count;
}
