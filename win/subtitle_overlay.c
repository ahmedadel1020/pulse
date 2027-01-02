// The click-through subtitle strip drawn above the video.
#include "kineto_internal.h"
#include "gdiplus_flat.h"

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

// The size of the second subtitles, in percent of the first.
#define SECOND_SIZE 85

// Subtitles made of pictures. They show in place of the first lines.
static struct {
    uint64_t key;
    BYTE *bits; // BGRA, multiplied by its opacity.
    int canvas_w, canvas_h;
    int x, y, w, h;
} picture;

// Where the picture goes in a video of this size, from its top left. The canvas covers the video as far as it fits.
// Pictures in the lower half stay above the controls and follow the position and size that the user chose for text.
static RECT picture_place(int w, int h, int floor_y, int margin) {
    double scale = (double)w / picture.canvas_w;
    if (scale > (double)h / picture.canvas_h) scale = (double)h / picture.canvas_h;
    double size = scale * (kw_ctx.sub_size > 0 ? kw_ctx.sub_size : 28) / 28.0;
    if (size * picture.w > w - margin * 2) size = (double)(w - margin * 2) / picture.w;
    if (size * picture.h > h) size = (double)h / picture.h;
    int pw = (int)(picture.w * size + 0.5), ph = (int)(picture.h * size + 0.5);
    int x = (int)((w - picture.canvas_w * scale) / 2 + (picture.x + picture.w / 2.0) * scale) - pw / 2;
    int y;
    if (picture.y + picture.h / 2 >= picture.canvas_h / 2) {
        int bottom = (int)((h - picture.canvas_h * scale) / 2 + (picture.y + picture.h) * scale);
        if (bottom > floor_y) bottom = floor_y;
        y = bottom - ph;
        y -= MulDiv(y - margin / 2, kw_ctx.sub_position, 100);
    } else {
        y = (int)((h - picture.canvas_h * scale) / 2 + picture.y * scale);
    }
    if (x > w - margin - pw) x = w - margin - pw;
    if (x < margin) x = margin;
    if (y > h - ph) y = h - ph;
    if (y < 0) y = 0;
    RECT r = { x, y, x + pw, y + ph };
    return r;
}

static void draw_picture(GpGraphics *g, const RECT *to) {
    GpImage *image = NULL;
    if (GdipCreateBitmapFromScan0(picture.w, picture.h, picture.w * 4, GP_PARGB32, picture.bits, &image) != 0) return;
    GdipSetInterpolationMode(g, 7);
    GdipSetPixelOffsetMode(g, 2);
    GdipDrawImageRectI(g, image, to->left, to->top, to->right - to->left, to->bottom - to->top);
    GdipDisposeImage(image);
}

// Lines and where they go in the strip.
typedef struct {
    const wchar_t *text;
    int percent;
    int top, height;
} SubBlock;

// The subtitle font for a video `video_h` pixels tall, SUB_SCALE times larger than `out_px`. The caller
// deletes it.
static HFONT create_subtitle_font(int video_h, int percent, int *out_px) {
    int px = MulDiv(kw_ctx.sub_size > 0 ? kw_ctx.sub_size : 28, video_h * percent, 720 * 100);
    if (px < 12) px = 12;
    *out_px = px;
    return CreateFontW(
        -px * SUB_SCALE, 0, 0, 0, kw_ctx.sub_bold ? FW_BOLD : FW_NORMAL, FALSE, FALSE, FALSE,
        DEFAULT_CHARSET, OUT_DEFAULT_PRECIS, CLIP_DEFAULT_PRECIS,
        ANTIALIASED_QUALITY, DEFAULT_PITCH | FF_SWISS,
        kw_ctx.sub_font[0] ? kw_ctx.sub_font : L"Segoe UI"
    );
}

