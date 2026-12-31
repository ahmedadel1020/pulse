// The click-through subtitle strip drawn above the video.
#include "kineto_internal.h"

static const wchar_t *k_sub_class = L"KinetoSubtitleOverlay";

static void hide_subtitle(void) {
    if (IsWindowVisible(kw_ctx.sub_hwnd)) ShowWindow(kw_ctx.sub_hwnd, SW_HIDE);
    kw_ctx.sub_rect_valid = 0;
}

// Space around the text for its outline.
#define SUB_PAD_X 12
#define SUB_PAD_Y 6

// The subtitle font for a video `video_h` pixels tall. The caller deletes it.
static HFONT create_subtitle_font(int video_h, int *out_px) {
    int px = MulDiv(kw_ctx.sub_size > 0 ? kw_ctx.sub_size : 28, video_h, 720);
    if (px < 12) px = 12;
    *out_px = px;
    return CreateFontW(
        -px, 0, 0, 0, FW_BOLD, FALSE, FALSE, FALSE,
        DEFAULT_CHARSET, OUT_DEFAULT_PRECIS, CLIP_DEFAULT_PRECIS,
        ANTIALIASED_QUALITY, DEFAULT_PITCH | FF_SWISS,
        kw_ctx.sub_font[0] ? kw_ctx.sub_font : L"Segoe UI"
    );
}

// Text that starts with a right-to-left letter, such as Arabic, needs that reading order for its
// punctuation to land on the correct side.
static UINT subtitle_draw_flags(void) {
    UINT flags = DT_CENTER | DT_WORDBREAK | DT_NOPREFIX;
    for (const wchar_t *p = kw_ctx.sub_text; *p; p++) {
        WORD type = 0;
        if (!GetStringTypeW(CT_CTYPE2, p, 1, &type)) break;
        if (type == C2_RIGHTTOLEFT) return flags | DT_RTLREADING;
        if (type == C2_LEFTTORIGHT) break;
    }
    return flags;
}

// Height of the strip that holds the whole text in a video of the given height.
static int measure_subtitle(int strip_w, int video_h) {
    int px = 0;
    RECT tr = { 0, 0, strip_w - SUB_PAD_X * 2, 0 };
    HDC dc = GetDC(NULL);
    HFONT font = create_subtitle_font(video_h, &px);
    HGDIOBJ old = SelectObject(dc, font);
    DrawTextW(dc, kw_ctx.sub_text, -1, &tr, subtitle_draw_flags() | DT_CALCRECT);
    SelectObject(dc, old);
    DeleteObject(font);
    ReleaseDC(NULL, dc);
    return tr.bottom + SUB_PAD_Y * 2;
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
    int pad_x = 24;
    int x = tl.x + pad_x;
    int sw = w - pad_x * 2;
    // Called on every pass of the event loop, so measure only what changed.
    static int measured_w, measured_h, strip_h;
    if (force_repaint || measured_w != sw || measured_h != h) {
        strip_h = measure_subtitle(sw, h);
        if (strip_h > h) strip_h = h;
        measured_w = sw;
        measured_h = h;
        force_repaint = 1;
    }
    // Position 0 is just above the controls, 100 the top of the video.
    int lowest = br.y - strip_h - lift;
    int highest = tl.y + pad_x / 2;
    int y = lowest - MulDiv(lowest - highest, kw_ctx.sub_position, 100);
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
                RECT vrc = {0};
                GetClientRect(kw_ctx.video_hwnd, &vrc);
                int px = 0;
                HFONT font = create_subtitle_font(vrc.bottom, &px);
                UINT flags = subtitle_draw_flags();
                HFONT old_font = font ? (HFONT)SelectObject(draw_dc, font) : NULL;
                RECT tr = rc;
                InflateRect(&tr, -SUB_PAD_X, -SUB_PAD_Y);
                SetTextColor(draw_dc, RGB(0, 0, 0));
                const int dx[8] = { -1, 0, 1, -1, 1, -1, 0, 1 };
                const int dy[8] = { -1, -1, -1, 0, 0, 1, 1, 1 };
                // The outline grows with the letters.
                int outline = px / 20;
                if (outline < 1) outline = 1;
                if (outline > SUB_PAD_Y) outline = SUB_PAD_Y;
                for (int r = 1; r <= outline; r++) {
                    for (int i = 0; i < 8; i++) {
                        RECT sr = tr;
                        OffsetRect(&sr, dx[i] * r, dy[i] * r);
                        DrawTextW(draw_dc, kw_ctx.sub_text, -1, &sr, flags);
                    }
                }
                SetTextColor(draw_dc, RGB(255, 255, 255));
                DrawTextW(draw_dc, kw_ctx.sub_text, -1, &tr, flags);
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

// `size` is the letter height for a video 720 pixels tall; `position` goes from 0 (bottom) to 100 (top).
void kineto_set_subtitle_style(const uint8_t *font_ptr, size_t font_len, int32_t size, int32_t position) {
    wchar_t font[LF_FACESIZE];
    if (!kw_utf8_to_wide(font_ptr, font_len, font, LF_FACESIZE)) font[0] = L'\0';
    if (size == kw_ctx.sub_size && position == kw_ctx.sub_position && wcscmp(font, kw_ctx.sub_font) == 0) return;
    wcscpy_s(kw_ctx.sub_font, LF_FACESIZE, font);
    kw_ctx.sub_size = size;
    kw_ctx.sub_position = position;
    kw_update_subtitle_overlay_bounds(1);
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
