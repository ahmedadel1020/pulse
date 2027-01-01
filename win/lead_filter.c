// Sits between the decoder and Pulse's own renderer, and drops the frames that only lead up to a jump.
// The sink would pass them on one by one at each tick of its timer, 64 a second at most, and some files
// have hundreds of them. The others leave as NV12 in normal memory, which is all that the sink takes.
#include "kineto_internal.h"
#include <d3d11.h>

typedef struct {
    IMFTransform iface;
    LONG refs;
    CRITICAL_SECTION lock;
    IMFMediaType *in_type, *out_type;
    IMFSample *held;
    ID3D11Texture2D *staging;
    int w, h, ten_bits; // Of what comes in.
    int changed; // The decoder has changed the format, and the sink does not know yet.
} LeadFilter;

static ULONG STDMETHODCALLTYPE f_addref(IMFTransform *self) {
    return (ULONG)InterlockedIncrement(&((LeadFilter *)self)->refs);
}

static ULONG STDMETHODCALLTYPE f_release(IMFTransform *self) {
    LeadFilter *f = (LeadFilter *)self;
    LONG left = InterlockedDecrement(&f->refs);
    if (left == 0) {
        if (f->in_type) IMFMediaType_Release(f->in_type);
        if (f->out_type) IMFMediaType_Release(f->out_type);
        if (f->held) IMFSample_Release(f->held);
        if (f->staging) ID3D11Texture2D_Release(f->staging);
        DeleteCriticalSection(&f->lock);
        free(f);
    }
    return (ULONG)left;
}

static HRESULT STDMETHODCALLTYPE f_query(IMFTransform *self, REFIID iid, void **out) {
    if (!out) return E_POINTER;
    *out = NULL;
    if (!IsEqualIID(iid, &IID_IUnknown) && !IsEqualIID(iid, &IID_IMFTransform)) return E_NOINTERFACE;
    *out = self;
    f_addref(self);
    return S_OK;
}

static HRESULT STDMETHODCALLTYPE f_limits(IMFTransform *self, DWORD *in_min, DWORD *in_max, DWORD *out_min, DWORD *out_max) {
    (void)self;
    *in_min = *in_max = *out_min = *out_max = 1;
    return S_OK;
}
static HRESULT STDMETHODCALLTYPE f_count(IMFTransform *self, DWORD *in, DWORD *out) { (void)self; *in = *out = 1; return S_OK; }
static HRESULT STDMETHODCALLTYPE f_ids(IMFTransform *self, DWORD in_cap, DWORD *in, DWORD out_cap, DWORD *out) {
    (void)self; (void)in_cap; (void)in; (void)out_cap; (void)out;
    return E_NOTIMPL; // They count from zero.
}
static HRESULT STDMETHODCALLTYPE f_in_info(IMFTransform *self, DWORD id, MFT_INPUT_STREAM_INFO *info) {
    (void)self;
    if (id) return MF_E_INVALIDSTREAMNUMBER;
    memset(info, 0, sizeof(*info));
    info->dwFlags = MFT_INPUT_STREAM_WHOLE_SAMPLES | MFT_INPUT_STREAM_SINGLE_SAMPLE_PER_BUFFER;
    return S_OK;
}
static HRESULT STDMETHODCALLTYPE f_out_info(IMFTransform *self, DWORD id, MFT_OUTPUT_STREAM_INFO *info) {
    (void)self;
    if (id) return MF_E_INVALIDSTREAMNUMBER;
    memset(info, 0, sizeof(*info));
    info->dwFlags = MFT_OUTPUT_STREAM_WHOLE_SAMPLES | MFT_OUTPUT_STREAM_SINGLE_SAMPLE_PER_BUFFER | MFT_OUTPUT_STREAM_PROVIDES_SAMPLES;
    return S_OK;
}
static HRESULT STDMETHODCALLTYPE f_attributes(IMFTransform *self, IMFAttributes **out) { (void)self; *out = NULL; return E_NOTIMPL; }
static HRESULT STDMETHODCALLTYPE f_stream_attributes(IMFTransform *self, DWORD id, IMFAttributes **out) { (void)self; (void)id; *out = NULL; return E_NOTIMPL; }
static HRESULT STDMETHODCALLTYPE f_delete_input(IMFTransform *self, DWORD id) { (void)self; (void)id; return E_NOTIMPL; }
static HRESULT STDMETHODCALLTYPE f_add_inputs(IMFTransform *self, DWORD n, DWORD *ids) { (void)self; (void)n; (void)ids; return E_NOTIMPL; }

static HRESULT copy_type(IMFMediaType *type, IMFMediaType **out) {
    HRESULT hr = MFCreateMediaType(out);
    if (SUCCEEDED(hr)) hr = IMFMediaType_CopyAllItems(type, (IMFAttributes *)*out);
    return hr;
}

static int is_video(IMFMediaType *type, const GUID *format) {
    GUID major = {0}, subtype = {0};
    IMFMediaType_GetGUID(type, &MF_MT_MAJOR_TYPE, &major);
    IMFMediaType_GetGUID(type, &MF_MT_SUBTYPE, &subtype);
    return IsEqualGUID(&major, &MFMediaType_Video) && IsEqualGUID(&subtype, format);
}

