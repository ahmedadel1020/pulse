// The video popup that sits above the UI: placement, cut-outs for floating controls, and mouse input.
#include "kineto_internal.h"

#define KINETO_RESIZE_GRIP_PT 6.0f

static const wchar_t *k_video_class = L"KinetoVideoWindow";
static int g_class_registered = 0;
static const UINT_PTR KINETO_CLICK_TIMER = 1;

// How long a click waits for a second one. Most double-clicks are faster. A slower one takes back what its
// first click did, which beats making every click wait for as long as Windows allows between the two.
#define CLICK_WAIT_MS 160

static enum { CLICK_NONE, CLICK_WAITING, CLICK_DONE } g_click;
static int g_second_click; // The button is down for the second time, so letting go is not a click.

static void double_click(HWND hwnd, int action) {
    KillTimer(hwnd, KINETO_CLICK_TIMER);
    if (g_click == CLICK_DONE && kw_ctx.pending_mouse_action != 1) {
        kw_ctx.pending_mouse_action = 1;
        kw_ctx.next_mouse_action = action;
    } else {
        kw_ctx.pending_mouse_action = action;
    }
    g_click = CLICK_NONE;
    g_second_click = 1;
}

static void hide_video_windows(void) {
    if (kw_ctx.sub_hwnd && IsWindowVisible(kw_ctx.sub_hwnd)) ShowWindow(kw_ctx.sub_hwnd, SW_HIDE);
    if (IsWindowVisible(kw_ctx.video_hwnd)) ShowWindow(kw_ctx.video_hwnd, SW_HIDE);
    kw_ctx.video_rect_valid = 0;
}

// Clip the video window to a rounded rect minus every cut-out. `ox`/`oy` is the video origin
// relative to the host client area, in pixels.
static void apply_video_region(int ox, int oy, int w, int h, float s) {
    if (kw_ctx.hole_count == 0 && kw_ctx.corner_radius == 0) {
        SetWindowRgn(kw_ctx.video_hwnd, NULL, TRUE);
        return;
    }
    int r = (int)((float)kw_ctx.corner_radius * s) * 2;
    HRGN rgn = r > 0 ? CreateRoundRectRgn(0, 0, w + 1, h + 1, r, r) : CreateRectRgn(0, 0, w, h);
    if (!rgn) return;
    for (int i = 0; i < kw_ctx.hole_count; i++) {
        const float *q = &kw_ctx.holes[i * 5];
        int x0 = (int)(q[0] * s) - ox;
        int y0 = (int)(q[1] * s) - oy;
        int x1 = (int)((q[0] + q[2]) * s + 0.5f) - ox;
        int y1 = (int)((q[1] + q[3]) * s + 0.5f) - oy;
        int d = (int)(q[4] * s * 2.0f);
        HRGN hole = d > 0 ? CreateRoundRectRgn(x0, y0, x1 + 1, y1 + 1, d, d) : CreateRectRgn(x0, y0, x1, y1);
        if (!hole) continue;
        CombineRgn(rgn, rgn, hole, RGN_DIFF);
        DeleteObject(hole);
    }
    // The window owns the region after a successful call.
    if (!SetWindowRgn(kw_ctx.video_hwnd, rgn, TRUE)) DeleteObject(rgn);
}

// Shows `hwnd` at the given place directly above `base`. Unlike HWND_TOP, this does not cover the
// windows of other apps that are in front of `base`.
void kw_show_just_above(HWND hwnd, HWND base, int x, int y, int w, int h) {
    if (kw_ctx.mini) {
        SetWindowPos(hwnd, HWND_TOPMOST, x, y, w, h, SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_NOOWNERZORDER);
        return;
    }
    UINT flags = SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_NOOWNERZORDER;
    HWND above = GetWindow(base, GW_HWNDPREV);
    if (above == hwnd) {
        flags |= SWP_NOZORDER;
    } else if (!above || (GetWindowLongPtrW(above, GWL_EXSTYLE) & WS_EX_TOPMOST)) {
        above = HWND_TOP;
    }
    SetWindowPos(hwnd, above, x, y, w, h, flags);
}