// Text that starts with a right-to-left letter, such as Arabic, needs that reading order for its
// punctuation to land on the correct side.
static UINT subtitle_draw_flags(const wchar_t *text) {
    UINT flags = DT_CENTER | DT_WORDBREAK | DT_NOPREFIX;
    for (const wchar_t *p = text; *p; p++) {
        WORD type = 0;
        if (!GetStringTypeW(CT_CTYPE2, p, 1, &type)) break;
        if (type == C2_RIGHTTOLEFT) return flags | DT_RTLREADING;
        if (type == C2_LEFTTORIGHT) break;
    }
    return flags;
}

// Height of the strip that holds the whole text in a video of the given height.
static int measure_subtitle(const wchar_t *text, int percent, int strip_w, int video_h) {
    int px = 0;
    RECT tr = { 0, 0, (strip_w - SUB_PAD_X * 2) * SUB_SCALE, 0 };
    HDC dc = GetDC(NULL);
    HFONT font = create_subtitle_font(video_h, percent, &px);
    HGDIOBJ old = SelectObject(dc, font);
    DrawTextW(dc, text, -1, &tr, subtitle_draw_flags(text) | DT_CALCRECT);
    SelectObject(dc, old);
    DeleteObject(font);
    ReleaseDC(NULL, dc);
    return tr.bottom / SUB_SCALE + subtitle_pad_y(px) * 2;
}

