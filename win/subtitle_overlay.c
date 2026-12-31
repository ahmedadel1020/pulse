// The click-through subtitle strip drawn above the video.
#include "kineto_internal.h"

static const wchar_t *k_sub_class = L"KinetoSubtitleOverlay";

static void hide_subtitle(void) {
    if (IsWindowVisible(kw_ctx.sub_hwnd)) ShowWindow(kw_ctx.sub_hwnd, SW_HIDE);
    kw_ctx.sub_rect_valid = 0;
}

void kw_update_subtitle_overlay_bounds(int force_repaint) {
    if (!kw_ctx.video_hwnd || !kw_ctx.sub_hwnd) return;
    if (!IsWindowVisible(kw_ctx.video_hwnd) || kw_ctx.sub_text[0] == L'\0') {
        hide_subtitle();
        return;
    }
    RECT rc = {0};
    GetClientRect(kw_ctx.video_hwnd, &rc);
    POINT tl = { rc.left, rc.top };
    POINT br = { rc.right, rc.bottom };
    ClientToScreen(kw_ctx.video_hwnd, &tl);
    ClientToScreen(kw_ctx.video_hwnd, &br);
    int w = br.x - tl.x;
    int h = br.y - tl.y;
    if (w < 80 || h < 80) {
        hide_subtitle();
        return;
    }
    int lift = MulDiv(kw_ctx.subtitle_lift, kw_window_dpi(kw_ctx.video_hwnd), 96);
    int strip_h = 72;
    if (strip_h > h / 3) strip_h = h / 3;
    int pad_x = 24;
    int x = tl.x + pad_x;
    int sw = w - pad_x * 2;
    int y = br.y - strip_h - lift;
    if (y < tl.y) y = tl.y;
    RECT target = { x, y, x + sw, y + strip_h };
    int moved = !kw_ctx.sub_rect_valid ||
        target.left != kw_ctx.last_sub_rect.left ||
        target.top != kw_ctx.last_sub_rect.top ||
        target.right != kw_ctx.last_sub_rect.right ||
        target.bottom != kw_ctx.last_sub_rect.bottom;
    if (moved || !IsWindowVisible(kw_ctx.sub_hwnd)) {
        kw_show_just_above(kw_ctx.sub_hwnd, kw_ctx.video_hwnd, x, y, sw, strip_h);
        kw_ctx.last_sub_rect = target;
        kw_ctx.sub_rect_valid = 1;
        force_repaint = 1;
    }
    if (force_repaint) {
        InvalidateRect(kw_ctx.sub_hwnd, NULL, FALSE);
    }
}

static LRESULT CALLBACK kineto_sub_wndproc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    if (msg == WM_ERASEBKGND) {
        return 1; // suppress background erase flicker completely
    }
    if (msg == WM_PAINT) {
        PAINTSTRUCT ps;
        HDC hdc = BeginPaint(hwnd, &ps);
        RECT rc = {0};
        GetClientRect(hwnd, &rc);
        int w = rc.right - rc.left;
        int h = rc.bottom - rc.top;
        if (w > 0 && h > 0) {
            HDC mem_dc = CreateCompatibleDC(hdc);
            HBITMAP bmp = CreateCompatibleBitmap(hdc, w, h);
            HBITMAP old_bmp = (mem_dc && bmp) ? (HBITMAP)SelectObject(mem_dc, bmp) : NULL;
            HDC draw_dc = (mem_dc && bmp) ? mem_dc : hdc;

            HBRUSH bg = CreateSolidBrush(RGB(1, 2, 3));
            FillRect(draw_dc, &rc, bg);
            DeleteObject(bg);
            if (kw_ctx.sub_text[0] != L'\0') {
                SetBkMode(draw_dc, TRANSPARENT);
                HFONT font = CreateFontW(
                    -26, 0, 0, 0, FW_BOLD, FALSE, FALSE, FALSE,
                    DEFAULT_CHARSET, OUT_DEFAULT_PRECIS, CLIP_DEFAULT_PRECIS,
                    ANTIALIASED_QUALITY, DEFAULT_PITCH | FF_SWISS, L"Segoe UI"
                );
                HFONT old_font = font ? (HFONT)SelectObject(draw_dc, font) : NULL;
                RECT tr = rc;
                tr.left += 12;
                tr.right -= 12;
                tr.top += 4;
                tr.bottom -= 4;
                SetTextColor(draw_dc, RGB(0, 0, 0));
                const int dx[8] = { -1, 0, 1, -1, 1, -1, 0, 1 };
                const int dy[8] = { -1, -1, -1, 0, 0, 1, 1, 1 };
                for (int i = 0; i < 8; i++) {
                    RECT sr = tr;
                    OffsetRect(&sr, dx[i], dy[i]);
                    DrawTextW(draw_dc, kw_ctx.sub_text, -1, &sr, DT_CENTER | DT_VCENTER | DT_WORDBREAK);
                }
                SetTextColor(draw_dc, RGB(255, 255, 255));
                DrawTextW(draw_dc, kw_ctx.sub_text, -1, &tr, DT_CENTER | DT_VCENTER | DT_WORDBREAK);
                if (old_font) SelectObject(draw_dc, old_font);
                if (font) DeleteObject(font);
            }

            if (mem_dc && bmp) {
                BitBlt(hdc, 0, 0, w, h, mem_dc, 0, 0, SRCCOPY);
                SelectObject(mem_dc, old_bmp);
                DeleteObject(bmp);
                DeleteDC(mem_dc);
            }
        }
        EndPaint(hwnd, &ps);
        return 0;
    }
    return DefWindowProcW(hwnd, msg, wp, lp);
}

// Creates the click-through subtitle strip owned by the video window.
void kw_ensure_subtitle_window(void) {
    static int class_registered = 0;
    if (kw_ctx.sub_hwnd) return;
    HINSTANCE hinst = GetModuleHandleW(NULL);
    if (!class_registered) {
        WNDCLASSW sc = {0};
        sc.lpfnWndProc = kineto_sub_wndproc;
        sc.hInstance = hinst;
        sc.lpszClassName = k_sub_class;
        sc.hbrBackground = (HBRUSH)GetStockObject(BLACK_BRUSH);
        RegisterClassW(&sc);
        class_registered = 1;
    }
    kw_ctx.sub_hwnd = CreateWindowExW(
        WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW,
        k_sub_class,
        L"",
        WS_POPUP,
        0, 0, 100, 60,
        kw_ctx.video_hwnd,
        NULL,
        hinst,
        NULL
    );
    if (kw_ctx.sub_hwnd) {
        SetLayeredWindowAttributes(kw_ctx.sub_hwnd, RGB(1, 2, 3), 255, LWA_COLORKEY);
    }
}

void kineto_set_subtitle_text(const uint8_t *text_ptr, size_t text_len) {
    if (!text_ptr || text_len == 0) {
        if (kw_ctx.sub_text[0] == L'\0') return;
        kw_ctx.sub_text[0] = L'\0';
        kw_update_subtitle_overlay_bounds(1);
        return;
    }
    wchar_t next[1024];
    if (!kw_utf8_to_wide(text_ptr, text_len, next, 1024)) {
        if (kw_ctx.sub_text[0] == L'\0') return;
        kw_ctx.sub_text[0] = L'\0';
    } else if (wcscmp(kw_ctx.sub_text, next) == 0) {
        return;
    } else {
        wcscpy_s(kw_ctx.sub_text, 1024, next);
    }
    kw_update_subtitle_overlay_bounds(1);
}
