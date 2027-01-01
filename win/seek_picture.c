// Small pictures of other places in the open file, for the seek bar. They come from a reader of their own on
// a worker thread, so playback goes on. Only the newest wish counts.
#include "kineto_internal.h"

#define RELEASE(p) do { if (p) { IUnknown_Release((IUnknown *)(p)); (p) = NULL; } } while (0)
#define PICTURE_BYTES (KINETO_THUMB_W * KINETO_THUMB_H * 4)
#define KEEP_OPEN_MS 20000
#define DECODE_ON_MS 150 // How long to go on from the last full picture before the place.

static SRWLOCK lock = SRWLOCK_INIT; // Guards everything up to `picture`.
static HANDLE wake, worker;
static wchar_t *path;
static uint8_t *header;
static size_t header_len;
static uint64_t resume_at;
static LONG file_number; // Changes with the file.
static int wanted;
static uint64_t wanted_ms;
static int answer; // 1 = `picture` is new, -1 = this file has none.
static uint64_t picture_ms;
static uint8_t picture[PICTURE_BYTES];

typedef struct {
    IMFSourceReader *reader;
    LONG file;
    int w, h;            // Of the whole frame.
    int left, top;       // The part that shows.
    int show_w, show_h;
    int pixel_w, pixel_h;
    int turn;            // Degrees with the clock until it is upright.
    LONG stride;
} Pictures;

static int read_format(Pictures *p) {
    IMFMediaType *type = NULL;
    UINT64 pair = 0;
    UINT32 turn = 0, stride = 0;
    MFVideoArea area = {0};
    if (FAILED(IMFSourceReader_GetCurrentMediaType(p->reader, (DWORD)MF_SOURCE_READER_FIRST_VIDEO_STREAM, &type))) return 0;
    IMFMediaType_GetUINT64(type, &MF_MT_FRAME_SIZE, &pair);
    p->w = p->show_w = (int)(pair >> 32);
    p->h = p->show_h = (int)(UINT32)pair;
    p->left = p->top = 0;
    if (SUCCEEDED(IMFMediaType_GetBlob(type, &MF_MT_MINIMUM_DISPLAY_APERTURE, (UINT8 *)&area, sizeof(area), NULL)) && area.Area.cx > 0 && area.Area.cy > 0
        && area.OffsetX.value >= 0 && area.OffsetY.value >= 0 && area.OffsetX.value + area.Area.cx <= p->w && area.OffsetY.value + area.Area.cy <= p->h) {
        p->left = area.OffsetX.value;
        p->top = area.OffsetY.value;
        p->show_w = area.Area.cx;
        p->show_h = area.Area.cy;
    }
    p->pixel_w = p->pixel_h = 1;
    if (SUCCEEDED(IMFMediaType_GetUINT64(type, &MF_MT_PIXEL_ASPECT_RATIO, &pair)) && pair >> 32 && (UINT32)pair) {
        p->pixel_w = (int)(pair >> 32);
        p->pixel_h = (int)(UINT32)pair;
    }
    p->stride = SUCCEEDED(IMFMediaType_GetUINT32(type, &MF_MT_DEFAULT_STRIDE, &stride)) ? (LONG)stride : p->w * 4;
    IMFMediaType_Release(type);
    if (SUCCEEDED(IMFSourceReader_GetNativeMediaType(p->reader, (DWORD)MF_SOURCE_READER_FIRST_VIDEO_STREAM, 0, &type))) {
        IMFMediaType_GetUINT32(type, &MF_MT_VIDEO_ROTATION, &turn);
        IMFMediaType_Release(type);
    }
    p->turn = (int)turn;
    return p->w > 0 && p->h > 0;
}

static int open_reader(Pictures *p, const wchar_t *from, const HeaderPatch *patch) {
    IMFMediaSource *source = NULL;
    IMFAttributes *how = NULL;
    IMFMediaType *type = NULL;
    HRESULT hr = kw_resolve_file(from, patch, &source);
    if (SUCCEEDED(hr)) hr = MFCreateAttributes(&how, 1);
    if (SUCCEEDED(hr)) hr = IMFAttributes_SetUINT32(how, &MF_SOURCE_READER_ENABLE_ADVANCED_VIDEO_PROCESSING, TRUE);
    if (SUCCEEDED(hr)) hr = MFCreateSourceReaderFromMediaSource(source, how, &p->reader);
    if (FAILED(hr) && source) IMFMediaSource_Shutdown(source);
    if (SUCCEEDED(hr)) hr = IMFSourceReader_SetStreamSelection(p->reader, (DWORD)MF_SOURCE_READER_ALL_STREAMS, FALSE);
    if (SUCCEEDED(hr)) hr = IMFSourceReader_SetStreamSelection(p->reader, (DWORD)MF_SOURCE_READER_FIRST_VIDEO_STREAM, TRUE);
    if (SUCCEEDED(hr)) hr = MFCreateMediaType(&type);
    if (SUCCEEDED(hr)) hr = IMFMediaType_SetGUID(type, &MF_MT_MAJOR_TYPE, &MFMediaType_Video);
    if (SUCCEEDED(hr)) hr = IMFMediaType_SetGUID(type, &MF_MT_SUBTYPE, &MFVideoFormat_RGB32);
    if (SUCCEEDED(hr)) hr = IMFSourceReader_SetCurrentMediaType(p->reader, (DWORD)MF_SOURCE_READER_FIRST_VIDEO_STREAM, NULL, type);
    RELEASE(type);
    RELEASE(how);
    RELEASE(source);
    if (SUCCEEDED(hr) && read_format(p)) return 1;
    RELEASE(p->reader);
    return 0;
}

