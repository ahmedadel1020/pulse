// The equalizer: five filters, the volume boost, and a limiter, for the sound that Pulse decodes and, as a
// Media Foundation transform, for the sound that Windows plays. The transform also delays that sound.
#include "kineto_internal.h"
#include <math.h>

#define BANDS KINETO_EQ_BANDS
#define BLOCK 256       // Frames between two steps towards new settings.
#define DB_STEP 0.25f   // One such step. Larger ones can be heard as clicks.
#define BOOST_STEP 0.03f
#define CEILING 0.98f

// The outer two are where a shelf is half way up, so that it is nearly all the way up at 60 and 14000 Hz.
static const float k_freq[BANDS] = { 110.0f, 230.0f, 910.0f, 4000.0f, 8500.0f };

// The settings, from the UI thread to those that play sound.
static SRWLOCK g_lock = SRWLOCK_INIT;
static float g_target[BANDS];
static float g_boost = 1.0f;
static volatile LONG64 g_delay_100ns;

void kineto_set_eq(float b60, float b230, float b910, float b4k, float b14k) {
    AcquireSRWLockExclusive(&g_lock);
    g_target[0] = b60;
    g_target[1] = b230;
    g_target[2] = b910;
    g_target[3] = b4k;
    g_target[4] = b14k;
    ReleaseSRWLockExclusive(&g_lock);
}

// Makes sound up to this many times louder than the file has it.
void kineto_set_audio_boost(float boost) {
    AcquireSRWLockExclusive(&g_lock);
    g_boost = boost < 1.0f ? 1.0f : boost;
    ReleaseSRWLockExclusive(&g_lock);
}

// Plays the sound of Windows later, or earlier when negative. Takes effect at the next jump.
void kineto_mf_set_audio_delay(int32_t ms) {
    InterlockedExchange64(&g_delay_100ns, (LONG64)ms * 10000);
}

// Whether a setting needs the sound to pass through here.
int kw_eq_wanted(void) {
    if (g_boost != 1.0f || g_delay_100ns != 0) return 1;
    for (int b = 0; b < BANDS; b++) {
        if (g_target[b] != 0.0f) return 1;
    }
    return 0;
}

// The filters of the Audio EQ Cookbook: shelves for the outer bands and peaks between them.
static void design(KwEqualizer *eq, int b) {
    double *c = eq->coef[b];
    double w = 2.0 * 3.14159265358979 * k_freq[b] / eq->rate;
    double a = pow(10.0, eq->db[b] / 40.0), cs = cos(w), sn = sin(w);
    double b0, b1, b2, a0, a1, a2;
    if (b == 0 || b == BANDS - 1) {
        double side = b == 0 ? 1.0 : -1.0; // Low or high.
        double r = sn * sqrt(a) * 1.41421356237;
        double p = a + 1.0, m = a - 1.0;
        b0 = a * (p - side * m * cs + r);
        b1 = side * 2.0 * a * (m - side * p * cs);
        b2 = a * (p - side * m * cs - r);
        a0 = p + side * m * cs + r;
        a1 = side * -2.0 * (m + side * p * cs);
        a2 = p + side * m * cs - r;
    } else {
        double alpha = sn / (2.0 * 0.8);
        b0 = 1.0 + alpha * a;
        b1 = a1 = -2.0 * cs;
        b2 = 1.0 - alpha * a;
        a0 = 1.0 + alpha / a;
        a2 = 1.0 - alpha / a;
    }
    c[0] = b0 / a0;
    c[1] = b1 / a0;
    c[2] = b2 / a0;
    c[3] = a1 / a0;
    c[4] = a2 / a0;
}

// Starts with the current settings.
void kw_eq_start(KwEqualizer *eq, int rate, int channels) {
    memset(eq, 0, sizeof(*eq));
    eq->rate = rate;
    eq->channels = channels;
    eq->gain = 1.0f;
    AcquireSRWLockShared(&g_lock);
    memcpy(eq->db, g_target, sizeof(eq->db));
    eq->boost = g_boost;
    ReleaseSRWLockShared(&g_lock);
    for (int b = 0; b < BANDS; b++) design(eq, b);
}