// The outlines of the text laid out in a strip `strip_w` pixels wide. Drawing text directly would cut off
// the parts of Arabic letters that reach below the line. The caller deletes the path.
static GpPath *create_subtitle_path(const SubBlock *b, int strip_w, int video_h, int *out_px) {
    GpPath *path = NULL;
    HDC dc = CreateCompatibleDC(NULL);
    if (!dc) return NULL;
    HFONT font = create_subtitle_font(video_h, b->percent, out_px);
    HGDIOBJ old = SelectObject(dc, font);
    RECT tr = { 0, 0, (strip_w - SUB_PAD_X * 2) * SUB_SCALE, 0x100000 };
    SetBkMode(dc, TRANSPARENT);
    BeginPath(dc);
    DrawTextW(dc, b->text, -1, &tr, subtitle_draw_flags(b->text));
    EndPath(dc);
    int count = GetPath(dc, NULL, NULL, 0);
    if (count > 0) {
        POINT *from = (POINT *)malloc((size_t)count * sizeof(POINT));
        GpPointF *to = (GpPointF *)malloc((size_t)count * sizeof(GpPointF));
        BYTE *types = (BYTE *)malloc((size_t)count);
        if (from && to && types && GetPath(dc, from, types, count) == count) {
            float top = (float)(b->top + subtitle_pad_y(*out_px));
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

int kw_gdiplus_ready(void) {
    static ULONG_PTR token = 0;
    GpStartupInput input = { 1, NULL, FALSE, FALSE };
    return token || GdiplusStartup(&token, &input, NULL) == 0;
}

// Fills a box with round corners behind the text.
static void draw_background(GpGraphics *g, GpPath *text, const SubBlock *b, int strip_w, int px) {
    GpRectF t;
    GpPath *box = NULL;
    GpBrush *brush = NULL;
    if (GdipGetPathWorldBounds(text, &t, NULL, NULL) != 0) return;
    float side = (float)px * 0.4f, edge = (float)subtitle_pad_y(px) * 0.25f, r = (float)px * 0.4f;
    float left = t.x - side, right = t.x + t.w + side, top = (float)b->top + edge, bottom = (float)(b->top + b->height) - edge;
    if (left < 0) left = 0;
    if (right > (float)strip_w) right = (float)strip_w;
    DWORD alpha = (DWORD)(kw_ctx.sub_background * 255 / 100);
    if (right - left < r || bottom - top < r || GdipCreatePath(0, &box) != 0) return;
    GdipAddPathArc(box, left, top, r, r, 180, 90);
    GdipAddPathArc(box, right - r, top, r, r, 270, 90);
    GdipAddPathArc(box, right - r, bottom - r, r, r, 0, 90);
    GdipAddPathArc(box, left, bottom - r, r, r, 90, 90);
    GdipClosePathFigure(box);
    if (GdipCreateSolidFill(alpha << 24 | kw_ctx.sub_back_color, &brush) == 0) {
        GdipFillPath(g, brush, box);
        GdipDeleteBrush(brush);
    }
    GdipDeletePath(box);
}

// Whether black or white shows better beside a color.
static DWORD edge_color(uint32_t rgb) {
    int light = ((rgb >> 16 & 255) * 3 + (rgb >> 8 & 255) * 6 + (rgb & 255)) / 10;
    return light < 80 ? 0xFFFFFF : 0;
}

// Draws the text with its outline or shadow.
static void draw_subtitle(GpGraphics *g, const SubBlock *b, int strip_w, int video_h) {
    int px = 0;
    GpPath *path = create_subtitle_path(b, strip_w, video_h, &px);
    if (!path) return;
    GpPen *pen = NULL;
    GpBrush *brush = NULL;
    // The outline grows with the letters. Half of the line lies under them.
    float outline = (float)px / 16.0f;
    if (outline < 1.5f) outline = 1.5f;
    GdipSetSmoothingMode(g, 4);
    if (kw_ctx.sub_background > 0) draw_background(g, path, b, strip_w, px);
    DWORD edge = edge_color(kw_ctx.sub_color);
    if (kw_ctx.sub_edge == 1 && GdipCreatePen1(0xFF000000 | edge, outline * 2.0f, 2, &pen) == 0) {
        GdipSetPenLineJoin(pen, 2);
        GdipDrawPath(g, pen, path);
    }
    if (kw_ctx.sub_edge == 2 && GdipCreateSolidFill(0x70000000 | edge, &brush) == 0) {
        // Three copies, each a little further, look soft at the end.
        for (int i = 1; i <= 3; i++) {
            GdipTranslateWorldTransform(g, outline * 0.6f, outline * 0.6f, 0);
            GdipFillPath(g, brush, path);
        }
        GdipResetWorldTransform(g);
        GdipDeleteBrush(brush);
        brush = NULL;
    }
    if (GdipCreateSolidFill(0xFF000000 | kw_ctx.sub_color, &brush) == 0) {
        GdipFillPath(g, brush, path);
        GdipDeleteBrush(brush);
    }
    if (pen) GdipDeletePen(pen);
    GdipDeletePath(path);
}

// Gives the strip new contents and its place at once, so that a line never shows at the place of the one
// before. Each pixel has its own transparency.
static void paint_strip(const RECT *place, const SubBlock *blocks, const RECT *pic, int video_h) {
    int w = place->right - place->left, h = place->bottom - place->top;
    if (!kw_gdiplus_ready()) return;
    BITMAPINFO bmi = {0};
    bmi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
    bmi.bmiHeader.biWidth = w;
    bmi.bmiHeader.biHeight = -h;
    bmi.bmiHeader.biPlanes = 1;
    bmi.bmiHeader.biBitCount = 32;
    bmi.bmiHeader.biCompression = BI_RGB;
    void *bits = NULL;
    HDC dc = CreateCompatibleDC(NULL);
    HBITMAP bmp = CreateDIBSection(NULL, &bmi, DIB_RGB_COLORS, &bits, NULL, 0);
    GpImage *image = NULL;
    GpGraphics *g = NULL;
    // The pixels start out clear.
    if (dc && bmp && GdipCreateBitmapFromScan0(w, h, w * 4, GP_PARGB32, (BYTE *)bits, &image) == 0) {
        if (GdipGetImageGraphicsContext(image, &g) == 0) {
            if (pic) draw_picture(g, pic);
            for (int i = pic ? 1 : 0; i < 2; i++) if (blocks[i].text[0]) draw_subtitle(g, &blocks[i], w, video_h);
            GdipDeleteGraphics(g);
        }
        GdipDisposeImage(image);
        HGDIOBJ old = SelectObject(dc, bmp);
        SIZE size = { w, h };
        POINT from = { 0, 0 }, to = { place->left, place->top };
        BLENDFUNCTION blend = { AC_SRC_OVER, 0, 255, AC_SRC_ALPHA };
        UpdateLayeredWindow(kw_ctx.sub_hwnd, NULL, &to, &size, dc, &from, 0, &blend, ULW_ALPHA);
        SelectObject(dc, old);
    }
    if (bmp) DeleteObject(bmp);
    if (dc) DeleteDC(dc);
}

void kw_update_subtitle_overlay_bounds(int force_repaint) {
    static int mini;
    if (!kw_ctx.video_hwnd || !kw_ctx.sub_hwnd) return;
    if (!IsWindowVisible(kw_ctx.video_hwnd) || (!kw_ctx.sub_text[0] && !kw_ctx.sub_second[0] && !picture.bits)) {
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
    static int measured_w, measured_h, first_h, second_h, room;
    if (force_repaint || measured_w != sw || measured_h != h) {
        first_h = kw_ctx.sub_text[0] ? measure_subtitle(kw_ctx.sub_text, 100, sw, h) : 0;
        second_h = kw_ctx.sub_second[0] ? measure_subtitle(kw_ctx.sub_second, SECOND_SIZE, sw, h) : 0;
        if (first_h > h) first_h = h;
        // The second keeps its place whether the first has one line, two, or none.
        room = second_h ? measure_subtitle(L"A\nA", 100, sw, h) : first_h;
        if (room < first_h) room = first_h;
        measured_w = sw;
        measured_h = h;
        force_repaint = 1;
    }
    // Position 0 is just above the controls, 100 the top of the video.
    int highest = tl.y + pad_x / 2, floor_y = br.y - lift;
    RECT pic = {0};
    int lines_h = first_h;
    if (picture.bits) {
        pic = picture_place(w, h, floor_y - tl.y, pad_x);
        first_h = pic.bottom - pic.top;
    }
    int y = floor_y - first_h - MulDiv(floor_y - first_h - highest, kw_ctx.sub_position, 100);
    if (y < tl.y) y = tl.y;
    if (picture.bits) y = tl.y + pic.top;
    int top = y, bottom = y + first_h, second_y = y;
    if (second_h) {
        int held = floor_y - room - MulDiv(floor_y - room - highest, kw_ctx.sub_position, 100);
        if (held < tl.y) held = tl.y;
        second_y = held - second_h;
        // No room above, so below.
        if (second_y < tl.y) second_y = held + room;
        if (second_y + second_h > br.y) second_y = br.y - second_h;
        if (!first_h || second_y < top) top = second_y;
        if (!first_h || second_y + second_h > bottom) bottom = second_y + second_h;
    }
    SubBlock blocks[2] = { { kw_ctx.sub_text, 100, y - top, first_h }, { kw_ctx.sub_second, SECOND_SIZE, second_y - top, second_h } };
    int strip_h = bottom - top;
    RECT target = { x, top, x + sw, bottom };
    first_h = lines_h;
    int moved = !kw_ctx.sub_rect_valid ||
        target.left != kw_ctx.last_sub_rect.left ||
        target.top != kw_ctx.last_sub_rect.top ||
        target.right != kw_ctx.last_sub_rect.right ||
        target.bottom != kw_ctx.last_sub_rect.bottom;
    if (moved || force_repaint) {
        OffsetRect(&pic, tl.x - x, tl.y - top);
        paint_strip(&target, blocks, picture.bits ? &pic : NULL, h);
        kw_ctx.last_sub_rect = target;
        kw_ctx.sub_rect_valid = 1;
    }
    if (!IsWindowVisible(kw_ctx.sub_hwnd) || mini != kw_ctx.mini) {
        kw_show_just_above(kw_ctx.sub_hwnd, kw_ctx.video_hwnd, x, top, sw, strip_h);
        mini = kw_ctx.mini;
    }
}

// Creates the click-through subtitle strip owned by the video window.
void kw_ensure_subtitle_window(void) {
    static int class_registered = 0;
    if (kw_ctx.sub_hwnd) return;
    HINSTANCE hinst = GetModuleHandleW(NULL);
    if (!class_registered) {
        WNDCLASSW sc = {0};
        sc.lpfnWndProc = DefWindowProcW;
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
}

// `size` is the letter height for a video 720 pixels tall; `position` goes from 0 (bottom) to 100 (top).
// Colors are 0xRRGGBB. `back_color` covers `background` percent of the picture behind the text. `edge` is 0 for
// none, 1 for an outline, and 2 for a shadow.
void kineto_set_subtitle_style(const uint8_t *font_ptr, size_t font_len, int32_t size, int32_t position, uint32_t color, int32_t background, uint32_t back_color, int32_t edge, int32_t bold) {
    wchar_t font[LF_FACESIZE];
    if (!kw_utf8_to_wide(font_ptr, font_len, font, LF_FACESIZE)) font[0] = L'\0';
    if (size == kw_ctx.sub_size && position == kw_ctx.sub_position && color == kw_ctx.sub_color && background == kw_ctx.sub_background && back_color == kw_ctx.sub_back_color && edge == kw_ctx.sub_edge && bold == kw_ctx.sub_bold && wcscmp(font, kw_ctx.sub_font) == 0) return;
    wcscpy_s(kw_ctx.sub_font, LF_FACESIZE, font);
    kw_ctx.sub_size = size;
    kw_ctx.sub_position = position;
    kw_ctx.sub_color = color;
    kw_ctx.sub_background = background;
    kw_ctx.sub_back_color = back_color;
    kw_ctx.sub_edge = edge;
    kw_ctx.sub_bold = bold;
    kw_update_subtitle_overlay_bounds(1);
}

// Keeps `text` in `slot`, or nothing when it is too long. Returns whether that is new.
static int keep_line(wchar_t *slot, const uint8_t *text_ptr, size_t text_len) {
    wchar_t next[1024];
    if (!text_ptr || text_len == 0 || !kw_utf8_to_wide(text_ptr, text_len, next, 1024)) next[0] = L'\0';
    if (wcscmp(slot, next) == 0) return 0;
    wcscpy_s(slot, 1024, next);
    return 1;
}

void kineto_set_subtitle_text(const uint8_t *text_ptr, size_t text_len, const uint8_t *second_ptr, size_t second_len) {
    int changed = keep_line(kw_ctx.sub_text, text_ptr, text_len);
    changed |= keep_line(kw_ctx.sub_second, second_ptr, second_len);
    if (changed) kw_update_subtitle_overlay_bounds(1);
}

uint64_t kineto_subtitle_picture_key(void) {
    return picture.key;
}

void kineto_set_subtitle_picture(uint64_t key, const uint8_t *bgra, size_t len, int32_t canvas_w, int32_t canvas_h, int32_t x, int32_t y, int32_t w, int32_t h) {
    int had = picture.bits != NULL;
    free(picture.bits);
    memset(&picture, 0, sizeof picture);
    picture.key = key;
    if (w > 0 && h > 0 && canvas_w > 0 && canvas_h > 0 && len == (size_t)w * (size_t)h * 4) {
        picture.bits = (BYTE *)malloc(len);
        if (picture.bits) memcpy(picture.bits, bgra, len);
        picture.canvas_w = canvas_w;
        picture.canvas_h = canvas_h;
        picture.x = x;
        picture.y = y;
        picture.w = w;
        picture.h = h;
    }
    if (had || picture.bits) kw_update_subtitle_overlay_bounds(1);
}