// Width over height of the open video as it should look.
double kw_video_aspect(void) {
    double own = kw_a4k_aspect();
    if (own > 0) return own;
    SIZE size = {0}, shape = {0};
    if (kw_ctx.video_display && SUCCEEDED(IMFVideoDisplayControl_GetNativeVideoSize(kw_ctx.video_display, &size, &shape))) {
        if (shape.cx > 0 && shape.cy > 0) return (double)shape.cx / (double)shape.cy;
        if (size.cx > 0 && size.cy > 0) return (double)size.cx / (double)size.cy;
    }
    return 16.0 / 9.0;
}

// The size to draw a picture at, in the middle of a window. `fit` is as in `picture_fit`.
void kw_fit_picture(int fit, double aspect, int win_w, int win_h, int *w, int *h) {
    *w = win_w;
    *h = win_h;
    if (fit == 2 || aspect <= 0) return;
    int tall = (int)((double)win_w / aspect + 0.5), wide = (int)((double)win_h * aspect + 0.5);
    if ((fit == 1) == (tall > win_h)) *h = tall;
    else *w = wide;
}

// Call when the video window has changed to `w` by `h` pixels, or the picture should fit it in another way.
void kw_size_video(int w, int h) {
    if (kw_ctx.video_display && w > 0 && h > 0) {
        RECT all = { 0, 0, w, h };
        MFVideoNormalizedRect part = { 0.0f, 0.0f, 1.0f, 1.0f };
        int fit = kw_ctx.picture_fit;
        if (fit == 1) {
            int pic_w, pic_h;
            kw_fit_picture(1, kw_video_aspect(), w, h, &pic_w, &pic_h);
            float x = (1.0f - (float)w / (float)pic_w) * 0.5f, y = (1.0f - (float)h / (float)pic_h) * 0.5f;
            part = (MFVideoNormalizedRect){ x, y, 1.0f - x, 1.0f - y };
        }
        IMFVideoDisplayControl_SetAspectRatioMode(kw_ctx.video_display, fit ? MFVideoARMode_None : MFVideoARMode_PreservePicture | MFVideoARMode_PreservePixel);
        IMFVideoDisplayControl_SetVideoPosition(kw_ctx.video_display, &part, &all);
    }
    kw_a4k_resize(w, h);
    kw_size_held_picture(w, h);
}

void kineto_set_picture_fit(int32_t fit) {
    kw_ctx.picture_fit = fit < 0 || fit > 2 ? 0 : fit;
    kw_a4k_set_fit(kw_ctx.picture_fit);
    if (!kw_ctx.video_hwnd) return;
    RECT rc = {0};
    GetClientRect(kw_ctx.video_hwnd, &rc);
    kw_size_video(rc.right, rc.bottom);
    if (kw_ctx.video_display) IMFVideoDisplayControl_RepaintVideo(kw_ctx.video_display);
}