// Forgets the sound so far, after a jump.
void kw_eq_flush(KwEqualizer *eq) {
    memset(eq->past, 0, sizeof(eq->past));
    eq->gain = 1.0f;
}

void kw_eq_process(KwEqualizer *eq, float *pcm, size_t frames) {
    int channels = eq->channels;
    float target[BANDS];
    AcquireSRWLockShared(&g_lock);
    memcpy(target, g_target, sizeof(target));
    float boost = g_boost;
    ReleaseSRWLockShared(&g_lock);
    float release = 1.0f - expf(-1.0f / (0.15f * (float)eq->rate));
    while (frames > 0) {
        size_t n = frames < BLOCK ? frames : BLOCK;
        int flat = 1;
        for (int b = 0; b < BANDS; b++) {
            if (eq->db[b] != target[b]) {
                float d = target[b] - eq->db[b];
                eq->db[b] = fabsf(d) <= DB_STEP ? target[b] : eq->db[b] + (d > 0 ? DB_STEP : -DB_STEP);
                design(eq, b);
            }
            if (eq->db[b] == 0.0f) {
                memset(eq->past[b], 0, sizeof(eq->past[b]));
                continue;
            }
            if (k_freq[b] > 0.45f * (float)eq->rate) continue;
            flat = 0;
            const double *c = eq->coef[b];
            for (int ch = 0; ch < channels; ch++) {
                double z1 = eq->past[b][ch][0], z2 = eq->past[b][ch][1];
                float *p = pcm + ch;
                for (size_t i = 0; i < n; i++, p += channels) {
                    double x = *p, y = c[0] * x + z1;
                    z1 = c[1] * x - c[3] * y + z2;
                    z2 = c[2] * x - c[4] * y;
                    *p = (float)y;
                }
                // Silence would otherwise fade into numbers that are slow to compute.
                eq->past[b][ch][0] = fabs(z1) < 1e-20 ? 0.0 : z1;
                eq->past[b][ch][1] = fabs(z2) < 1e-20 ? 0.0 : z2;
            }
        }
        if (eq->boost != 1.0f || boost != 1.0f) {
            flat = 0;
            float d = boost - eq->boost;
            float next = fabsf(d) <= BOOST_STEP ? boost : eq->boost + (d > 0 ? BOOST_STEP : -BOOST_STEP);
            float step = (next - eq->boost) / (float)n, now = eq->boost;
            float *p = pcm;
            for (size_t i = 0; i < n; i++, p += channels) {
                now += step;
                for (int ch = 0; ch < channels; ch++) p[ch] *= now;
            }
            eq->boost = next;
        }
        if (!flat || eq->gain < 0.9999f) {
            // Turns loud parts down for a moment, where a raised band would distort them.
            float gain = eq->gain;
            float *p = pcm;
            for (size_t i = 0; i < n; i++, p += channels) {
                float peak = 0.0f;
                for (int ch = 0; ch < channels; ch++) peak = fmaxf(peak, fabsf(p[ch]));
                gain += (1.0f - gain) * release;
                if (peak * gain > CEILING) gain = CEILING / peak;
                for (int ch = 0; ch < channels; ch++) p[ch] *= gain;
            }
            eq->gain = gain;
        }
        pcm += n * channels;
        frames -= n;
    }
}

// ---- The Media Foundation transform ----

typedef struct {
    IMFTransform iface;
    LONG refs;
    CRITICAL_SECTION lock;
    IMFMediaType *in_type, *out_type;
    IMFSample *held;
    KwEqualizer eq;
    // The delay, taken over at the first sound after a jump.
    int started;
    LONGLONG delay;
    // Silence to play before `held`.
    LONGLONG gap_at;
    LONGLONG gap_frames;
} EqTransform;

static ULONG STDMETHODCALLTYPE t_addref(IMFTransform *self) {
    return (ULONG)InterlockedIncrement(&((EqTransform *)self)->refs);
}

static ULONG STDMETHODCALLTYPE t_release(IMFTransform *self) {
    EqTransform *t = (EqTransform *)self;
    LONG left = InterlockedDecrement(&t->refs);
    if (left == 0) {
        if (t->in_type) IMFMediaType_Release(t->in_type);
        if (t->out_type) IMFMediaType_Release(t->out_type);
        if (t->held) IMFSample_Release(t->held);
        DeleteCriticalSection(&t->lock);
        free(t);
    }
    return (ULONG)left;
}

