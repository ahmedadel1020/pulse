// Looks for a newer Pulse on GitHub, downloads its installer, checks it, and runs it.
// The work happens on one thread at a time; the UI thread only reads `state` and, once it is set, `found`.
#include "kineto_internal.h"
#include <shellapi.h>
#include <winhttp.h>
#include <bcrypt.h>

#define HOST L"github.com"
#define REPO L"/ahmedadel1020/pulse"
#define MAX_SETUP_BYTES (300u * 1024 * 1024)

enum { UP_IDLE, UP_CHECKING, UP_NEWEST, UP_AVAILABLE, UP_DOWNLOADING, UP_READY, UP_FAILED };

typedef struct { unsigned part[3]; } Version;

static volatile LONG state = UP_IDLE;
static volatile LONG percent;
static Version found;
static wchar_t setup_path[MAX_PATH + 64];
static HANDLE running_mutex;

static int newer(Version a, Version b) {
    for (int i = 0; i < 3; i++) if (a.part[i] != b.part[i]) return a.part[i] > b.part[i];
    return 0;
}

static Version own_version(void) {
    Version v = {{0, 0, 0}};
    wchar_t exe[MAX_PATH];
    DWORD n = GetModuleFileNameW(NULL, exe, MAX_PATH);
    if (!n || n >= MAX_PATH) return v;
    DWORD unused, size = GetFileVersionInfoSizeW(exe, &unused);
    void *data = size ? malloc(size) : NULL;
    VS_FIXEDFILEINFO *info; UINT len;
    if (data && GetFileVersionInfoW(exe, 0, size, data) && VerQueryValueW(data, L"\\", (void **)&info, &len)) {
        v.part[0] = HIWORD(info->dwFileVersionMS);
        v.part[1] = LOWORD(info->dwFileVersionMS);
        v.part[2] = HIWORD(info->dwFileVersionLS);
    }
    free(data);
    return v;
}

// Whether the installer put this copy here. It does not replace others, but puts a new one beside them.
int32_t kineto_update_installed(void) {
    wchar_t path[MAX_PATH];
    DWORD n = GetModuleFileNameW(NULL, path, MAX_PATH);
    if (!n || n >= MAX_PATH) return 0;
    wchar_t *name = wcsrchr(path, L'\\');
    if (!name || name + 14 >= path + MAX_PATH) return 0;
    wcscpy(name + 1, L"unins000.exe");
    return GetFileAttributesW(path) != INVALID_FILE_ATTRIBUTES;
}

// Reads exactly "X.Y.Z" and nothing after it.
static int parse_version(const wchar_t *s, Version *v) {
    for (int i = 0; i < 3; i++) {
        unsigned n = 0; int digits = 0;
        for (; *s >= L'0' && *s <= L'9'; s++) { n = n * 10 + (unsigned)(*s - L'0'); if (++digits > 5) return 0; }
        if (!digits || (i < 2 && *s++ != L'.')) return 0;
        v->part[i] = n;
    }
    return *s == 0;
}

static HINTERNET request(HINTERNET conn, const wchar_t *path, int follow, DWORD *status) {
    HINTERNET req = WinHttpOpenRequest(conn, L"GET", path, NULL, WINHTTP_NO_REFERER, WINHTTP_DEFAULT_ACCEPT_TYPES, WINHTTP_FLAG_SECURE);
    if (!req) return NULL;
    // By default WinHTTP refuses to be sent from https to http.
    DWORD never = WINHTTP_OPTION_REDIRECT_POLICY_NEVER, len = sizeof(*status);
    if (!follow) WinHttpSetOption(req, WINHTTP_OPTION_REDIRECT_POLICY, &never, sizeof(never));
    if (WinHttpSendRequest(req, WINHTTP_NO_ADDITIONAL_HEADERS, 0, NULL, 0, 0, 0) && WinHttpReceiveResponse(req, NULL) &&
        WinHttpQueryHeaders(req, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER, NULL, status, &len, NULL)) return req;
    WinHttpCloseHandle(req);
    return NULL;
}

// The address of the latest release ends in its version.
static int latest_version(HINTERNET conn, Version *v) {
    DWORD status = 0;
    HINTERNET req = request(conn, REPO L"/releases/latest", 0, &status);
    if (!req) return 0;
    wchar_t to[512]; DWORD size = sizeof(to); int ok = 0;
    if (status >= 300 && status < 400 && WinHttpQueryHeaders(req, WINHTTP_QUERY_LOCATION, NULL, to, &size, NULL)) {
        const wchar_t *start = L"https://" HOST REPO L"/releases/tag/v";
        ok = !wcsncmp(to, start, wcslen(start)) && parse_version(to + wcslen(start), v);
    }
    WinHttpCloseHandle(req);
    return ok;
}

