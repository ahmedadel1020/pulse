// Opens web links on a worker thread, because a server may take seconds to answer. Only the newest link is kept.
#include "kineto_internal.h"

typedef struct {
    LONG refs; // The worker has one while it runs.
    HANDLE done;
    HRESULT hr;
    IMFMediaSource *source;
    wchar_t url[2048];
} LinkJob;

static LinkJob *g_link;

int kw_is_link(const wchar_t *path) {
    return _wcsnicmp(path, L"http://", 7) == 0 || _wcsnicmp(path, L"https://", 8) == 0;
}

static void release_job(LinkJob *job) {
    if (!job || InterlockedDecrement(&job->refs) != 0) return;
    if (job->source) {
        IMFMediaSource_Shutdown(job->source);
        IMFMediaSource_Release(job->source);
    }
    CloseHandle(job->done);
    free(job);
}

static DWORD WINAPI link_worker(LPVOID arg) {
    LinkJob *job = (LinkJob *)arg;
    HRESULT com = CoInitializeEx(NULL, COINIT_MULTITHREADED);
    IMFSourceResolver *resolver = NULL;
    IUnknown *found = NULL;
    HRESULT hr = MFCreateSourceResolver(&resolver);
    if (SUCCEEDED(hr)) {
        MF_OBJECT_TYPE type = MF_OBJECT_INVALID;
        hr = IMFSourceResolver_CreateObjectFromURL(resolver, job->url,
            MF_RESOLUTION_MEDIASOURCE | MF_RESOLUTION_CONTENT_DOES_NOT_HAVE_TO_MATCH_EXTENSION_OR_MIME_TYPE, NULL, &type, &found);
        IMFSourceResolver_Release(resolver);
    }
    if (found) {
        hr = IUnknown_QueryInterface(found, &IID_IMFMediaSource, (void **)&job->source);
        IUnknown_Release(found);
    }
    job->hr = SUCCEEDED(hr) && !job->source ? E_FAIL : hr;
    SetEvent(job->done);
    release_job(job);
    if (SUCCEEDED(com)) CoUninitialize();
    return 0;
}

void kw_forget_link(void) {
    release_job(g_link);
    g_link = NULL;
}

// Starts to open `url` unless that is under way already. Returns whether it was.
static int start_link(const wchar_t *url) {
    if (g_link && wcscmp(g_link->url, url) == 0) return 1;
    kw_forget_link();
    LinkJob *job = (LinkJob *)calloc(1, sizeof(LinkJob));
    if (!job) return 0;
    job->refs = 2;
    job->hr = E_PENDING;
    wcsncpy(job->url, url, 2047);
    job->done = CreateEventW(NULL, TRUE, FALSE, NULL);
    HANDLE thread = job->done ? CreateThread(NULL, 0, link_worker, job, 0, NULL) : NULL;
    if (!thread) {
        if (job->done) CloseHandle(job->done);
        free(job);
        return 0;
    }
    CloseHandle(thread);
    g_link = job;
    return 0;
}

static void explain_failure(HRESULT hr) {
    if (hr == MF_E_UNSUPPORTED_BYTESTREAM_TYPE || hr == MF_E_UNSUPPORTED_SCHEME || hr == MF_E_INVALID_FORMAT || hr == MF_E_UNSUPPORTED_FORMAT) {
        kw_set_last_error_str("This link does not lead to a video or music file that Windows can play");
    } else {
        kw_set_last_error_str("The link did not open. Check the address and your connection");
    }
}

// 0 while the link is being opened, which the first call starts, 1 when `kineto_mf_open` can open it at
// once, and -1 when it failed.
int32_t kineto_link_state(const uint8_t *url_ptr, size_t url_len) {
    wchar_t url[2048];
    kw_ensure_init();
    if (!kw_utf8_to_wide(url_ptr, url_len, url, 2048)) {
        kw_set_last_error_str("The address is too long");
        return -1;
    }
    if (!start_link(url)) {
        if (g_link) return 0;
        kw_set_last_error_str("The link did not open");
        return -1;
    }
    if (WaitForSingleObject(g_link->done, 0) != WAIT_OBJECT_0) return 0;
    if (SUCCEEDED(g_link->hr)) return 1;
    explain_failure(g_link->hr);
    kw_forget_link(); // The next call tries again.
    return -1;
}

int32_t kineto_link_busy(void) {
    return g_link && WaitForSingleObject(g_link->done, 0) != WAIT_OBJECT_0;
}

// Opens a link that has just worked, waiting for it.
void kineto_link_prepare(const uint8_t *url_ptr, size_t url_len) {
    wchar_t url[2048];
    if (!kw_utf8_to_wide(url_ptr, url_len, url, 2048)) return;
    start_link(url);
    if (g_link) WaitForSingleObject(g_link->done, 8000);
}

// Hands over the source behind a link. When a file is opened twice in a row, for other sound for example, the
// second time waits for the server here.
HRESULT kw_take_link(const wchar_t *url, IMFMediaSource **out) {
    *out = NULL;
    start_link(url);
    if (!g_link) return E_OUTOFMEMORY;
    HRESULT hr = WaitForSingleObject(g_link->done, 8000) == WAIT_OBJECT_0 ? g_link->hr : E_PENDING;
    if (SUCCEEDED(hr)) {
        *out = g_link->source;
        g_link->source = NULL;
    } else {
        explain_failure(hr);
    }
    kw_forget_link();
    return hr;
}