static HRESULT STDMETHODCALLTYPE t_query(IMFTransform *self, REFIID iid, void **out) {
    if (!out) return E_POINTER;
    *out = NULL;
    if (!IsEqualIID(iid, &IID_IUnknown) && !IsEqualIID(iid, &IID_IMFTransform)) return E_NOINTERFACE;
    *out = self;
    t_addref(self);
    return S_OK;
}

static HRESULT STDMETHODCALLTYPE t_limits(IMFTransform *self, DWORD *in_min, DWORD *in_max, DWORD *out_min, DWORD *out_max) {
    (void)self;
    *in_min = *in_max = *out_min = *out_max = 1;
    return S_OK;
}
static HRESULT STDMETHODCALLTYPE t_count(IMFTransform *self, DWORD *in, DWORD *out) { (void)self; *in = *out = 1; return S_OK; }
static HRESULT STDMETHODCALLTYPE t_ids(IMFTransform *self, DWORD in_cap, DWORD *in, DWORD out_cap, DWORD *out) {
    (void)self; (void)in_cap; (void)in; (void)out_cap; (void)out;
    return E_NOTIMPL; // They count from zero.
}
static HRESULT STDMETHODCALLTYPE t_in_info(IMFTransform *self, DWORD id, MFT_INPUT_STREAM_INFO *info) {
    (void)self;
    if (id) return MF_E_INVALIDSTREAMNUMBER;
    memset(info, 0, sizeof(*info));
    info->dwFlags = MFT_INPUT_STREAM_WHOLE_SAMPLES | MFT_INPUT_STREAM_PROCESSES_IN_PLACE;
    return S_OK;
}
static HRESULT STDMETHODCALLTYPE t_out_info(IMFTransform *self, DWORD id, MFT_OUTPUT_STREAM_INFO *info) {
    (void)self;
    if (id) return MF_E_INVALIDSTREAMNUMBER;
    memset(info, 0, sizeof(*info));
    info->dwFlags = MFT_OUTPUT_STREAM_WHOLE_SAMPLES | MFT_OUTPUT_STREAM_PROVIDES_SAMPLES;
    return S_OK;
}
static HRESULT STDMETHODCALLTYPE t_attributes(IMFTransform *self, IMFAttributes **out) { (void)self; *out = NULL; return E_NOTIMPL; }
static HRESULT STDMETHODCALLTYPE t_stream_attributes(IMFTransform *self, DWORD id, IMFAttributes **out) { (void)self; (void)id; *out = NULL; return E_NOTIMPL; }
static HRESULT STDMETHODCALLTYPE t_delete_input(IMFTransform *self, DWORD id) { (void)self; (void)id; return E_NOTIMPL; }
static HRESULT STDMETHODCALLTYPE t_add_inputs(IMFTransform *self, DWORD n, DWORD *ids) { (void)self; (void)n; (void)ids; return E_NOTIMPL; }

static HRESULT copy_type(IMFMediaType *type, IMFMediaType **out) {
    HRESULT hr = MFCreateMediaType(out);
    if (SUCCEEDED(hr)) hr = IMFMediaType_CopyAllItems(type, (IMFAttributes *)*out);
    return hr;
}

