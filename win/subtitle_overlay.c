// The click-through subtitle strip drawn above the video.
#include "kineto_internal.h"

// The GDI+ header is for C++ only, so declare the few functions of its C interface used here.
typedef struct GpGraphics GpGraphics;
typedef struct GpPath GpPath;
typedef struct GpPen GpPen;
typedef struct GpBrush GpBrush;
typedef struct { float x, y; } GpPointF;
typedef struct { UINT32 version; void *debug; BOOL no_thread; BOOL no_codecs; } GpStartupInput;
int WINAPI GdiplusStartup(ULONG_PTR *token, const GpStartupInput *input, void *output);
int WINAPI GdipCreateFromHDC(HDC dc, GpGraphics **out);
int WINAPI GdipDeleteGraphics(GpGraphics *g);
int WINAPI GdipSetSmoothingMode(GpGraphics *g, int mode);
int WINAPI GdipCreatePath2(const GpPointF *points, const BYTE *types, INT count, int fill_mode, GpPath **out);
int WINAPI GdipDeletePath(GpPath *path);
int WINAPI GdipCreatePen1(DWORD argb, float width, int unit, GpPen **out);
int WINAPI GdipSetPenLineJoin(GpPen *pen, int join);
int WINAPI GdipDeletePen(GpPen *pen);
int WINAPI GdipCreateSolidFill(DWORD argb, GpBrush **out);
int WINAPI GdipDeleteBrush(GpBrush *brush);
int WINAPI GdipDrawPath(GpGraphics *g, GpPen *pen, GpPath *path);
int WINAPI GdipFillPath(GpGraphics *g, GpBrush *brush, GpPath *path);

static const wchar_t *k_sub_class = L"KinetoSubtitleOverlay";

static void hide_subtitle(void) {
    if (IsWindowVisible(kw_ctx.sub_hwnd)) ShowWindow(kw_ctx.sub_hwnd, SW_HIDE);
    kw_ctx.sub_rect_valid = 0;
}

// Space beside the text for its outline.
#define SUB_PAD_X 12

// Space above and below the text. Dots and tails of Arabic letters reach past the height that Windows
// reports for a line, so this grows with the letters.
static int subtitle_pad_y(int px) {
    return px / 4 + 4;
}

// Text is laid out this many times larger than it is drawn, for exact letter shapes.
#define SUB_SCALE 8

// The subtitle font for a video `video_h` pixels tall, SUB_SCALE times larger than `out_px`. The caller
// deletes it.
static HFONT create_subtitle_font(int video_h, int *out_px) {
    int px = MulDiv(kw_ctx.sub_size > 0 ? kw_ctx.sub_size : 28, video_h, 720);
    if (px < 12) px = 12;
    *out_px = px;
    return CreateFontW(
        -px * SUB_SCALE, 0, 0, 0, FW_BOLD, FALSE, FALSE, FALSE,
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
    RECT tr = { 0, 0, (strip_w - SUB_PAD_X * 2) * SUB_SCALE, 0 };
    HDC dc = GetDC(NULL);
    HFONT font = create_subtitle_font(video_h, &px);
    HGDIOBJ old = SelectObject(dc, font);
    DrawTextW(dc, kw_ctx.sub_text, -1, &tr, subtitle_draw_flags() | DT_CALCRECT);
    SelectObject(dc, old);
    DeleteObject(font);
    ReleaseDC(NULL, dc);
    return tr.bottom / SUB_SCALE + subtitle_pad_y(px) * 2;
}

// The outlines of the text laid out in a strip `strip_w` pixels wide. Drawing text directly would cut off
// the parts of Arabic letters that reach below the line. The caller deletes the path.
static GpPath *create_subtitle_path(int strip_w, int video_h, int *out_px) {
    GpPath *path = NULL;
    HDC dc = CreateCompatibleDC(NULL);
    if (!dc) return NULL;
    HFONT font = create_subtitle_font(video_h, out_px);
    HGDIOBJ old = SelectObject(dc, font);
    RECT tr = { 0, 0, (strip_w - SUB_PAD_X * 2) * SUB_SCALE, 0x100000 };
    SetBkMode(dc, TRANSPARENT);
    BeginPath(dc);
    DrawTextW(dc, kw_ctx.sub_text, -1, &tr, subtitle_draw_flags());
    EndPath(dc);
    int count = GetPath(dc, NULL, NULL, 0);
    if (count > 0) {
        POINT *from = (POINT *)malloc((size_t)count * sizeof(POINT));
        GpPointF *to = (GpPointF *)malloc((size_t)count * sizeof(GpPointF));
        BYTE *types = (BYTE *)malloc((size_t)count);
        if (from && to && types && GetPath(dc, from, types, count) == count) {
            float top = (float)subtitle_pad_y(*out_px);
            for (int i = 0; i < count; i++) {
                to[i].x = (float)from[i].x / SUB_SCALE + SUB_PAD_X;
                to[i].y = (float)from[i].y / SUB_SCALE + top;
                int kind = types[i] & ~PT_CLOSEFIGURE;
                BYTE close = (types[i] & PT_CLOSEFIGURE) ? 0x80 : 0;
                // GDI+ numbers a start 0, a line 1, and a curve 3.
                types[i] = (BYTE)((kind == PT_MOVETO ? 0 : kind == PT_LINETO ? 1 : 3) | close);
            }
            GdipCreatePath2(to, types, count, 1, &path);
        }
        free(from);
        free(to);
        free(types);
    }
    SelectObject(dc, old);
    DeleteObject(font);
    DeleteDC(dc);
    return path;
}

// Draws white text with a black outline.
static void draw_subtitle(HDC dc, int strip_w, int video_h) {
    static ULONG_PTR gdiplus = 0;
    if (!gdiplus) {
        GpStartupInput input = { 1, NULL, FALSE, FALSE };
        if (GdiplusStartup(&gdiplus, &input, NULL) != 0) return;
    }
    int px = 0;
    GpPath *path = create_subtitle_path(strip_w, video_h, &px);
    if (!path) return;
    GpGraphics *g = NULL;
    GpPen *pen = NULL;
    GpBrush *brush = NULL;
    // The outline grows with the letters. Half of the line lies under them.
    float outline = (float)px / 16.0f;
    if (outline < 1.5f) outline = 1.5f;
    if (GdipCreateFromHDC(dc, &g) == 0 && GdipCreatePen1(0xFF000000, outline * 2.0f, 2, &pen) == 0 &&
        GdipCreateSolidFill(0xFFFFFFFF, &brush) == 0) {
        GdipSetSmoothingMode(g, 4);
        GdipSetPenLineJoin(pen, 2);
        GdipDrawPath(g, pen, path);
        GdipFillPath(g, brush, path);
    }
    if (brush) GdipDeleteBrush(brush);
    if (pen) GdipDeletePen(pen);
    if (g) GdipDeleteGraphics(g);
    GdipDeletePath(path);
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
                RECT vrc = {0};
                GetClientRect(kw_ctx.video_hwnd, &vrc);
                draw_subtitle(draw_dc, w, vrc.bottom);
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