// Fits the frame into the picture, with black around it. Each pixel is the average of 16 places.
static void shrink(const Pictures *p, const uint8_t *bytes, LONG pitch, uint8_t *to) {
    int across = p->turn == 90 || p->turn == 270;
    double w = (double)p->show_w * p->pixel_w / p->pixel_h, h = p->show_h;
    if (across) { double t = w; w = h; h = t; }
    double scale = min(KINETO_THUMB_W / w, KINETO_THUMB_H / h);
    int out_w = max(1, (int)(w * scale + 0.5)), out_h = max(1, (int)(h * scale + 0.5));
    int x0 = (KINETO_THUMB_W - out_w) / 2, y0 = (KINETO_THUMB_H - out_h) / 2;
    for (int i = 0; i < PICTURE_BYTES; i++) to[i] = i % 4 == 3 ? 255 : 0;
    for (int y = 0; y < out_h; y++) for (int x = 0; x < out_w; x++) {
        unsigned sum[3] = {0};
        for (int k = 0; k < 16; k++) {
            double u = (x + (k % 4 + 0.5) / 4) / out_w, v = (y + (k / 4 + 0.5) / 4) / out_h, s = u, t = v;
            if (p->turn == 90) { s = v; t = 1 - u; }
            if (p->turn == 180) { s = 1 - u; t = 1 - v; }
            if (p->turn == 270) { s = 1 - v; t = u; }
            const uint8_t *from = bytes + (LONGLONG)pitch * (p->top + min(p->show_h - 1, (int)(t * p->show_h))) + 4 * (p->left + min(p->show_w - 1, (int)(s * p->show_w)));
            for (int c = 0; c < 3; c++) sum[c] += from[c];
        }
        uint8_t *at = to + ((size_t)(y0 + y) * KINETO_THUMB_W + (size_t)(x0 + x)) * 4;
        at[0] = (uint8_t)(sum[2] / 16);
        at[1] = (uint8_t)(sum[1] / 16);
        at[2] = (uint8_t)(sum[0] / 16);
    }
}

static int copy_frame(const Pictures *p, IMFSample *sample, uint8_t *to) {
    IMFMediaBuffer *buffer = NULL;
    IMF2DBuffer *flat = NULL;
    BYTE *bytes = NULL;
    LONG pitch = 0;
    DWORD size = 0;
    int ok = 0;
    if (FAILED(IMFSample_ConvertToContiguousBuffer(sample, &buffer))) return 0;
    if (SUCCEEDED(IMFMediaBuffer_QueryInterface(buffer, &IID_IMF2DBuffer, (void **)&flat)) && SUCCEEDED(IMF2DBuffer_Lock2D(flat, &bytes, &pitch))) {
        shrink(p, bytes, pitch, to);
        IMF2DBuffer_Unlock2D(flat);
        ok = 1;
    } else if (SUCCEEDED(IMFMediaBuffer_Lock(buffer, &bytes, NULL, &size))) {
        pitch = p->stride;
        ok = labs(pitch) >= p->w * 4 && (ULONGLONG)labs(pitch) * (ULONGLONG)p->h <= size;
        if (ok) shrink(p, pitch < 0 ? bytes + (size_t)-pitch * (size_t)(p->h - 1) : bytes, pitch, to);
        IMFMediaBuffer_Unlock(buffer);
    }
    RELEASE(flat);
    RELEASE(buffer);
    return ok;
}

static int newer_wish(LONG file) {
    AcquireSRWLockShared(&lock);
    int newer = wanted || file_number != file;
    ReleaseSRWLockShared(&lock);
    return newer;
}

// The picture at `ms`, or a little before it when getting there takes long.
static int take_picture(Pictures *p, uint64_t ms, uint8_t *to) {
    PROPVARIANT at;
    IMFSample *best = NULL;
    ULONGLONG began = GetTickCount64();
    PropVariantInit(&at);
    at.vt = VT_I8;
    at.hVal.QuadPart = (LONGLONG)(ms * 10000);
    if (FAILED(IMFSourceReader_SetCurrentPosition(p->reader, &GUID_NULL, &at))) return 0;
    for (int i = 0; i < 1000; i++) {
        DWORD stream = 0, flags = 0;
        LONGLONG time = 0;
        IMFSample *sample = NULL;
        if (FAILED(IMFSourceReader_ReadSample(p->reader, (DWORD)MF_SOURCE_READER_FIRST_VIDEO_STREAM, 0, &stream, &flags, &time, &sample))) break;
        if (flags & MF_SOURCE_READERF_CURRENTMEDIATYPECHANGED) read_format(p);
        if (sample) {
            RELEASE(best);
            best = sample;
            if (time + 400000 >= at.hVal.QuadPart || GetTickCount64() - began > DECODE_ON_MS || newer_wish(p->file)) break;
        }
        if (flags & (MF_SOURCE_READERF_ENDOFSTREAM | MF_SOURCE_READERF_ERROR)) break;
    }
    int ok = best && copy_frame(p, best, to);
    RELEASE(best);
    return ok;
}