// Both sides take the same format, so each offers what the other has. Any float format will do at first.
static HRESULT available_type(EqTransform *t, DWORD id, DWORD index, IMFMediaType *other, IMFMediaType **out) {
    if (id) return MF_E_INVALIDSTREAMNUMBER;
    if (index) return MF_E_NO_MORE_TYPES;
    EnterCriticalSection(&t->lock);
    HRESULT hr;
    if (other) {
        hr = copy_type(other, out);
    } else {
        hr = MFCreateMediaType(out);
        if (SUCCEEDED(hr)) IMFMediaType_SetGUID(*out, &MF_MT_MAJOR_TYPE, &MFMediaType_Audio);
        if (SUCCEEDED(hr)) IMFMediaType_SetGUID(*out, &MF_MT_SUBTYPE, &MFAudioFormat_Float);
        if (SUCCEEDED(hr)) IMFMediaType_SetUINT32(*out, &MF_MT_AUDIO_BITS_PER_SAMPLE, 32);
    }
    LeaveCriticalSection(&t->lock);
    return hr;
}
static HRESULT STDMETHODCALLTYPE t_in_available(IMFTransform *self, DWORD id, DWORD index, IMFMediaType **out) {
    return available_type((EqTransform *)self, id, index, ((EqTransform *)self)->out_type, out);
}
static HRESULT STDMETHODCALLTYPE t_out_available(IMFTransform *self, DWORD id, DWORD index, IMFMediaType **out) {
    return available_type((EqTransform *)self, id, index, ((EqTransform *)self)->in_type, out);
}

static int read_audio_type(IMFMediaType *type, UINT32 *rate, UINT32 *channels) {
    GUID major = {0}, subtype = {0};
    UINT32 bits = 0;
    IMFMediaType_GetGUID(type, &MF_MT_MAJOR_TYPE, &major);
    IMFMediaType_GetGUID(type, &MF_MT_SUBTYPE, &subtype);
    IMFMediaType_GetUINT32(type, &MF_MT_AUDIO_BITS_PER_SAMPLE, &bits);
    *rate = *channels = 0;
    IMFMediaType_GetUINT32(type, &MF_MT_AUDIO_SAMPLES_PER_SECOND, rate);
    IMFMediaType_GetUINT32(type, &MF_MT_AUDIO_NUM_CHANNELS, channels);
    return IsEqualGUID(&major, &MFMediaType_Audio) && IsEqualGUID(&subtype, &MFAudioFormat_Float) && bits == 32
        && *rate >= 8000 && *rate <= 768000 && *channels >= 1 && *channels <= KINETO_EQ_CHANNELS;
}

static HRESULT set_type(EqTransform *t, DWORD id, IMFMediaType *type, DWORD flags, IMFMediaType **mine, IMFMediaType *other) {
    if (id) return MF_E_INVALIDSTREAMNUMBER;
    HRESULT hr = S_OK;
    EnterCriticalSection(&t->lock);
    UINT32 rate = 0, channels = 0, other_rate = 0, other_channels = 0;
    if (type && !read_audio_type(type, &rate, &channels)) {
        hr = MF_E_INVALIDMEDIATYPE;
    } else if (type && other && read_audio_type(other, &other_rate, &other_channels) && (rate != other_rate || channels != other_channels)) {
        hr = MF_E_INVALIDMEDIATYPE;
    } else if (!(flags & MFT_SET_TYPE_TEST_ONLY)) {
        IMFMediaType *copy = NULL;
        if (type) hr = copy_type(type, &copy);
        if (SUCCEEDED(hr)) {
            if (*mine) IMFMediaType_Release(*mine);
            *mine = copy;
            if (type && ((int)rate != t->eq.rate || (int)channels != t->eq.channels)) kw_eq_start(&t->eq, (int)rate, (int)channels);
        } else if (copy) {
            IMFMediaType_Release(copy);
        }
    }
    LeaveCriticalSection(&t->lock);
    return hr;
}
static HRESULT STDMETHODCALLTYPE t_set_in(IMFTransform *self, DWORD id, IMFMediaType *type, DWORD flags) {
    EqTransform *t = (EqTransform *)self;
    return set_type(t, id, type, flags, &t->in_type, t->out_type);
}
static HRESULT STDMETHODCALLTYPE t_set_out(IMFTransform *self, DWORD id, IMFMediaType *type, DWORD flags) {
    EqTransform *t = (EqTransform *)self;
    return set_type(t, id, type, flags, &t->out_type, t->in_type);
}

static HRESULT current_type(EqTransform *t, DWORD id, IMFMediaType *mine, IMFMediaType **out) {
    if (id) return MF_E_INVALIDSTREAMNUMBER;
    EnterCriticalSection(&t->lock);
    HRESULT hr = mine ? copy_type(mine, out) : MF_E_TRANSFORM_TYPE_NOT_SET;
    LeaveCriticalSection(&t->lock);
    return hr;
}
static HRESULT STDMETHODCALLTYPE t_get_in(IMFTransform *self, DWORD id, IMFMediaType **out) {
    return current_type((EqTransform *)self, id, ((EqTransform *)self)->in_type, out);
}
static HRESULT STDMETHODCALLTYPE t_get_out(IMFTransform *self, DWORD id, IMFMediaType **out) {
    return current_type((EqTransform *)self, id, ((EqTransform *)self)->out_type, out);
}