static HRESULT available_type(LeadFilter *f, DWORD id, DWORD index, IMFMediaType *other, IMFMediaType **out) {
    if (id) return MF_E_INVALIDSTREAMNUMBER;
    if (index) return MF_E_NO_MORE_TYPES;
    EnterCriticalSection(&f->lock);
    HRESULT hr;
    if (other) {
        hr = copy_type(other, out);
        if (SUCCEEDED(hr) && f->ten_bits) {
            IMFMediaType_SetGUID(*out, &MF_MT_SUBTYPE, &MFVideoFormat_NV12);
            IMFMediaType_DeleteItem(*out, &MF_MT_DEFAULT_STRIDE);
            IMFMediaType_DeleteItem(*out, &MF_MT_SAMPLE_SIZE);
        }
    } else {
        hr = MFCreateMediaType(out);
        if (SUCCEEDED(hr)) IMFMediaType_SetGUID(*out, &MF_MT_MAJOR_TYPE, &MFMediaType_Video);
        if (SUCCEEDED(hr)) IMFMediaType_SetGUID(*out, &MF_MT_SUBTYPE, &MFVideoFormat_NV12);
    }
    LeaveCriticalSection(&f->lock);
    return hr;
}
static HRESULT STDMETHODCALLTYPE f_in_available(IMFTransform *self, DWORD id, DWORD index, IMFMediaType **out) {
    return available_type((LeadFilter *)self, id, index, NULL, out);
}
static HRESULT STDMETHODCALLTYPE f_out_available(IMFTransform *self, DWORD id, DWORD index, IMFMediaType **out) {
    return available_type((LeadFilter *)self, id, index, ((LeadFilter *)self)->in_type, out);
}

static HRESULT set_type(LeadFilter *f, DWORD id, IMFMediaType *type, DWORD flags, IMFMediaType **mine) {
    if (id) return MF_E_INVALIDSTREAMNUMBER;
    int ten_bits = type && mine == &f->in_type && is_video(type, &MFVideoFormat_P010);
    if (type && !ten_bits && !is_video(type, &MFVideoFormat_NV12)) return MF_E_INVALIDMEDIATYPE;
    if (flags & MFT_SET_TYPE_TEST_ONLY) return S_OK;
    IMFMediaType *copy = NULL;
    HRESULT hr = type ? copy_type(type, &copy) : S_OK;
    if (FAILED(hr)) {
        if (copy) IMFMediaType_Release(copy);
        return hr;
    }
    EnterCriticalSection(&f->lock);
    if (*mine) IMFMediaType_Release(*mine);
    *mine = copy;
    if (copy && mine == &f->in_type) {
        UINT64 size = 0;
        IMFMediaType_GetUINT64(copy, &MF_MT_FRAME_SIZE, &size);
        f->w = (int)(size >> 32);
        f->h = (int)(UINT32)size;
        f->ten_bits = ten_bits;
    }
    LeaveCriticalSection(&f->lock);
    return S_OK;
}
static HRESULT STDMETHODCALLTYPE f_set_in(IMFTransform *self, DWORD id, IMFMediaType *type, DWORD flags) {
    LeadFilter *f = (LeadFilter *)self;
    HRESULT hr = set_type(f, id, type, flags, &f->in_type);
    if (SUCCEEDED(hr) && type && f->out_type && !(flags & MFT_SET_TYPE_TEST_ONLY)) {
        UINT64 was = 0, now = 0;
        IMFMediaType_GetUINT64(f->out_type, &MF_MT_FRAME_SIZE, &was);
        IMFMediaType_GetUINT64(type, &MF_MT_FRAME_SIZE, &now);
        f->changed = was != now;
    }
    return hr;
}
static HRESULT STDMETHODCALLTYPE f_set_out(IMFTransform *self, DWORD id, IMFMediaType *type, DWORD flags) {
    LeadFilter *f = (LeadFilter *)self;
    return set_type(f, id, type, flags, &f->out_type);
}

static HRESULT current_type(LeadFilter *f, DWORD id, IMFMediaType **mine, IMFMediaType **out) {
    if (id) return MF_E_INVALIDSTREAMNUMBER;
    EnterCriticalSection(&f->lock);
    HRESULT hr = *mine ? copy_type(*mine, out) : MF_E_TRANSFORM_TYPE_NOT_SET;
    LeaveCriticalSection(&f->lock);
    return hr;
}
static HRESULT STDMETHODCALLTYPE f_get_in(IMFTransform *self, DWORD id, IMFMediaType **out) {
    return current_type((LeadFilter *)self, id, &((LeadFilter *)self)->in_type, out);
}
static HRESULT STDMETHODCALLTYPE f_get_out(IMFTransform *self, DWORD id, IMFMediaType **out) {
    return current_type((LeadFilter *)self, id, &((LeadFilter *)self)->out_type, out);
}

