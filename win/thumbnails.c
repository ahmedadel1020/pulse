// Pictures of files from the Windows shell, one at a time on a worker thread, because decoding a
// frame of a large movie can take longer than a UI frame.
#include "kineto_internal.h"

enum { THUMB_IDLE = 0, THUMB_BUSY = 1, THUMB_READY = 2, THUMB_FAILED = 3 };
static volatile LONG g_thumb_state = THUMB_IDLE;
static wchar_t g_thumb_path[1024];
static uint8_t g_thumb_rgba[KINETO_THUMB_W * KINETO_THUMB_H * 4];

static int render_thumbnail(void) {
    int ok = 0;
    IShellItemImageFactory *factory = NULL;
    HBITMAP bmp = NULL;
    if (FAILED(SHCreateItemFromParsingName(g_thumb_path, NULL, &IID_IShellItemImageFactory, (void **)&factory))) return 0;
    SIZE want = { 480, 480 };
    HRESULT hr = IShellItemImageFactory_GetImage(factory, want, SIIGBF_THUMBNAILONLY, &bmp);
    IShellItemImageFactory_Release(factory);
    if (FAILED(hr) || !bmp) return 0;

    BITMAP info = {0};
    GetObjectW(bmp, sizeof(info), &info);
    BITMAPINFO bmi = {0};
    bmi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
    bmi.bmiHeader.biWidth = KINETO_THUMB_W;
    bmi.bmiHeader.biHeight = -KINETO_THUMB_H;
    bmi.bmiHeader.biPlanes = 1;
    bmi.bmiHeader.biBitCount = 32;
    bmi.bmiHeader.biCompression = BI_RGB;
    void *bits = NULL;
    HDC src = CreateCompatibleDC(NULL);
    HDC dst = CreateCompatibleDC(NULL);
    HBITMAP out = CreateDIBSection(NULL, &bmi, DIB_RGB_COLORS, &bits, NULL, 0);
    // The largest part from the middle with the shape of the picture.
    int w = info.bmWidth, h = info.bmWidth * KINETO_THUMB_H / KINETO_THUMB_W;
    if (h > info.bmHeight) { h = info.bmHeight; w = h * KINETO_THUMB_W / KINETO_THUMB_H; }
    if (src && dst && out && bits && w > 0 && h > 0) {
        HGDIOBJ old_src = SelectObject(src, bmp);
        HGDIOBJ old_dst = SelectObject(dst, out);
        SetStretchBltMode(dst, HALFTONE);
        SetBrushOrgEx(dst, 0, 0, NULL);
        ok = StretchBlt(dst, 0, 0, KINETO_THUMB_W, KINETO_THUMB_H, src,
            (info.bmWidth - w) / 2, (info.bmHeight - h) / 2, w, h, SRCCOPY) != 0;
        GdiFlush();
        const uint8_t *in = (const uint8_t *)bits;
        for (int i = 0; ok && i < KINETO_THUMB_W * KINETO_THUMB_H; i++) {
            g_thumb_rgba[i * 4 + 0] = in[i * 4 + 2];
            g_thumb_rgba[i * 4 + 1] = in[i * 4 + 1];
            g_thumb_rgba[i * 4 + 2] = in[i * 4 + 0];
            g_thumb_rgba[i * 4 + 3] = 255;
        }
        SelectObject(src, old_src);
        SelectObject(dst, old_dst);
    }
    if (out) DeleteObject(out);
    if (src) DeleteDC(src);
    if (dst) DeleteDC(dst);
    DeleteObject(bmp);
    return ok;
}

static DWORD WINAPI thumb_worker(LPVOID arg) {
    (void)arg;
    HRESULT co = CoInitializeEx(NULL, COINIT_APARTMENTTHREADED);
    int ok = render_thumbnail();
    if (SUCCEEDED(co)) CoUninitialize();
    InterlockedExchange(&g_thumb_state, ok ? THUMB_READY : THUMB_FAILED);
    return 0;
}

// Start loading a thumbnail. Returns 1 when accepted, 0 while another request is pending.
int32_t kineto_thumb_request(const uint8_t *path_ptr, size_t path_len) {
    if (InterlockedCompareExchange(&g_thumb_state, THUMB_BUSY, THUMB_IDLE) != THUMB_IDLE) return 0;
    HANDLE th = NULL;
    if (kw_utf8_to_wide(path_ptr, path_len, g_thumb_path, 1024)) {
        // Shell parsing names only accept backslashes.
        for (wchar_t *c = g_thumb_path; *c; c++) if (*c == L'/') *c = L'\\';
        th = CreateThread(NULL, 0, thumb_worker, NULL, 0, NULL);
    }
    if (th) CloseHandle(th);
    else InterlockedExchange(&g_thumb_state, THUMB_FAILED);
    return 1;
}

// Collect the pending request: 0 = still loading or none, 1 = 320x180 RGBA copied out, -1 = no thumbnail.
int32_t kineto_thumb_take(uint8_t *out_ptr, size_t out_cap) {
    LONG st = InterlockedCompareExchange(&g_thumb_state, 0, 0);
    if (st != THUMB_READY && st != THUMB_FAILED) return 0;
    int32_t rc = -1;
    if (st == THUMB_READY && out_ptr && out_cap >= sizeof(g_thumb_rgba)) {
        memcpy(out_ptr, g_thumb_rgba, sizeof(g_thumb_rgba));
        rc = 1;
    }
    InterlockedExchange(&g_thumb_state, THUMB_IDLE);
    return rc;
}