static HRESULT STDMETHODCALLTYPE t_in_status(IMFTransform *self, DWORD id, DWORD *flags) {
    if (id) return MF_E_INVALIDSTREAMNUMBER;
    *flags = ((EqTransform *)self)->held ? 0 : MFT_INPUT_STATUS_ACCEPT_DATA;
    return S_OK;
}
static HRESULT STDMETHODCALLTYPE t_out_status(IMFTransform *self, DWORD *flags) {
    *flags = ((EqTransform *)self)->held ? MFT_OUTPUT_STATUS_SAMPLE_READY : 0;
    return S_OK;
}
static HRESULT STDMETHODCALLTYPE t_bounds(IMFTransform *self, LONGLONG from, LONGLONG to) { (void)self; (void)from; (void)to; return E_NOTIMPL; }
static HRESULT STDMETHODCALLTYPE t_event(IMFTransform *self, DWORD id, IMFMediaEvent *evt) { (void)self; (void)id; (void)evt; return E_NOTIMPL; }

static HRESULT STDMETHODCALLTYPE t_message(IMFTransform *self, MFT_MESSAGE_TYPE message, ULONG_PTR param) {
    (void)param;
    EqTransform *t = (EqTransform *)self;
    if (message != MFT_MESSAGE_COMMAND_FLUSH) return S_OK;
    EnterCriticalSection(&t->lock);
    if (t->held) IMFSample_Release(t->held);
    t->held = NULL;
    t->started = 0;
    t->gap_frames = 0;
    kw_eq_flush(&t->eq);
    LeaveCriticalSection(&t->lock);
    return S_OK;
}

// Moves `sample` by the delay. Returns 0 when that puts it before the place where playback starts.
static int shift_sample(EqTransform *t, IMFSample *sample) {
    LONGLONG time = 0, length = 0;
    if (FAILED(IMFSample_GetSampleTime(sample, &time))) return 1;
    if (!t->started) {
        t->delay = InterlockedCompareExchange64(&g_delay_100ns, 0, 0);
        if (t->delay != 0) {
            LONGLONG from = InterlockedCompareExchange64(&kw_ctx.play_from_100ns, 0, 0);
            LONGLONG gap = time + t->delay - from;
            IMFSample_GetSampleDuration(sample, &length);
            if (gap + length <= 0) return 0;
            // The renderer expects sound from the start on. A longer gap is not from the delay.
            if (gap > 0 && gap <= (t->delay > 0 ? t->delay : 0) + 5000000) {
                t->gap_at = from;
                t->gap_frames = gap * t->eq.rate / 10000000;
            }
        }
        t->started = 1;
    }
    if (t->delay != 0) IMFSample_SetSampleTime(sample, time + t->delay);
    return 1;
}

// Makes the next piece of the silence.
static HRESULT make_silence(EqTransform *t, IMFSample **out) {
    DWORD frames = (DWORD)(t->gap_frames < 4096 ? t->gap_frames : 4096);
    DWORD bytes = frames * (DWORD)t->eq.channels * sizeof(float);
    LONGLONG length = (LONGLONG)frames * 10000000 / t->eq.rate;
    IMFMediaBuffer *buffer = NULL;
    BYTE *data = NULL;
    HRESULT hr = MFCreateMemoryBuffer(bytes, &buffer);
    if (SUCCEEDED(hr)) hr = IMFMediaBuffer_Lock(buffer, &data, NULL, NULL);
    if (SUCCEEDED(hr)) {
        memset(data, 0, bytes);
        IMFMediaBuffer_Unlock(buffer);
        IMFMediaBuffer_SetCurrentLength(buffer, bytes);
        hr = MFCreateSample(out);
    }
    if (SUCCEEDED(hr)) {
        IMFSample_AddBuffer(*out, buffer);
        IMFSample_SetSampleTime(*out, t->gap_at);
        IMFSample_SetSampleDuration(*out, length);
    }
    if (buffer) IMFMediaBuffer_Release(buffer);
    t->gap_at += length;
    t->gap_frames -= frames;
    return hr;
}

