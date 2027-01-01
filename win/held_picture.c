// Keeps the last picture on screen while the same file is opened again, such as for Anime4K.
#include "kineto_internal.h"

#define HELD_TIMER 1
#define HELD_LONGEST_MS 4000

static struct {
    HWND hwnd; // Covers the video window.
    uint8_t *pixels; // Blue, green, red, and an unused byte.
    int w, h;
    int top_down;
    double aspect; // Of the picture as it should look, or 0 when the pixels are already as they were drawn.
    ULONGLONG since;
    ULONGLONG ready; // When Windows drew the new session, or 0.
} held;

static void paint(HDC dc, int win_w, int win_h) {
    int w = win_w, h = win_h;
    if (held.aspect > 0) kw_fit_picture(kw_ctx.picture_fit, held.aspect, win_w, win_h, &w, &h);
    int x = (win_w - w) / 2, y = (win_h - h) / 2;
    BITMAPINFO bmi = {0};
    bmi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
    bmi.bmiHeader.biWidth = held.w;
    bmi.bmiHeader.biHeight = held.top_down ? -held.h : held.h;
    bmi.bmiHeader.biPlanes = 1;
    bmi.bmiHeader.biBitCount = 32;
    SetStretchBltMode(dc, HALFTONE);
    SetBrushOrgEx(dc, 0, 0, NULL);
    StretchDIBits(dc, x, y, w, h, 0, 0, held.w, held.h, held.pixels, &bmi, DIB_RGB_COLORS, SRCCOPY);
    // Only the bars, so that the picture does not flash.
    ExcludeClipRect(dc, x, y, x + w, y + h);
    PatBlt(dc, 0, 0, win_w, win_h, BLACKNESS);
}

int kw_holding(void) {
    return held.hwnd != NULL;
}

void kw_release_picture(void) {
    if (!held.hwnd) return;
    HWND gone = held.hwnd;
    held.hwnd = NULL;
    DestroyWindow(gone);
    free(held.pixels);
    held.pixels = NULL;
}

// Pulse's own renderer tells when it has drawn. Windows does not, so that is taken from the session.
static void look_for_new_picture(void) {
    ULONGLONG now = GetTickCount64();
    kw_pump_session();
    if (now - held.since > HELD_LONGEST_MS) {
        kw_release_picture();
    } else if (kw_ctx.has_session && !kw_a4k_running() && kw_ctx.starts_pending == 0 && !kw_ctx.seek_active && !kw_ctx.seek_queued) {
        if (!held.ready) held.ready = now;
        else if (now - held.ready > 100) kw_release_picture();
    }
}

static LRESULT CALLBACK held_wndproc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    switch (msg) {
        case WM_NCHITTEST:
            return HTTRANSPARENT; // The video window handles the mouse.
        case WM_ERASEBKGND:
            return 1;
        case WM_TIMER:
            look_for_new_picture();
            return 0;
        case WM_PAINT: {
            PAINTSTRUCT ps;
            RECT rc;
            GetClientRect(hwnd, &rc);
            HDC dc = BeginPaint(hwnd, &ps);
            if (held.pixels) paint(dc, rc.right, rc.bottom);
            EndPaint(hwnd, &ps);
            return 0;
        }
        default:
            return DefWindowProcW(hwnd, msg, wp, lp);
    }
}

// What the renderer of Windows shows, as large as it is drawn.
static int take_from_windows(void) {
    BITMAPINFOHEADER head = {0};
    head.biSize = sizeof(head);
    BYTE *bits = NULL;
    DWORD size = 0;
    LONGLONG at = 0;
    if (!kw_ctx.video_display || FAILED(IMFVideoDisplayControl_GetCurrentImage(kw_ctx.video_display, &head, &bits, &size, &at))) return 0;
    held.w = head.biWidth;
    held.h = head.biHeight < 0 ? -head.biHeight : head.biHeight;
    held.top_down = head.biHeight < 0;
    size_t bytes = (size_t)held.w * (size_t)held.h * 4;
    if (bits && head.biBitCount == 32 && held.w > 0 && held.h > 0 && size >= bytes) held.pixels = malloc(bytes);
    if (held.pixels) memcpy(held.pixels, bits, bytes);
    CoTaskMemFree(bits);
    // It has the black bars in it.
    held.aspect = 0;
    return held.pixels != NULL;
}

// Call before the open file is opened again. The picture goes once there is a new one.
void kineto_mf_hold_picture(void) {
    held.ready = 0;
    held.since = GetTickCount64();
    if (held.hwnd || !kw_ctx.has_session || !kw_ctx.has_video || !IsWindowVisible(kw_ctx.video_hwnd)) return;
    if (kw_a4k_running()) {
        held.pixels = kw_a4k_picture(&held.w, &held.h);
        held.top_down = 1;
        if (!held.pixels) return;
        held.aspect = (double)held.w / (double)held.h;
    } else if (!take_from_windows()) {
        return;
    }
    static int registered = 0;
    HINSTANCE hinst = GetModuleHandleW(NULL);
    if (!registered) {
        WNDCLASSW wc = {0};
        wc.lpfnWndProc = held_wndproc;
        wc.hInstance = hinst;
        wc.lpszClassName = L"KinetoHeldPicture";
        RegisterClassW(&wc);
        registered = 1;
    }
    RECT rc = {0};
    GetClientRect(kw_ctx.video_hwnd, &rc);
    held.hwnd = CreateWindowExW(WS_EX_NOPARENTNOTIFY, L"KinetoHeldPicture", L"", WS_CHILD | WS_VISIBLE, 0, 0, rc.right, rc.bottom, kw_ctx.video_hwnd, NULL, hinst, NULL);
    if (!held.hwnd) {
        free(held.pixels);
        held.pixels = NULL;
        return;
    }
    SetWindowPos(held.hwnd, HWND_TOP, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
    SetTimer(held.hwnd, HELD_TIMER, 30, NULL);
    UpdateWindow(held.hwnd);
}

void kw_size_held_picture(int w, int h) {
    if (held.hwnd) SetWindowPos(held.hwnd, NULL, 0, 0, w, h, SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOMOVE);
}
