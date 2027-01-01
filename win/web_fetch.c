// Gets one small text from the web at a time, on a worker thread. A new request replaces the one before.
#include "kineto_internal.h"
#include <winhttp.h>

#define MOST_BYTES (4u << 20)

typedef struct {
    LONG refs; // The worker has one while it runs.
    HANDLE done;
    uint8_t *bytes;
    DWORD size;
    int ok;
    wchar_t url[4096]; // Addresses of add-ons hold settings and may be long.
} WebJob;

static WebJob *g_web;

static void release_job(WebJob *job) {
    if (!job || InterlockedDecrement(&job->refs) != 0) return;
    CloseHandle(job->done);
    free(job->bytes);
    free(job);
}

static int read_all(HINTERNET req, WebJob *job) {
    DWORD got = 0;
    job->bytes = malloc(MOST_BYTES);
    if (!job->bytes) return 0;
    while (WinHttpReadData(req, job->bytes + job->size, MOST_BYTES - job->size, &got)) {
        if (!got) return job->size > 0;
        job->size += got;
        if (job->size == MOST_BYTES) return 0;
    }
    return 0;
}

static int fetch(WebJob *job) {
    wchar_t host[256];
    URL_COMPONENTS url = {0};
    url.dwStructSize = sizeof(url);
    url.lpszHostName = host;
    url.dwHostNameLength = 256;
    url.dwUrlPathLength = url.dwExtraInfoLength = (DWORD)-1;
    if (!WinHttpCrackUrl(job->url, 0, 0, &url) || !url.lpszUrlPath) return 0;
    int ok = 0;
    DWORD status = 0, len = sizeof(status), unpack = WINHTTP_DECOMPRESSION_FLAG_ALL;
    HINTERNET net = WinHttpOpen(L"Pulse", WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY, NULL, NULL, 0);
    HINTERNET conn = net ? WinHttpConnect(net, host, url.nPort, 0) : NULL;
    HINTERNET req = conn ? WinHttpOpenRequest(conn, L"GET", url.lpszUrlPath, NULL, WINHTTP_NO_REFERER, WINHTTP_DEFAULT_ACCEPT_TYPES,
        url.nScheme == INTERNET_SCHEME_HTTPS ? WINHTTP_FLAG_SECURE : 0) : NULL;
    if (req) {
        WinHttpSetTimeouts(req, 8000, 8000, 8000, 15000);
        WinHttpSetOption(req, WINHTTP_OPTION_DECOMPRESSION, &unpack, sizeof(unpack));
        ok = WinHttpSendRequest(req, WINHTTP_NO_ADDITIONAL_HEADERS, 0, NULL, 0, 0, 0) && WinHttpReceiveResponse(req, NULL) &&
            WinHttpQueryHeaders(req, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER, NULL, &status, &len, NULL) &&
            status == 200 && read_all(req, job);
        WinHttpCloseHandle(req);
    }
    if (conn) WinHttpCloseHandle(conn);
    if (net) WinHttpCloseHandle(net);
    return ok;
}

static DWORD WINAPI web_worker(LPVOID arg) {
    WebJob *job = (WebJob *)arg;
    job->ok = fetch(job);
    SetEvent(job->done);
    release_job(job);
    return 0;
}

void kineto_web_start(const uint8_t *url_ptr, size_t url_len) {
    release_job(g_web);
    g_web = NULL;
    WebJob *job = (WebJob *)calloc(1, sizeof(WebJob));
    if (!job) return;
    job->refs = 2;
    job->done = CreateEventW(NULL, TRUE, FALSE, NULL);
    HANDLE thread = job->done && kw_utf8_to_wide(url_ptr, url_len, job->url, 4096) ? CreateThread(NULL, 0, web_worker, job, 0, NULL) : NULL;
    if (!thread) {
        if (job->done) CloseHandle(job->done);
        free(job);
        return;
    }
    CloseHandle(thread);
    g_web = job;
}

// 0 while the request runs, 1 when it has worked, and -1 when it has failed or there is none.
int32_t kineto_web_state(void) {
    if (!g_web) return -1;
    if (WaitForSingleObject(g_web->done, 0) != WAIT_OBJECT_0) return 0;
    return g_web->ok ? 1 : -1;
}

// Hands over what has arrived as UTF-8 and forgets it. Returns its length, or a negative number.
int32_t kineto_web_take(uint8_t *out_ptr, size_t out_cap) {
    int32_t size = -1;
    if (kineto_web_state() == 1 && out_ptr && g_web->size <= out_cap) {
        memcpy(out_ptr, g_web->bytes, g_web->size);
        size = kw_make_utf8(out_ptr, g_web->size, out_cap);
    }
    release_job(g_web);
    g_web = NULL;
    return size;
}

// Writes what has arrived to a new file, in a folder that is made for it, and forgets it.
int32_t kineto_web_save(const uint8_t *path_ptr, size_t path_len) {
    wchar_t path[1024], dir[1024];
    int32_t ok = 0;
    if (kineto_web_state() == 1 && kw_utf8_to_wide(path_ptr, path_len, path, 1024)) {
        wcscpy_s(dir, 1024, path);
        wchar_t *end = wcsrchr(dir, L'\\');
        if (end) *end = 0;
        CreateDirectoryW(dir, NULL);
        HANDLE file = CreateFileW(path, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
        DWORD wrote = 0;
        if (file != INVALID_HANDLE_VALUE) {
            ok = WriteFile(file, g_web->bytes, g_web->size, &wrote, NULL) && wrote == g_web->size;
            CloseHandle(file);
            if (!ok) DeleteFileW(path);
        }
    }
    release_job(g_web);
    g_web = NULL;
    return ok;
}