static DWORD WINAPI work(LPVOID unused) {
    (void)unused;
    static uint8_t made[PICTURE_BYTES];
    Pictures p = {0};
    CoInitializeEx(NULL, COINIT_MULTITHREADED);
    for (;;) {
        DWORD why = WaitForSingleObject(wake, p.reader ? KEEP_OPEN_MS : INFINITE);
        AcquireSRWLockExclusive(&lock);
        int go = wanted && path;
        uint64_t ms = wanted_ms;
        LONG file = file_number;
        wanted = 0;
        wchar_t *from = NULL;
        HeaderPatch patch = {0};
        uint8_t *copy = NULL;
        int reopen = go && (!p.reader || p.file != file);
        if (reopen) {
            from = _wcsdup(path);
            copy = header_len ? malloc(header_len) : NULL;
            if (copy) {
                memcpy(copy, header, header_len);
                patch = (HeaderPatch){ copy, header_len, resume_at };
            }
        }
        ReleaseSRWLockExclusive(&lock);
        if (p.reader && (p.file != file || why == WAIT_TIMEOUT)) RELEASE(p.reader);
        if (reopen) {
            memset(&p, 0, sizeof(p));
            p.file = file;
            if (from) open_reader(&p, from, &patch);
            free(from);
            free(copy);
        }
        if (!go) continue;
        int ok = p.reader && take_picture(&p, ms, made);
        AcquireSRWLockExclusive(&lock);
        // A single place without a picture, such as the very end, says nothing about the others.
        if (file == file_number && (ok || !p.reader)) {
            answer = ok ? 1 : -1;
            picture_ms = ms;
            if (ok) memcpy(picture, made, PICTURE_BYTES);
        }
        ReleaseSRWLockExclusive(&lock);
    }
}

// Copies what is needed to open the same file once more. The caller frees `from` and `copy`. Returns 0 when there is none.
int kw_copy_open_file(wchar_t **from, HeaderPatch *patch, uint8_t **copy) {
    AcquireSRWLockShared(&lock);
    *from = path ? _wcsdup(path) : NULL;
    *copy = header_len ? malloc(header_len) : NULL;
    if (*copy) {
        memcpy(*copy, header, header_len);
        *patch = (HeaderPatch){ *copy, header_len, resume_at };
    }
    ReleaseSRWLockShared(&lock);
    return *from != NULL;
}

// The file that pictures come from, or NULL for none. It is opened with the first wish.
void kw_seek_picture_file(const wchar_t *from, const HeaderPatch *patch) {
    wchar_t *name = from ? _wcsdup(from) : NULL;
    uint8_t *copy = name && patch->len ? malloc(patch->len) : NULL;
    if (copy) memcpy(copy, patch->bytes, patch->len);
    AcquireSRWLockExclusive(&lock);
    free(path);
    free(header);
    path = name;
    header = copy;
    header_len = copy ? patch->len : 0;
    resume_at = copy ? patch->resume_at : 0;
    file_number++;
    wanted = answer = 0;
    ReleaseSRWLockExclusive(&lock);
    if (wake) SetEvent(wake);
}

void kineto_seek_picture_want(uint64_t ms) {
    if (!worker) {
        if (!wake) wake = CreateEventW(NULL, FALSE, FALSE, NULL);
        worker = wake ? CreateThread(NULL, 0, work, NULL, 0, NULL) : NULL;
        if (!worker) return;
        SetThreadPriority(worker, THREAD_PRIORITY_BELOW_NORMAL);
    }
    AcquireSRWLockExclusive(&lock);
    wanted = 1;
    wanted_ms = ms;
    ReleaseSRWLockExclusive(&lock);
    SetEvent(wake);
}

// 0 = nothing new, 1 = 320x180 RGBA copied out, with the place it was asked for, -1 = the file has no pictures.
int32_t kineto_seek_picture_take(uint8_t *out_ptr, size_t out_cap, uint64_t *out_ms) {
    AcquireSRWLockExclusive(&lock);
    int32_t rc = answer;
    answer = 0;
    if (rc == 1 && out_cap >= PICTURE_BYTES) {
        memcpy(out_ptr, picture, PICTURE_BYTES);
        *out_ms = picture_ms;
    }
    ReleaseSRWLockExclusive(&lock);
    return rc;
}
