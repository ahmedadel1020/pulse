// The small player: the video window on its own, in front of other apps, while the main window is minimized.
// It is dragged and resized here and not by Windows, whose own loop for that would hold up sound and subtitles.
#include "kineto_internal.h"

#define BUTTON_W 42
#define BAR_H 38
#define GRIP 9
#define MIN_W 220

static const wchar_t *k_bar_class = L"KinetoMiniBar";

// What each button queues. See kineto_poll_media_key.
static const int k_actions[] = { 6, 1, 5, 17 };
#define BUTTONS ((int)(sizeof(k_actions) / sizeof(k_actions[0])))

static struct {
    HWND bar;
    int hovered;       // Button under the pointer, or -1.
    int drawn_playing;
    RECT place;        // Where it was last, kept for the next time.
    int has_place;
    int dragging, moved;
    int edge_x, edge_y; // -1 for the left or top edge, 1 for the right or bottom one, 0 to move the window.
    POINT from;
    RECT start;
} m = { .hovered = -1 };

static int scaled(int points) {
    return MulDiv(points, kw_window_dpi(kw_ctx.video_hwnd), 96);
}

static void edges_at(POINT screen, int *x, int *y) {
    RECT r;
    GetWindowRect(kw_ctx.video_hwnd, &r);
    int grip = scaled(GRIP);
    *x = screen.x < r.left + grip ? -1 : screen.x >= r.right - grip ? 1 : 0;
    *y = screen.y < r.top + grip ? -1 : screen.y >= r.bottom - grip ? 1 : 0;
}

static LRESULT CALLBACK bar_proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    RECT rc;
    GetClientRect(hwnd, &rc);
    int each = rc.right > 0 ? rc.right / BUTTONS : 1;
    switch (msg) {
        case WM_ERASEBKGND:
            return 1;
        case WM_MOUSEACTIVATE:
            return MA_NOACTIVATE;
        case WM_MOUSEMOVE: {
            int at = (short)LOWORD(lp) / each;
            if (at != m.hovered) { m.hovered = at; InvalidateRect(hwnd, NULL, FALSE); }
            TRACKMOUSEEVENT t = { sizeof(t), TME_LEAVE, hwnd, 0 };
            TrackMouseEvent(&t);
            return 0;
        }
        case WM_MOUSELEAVE:
            m.hovered = -1;
            InvalidateRect(hwnd, NULL, FALSE);
            return 0;
        case WM_LBUTTONUP: {
            int at = (short)LOWORD(lp) / each;
            if (at >= 0 && at < BUTTONS) kw_ctx.pending_mouse_action = k_actions[at];
            return 0;
        }
        case WM_PAINT: {
            PAINTSTRUCT ps;
            HDC dc = BeginPaint(hwnd, &ps);
            // Back, play or pause, forward, and back to the window.
            const wchar_t *glyphs[BUTTONS] = { L"\uE76B", kw_ctx.is_playing ? L"\uE769" : L"\uE768", L"\uE76C", L"\uE740" };
            HFONT font = CreateFontW(-scaled(15), 0, 0, 0, FW_NORMAL, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, L"Segoe MDL2 Assets");
            HGDIOBJ old = SelectObject(dc, font);
            SetBkMode(dc, TRANSPARENT);
            SetTextColor(dc, RGB(245, 245, 245));
            for (int i = 0; i < BUTTONS; i++) {
                RECT cell = { i * each, 0, i == BUTTONS - 1 ? rc.right : (i + 1) * each, rc.bottom };
                HBRUSH fill = CreateSolidBrush(i == m.hovered ? RGB(58, 58, 64) : RGB(20, 20, 23));
                FillRect(dc, &cell, fill);
                DeleteObject(fill);
                DrawTextW(dc, glyphs[i], 1, &cell, DT_CENTER | DT_VCENTER | DT_SINGLELINE);
            }
            SelectObject(dc, old);
            DeleteObject(font);
            EndPaint(hwnd, &ps);
            return 0;
        }
        default:
            return DefWindowProcW(hwnd, msg, wp, lp);
    }
}

