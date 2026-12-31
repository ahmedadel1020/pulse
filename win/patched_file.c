// A read-only view of a file whose first bytes are replaced from memory, so that Media Foundation sees a
// complete header without the file being changed.
#include "kineto_internal.h"

typedef struct {
    IStream iface;
    LONG refs;
    CRITICAL_SECTION lock;
    HANDLE file;
    uint8_t *header;
    uint64_t header_len;
    uint64_t resume_at; // Where in the file the view continues after the header.
    uint64_t size;
    uint64_t pos;
} PatchedFile;

static HRESULT STDMETHODCALLTYPE pf_query(IStream *self, REFIID iid, void **out) {
    if (!out) return E_POINTER;
    if (IsEqualIID(iid, &IID_IUnknown) || IsEqualIID(iid, &IID_ISequentialStream) || IsEqualIID(iid, &IID_IStream)) {
        *out = self;
        IStream_AddRef(self);
        return S_OK;
    }
    *out = NULL;
    return E_NOINTERFACE;
}

static ULONG STDMETHODCALLTYPE pf_add_ref(IStream *self) {
    return (ULONG)InterlockedIncrement(&((PatchedFile *)self)->refs);
}

static ULONG STDMETHODCALLTYPE pf_release(IStream *self) {
    PatchedFile *f = (PatchedFile *)self;
    LONG refs = InterlockedDecrement(&f->refs);
    if (refs == 0) {
        CloseHandle(f->file);
        DeleteCriticalSection(&f->lock);
        free(f->header);
        free(f);
    }
    return (ULONG)refs;
}

static HRESULT STDMETHODCALLTYPE pf_read(IStream *self, void *buf, ULONG want, ULONG *out_got) {
    PatchedFile *f = (PatchedFile *)self;
    ULONG got = 0;
    HRESULT hr = S_OK;
    EnterCriticalSection(&f->lock);
    while (got < want && f->pos < f->size) {
        ULONG n = want - got;
        if (f->pos < f->header_len) {
            uint64_t left = f->header_len - f->pos;
            if (n > left) n = (ULONG)left;
            memcpy((uint8_t *)buf + got, f->header + f->pos, n);
        } else {
            uint64_t at = f->pos - f->header_len + f->resume_at;
            OVERLAPPED ov = {0};
            ov.Offset = (DWORD)at;
            ov.OffsetHigh = (DWORD)(at >> 32);
            DWORD read = 0;
            if (!ReadFile(f->file, (uint8_t *)buf + got, n, &read, &ov) && GetLastError() != ERROR_HANDLE_EOF) {
                hr = HRESULT_FROM_WIN32(GetLastError());
                break;
            }
            if (read == 0) break;
            n = read;
        }
        got += n;
        f->pos += n;
    }
    LeaveCriticalSection(&f->lock);
    if (out_got) *out_got = got;
    if (FAILED(hr)) return hr;
    return got == want ? S_OK : S_FALSE;
}

static HRESULT STDMETHODCALLTYPE pf_seek(IStream *self, LARGE_INTEGER move, DWORD origin, ULARGE_INTEGER *out_pos) {
    PatchedFile *f = (PatchedFile *)self;
    HRESULT hr = S_OK;
    EnterCriticalSection(&f->lock);
    int64_t base = origin == STREAM_SEEK_CUR ? (int64_t)f->pos : origin == STREAM_SEEK_END ? (int64_t)f->size : 0;
    if (origin > STREAM_SEEK_END || base + move.QuadPart < 0) {
        hr = STG_E_INVALIDFUNCTION;
    } else {
        f->pos = (uint64_t)(base + move.QuadPart);
        if (out_pos) out_pos->QuadPart = f->pos;
    }
    LeaveCriticalSection(&f->lock);
    return hr;
}

static HRESULT STDMETHODCALLTYPE pf_stat(IStream *self, STATSTG *out, DWORD flags) {
    (void)flags;
    if (!out) return E_POINTER;
    memset(out, 0, sizeof(*out));
    out->type = STGTY_STREAM;
    out->cbSize.QuadPart = ((PatchedFile *)self)->size;
    out->grfMode = STGM_READ;
    return S_OK;
}

static HRESULT STDMETHODCALLTYPE pf_write(IStream *s, const void *b, ULONG n, ULONG *w) { (void)s; (void)b; (void)n; (void)w; return STG_E_ACCESSDENIED; }
static HRESULT STDMETHODCALLTYPE pf_set_size(IStream *s, ULARGE_INTEGER n) { (void)s; (void)n; return STG_E_ACCESSDENIED; }
static HRESULT STDMETHODCALLTYPE pf_copy_to(IStream *s, IStream *t, ULARGE_INTEGER n, ULARGE_INTEGER *r, ULARGE_INTEGER *w) { (void)s; (void)t; (void)n; (void)r; (void)w; return E_NOTIMPL; }
static HRESULT STDMETHODCALLTYPE pf_commit(IStream *s, DWORD f) { (void)s; (void)f; return S_OK; }
static HRESULT STDMETHODCALLTYPE pf_revert(IStream *s) { (void)s; return E_NOTIMPL; }
static HRESULT STDMETHODCALLTYPE pf_lock(IStream *s, ULARGE_INTEGER o, ULARGE_INTEGER n, DWORD t) { (void)s; (void)o; (void)n; (void)t; return STG_E_INVALIDFUNCTION; }
static HRESULT STDMETHODCALLTYPE pf_clone(IStream *s, IStream **out) { (void)s; if (out) *out = NULL; return E_NOTIMPL; }

static IStreamVtbl k_vtbl = {
    pf_query, pf_add_ref, pf_release, pf_read, pf_write, pf_seek, pf_set_size,
    pf_copy_to, pf_commit, pf_revert, pf_lock, pf_lock, pf_stat, pf_clone,
};

// Opens `wpath` with `header` standing in for its first `resume_at` bytes. Returns NULL on failure.
IMFByteStream *kw_open_patched_file(const wchar_t *wpath, const uint8_t *header, size_t header_len, uint64_t resume_at) {
    HANDLE file = CreateFileW(
        wpath, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
        NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL
    );
    if (file == INVALID_HANDLE_VALUE) return NULL;
    LARGE_INTEGER size = {0};
    PatchedFile *f = calloc(1, sizeof(*f));
    uint8_t *copy = malloc(header_len);
    if (!f || !copy || !GetFileSizeEx(file, &size) || (uint64_t)size.QuadPart < resume_at) {
        free(copy);
        free(f);
        CloseHandle(file);
        return NULL;
    }
    memcpy(copy, header, header_len);
    f->iface.lpVtbl = &k_vtbl;
    f->refs = 1;
    InitializeCriticalSection(&f->lock);
    f->file = file;
    f->header = copy;
    f->header_len = header_len;
    f->resume_at = resume_at;
    f->size = header_len + (uint64_t)size.QuadPart - resume_at;
    IMFByteStream *stream = NULL;
    MFCreateMFByteStreamOnStream(&f->iface, &stream);
    IStream_Release(&f->iface);
    return stream;
}