// The checksum that the release lists for `name`.
static int listed_hash(HINTERNET conn, const wchar_t *folder, const char *name, uint8_t out[32]) {
    wchar_t path[256];
    swprintf(path, 256, L"%lsSHA256SUMS.txt", folder);
    DWORD status = 0, got = 0, len = 0;
    HINTERNET req = request(conn, path, 1, &status);
    if (!req) return 0;
    char text[8192];
    if (status == 200) while (len < sizeof(text) - 1 && WinHttpReadData(req, text + len, sizeof(text) - 1 - len, &got) && got) len += got;
    WinHttpCloseHandle(req);
    text[len] = 0;
    for (char *line = strtok(text, "\r\n"); line; line = strtok(NULL, "\r\n")) {
        if (strlen(line) < 67 || strcmp(line + 66, name)) continue;
        for (int i = 0; i < 32; i++) {
            unsigned byte;
            if (sscanf(line + i * 2, "%2x", &byte) != 1) return 0;
            out[i] = (uint8_t)byte;
        }
        return 1;
    }
    return 0;
}

static int file_matches(const wchar_t *path, const uint8_t want[32]) {
    HANDLE f = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
    if (f == INVALID_HANDLE_VALUE) return 0;
    BCRYPT_ALG_HANDLE alg = NULL; BCRYPT_HASH_HANDLE hash = NULL;
    uint8_t got[32], *buf = malloc(1 << 16); DWORD n = 0; int ok = 0;
    if (buf && !BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, NULL, 0) && !BCryptCreateHash(alg, &hash, NULL, 0, NULL, 0, 0)) {
        ok = 1;
        for (;;) {
            if (!ReadFile(f, buf, 1 << 16, &n, NULL)) { ok = 0; break; }
            if (!n) break;
            if (BCryptHashData(hash, buf, n, 0)) { ok = 0; break; }
        }
        ok = ok && !BCryptFinishHash(hash, got, 32, 0) && !memcmp(got, want, 32);
    }
    if (hash) BCryptDestroyHash(hash);
    if (alg) BCryptCloseAlgorithmProvider(alg, 0);
    free(buf);
    CloseHandle(f);
    return ok;
}

static int download(HINTERNET conn, const wchar_t *from, const wchar_t *to) {
    DWORD status = 0, total = 0, len = sizeof(total), got = 0, wrote, sum = 0;
    HINTERNET req = request(conn, from, 1, &status);
    if (!req) return 0;
    WinHttpQueryHeaders(req, WINHTTP_QUERY_CONTENT_LENGTH | WINHTTP_QUERY_FLAG_NUMBER, NULL, &total, &len, NULL);
    HANDLE f = status == 200 ? CreateFileW(to, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, 0, NULL) : INVALID_HANDLE_VALUE;
    uint8_t *buf = malloc(1 << 16);
    int ok = buf && f != INVALID_HANDLE_VALUE;
    while (ok) {
        ok = WinHttpReadData(req, buf, 1 << 16, &got);
        if (!ok || !got) break;
        sum += got;
        ok = sum <= MAX_SETUP_BYTES && WriteFile(f, buf, got, &wrote, NULL) && wrote == got;
        if (total) InterlockedExchange(&percent, (LONG)((uint64_t)sum * 100 / total));
    }
    free(buf);
    if (f != INVALID_HANDLE_VALUE) CloseHandle(f);
    WinHttpCloseHandle(req);
    return ok && sum > 0;
}

// Finds the folder for downloads and empties it of installers other than `keep`.
static int updates_folder(wchar_t *out, const wchar_t *keep) {
    wchar_t base[MAX_PATH], find[MAX_PATH + 32], old[MAX_PATH * 2];
    if (FAILED(SHGetFolderPathW(NULL, CSIDL_LOCAL_APPDATA, NULL, 0, base)) || wcslen(base) > MAX_PATH - 80) return 0;
    swprintf(out, MAX_PATH, L"%ls\\Pulse", base);
    CreateDirectoryW(out, NULL);
    wcscat(out, L"\\Updates");
    CreateDirectoryW(out, NULL);
    swprintf(find, MAX_PATH + 32, L"%ls\\pulse-v*-setup.*", out);
    WIN32_FIND_DATAW e;
    HANDLE h = FindFirstFileW(find, &e);
    if (h != INVALID_HANDLE_VALUE) {
        do {
            if (keep && !wcscmp(e.cFileName, keep)) continue;
            swprintf(old, MAX_PATH * 2, L"%ls\\%ls", out, e.cFileName);
            DeleteFileW(old);
        } while (FindNextFileW(h, &e));
        FindClose(h);
    }
    return 1;
}