static void ensure_bar(void) {
    if (m.bar) return;
    WNDCLASSW wc = {0};
    wc.lpfnWndProc = bar_proc;
    wc.hInstance = GetModuleHandleW(NULL);
    wc.lpszClassName = k_bar_class;
    wc.hCursor = LoadCursorW(NULL, IDC_HAND);
    RegisterClassW(&wc);
    m.bar = CreateWindowExW(WS_EX_TOPMOST | WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, k_bar_class, L"", WS_POPUP, 0, 0, 10, 10,
        kw_ctx.video_hwnd, NULL, wc.hInstance, NULL);
    if (m.bar) SetLayeredWindowAttributes(m.bar, 0, 235, LWA_ALPHA);
}

// Shows the buttons while the pointer is over the small player.
static void place_bar(void) {
    POINT pt;
    RECT r;
    GetWindowRect(kw_ctx.video_hwnd, &r);
    HWND under = GetCursorPos(&pt) ? WindowFromPoint(pt) : NULL;
    int show = m.bar && !m.dragging && under && (under == m.bar || GetAncestor(under, GA_ROOT) == kw_ctx.video_hwnd);
    kw_ctx.subtitle_lift = show ? BAR_H + 14 : 6;
    if (!m.bar) return;
    if (!show) {
        if (IsWindowVisible(m.bar)) ShowWindow(m.bar, SW_HIDE);
        return;
    }
    int w = scaled(BUTTON_W) * BUTTONS, h = scaled(BAR_H);
    RECT old;
    GetWindowRect(m.bar, &old);
    int x = (r.left + r.right - w) / 2, y = r.bottom - h - scaled(8);
    if (!IsWindowVisible(m.bar) || old.left != x || old.top != y || old.right - old.left != w) {
        HRGN round = CreateRoundRectRgn(0, 0, w + 1, h + 1, scaled(12), scaled(12));
        if (round && !SetWindowRgn(m.bar, round, TRUE)) DeleteObject(round);
        SetWindowPos(m.bar, HWND_TOPMOST, x, y, w, h, SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_NOOWNERZORDER);
    }
    if (m.drawn_playing != kw_ctx.is_playing) {
        m.drawn_playing = kw_ctx.is_playing;
        InvalidateRect(m.bar, NULL, FALSE);
    }
}

static void enter(void) {
    HWND host = kw_find_host_hwnd();
    if (!host || !kw_ctx.video_hwnd || !kw_ctx.has_session || !kw_ctx.has_video) return;
    MONITORINFO screen = { sizeof(screen) };
    if (!GetMonitorInfoW(MonitorFromWindow(host, MONITOR_DEFAULTTONEAREST), &screen)) return;
    double aspect = kw_video_aspect();
    int w = m.has_place ? m.place.right - m.place.left : scaled(aspect < 1.0 ? 270 : 480);
    int h = (int)(w / aspect + 0.5);
    int gap = scaled(24);
    int x = screen.rcWork.right - w - gap, y = screen.rcWork.bottom - h - gap;
    if (m.has_place && MonitorFromRect(&m.place, MONITOR_DEFAULTTONULL)) {
        // The corner nearest to where it was, for a video of another shape.
        x = m.place.left;
        y = m.place.bottom - h;
    }
    // Windows hides what belongs to a window that is minimized.
    SetWindowLongPtrW(kw_ctx.video_hwnd, GWLP_HWNDPARENT, 0);
    kw_ctx.mini = 1;
    ensure_bar();
    ShowWindow(host, SW_MINIMIZE);
    SetWindowRgn(kw_ctx.video_hwnd, NULL, FALSE);
    SetWindowPos(kw_ctx.video_hwnd, HWND_TOPMOST, x, y, w, h, SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_NOOWNERZORDER);
    kw_size_video(w, h);
    place_bar();
    kw_update_subtitle_overlay_bounds(1);
}