void kw_sync_video_window_to_host(void) {
    // The small player does not follow the main window.
    if (!kw_ctx.video_hwnd || kw_ctx.mini) return;
    if (!kw_ctx.has_session || !kw_ctx.has_video) {
        hide_video_windows();
        return;
    }
    HWND host = kw_find_host_hwnd();
    if (!host || IsIconic(host) || !IsWindowVisible(host)) {
        hide_video_windows();
        return;
    }
    // A file passed on the command line opens before the host exists. Attach the video to it now,
    // or clicking a floating control would raise the host above the video.
    if (GetWindow(kw_ctx.video_hwnd, GW_OWNER) != host) {
        SetWindowLongPtrW(kw_ctx.video_hwnd, GWLP_HWNDPARENT, (LONG_PTR)host);
        kw_ctx.video_rect_valid = 0;
    }
    RECT crc = {0};
    GetClientRect(host, &crc);
    POINT tl = { crc.left, crc.top };
    POINT br = { crc.right, crc.bottom };
    ClientToScreen(host, &tl);
    ClientToScreen(host, &br);
    int cw = br.x - tl.x;
    int ch = br.y - tl.y;

    float s = kw_window_scale(host);

    int left = (int)((float)kw_ctx.inset_left * s);
    int top = (int)((float)kw_ctx.inset_top * s);
    int right = (int)((float)kw_ctx.inset_right * s);
    int bottom = (int)((float)kw_ctx.inset_bottom * s);

    int vx = tl.x + left;
    int vy = tl.y + top;
    int vw = cw - left - right;
    int vh = ch - top - bottom;
    if (vw < 120 || vh < 80) {
        hide_video_windows();
        return;
    }
    RECT target = { vx, vy, vx + vw, vy + vh };
    int changed = !kw_ctx.video_rect_valid ||
        target.left != kw_ctx.last_video_rect.left ||
        target.top != kw_ctx.last_video_rect.top ||
        target.right != kw_ctx.last_video_rect.right ||
        target.bottom != kw_ctx.last_video_rect.bottom;
    if (changed || !IsWindowVisible(kw_ctx.video_hwnd)) {
        kw_show_just_above(kw_ctx.video_hwnd, host, vx, vy, vw, vh);
        kw_size_video(vw, vh);
        kw_ctx.last_video_rect = target;
        kw_ctx.video_rect_valid = 1;
        kw_ctx.region_dirty = 1;
    }
    if (kw_ctx.region_dirty) {
        apply_video_region(left, top, vw, vh, s);
        kw_ctx.region_dirty = 0;
    }
    kw_update_subtitle_overlay_bounds(0);
}

static LRESULT CALLBACK kineto_video_wndproc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    if (msg == WM_LBUTTONDOWN) {
        g_click = CLICK_NONE;
        g_second_click = 0;
    }
    if (kw_ctx.mini) {
        if (msg == WM_LBUTTONDBLCLK) {
            double_click(hwnd, 17); // back to the main window
            return 0;
        }
        if (msg == WM_RBUTTONUP) {
            KillTimer(hwnd, KINETO_CLICK_TIMER);
            kw_ctx.pending_mouse_action = 17; // back to the main window
            return 0;
        }
        if (kw_mini_mouse(msg)) return msg == WM_SETCURSOR;
    }
    switch (msg) {
        case WM_MOUSEACTIVATE:
            return MA_NOACTIVATE;
        case WM_NCHITTEST: {
            if (kw_ctx.mini) return HTCLIENT;
            // Edge-to-edge video covers the frameless host's resize grips and drag strip,
            // so hand those pixels back to the host window underneath.
            HWND host = kw_find_host_hwnd();
            if (host && !kw_ctx.fullscreen) {
                POINT pt = { (short)LOWORD(lp), (short)HIWORD(lp) };
                RECT rc = {0};
                GetClientRect(host, &rc);
                ScreenToClient(host, &pt);
                float s = kw_window_scale(host);
                int grip = (int)(KINETO_RESIZE_GRIP_PT * s);
                if (pt.y < (int)(kw_ctx.title_h * s) || pt.x < grip || pt.y < grip ||
                    pt.x >= rc.right - grip || pt.y >= rc.bottom - grip) {
                    return HTTRANSPARENT;
                }
            }
            return HTCLIENT;
        }
        case WM_LBUTTONDOWN:
        case WM_RBUTTONDOWN: {
            // This window never takes focus itself, so bring the player forward when it is behind another app.
            DWORD fg_pid = 0;
            GetWindowThreadProcessId(GetForegroundWindow(), &fg_pid);
            HWND host = kw_find_host_hwnd();
            if (host && fg_pid != GetCurrentProcessId()) SetForegroundWindow(host);
            break;
        }
        case WM_LBUTTONUP:
            if (!g_second_click) {
                g_click = CLICK_WAITING;
                SetTimer(hwnd, KINETO_CLICK_TIMER, CLICK_WAIT_MS, NULL);
            }
            g_second_click = 0;
            return 0;
        case WM_LBUTTONDBLCLK:
            double_click(hwnd, 10); // toggle fullscreen
            return 0;
        case KW_FIRST_FRAME:
            if ((HWND)wp == kw_a4k_window()) kw_release_picture();
            return 0;
        case WM_TIMER:
            if (wp == KINETO_CLICK_TIMER) {
                KillTimer(hwnd, KINETO_CLICK_TIMER);
                g_click = CLICK_DONE;
                kw_ctx.pending_mouse_action = 1; // toggle play/pause
                return 0;
            }
            break;
        case WM_DROPFILES:
            kw_take_drop((HDROP)wp);
            return 0;
        case WM_MOUSEWHEEL:
            kw_ctx.wheel += GET_WHEEL_DELTA_WPARAM(wp);
            return 0;
        case WM_RBUTTONUP:
            KillTimer(hwnd, KINETO_CLICK_TIMER);
            kw_ctx.pending_mouse_action = 16; // open settings panel (EQ & Color)
            return 0;
        case WM_MOVE:
            kw_update_subtitle_overlay_bounds(0);
            return 0;
        case WM_SIZE:
            kw_size_video(LOWORD(lp), HIWORD(lp));
            kw_update_subtitle_overlay_bounds(0);
            return 0;
        case WM_ERASEBKGND:
            // Black would flash before the picture is drawn again, and that has its own black bars.
            if (kw_ctx.video_display) return 1;
            break;
        case WM_PAINT:
            if (kw_ctx.video_display) {
                PAINTSTRUCT ps;
                BeginPaint(hwnd, &ps);
                IMFVideoDisplayControl_RepaintVideo(kw_ctx.video_display);
                EndPaint(hwnd, &ps);
                return 0;
            }
            break;
        case WM_CLOSE:
            if (kw_ctx.sub_hwnd) ShowWindow(kw_ctx.sub_hwnd, SW_HIDE);
            ShowWindow(hwnd, SW_HIDE);
            return 0;
        default:
            break;
    }
    return DefWindowProcW(hwnd, msg, wp, lp);
}