static HRESULT STDMETHODCALLTYPE f_in_status(IMFTransform *self, DWORD id, DWORD *flags) {
    if (id) return MF_E_INVALIDSTREAMNUMBER;
    *flags = ((LeadFilter *)self)->held ? 0 : MFT_INPUT_STATUS_ACCEPT_DATA;
    return S_OK;
}
static HRESULT STDMETHODCALLTYPE f_out_status(IMFTransform *self, DWORD *flags) {
    *flags = ((LeadFilter *)self)->held ? MFT_OUTPUT_STATUS_SAMPLE_READY : 0;
    return S_OK;
}
static HRESULT STDMETHODCALLTYPE f_bounds(IMFTransform *self, LONGLONG from, LONGLONG to) { (void)self; (void)from; (void)to; return E_NOTIMPL; }
static HRESULT STDMETHODCALLTYPE f_event(IMFTransform *self, DWORD id, IMFMediaEvent *evt) { (void)self; (void)id; (void)evt; return E_NOTIMPL; }

static HRESULT STDMETHODCALLTYPE f_message(IMFTransform *self, MFT_MESSAGE_TYPE message, ULONG_PTR param) {
    (void)param;
    LeadFilter *f = (LeadFilter *)self;
    if (message != MFT_MESSAGE_COMMAND_FLUSH) return S_OK;
    EnterCriticalSection(&f->lock);
    if (f->held) IMFSample_Release(f->held);
    f->held = NULL;
    LeaveCriticalSection(&f->lock);
    return S_OK;
}

static HRESULT STDMETHODCALLTYPE f_input(IMFTransform *self, DWORD id, IMFSample *sample, DWORD flags) {
    (void)flags;
    LeadFilter *f = (LeadFilter *)self;
    if (id) return MF_E_INVALIDSTREAMNUMBER;
    if (!sample) return E_POINTER;
    LONGLONG time = 0, length = 0;
    int leads_up = 0;
    if (SUCCEEDED(IMFSample_GetSampleTime(sample, &time))) {
        IMFSample_GetSampleDuration(sample, &length);
        leads_up = kw_a4k_leads_up(time, length);
    }
    HRESULT hr = S_OK;
    EnterCriticalSection(&f->lock);
    if (!f->in_type || !f->out_type) {
        hr = MF_E_TRANSFORM_TYPE_NOT_SET;
    } else if (f->held) {
        hr = MF_E_NOTACCEPTING;
    } else if (!leads_up) {
        f->held = kw_plain_frame(sample, f->w, f->h, f->ten_bits, &f->staging);
        if (!f->held) kw_a4k_fail();
    }
    LeaveCriticalSection(&f->lock);
    return hr;
}

static HRESULT STDMETHODCALLTYPE f_output(IMFTransform *self, DWORD flags, DWORD count, MFT_OUTPUT_DATA_BUFFER *out, DWORD *status) {
    (void)flags;
    LeadFilter *f = (LeadFilter *)self;
    if (count != 1 || !out) return E_INVALIDARG;
    if (status) *status = 0;
    EnterCriticalSection(&f->lock);
    HRESULT hr = S_OK;
    if (!f->held) {
        hr = MF_E_TRANSFORM_NEED_MORE_INPUT;
    } else if (f->changed) {
        f->changed = 0;
        out->dwStatus = MFT_OUTPUT_DATA_BUFFER_FORMAT_CHANGE;
        hr = MF_E_TRANSFORM_STREAM_CHANGE;
    } else {
        out->pSample = f->held;
        out->dwStatus = 0;
        f->held = NULL;
    }
    LeaveCriticalSection(&f->lock);
    return hr;
}

static IMFTransformVtbl g_vtbl = {
    .QueryInterface = f_query,
    .AddRef = f_addref,
    .Release = f_release,
    .GetStreamLimits = f_limits,
    .GetStreamCount = f_count,
    .GetStreamIDs = f_ids,
    .GetInputStreamInfo = f_in_info,
    .GetOutputStreamInfo = f_out_info,
    .GetAttributes = f_attributes,
    .GetInputStreamAttributes = f_stream_attributes,
    .GetOutputStreamAttributes = f_stream_attributes,
    .DeleteInputStream = f_delete_input,
    .AddInputStreams = f_add_inputs,
    .GetInputAvailableType = f_in_available,
    .GetOutputAvailableType = f_out_available,
    .SetInputType = f_set_in,
    .SetOutputType = f_set_out,
    .GetInputCurrentType = f_get_in,
    .GetOutputCurrentType = f_get_out,
    .GetInputStatus = f_in_status,
    .GetOutputStatus = f_out_status,
    .SetOutputBounds = f_bounds,
    .ProcessEvent = f_event,
    .ProcessMessage = f_message,
    .ProcessInput = f_input,
    .ProcessOutput = f_output,
};

// Returns NULL when there is no memory.
IMFTransform *kw_create_lead_filter(void) {
    LeadFilter *f = (LeadFilter *)calloc(1, sizeof(LeadFilter));
    if (!f) return NULL;
    f->iface.lpVtbl = &g_vtbl;
    f->refs = 1;
    InitializeCriticalSection(&f->lock);
    return &f->iface;
}