static void leave(void) {
    HWND host = kw_find_host_hwnd();
    if (m.dragging) ReleaseCapture();
    m.dragging = 0;
    GetWindowRect(kw_ctx.video_hwnd, &m.place);
    m.has_place = 1;
    kw_ctx.mini = 0;
    if (m.bar) ShowWindow(m.bar, SW_HIDE);
    if (kw_ctx.sub_hwnd) ShowWindow(kw_ctx.sub_hwnd, SW_HIDE);
    ShowWindow(kw_ctx.video_hwnd, SW_HIDE);
    SetWindowPos(kw_ctx.video_hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
    if (kw_ctx.sub_hwnd) SetWindowPos(kw_ctx.sub_hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
    SetWindowLongPtrW(kw_ctx.video_hwnd, GWLP_HWNDPARENT, (LONG_PTR)host);
    kw_ctx.video_rect_valid = 0;
    kw_ctx.sub_rect_valid = 0;
    kw_ctx.region_dirty = 1;
    if (host && IsIconic(host)) {
        ShowWindow(host, SW_RESTORE);
        SetForegroundWindow(host);
    }
}

void kineto_toggle_mini(void) {
    if (kw_ctx.mini) leave();
    else enter();
}

// Called on every pass of the event loop while the small player shows.
void kw_sync_mini(void) {
    HWND host = kw_find_host_hwnd();
    // The user may bring the window back from the taskbar, or the next file may have no picture.
    if (!host || !IsIconic(host) || !kw_ctx.has_session || !kw_ctx.has_video) {
        leave();
        return;
    }
    // Windows may put it behind the others while the main window is going away.
    if (!IsWindowVisible(kw_ctx.video_hwnd) || !(GetWindowLongPtrW(kw_ctx.video_hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST)) {
        SetWindowPos(kw_ctx.video_hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_NOOWNERZORDER);
    }
    place_bar();
    kw_update_subtitle_overlay_bounds(0);
}

static void drag_to(POINT pt) {
    int dx = pt.x - m.from.x, dy = pt.y - m.from.y;
    if (!m.moved && abs(dx) < GetSystemMetrics(SM_CXDRAG) && abs(dy) < GetSystemMetrics(SM_CYDRAG)) return;
    m.moved = 1;
    RECT r = m.start;
    if (!m.edge_x && !m.edge_y) {
        SetWindowPos(kw_ctx.video_hwnd, NULL, r.left + dx, r.top + dy, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE);
    } else {
        double aspect = (double)(r.right - r.left) / (double)(r.bottom - r.top);
        MONITORINFO screen = { sizeof(screen) };
        GetMonitorInfoW(MonitorFromWindow(kw_ctx.video_hwnd, MONITOR_DEFAULTTONEAREST), &screen);
        int w = m.edge_x ? r.right - r.left + dx * m.edge_x : (int)((r.bottom - r.top + dy * m.edge_y) * aspect + 0.5);
        int most = screen.rcWork.right - screen.rcWork.left;
        int tallest = (int)((screen.rcWork.bottom - screen.rcWork.top) * aspect);
        if (most > tallest) most = tallest;
        if (w > most) w = most;
        if (w < scaled(MIN_W)) w = scaled(MIN_W);
        int h = (int)(w / aspect + 0.5);
        // The opposite corner stays where it is.
        int x = m.edge_x < 0 ? r.right - w : r.left;
        int y = m.edge_y < 0 ? r.bottom - h : r.top;
        SetWindowPos(kw_ctx.video_hwnd, NULL, x, y, w, h, SWP_NOZORDER | SWP_NOACTIVATE);
        kw_size_video(w, h);
    }
    kw_update_subtitle_overlay_bounds(0);
}

// Mouse messages of the video window while it is the small player. Returns whether `msg` is done with.
int kw_mini_mouse(UINT msg) {
    POINT pt;
    GetCursorPos(&pt);
    switch (msg) {
        case WM_LBUTTONDOWN:
            m.dragging = 1;
            m.moved = 0;
            m.from = pt;
            GetWindowRect(kw_ctx.video_hwnd, &m.start);
            edges_at(pt, &m.edge_x, &m.edge_y);
            SetCapture(kw_ctx.video_hwnd);
            return 1;
        case WM_MOUSEMOVE:
            if (m.dragging) drag_to(pt);
            return 1;
        case WM_LBUTTONUP: {
            int was_drag = m.dragging && m.moved;
            m.dragging = 0;
            ReleaseCapture();
            return was_drag; // Otherwise it was a click.
        }
        case WM_CAPTURECHANGED:
            m.dragging = 0;
            return 1;
        case WM_SETCURSOR: {
            int x, y;
            edges_at(pt, &x, &y);
            const wchar_t *shape = x && y ? (x == y ? IDC_SIZENWSE : IDC_SIZENESW) : x ? IDC_SIZEWE : y ? IDC_SIZENS : IDC_ARROW;
            SetCursor(LoadCursorW(NULL, shape));
            return 1;
        }
        default:
            return 0;
    }
}