HWND kw_ensure_video_window(void) {
    if (kw_ctx.video_hwnd) return kw_ctx.video_hwnd;
    HINSTANCE hinst = GetModuleHandleW(NULL);
    if (!g_class_registered) {
        WNDCLASSW wc = {0};
        wc.style = CS_DBLCLKS;
        wc.lpfnWndProc = kineto_video_wndproc;
        wc.hInstance = hinst;
        wc.lpszClassName = k_video_class;
        wc.hCursor = LoadCursorW(NULL, IDC_ARROW);
        wc.hbrBackground = (HBRUSH)GetStockObject(BLACK_BRUSH);
        RegisterClassW(&wc);
        g_class_registered = 1;
    }
    kw_ctx.video_hwnd = CreateWindowExW(
        WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
        k_video_class,
        L"Pulse Video",
        WS_POPUP | WS_CLIPCHILDREN,
        0,
        0,
        640,
        360,
        kw_find_host_hwnd(),
        NULL,
        hinst,
        NULL
    );
    if (kw_ctx.video_hwnd) DragAcceptFiles(kw_ctx.video_hwnd, TRUE);
    kw_ensure_subtitle_window();
    return kw_ctx.video_hwnd;
}

void kineto_sync_video_bounds(
    int32_t fullscreen, int32_t left, int32_t top, int32_t right, int32_t bottom,
    int32_t radius, int32_t subtitle_lift, const float *holes, size_t hole_floats
) {
    int count = (int)(hole_floats / 5);
    if (count > KINETO_MAX_HOLES) count = KINETO_MAX_HOLES;
    size_t bytes = (size_t)count * 5 * sizeof(float);
    if (count != kw_ctx.hole_count || radius != kw_ctx.corner_radius ||
        (bytes > 0 && memcmp(kw_ctx.holes, holes, bytes) != 0)) {
        if (bytes > 0) memcpy(kw_ctx.holes, holes, bytes);
        kw_ctx.hole_count = count;
        kw_ctx.corner_radius = radius;
        kw_ctx.region_dirty = 1;
    }
    kw_ctx.fullscreen = fullscreen ? 1 : 0;
    kw_ctx.inset_left = left;
    kw_ctx.inset_top = top;
    kw_ctx.inset_right = right;
    kw_ctx.inset_bottom = bottom;
    if (!kw_ctx.mini) kw_ctx.subtitle_lift = subtitle_lift;
    kw_pump_session();
    if (kw_ctx.mini) kw_sync_mini();
    kw_sync_video_window_to_host();
}