static HRESULT STDMETHODCALLTYPE t_input(IMFTransform *self, DWORD id, IMFSample *sample, DWORD flags) {
    (void)flags;
    EqTransform *t = (EqTransform *)self;
    if (id) return MF_E_INVALIDSTREAMNUMBER;
    if (!sample) return E_POINTER;
    HRESULT hr = S_OK;
    EnterCriticalSection(&t->lock);
    if (!t->in_type || !t->out_type) {
        hr = MF_E_TRANSFORM_TYPE_NOT_SET;
    } else if (t->held) {
        hr = MF_E_NOTACCEPTING;
    } else if (shift_sample(t, sample)) {
        IMFSample_AddRef(sample);
        t->held = sample;
    }
    LeaveCriticalSection(&t->lock);
    return hr;
}

static HRESULT STDMETHODCALLTYPE t_output(IMFTransform *self, DWORD flags, DWORD count, MFT_OUTPUT_DATA_BUFFER *out, DWORD *status) {
    (void)flags;
    EqTransform *t = (EqTransform *)self;
    if (count != 1 || !out) return E_INVALIDARG;
    if (status) *status = 0;
    EnterCriticalSection(&t->lock);
    HRESULT hr = t->held ? S_OK : MF_E_TRANSFORM_NEED_MORE_INPUT;
    if (t->held && t->gap_frames > 0) {
        hr = make_silence(t, &out->pSample);
        out->dwStatus = 0;
    } else if (t->held) {
        IMFMediaBuffer *buffer = NULL;
        BYTE *bytes = NULL;
        DWORD len = 0;
        hr = IMFSample_ConvertToContiguousBuffer(t->held, &buffer);
        if (SUCCEEDED(hr)) hr = IMFMediaBuffer_Lock(buffer, &bytes, NULL, &len);
        if (SUCCEEDED(hr)) {
            kw_eq_process(&t->eq, (float *)bytes, len / (sizeof(float) * (size_t)t->eq.channels));
            IMFMediaBuffer_Unlock(buffer);
            out->pSample = t->held;
        } else {
            IMFSample_Release(t->held);
        }
        t->held = NULL;
        if (buffer) IMFMediaBuffer_Release(buffer);
        out->dwStatus = 0;
    }
    LeaveCriticalSection(&t->lock);
    return hr;
}

static IMFTransformVtbl g_vtbl = {
    .QueryInterface = t_query,
    .AddRef = t_addref,
    .Release = t_release,
    .GetStreamLimits = t_limits,
    .GetStreamCount = t_count,
    .GetStreamIDs = t_ids,
    .GetInputStreamInfo = t_in_info,
    .GetOutputStreamInfo = t_out_info,
    .GetAttributes = t_attributes,
    .GetInputStreamAttributes = t_stream_attributes,
    .GetOutputStreamAttributes = t_stream_attributes,
    .DeleteInputStream = t_delete_input,
    .AddInputStreams = t_add_inputs,
    .GetInputAvailableType = t_in_available,
    .GetOutputAvailableType = t_out_available,
    .SetInputType = t_set_in,
    .SetOutputType = t_set_out,
    .GetInputCurrentType = t_get_in,
    .GetOutputCurrentType = t_get_out,
    .GetInputStatus = t_in_status,
    .GetOutputStatus = t_out_status,
    .SetOutputBounds = t_bounds,
    .ProcessEvent = t_event,
    .ProcessMessage = t_message,
    .ProcessInput = t_input,
    .ProcessOutput = t_output,
};

// Returns NULL when there is no memory.
IMFTransform *kw_eq_create_transform(void) {
    EqTransform *t = (EqTransform *)calloc(1, sizeof(EqTransform));
    if (!t) return NULL;
    t->iface.lpVtbl = &g_vtbl;
    t->refs = 1;
    InitializeCriticalSection(&t->lock);
    return &t->iface;
}
