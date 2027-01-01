// Saves the picture that the video shows as a PNG file, without subtitles and controls.
#include "kineto_internal.h"
#include "gdiplus_flat.h"

static const CLSID k_png = { 0x557cf406, 0x1a04, 0x11d3, { 0x9a, 0x73, 0x00, 0x00, 0xf8, 0x1e, 0xf3, 0x2e } };

// Writes `w` by `h` pixels of blue, green, red, and an unused byte. `stride` is below zero when the last row
// comes first. The file is `out_w` pixels wide, which differs from `w` when the pixels are not square.
static int write_png(const wchar_t *path, uint8_t *first_row, int w, int h, int stride, int out_w) {
    if (!kw_gdiplus_ready()) return 0;
    GpImage *image = NULL, *wide = NULL;
    GpGraphics *g = NULL;
    if (GdipCreateBitmapFromScan0(w, h, stride, GP_RGB32, first_row, &image) != 0) return 0;
    int ok = 0;
    if (out_w == w) {
        ok = GdipSaveImageToFile(image, path, &k_png, NULL) == 0;
    } else if (GdipCreateBitmapFromScan0(out_w, h, 0, GP_RGB32, NULL, &wide) == 0) {
        if (GdipGetImageGraphicsContext(wide, &g) == 0) {
            GdipSetInterpolationMode(g, 7);
            GdipSetPixelOffsetMode(g, 4);
            ok = GdipDrawImageRectI(g, image, 0, 0, out_w, h) == 0;
            GdipDeleteGraphics(g);
        }
        ok = ok && GdipSaveImageToFile(wide, path, &k_png, NULL) == 0;
        GdipDisposeImage(wide);
    }
    GdipDisposeImage(image);
    return ok;
}

// The picture of the renderer of Windows.
static int save_from_windows(const wchar_t *path) {
    BITMAPINFOHEADER head = { sizeof(head) };
    BYTE *bits = NULL;
    DWORD size = 0;
    LONGLONG at = 0;
    SIZE native = {0}, shape = {0};
    if (!kw_ctx.video_display || FAILED(IMFVideoDisplayControl_GetNativeVideoSize(kw_ctx.video_display, &native, &shape)) || native.cy < 1) return 0;
    // It hands out the picture as large as it is drawn, so for a moment it draws all of it at full size.
    RECT rc = {0}, full = { 0, 0, (LONG)((double)native.cy * kw_video_aspect() + 0.5), native.cy };
    MFVideoNormalizedRect all = { 0.0f, 0.0f, 1.0f, 1.0f };
    GetClientRect(kw_ctx.video_hwnd, &rc);
    IMFVideoDisplayControl_SetAspectRatioMode(kw_ctx.video_display, MFVideoARMode_None);
    IMFVideoDisplayControl_SetVideoPosition(kw_ctx.video_display, &all, &full);
    IMFVideoDisplayControl_RepaintVideo(kw_ctx.video_display);
    HRESULT hr = IMFVideoDisplayControl_GetCurrentImage(kw_ctx.video_display, &head, &bits, &size, &at);
    kw_size_video(rc.right, rc.bottom);
    IMFVideoDisplayControl_RepaintVideo(kw_ctx.video_display);
    if (FAILED(hr)) return 0;
    int ok = 0;
    int w = head.biWidth, h = head.biHeight < 0 ? -head.biHeight : head.biHeight;
    if (bits && head.biBitCount == 32 && w > 0 && h > 0 && (size_t)size >= (size_t)w * (size_t)h * 4) {
        int out_w = (int)((double)h * kw_video_aspect() + 0.5);
        // Rounding is no reason to scale.
        if (abs(out_w - w) <= 2) out_w = w;
        int stride = w * 4;
        ok = head.biHeight > 0 ? write_png(path, bits + (size_t)stride * (size_t)(h - 1), w, h, -stride, out_w) : write_png(path, bits, w, h, stride, out_w);
    }
    CoTaskMemFree(bits);
    return ok;
}

// A free name in the folder Pulse of the user's pictures. `name` may hold characters that file names cannot.
static int choose_path(const wchar_t *name, wchar_t *out, size_t cap) {
    PWSTR pictures = NULL;
    wchar_t clean[120];
    if (FAILED(SHGetKnownFolderPath(&FOLDERID_Pictures, KF_FLAG_CREATE, NULL, &pictures))) return 0;
    wcsncpy_s(clean, 120, name, _TRUNCATE);
    for (wchar_t *c = clean; *c; c++) if (*c < 32 || wcschr(L"<>:\"/\\|?*", *c)) *c = L'-';
    int ok = swprintf_s(out, cap, L"%ls\\Pulse", pictures) > 0;
    if (ok) CreateDirectoryW(out, NULL);
    for (int i = 1; ok; i++) {
        if (i == 1) ok = swprintf_s(out, cap, L"%ls\\Pulse\\%ls.png", pictures, clean) > 0;
        else ok = swprintf_s(out, cap, L"%ls\\Pulse\\%ls (%d).png", pictures, clean, i) > 0;
        if (ok && GetFileAttributesW(out) == INVALID_FILE_ATTRIBUTES) break;
        if (i == 999) ok = 0;
    }
    CoTaskMemFree(pictures);
    return ok;
}

// Saves the current picture as `name`. Returns 1 when that worked.
int32_t kineto_save_picture(const uint8_t *name_ptr, size_t name_len) {
    wchar_t name[512], path[MAX_PATH];
    if (!kw_ctx.has_session || !kw_ctx.has_video) return 0;
    if (!kw_utf8_to_wide(name_ptr, name_len, name, 512) || !choose_path(name, path, MAX_PATH)) return 0;
    if (!kw_a4k_running()) return save_from_windows(path);
    int w = 0, h = 0;
    uint8_t *pixels = kw_a4k_picture(&w, &h);
    int ok = pixels && write_png(path, pixels, w, h, w * 4, w);
    free(pixels);
    return ok;
}