static int fetch_setup(HINTERNET conn, Version v) {
    wchar_t name[64], release[128], from[256], folder[MAX_PATH], part[MAX_PATH + 64]; char ascii[64]; uint8_t want[32];
    swprintf(name, 64, L"pulse-v%u.%u.%u-setup.exe", v.part[0], v.part[1], v.part[2]);
    snprintf(ascii, 64, "pulse-v%u.%u.%u-setup.exe", v.part[0], v.part[1], v.part[2]);
    swprintf(release, 128, REPO L"/releases/download/v%u.%u.%u/", v.part[0], v.part[1], v.part[2]);
    if (!updates_folder(folder, name) || !listed_hash(conn, release, ascii, want)) return 0;
    swprintf(setup_path, MAX_PATH + 64, L"%ls\\%ls", folder, name);
    if (file_matches(setup_path, want)) return 1;
    swprintf(from, 256, L"%ls%ls", release, name);
    swprintf(part, MAX_PATH + 64, L"%ls\\%ls.part", folder, name);
    if (download(conn, from, part) && file_matches(part, want) && MoveFileExW(part, setup_path, MOVEFILE_REPLACE_EXISTING)) return 1;
    DeleteFileW(part);
    return 0;
}

static DWORD WINAPI worker(void *unused) {
    (void)unused;
    LONG end = UP_FAILED;
    Version v;
    HINTERNET net = WinHttpOpen(L"Pulse", WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY, NULL, NULL, 0);
    HINTERNET conn = net ? WinHttpConnect(net, HOST, INTERNET_DEFAULT_HTTPS_PORT, 0) : NULL;
    if (net) WinHttpSetTimeouts(net, 15000, 15000, 15000, 30000);
    if (conn && latest_version(conn, &v)) {
        if (!newer(v, own_version())) {
            wchar_t folder[MAX_PATH];
            updates_folder(folder, NULL);
            end = UP_NEWEST;
        } else {
            found = v;
            InterlockedExchange(&state, UP_DOWNLOADING);
            // The user can still get it from the page.
            end = fetch_setup(conn, v) ? UP_READY : UP_AVAILABLE;
        }
    }
    if (conn) WinHttpCloseHandle(conn);
    if (net) WinHttpCloseHandle(net);
    InterlockedExchange(&state, end);
    return 0;
}

void kineto_update_check(void) {
    LONG now = state;
    if (now == UP_CHECKING || now == UP_DOWNLOADING || now == UP_READY) return;
    percent = 0;
    InterlockedExchange(&state, UP_CHECKING);
    HANDLE t = CreateThread(NULL, 0, worker, NULL, 0, NULL);
    if (t) CloseHandle(t); else InterlockedExchange(&state, UP_FAILED);
}

int32_t kineto_update_state(void) { return state; }
int32_t kineto_update_percent(void) { return percent; }

// Packs X.Y.Z into one number. `which` is 0 for this Pulse and 1 for the one that was found.
uint64_t kineto_update_version(int32_t which) {
    Version v = which ? found : own_version();
    return ((uint64_t)v.part[0] << 40) | ((uint64_t)v.part[1] << 20) | v.part[2];
}

// Lets other copies of Pulse see that this one is open.
void kineto_update_mark_running(void) {
    if (!running_mutex) running_mutex = CreateMutexW(NULL, FALSE, L"Local\\PulseMediaPlayerRunning");
}

// The installer closes every open Pulse, so it must wait while there is another.
int32_t kineto_update_others_open(void) {
    if (!running_mutex) return 0;
    CloseHandle(running_mutex);
    running_mutex = NULL;
    HANDLE other = OpenMutexW(SYNCHRONIZE, FALSE, L"Local\\PulseMediaPlayerRunning");
    if (other) CloseHandle(other);
    kineto_update_mark_running();
    return other != NULL;
}

// Starts the installer. Pulse must exit right after this.
int32_t kineto_update_install(int32_t relaunch) {
    if (state != UP_READY || kineto_update_others_open()) return 0;
    wchar_t cmd[MAX_PATH + 256];
    swprintf(cmd, MAX_PATH + 256, L"\"%ls\" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART%ls", setup_path, relaunch ? L" /RELAUNCH=1" : L"");
    STARTUPINFOW si = {0}; PROCESS_INFORMATION pi;
    si.cb = sizeof(si);
    if (!CreateProcessW(setup_path, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi)) return 0;
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 1;
}

void kineto_update_open_page(void) {
    ShellExecuteW(NULL, L"open", L"https://" HOST REPO L"/releases/latest", NULL, NULL, SW_SHOWNORMAL);
}
