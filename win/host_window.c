// Pulse's main window, which Blood's `ui` creates: finding it, its drag strip, and pointer zones.
#include "kineto_internal.h"

// Exported by Blood's `ui` Windows host for `Toolbar.Unified` windows.
extern uint32_t blood_win_set_titlebar(
    void *hwnd, float height_pt, uint32_t flags,
    const float *client_rects_xywh, uint32_t rect_count
);
#define KINETO_TITLEBAR_NO_F11 0x4u

static BOOL CALLBACK find_host_enum_cb(HWND hwnd, LPARAM lp) {
    DWORD pid = 0;
    GetWindowThreadProcessId(hwnd, &pid);
    if (pid != GetCurrentProcessId()) return TRUE;
    if (!IsWindowVisible(hwnd)) return TRUE;
    if (hwnd == kw_ctx.video_hwnd || hwnd == kw_ctx.sub_hwnd) return TRUE;
    wchar_t title[128];
    title[0] = L'\0';
    GetWindowTextW(hwnd, title, 128);
    if (wcsncmp(title, L"Pulse", 5) == 0) {
        HWND *out = (HWND *)lp;
        *out = hwnd;
        return FALSE;
    }
    return TRUE;
}

HWND kw_find_host_hwnd(void) {
    if (kw_ctx.host_hwnd && IsWindow(kw_ctx.host_hwnd)) {
        return kw_ctx.host_hwnd;
    }
    HWND found = NULL;
    EnumWindows(find_host_enum_cb, (LPARAM)&found);
    kw_ctx.host_hwnd = found;
    return found;
}

int kw_window_dpi(HWND hwnd) {
    UINT dpi = GetDpiForWindow(hwnd);
    return dpi ? (int)dpi : 96;
}

float kw_window_scale(HWND hwnd) {
    return (float)kw_window_dpi(hwnd) / 96.0f;
}

// Set the draggable title strip height and the clickable [x, y, w, h] controls inside it.
void kineto_sync_titlebar(float height, const float *rects, size_t rect_floats) {
    HWND host = kw_find_host_hwnd();
    if (!host) return;
    int count = (int)(rect_floats / 4);
    if (count > KINETO_MAX_HOLES) count = KINETO_MAX_HOLES;
    size_t bytes = (size_t)count * 4 * sizeof(float);
    if (height == kw_ctx.title_h && count == kw_ctx.title_rect_count &&
        (bytes == 0 || memcmp(kw_ctx.title_rects, rects, bytes) == 0)) {
        return;
    }
    if (!blood_win_set_titlebar(host, height, KINETO_TITLEBAR_NO_F11, count ? rects : NULL, (uint32_t)count)) return;
    if (bytes > 0) memcpy(kw_ctx.title_rects, rects, bytes);
    kw_ctx.title_h = height;
    kw_ctx.title_rect_count = count;
}

// Returns 1 while the cursor is in the top strip of the host, where frameless window buttons appear.
int32_t kineto_cursor_in_title(void) {
    POINT pt = {0};
    HWND host = kw_find_host_hwnd();
    if (!host || !GetCursorPos(&pt)) return 0;
    RECT rc = {0};
    GetClientRect(host, &rc);
    ScreenToClient(host, &pt);
    return pt.x >= 0 && pt.x < rc.right && pt.y >= 0 && pt.y < MulDiv(56, kw_window_dpi(host), 96);
}

// Returns 1 when the cursor is inside the top or bottom reveal edge zone of Kineto's window
// (so fullscreen menus appear only when touching the top/bottom edges, not from center movement).
int32_t kineto_poll_cursor_moved(void) {
    POINT pt = {0};
    if (!GetCursorPos(&pt)) return 0;
    HWND host = kw_find_host_hwnd();
    if (!host) return 0;
    RECT rc = {0};
    GetClientRect(host, &rc);
    POINT tl = { rc.left, rc.top };
    POINT br = { rc.right, rc.bottom };
    ClientToScreen(host, &tl);
    ClientToScreen(host, &br);
    if (pt.x < tl.x || pt.x > br.x || pt.y < tl.y || pt.y > br.y) {
        return 0;
    }
    float s = kw_window_scale(host);
    int top_zone = (int)(72.0f * s);
    int bot_zone = (int)(116.0f * s);
    if (pt.y <= tl.y + top_zone || pt.y >= br.y - bot_zone) {
        return 1;
    }
    return 0;
}

// Milliseconds since the last input while the pointer is over the right `width` points of the host, where
// the side panel is, or -1 when it is elsewhere. Input covers the wheel, which does not move the pointer.
int32_t kineto_right_edge_idle_ms(float width) {
    POINT pt = {0};
    HWND host = kw_find_host_hwnd();
    if (!host || !GetCursorPos(&pt)) return -1;
    // Another window may cover the panel.
    if (GetAncestor(WindowFromPoint(pt), GA_ROOT) != host) return -1;
    RECT rc = {0};
    GetClientRect(host, &rc);
    ScreenToClient(host, &pt);
    if (pt.x < rc.right - (int)(width * kw_window_scale(host)) || pt.x >= rc.right) return -1;
    // A slider may be held without moving.
    if (GetAsyncKeyState(VK_LBUTTON) & 0x8000) return 0;
    LASTINPUTINFO info = { sizeof(info), 0 };
    if (!GetLastInputInfo(&info)) return -1;
    DWORD idle = GetTickCount() - info.dwTime;
    return idle > 0x7FFFFFFF ? 0 : (int32_t)idle;
}