// Update the Win32 video window title with the currently playing track.
void kineto_set_video_title(const uint8_t *title_ptr, size_t title_len) {
    if (!kw_ctx.video_hwnd) return;
    wchar_t wtitle[512];
    if (!kw_utf8_to_wide(title_ptr, title_len, wtitle, 512)) return;
    SetWindowTextW(kw_ctx.video_hwnd, wtitle);
}

// Show or hide the docked video surface for the pure-Blood `smear` software decode fallback.
void kineto_show_software_video(int32_t show) {
    kw_ensure_init();
    kw_ensure_video_window();
    kw_ctx.has_session = show ? 1 : 0;
    kw_ctx.has_video = show ? 1 : 0;
    kw_sync_video_window_to_host();
}

// Blit a top-down BGRA32 video frame into the docked video surface using HALFTONE scaling
// while preserving the native aspect ratio with black letterbox bars.
int32_t kineto_blit_bgra(const uint8_t *bgra_ptr, size_t bgra_len, uint32_t src_w, uint32_t src_h) {
    if (!bgra_ptr || src_w == 0 || src_h == 0) return -1;
    if (bgra_len < (size_t)src_w * (size_t)src_h * 4u) return -2;
    if (!kw_ctx.video_hwnd) {
        kw_ensure_init();
        kw_ensure_video_window();
    }
    if (!kw_ctx.video_hwnd) return -3;
    if (!IsWindowVisible(kw_ctx.video_hwnd)) {
        kw_sync_video_window_to_host();
    }
    HDC hdc = GetDC(kw_ctx.video_hwnd);
    if (!hdc) return -4;

    RECT rc = {0};
    GetClientRect(kw_ctx.video_hwnd, &rc);
    int dst_w = rc.right - rc.left;
    int dst_h = rc.bottom - rc.top;
    if (dst_w <= 0 || dst_h <= 0) {
        ReleaseDC(kw_ctx.video_hwnd, hdc);
        return 0;
    }

    // Preserve aspect ratio with dark letterbox bars matching Kineto's stage.
    int draw_w, draw_h;
    kw_fit_picture(kw_ctx.picture_fit, (double)src_w / (double)src_h, dst_w, dst_h, &draw_w, &draw_h);
    int draw_x = (dst_w - draw_w) / 2;
    int draw_y = (dst_h - draw_h) / 2;

    HBRUSH bg = CreateSolidBrush(RGB(0, 0, 0));
    if (draw_y > 0) {
        RECT top = { 0, 0, dst_w, draw_y };
        RECT bot = { 0, draw_y + draw_h, dst_w, dst_h };
        FillRect(hdc, &top, bg);
        FillRect(hdc, &bot, bg);
    }
    if (draw_x > 0) {
        RECT left = { 0, 0, draw_x, dst_h };
        RECT right = { draw_x + draw_w, 0, dst_w, dst_h };
        FillRect(hdc, &left, bg);
        FillRect(hdc, &right, bg);
    }
    DeleteObject(bg);

    BITMAPINFO bmi = {0};
    bmi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
    bmi.bmiHeader.biWidth = (LONG)src_w;
    bmi.bmiHeader.biHeight = -(LONG)src_h; // top-down
    bmi.bmiHeader.biPlanes = 1;
    bmi.bmiHeader.biBitCount = 32;
    bmi.bmiHeader.biCompression = BI_RGB;

    SetStretchBltMode(hdc, HALFTONE);
    SetBrushOrgEx(hdc, 0, 0, NULL);
    StretchDIBits(
        hdc,
        draw_x, draw_y, draw_w, draw_h,
        0, 0, (int)src_w, (int)src_h,
        bgra_ptr,
        &bmi,
        DIB_RGB_COLORS,
        SRCCOPY
    );
    ReleaseDC(kw_ctx.video_hwnd, hdc);
    return 0;
}
