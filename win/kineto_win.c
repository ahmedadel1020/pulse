// Kineto Windows native media shim:
//   - Media Foundation (IMFMediaSession + EVR video window + SAR audio)
//   - Win32 Open File dialogs (comdlg32)
//   - Zero inline assembly (Blood MSVC x86-64 safe)
//
// All COM/Win32 state lives inside a single static context guarded by a mutex
// because Blood calls these entry points from the UI/main thread.

#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS

#include <windows.h>
#include <commdlg.h>
#include <objbase.h>
#include <mfapi.h>
#include <mfidl.h>
#include <mfreadwrite.h>
#include <mferror.h>
#include <evr.h>
#include <propvarutil.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <shlobj.h>
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

typedef struct KinetoWinCtx {
    int initialized;
    int mf_started;
    int has_session;
    int is_playing;
    int muted;
    float volume;
    float speed;
    int64_t duration_100ns;
    int64_t last_pos_100ns;

    HWND host_hwnd;
    HWND video_hwnd;
    HWND sub_hwnd;
    int has_video;
    int drawer_open;
    int fullscreen;
    int controls_visible;
    int host_is_fs;
    LONG saved_style;
    LONG saved_ex_style;
    WINDOWPLACEMENT saved_placement;
    POINT last_cursor;
    RECT last_sub_rect;
    int sub_rect_valid;
    RECT last_video_rect;
    int video_rect_valid;
    int pending_mouse_action;
    ULONGLONG last_seek_tick;
    wchar_t sub_text[1024];
    char last_error[256];
    IMFMediaSession *session;
    IMFMediaSource *source;
    IMFPresentationClock *clock;
    IMFSimpleAudioVolume *audio_vol;
    IMFVideoDisplayControl *video_display;
    IMFRateControl *rate_ctrl;

    // WASAPI PCM output (for pure-Blood FLAC decoding path).
    IMMDeviceEnumerator *mm_enum;
    IMMDevice *mm_device;
    IAudioClient *audio_client;
    IAudioRenderClient *render_client;
    UINT32 wasapi_buf_frames;
    UINT32 wasapi_frame_bytes;

    // Global media key edge tracking (works even when the EVR video window has focus).
    uint8_t prev_key_state[16];
    float brightness;
    float contrast;
    float saturation;
    int hotkeys_init;
} KinetoWinCtx;

static KinetoWinCtx g_ctx = {0};

static const wchar_t *k_video_class = L"KinetoVideoWindow";
static const wchar_t *k_sub_class = L"KinetoSubtitleOverlay";
static int g_class_registered = 0;

static void set_last_error_str(const char *msg) {
    if (!msg) { g_ctx.last_error[0] = '\0'; return; }
    snprintf(g_ctx.last_error, sizeof(g_ctx.last_error), "%s", msg);
}

static void set_last_hr_error(const char *stage, HRESULT hr) {
    const char *hint = "";
    switch ((uint32_t)hr) {
        case 0xC00D36C4u: hint = "Unsupported container/bytestream format"; break;
        case 0xC00D5212u: hint = "No suitable Windows codec/decoder installed"; break;
        case 0xC00D36B4u: hint = "Unsupported media type"; break;
        case 0xC00D36B2u: hint = "Invalid media source"; break;
        case 0x80070002u: hint = "File not found"; break;
        case 0x80070005u: hint = "Access denied"; break;
        default: hint = "Media Foundation error"; break;
    }
    snprintf(g_ctx.last_error, sizeof(g_ctx.last_error), "%s: %s (0x%08X)", stage, hint, (unsigned int)hr);
}

static BOOL CALLBACK find_host_enum_cb(HWND hwnd, LPARAM lp) {
    DWORD pid = 0;
    GetWindowThreadProcessId(hwnd, &pid);
    if (pid != GetCurrentProcessId()) return TRUE;
    if (!IsWindowVisible(hwnd)) return TRUE;
    if (hwnd == g_ctx.video_hwnd || hwnd == g_ctx.sub_hwnd) return TRUE;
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

static HWND find_host_hwnd(void) {
    if (g_ctx.host_hwnd && IsWindow(g_ctx.host_hwnd)) {
        return g_ctx.host_hwnd;
    }
    HWND found = NULL;
    EnumWindows(find_host_enum_cb, (LPARAM)&found);
    g_ctx.host_hwnd = found;
    return found;
}

static void update_subtitle_overlay_bounds(int force_repaint) {
    if (!g_ctx.video_hwnd || !g_ctx.sub_hwnd) return;
    if (!IsWindowVisible(g_ctx.video_hwnd) || g_ctx.sub_text[0] == L'\0') {
        if (IsWindowVisible(g_ctx.sub_hwnd)) {
            ShowWindow(g_ctx.sub_hwnd, SW_HIDE);
        }
        g_ctx.sub_rect_valid = 0;
        return;
    }
    RECT rc = {0};
    GetClientRect(g_ctx.video_hwnd, &rc);
    POINT tl = { rc.left, rc.top };
    POINT br = { rc.right, rc.bottom };
    ClientToScreen(g_ctx.video_hwnd, &tl);
    ClientToScreen(g_ctx.video_hwnd, &br);
    int w = br.x - tl.x;
    int h = br.y - tl.y;
    if (w < 80 || h < 80) {
        if (IsWindowVisible(g_ctx.sub_hwnd)) {
            ShowWindow(g_ctx.sub_hwnd, SW_HIDE);
        }
        g_ctx.sub_rect_valid = 0;
        return;
    }
    int strip_h = 72;
    if (strip_h > h / 3) strip_h = h / 3;
    int pad_x = 24;
    int x = tl.x + pad_x;
    int sw = w - pad_x * 2;
    int y = br.y - strip_h - 18;
    RECT target = { x, y, x + sw, y + strip_h };
    int moved = !g_ctx.sub_rect_valid ||
        target.left != g_ctx.last_sub_rect.left ||
        target.top != g_ctx.last_sub_rect.top ||
        target.right != g_ctx.last_sub_rect.right ||
        target.bottom != g_ctx.last_sub_rect.bottom;
    if (moved || !IsWindowVisible(g_ctx.sub_hwnd)) {
        SetWindowPos(g_ctx.sub_hwnd, HWND_TOP, x, y, sw, strip_h, SWP_NOACTIVATE | SWP_SHOWWINDOW);
        g_ctx.last_sub_rect = target;
        g_ctx.sub_rect_valid = 1;
        force_repaint = 1;
    }
    if (force_repaint) {
        InvalidateRect(g_ctx.sub_hwnd, NULL, FALSE);
    }
}

static void sync_video_window_to_host(void) {
    if (!g_ctx.video_hwnd) return;
    if (!g_ctx.has_session || !g_ctx.has_video) {
        if (g_ctx.sub_hwnd && IsWindowVisible(g_ctx.sub_hwnd)) ShowWindow(g_ctx.sub_hwnd, SW_HIDE);
        if (IsWindowVisible(g_ctx.video_hwnd)) ShowWindow(g_ctx.video_hwnd, SW_HIDE);
        g_ctx.video_rect_valid = 0;
        return;
    }
    HWND host = find_host_hwnd();
    if (!host || IsIconic(host) || !IsWindowVisible(host)) {
        if (g_ctx.sub_hwnd && IsWindowVisible(g_ctx.sub_hwnd)) ShowWindow(g_ctx.sub_hwnd, SW_HIDE);
        if (IsWindowVisible(g_ctx.video_hwnd)) ShowWindow(g_ctx.video_hwnd, SW_HIDE);
        g_ctx.video_rect_valid = 0;
        return;
    }
    // Only hide if another app's window is explicitly foreground; never hide on transient NULL
    // during Win32 fullscreen style transitions.
    HWND fg = GetForegroundWindow();
    if (fg) {
        DWORD fg_pid = 0;
        GetWindowThreadProcessId(fg, &fg_pid);
        if (fg_pid != GetCurrentProcessId()) {
            if (g_ctx.sub_hwnd && IsWindowVisible(g_ctx.sub_hwnd)) ShowWindow(g_ctx.sub_hwnd, SW_HIDE);
            if (IsWindowVisible(g_ctx.video_hwnd)) ShowWindow(g_ctx.video_hwnd, SW_HIDE);
            g_ctx.video_rect_valid = 0;
            return;
        }
    }
    RECT crc = {0};
    GetClientRect(host, &crc);
    POINT tl = { crc.left, crc.top };
    POINT br = { crc.right, crc.bottom };
    ClientToScreen(host, &tl);
    ClientToScreen(host, &br);
    int cw = br.x - tl.x;
    int ch = br.y - tl.y;

    UINT dpi = GetDpiForWindow(host);
    if (dpi == 0) dpi = 96;
    float s = (float)dpi / 96.0f;

    int top_h = g_ctx.fullscreen ? (g_ctx.controls_visible ? (int)(52.0f * s) : 0) : (int)(58.0f * s);
    int bot_h = g_ctx.fullscreen ? (g_ctx.controls_visible ? (int)(92.0f * s) : 0) : (int)(98.0f * s);
    int pad_x = g_ctx.fullscreen ? 0 : (int)(20.0f * s);
    int drawer_w = (g_ctx.drawer_open && !g_ctx.fullscreen) ? (int)(332.0f * s) : 0;

    int vx = tl.x + pad_x;
    int vy = tl.y + top_h;
    int vw = cw - pad_x * 2 - drawer_w;
    int vh = ch - top_h - bot_h;
    if (vw < 120 || vh < 80) {
        if (g_ctx.sub_hwnd && IsWindowVisible(g_ctx.sub_hwnd)) ShowWindow(g_ctx.sub_hwnd, SW_HIDE);
        if (IsWindowVisible(g_ctx.video_hwnd)) ShowWindow(g_ctx.video_hwnd, SW_HIDE);
        g_ctx.video_rect_valid = 0;
        return;
    }
    RECT target = { vx, vy, vx + vw, vy + vh };
    int changed = !g_ctx.video_rect_valid ||
        target.left != g_ctx.last_video_rect.left ||
        target.top != g_ctx.last_video_rect.top ||
        target.right != g_ctx.last_video_rect.right ||
        target.bottom != g_ctx.last_video_rect.bottom;
    if (changed || !IsWindowVisible(g_ctx.video_hwnd)) {
        SetWindowPos(g_ctx.video_hwnd, HWND_TOP, vx, vy, vw, vh, SWP_NOACTIVATE | SWP_SHOWWINDOW);
        if (g_ctx.video_display) {
            RECT vrc = { 0, 0, vw, vh };
            IMFVideoDisplayControl_SetVideoPosition(g_ctx.video_display, NULL, &vrc);
        }
        g_ctx.last_video_rect = target;
        g_ctx.video_rect_valid = 1;
    }
    update_subtitle_overlay_bounds(0);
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
            if (g_ctx.sub_text[0] != L'\0') {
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
                    DrawTextW(draw_dc, g_ctx.sub_text, -1, &sr, DT_CENTER | DT_VCENTER | DT_WORDBREAK);
                }
                SetTextColor(draw_dc, RGB(255, 255, 255));
                DrawTextW(draw_dc, g_ctx.sub_text, -1, &tr, DT_CENTER | DT_VCENTER | DT_WORDBREAK);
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

static int utf8_to_wide(const uint8_t *src, size_t src_len, wchar_t *dst, int dst_cap) {
    if (!src || src_len == 0 || !dst || dst_cap <= 1) return 0;
    int n = MultiByteToWideChar(CP_UTF8, 0, (const char *)src, (int)src_len, dst, dst_cap - 1);
    if (n <= 0) return 0;
    dst[n] = L'\0';
    return n;
}

static int32_t wide_to_utf8(const wchar_t *src, uint8_t *dst, size_t dst_cap) {
    if (!src || !dst || dst_cap == 0) return -1;
    int n = WideCharToMultiByte(CP_UTF8, 0, src, -1, (char *)dst, (int)dst_cap, NULL, NULL);
    if (n <= 1) return -1;
    return (int32_t)(n - 1); // exclude trailing NUL
}

static const UINT_PTR KINETO_CLICK_TIMER = 1;

static LRESULT CALLBACK kineto_video_wndproc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    switch (msg) {
        case WM_LBUTTONUP:
            // Wait briefly for a possible double-click before toggling play/pause.
            SetTimer(hwnd, KINETO_CLICK_TIMER, GetDoubleClickTime(), NULL);
            return 0;
        case WM_LBUTTONDBLCLK:
            KillTimer(hwnd, KINETO_CLICK_TIMER);
            g_ctx.pending_mouse_action = 10; // toggle fullscreen
            return 0;
        case WM_TIMER:
            if (wp == KINETO_CLICK_TIMER) {
                KillTimer(hwnd, KINETO_CLICK_TIMER);
                g_ctx.pending_mouse_action = 1; // toggle play/pause
                return 0;
            }
            break;
        case WM_RBUTTONUP:
            KillTimer(hwnd, KINETO_CLICK_TIMER);
            g_ctx.pending_mouse_action = 16; // open settings panel (EQ & Color)
            return 0;
        case WM_MOVE:
            update_subtitle_overlay_bounds(0);
            return 0;
        case WM_SIZE:
            if (g_ctx.video_display) {
                RECT rc = {0};
                GetClientRect(hwnd, &rc);
                IMFVideoDisplayControl_SetVideoPosition(g_ctx.video_display, NULL, &rc);
            }
            update_subtitle_overlay_bounds(0);
            return 0;
        case WM_PAINT:
            if (g_ctx.video_display) {
                PAINTSTRUCT ps;
                BeginPaint(hwnd, &ps);
                IMFVideoDisplayControl_RepaintVideo(g_ctx.video_display);
                EndPaint(hwnd, &ps);
                return 0;
            }
            break;
        case WM_CLOSE:
            if (g_ctx.sub_hwnd) ShowWindow(g_ctx.sub_hwnd, SW_HIDE);
            ShowWindow(hwnd, SW_HIDE);
            return 0;
        default:
            break;
    }
    return DefWindowProcW(hwnd, msg, wp, lp);
}

static void ensure_init(void) {
    if (g_ctx.initialized) return;
    g_ctx.volume = 0.85f;
    g_ctx.speed = 1.0f;
    CoInitializeEx(NULL, COINIT_APARTMENTTHREADED);
    if (SUCCEEDED(MFStartup(MF_VERSION, MFSTARTUP_NOSOCKET))) {
        g_ctx.mf_started = 1;
    }
    g_ctx.initialized = 1;
}

static HWND ensure_video_window(void) {
    if (g_ctx.video_hwnd) return g_ctx.video_hwnd;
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

        WNDCLASSW sc = {0};
        sc.lpfnWndProc = kineto_sub_wndproc;
        sc.hInstance = hinst;
        sc.lpszClassName = k_sub_class;
        sc.hbrBackground = (HBRUSH)GetStockObject(BLACK_BRUSH);
        RegisterClassW(&sc);
        g_class_registered = 1;
    }
    g_ctx.video_hwnd = CreateWindowExW(
        WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
        k_video_class,
        L"Pulse Video",
        WS_POPUP,
        0,
        0,
        640,
        360,
        find_host_hwnd(),
        NULL,
        hinst,
        NULL
    );
    if (!g_ctx.sub_hwnd) {
        g_ctx.sub_hwnd = CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW,
            k_sub_class,
            L"",
            WS_POPUP,
            0, 0, 100, 60,
            g_ctx.video_hwnd,
            NULL,
            hinst,
            NULL
        );
        if (g_ctx.sub_hwnd) {
            SetLayeredWindowAttributes(g_ctx.sub_hwnd, RGB(1, 2, 3), 255, LWA_COLORKEY);
        }
    }
    return g_ctx.video_hwnd;
}

static void release_session(void) {
    if (g_ctx.session) {
        IMFMediaSession_Close(g_ctx.session);
        IMFMediaSession_Shutdown(g_ctx.session);
    }
    if (g_ctx.source) {
        IMFMediaSource_Shutdown(g_ctx.source);
    }
    if (g_ctx.rate_ctrl) { IMFRateControl_Release(g_ctx.rate_ctrl); g_ctx.rate_ctrl = NULL; }
    if (g_ctx.video_display) { IMFVideoDisplayControl_Release(g_ctx.video_display); g_ctx.video_display = NULL; }
    if (g_ctx.audio_vol) { IMFSimpleAudioVolume_Release(g_ctx.audio_vol); g_ctx.audio_vol = NULL; }
    if (g_ctx.clock) { IMFPresentationClock_Release(g_ctx.clock); g_ctx.clock = NULL; }
    if (g_ctx.source) { IMFMediaSource_Release(g_ctx.source); g_ctx.source = NULL; }
    if (g_ctx.session) { IMFMediaSession_Release(g_ctx.session); g_ctx.session = NULL; }
    g_ctx.has_session = 0;
    g_ctx.has_video = 0;
    g_ctx.is_playing = 0;
    g_ctx.duration_100ns = 0;
    g_ctx.last_pos_100ns = 0;
    if (g_ctx.sub_hwnd) ShowWindow(g_ctx.sub_hwnd, SW_HIDE);
    if (g_ctx.video_hwnd) ShowWindow(g_ctx.video_hwnd, SW_HIDE);
}

static void apply_audio_volume(void) {
    if (!g_ctx.audio_vol) return;
    float vol = g_ctx.muted ? 0.0f : g_ctx.volume;
    if (vol < 0.0f) vol = 0.0f;
    if (vol > 1.0f) vol = 1.0f;
    IMFSimpleAudioVolume_SetMasterVolume(g_ctx.audio_vol, vol);
    IMFSimpleAudioVolume_SetMute(g_ctx.audio_vol, g_ctx.muted ? TRUE : FALSE);
}

static HRESULT add_stream_node(
    IMFTopology *topo,
    IMFPresentationDescriptor *pd,
    IMFStreamDescriptor *sd,
    HWND video_hwnd,
    int *out_has_video
) {
    IMFMediaTypeHandler *handler = NULL;
    HRESULT hr = IMFStreamDescriptor_GetMediaTypeHandler(sd, &handler);
    if (FAILED(hr)) return hr;

    GUID major = {0};
    hr = IMFMediaTypeHandler_GetMajorType(handler, &major);
    IMFMediaTypeHandler_Release(handler);
    if (FAILED(hr)) return hr;

    IMFActivate *activate = NULL;
    if (IsEqualGUID(&major, &MFMediaType_Audio)) {
        hr = MFCreateAudioRendererActivate(&activate);
    } else if (IsEqualGUID(&major, &MFMediaType_Video)) {
        if (out_has_video) *out_has_video = 1;
        hr = MFCreateVideoRendererActivate(video_hwnd, &activate);
    } else {
        return S_FALSE;
    }
    if (FAILED(hr)) return hr;

    IMFTopologyNode *src_node = NULL;
    IMFTopologyNode *out_node = NULL;
    hr = MFCreateTopologyNode(MF_TOPOLOGY_SOURCESTREAM_NODE, &src_node);
    if (SUCCEEDED(hr)) hr = IMFTopologyNode_SetUnknown(src_node, &MF_TOPONODE_SOURCE, (IUnknown *)g_ctx.source);
    if (SUCCEEDED(hr)) hr = IMFTopologyNode_SetUnknown(src_node, &MF_TOPONODE_PRESENTATION_DESCRIPTOR, (IUnknown *)pd);
    if (SUCCEEDED(hr)) hr = IMFTopologyNode_SetUnknown(src_node, &MF_TOPONODE_STREAM_DESCRIPTOR, (IUnknown *)sd);
    if (SUCCEEDED(hr)) hr = MFCreateTopologyNode(MF_TOPOLOGY_OUTPUT_NODE, &out_node);
    if (SUCCEEDED(hr)) hr = IMFTopologyNode_SetObject(out_node, (IUnknown *)activate);
    if (SUCCEEDED(hr)) hr = IMFTopologyNode_SetUINT32(out_node, &MF_TOPONODE_STREAMID, 0);
    if (SUCCEEDED(hr)) hr = IMFTopology_AddNode(topo, src_node);
    if (SUCCEEDED(hr)) hr = IMFTopology_AddNode(topo, out_node);
    if (SUCCEEDED(hr)) hr = IMFTopologyNode_ConnectOutput(src_node, 0, out_node, 0);

    if (out_node) IMFTopologyNode_Release(out_node);
    if (src_node) IMFTopologyNode_Release(src_node);
    if (activate) IMFActivate_Release(activate);
    return hr;
}

int32_t kineto_mf_open(const uint8_t *path_ptr, size_t path_len, uint64_t *out_dur_ms) {
    if (out_dur_ms) *out_dur_ms = 0;
    set_last_error_str("");
    ensure_init();
    if (!g_ctx.mf_started) {
        set_last_error_str("Media Foundation failed to start");
        return -1;
    }

    wchar_t wpath[2048];
    if (!utf8_to_wide(path_ptr, path_len, wpath, 2048)) {
        set_last_error_str("Invalid UTF-8 file path");
        return -2;
    }

    release_session();

    IMFSourceResolver *resolver = NULL;
    HRESULT hr = MFCreateSourceResolver(&resolver);
    if (FAILED(hr)) {
        set_last_hr_error("MFCreateSourceResolver", hr);
        return -3;
    }

    MF_OBJECT_TYPE obj_type = MF_OBJECT_INVALID;
    IUnknown *unk_src = NULL;
    hr = IMFSourceResolver_CreateObjectFromURL(
        resolver,
        wpath,
        MF_RESOLUTION_MEDIASOURCE | MF_RESOLUTION_CONTENT_DOES_NOT_HAVE_TO_MATCH_EXTENSION_OR_MIME_TYPE,
        NULL,
        &obj_type,
        &unk_src
    );
    IMFSourceResolver_Release(resolver);
    if (FAILED(hr) || !unk_src) {
        set_last_hr_error("Open URL", hr);
        return -4;
    }

    hr = IUnknown_QueryInterface(unk_src, &IID_IMFMediaSource, (void **)&g_ctx.source);
    IUnknown_Release(unk_src);
    if (FAILED(hr)) {
        set_last_hr_error("Query IMFMediaSource", hr);
        release_session();
        return -5;
    }

    hr = MFCreateMediaSession(NULL, &g_ctx.session);
    if (FAILED(hr)) {
        set_last_hr_error("MFCreateMediaSession", hr);
        release_session();
        return -6;
    }

    IMFPresentationDescriptor *pd = NULL;
    hr = IMFMediaSource_CreatePresentationDescriptor(g_ctx.source, &pd);
    if (FAILED(hr)) {
        set_last_hr_error("CreatePresentationDescriptor", hr);
        release_session();
        return -7;
    }

    UINT64 dur = 0;
    if (SUCCEEDED(IMFPresentationDescriptor_GetUINT64(pd, &MF_PD_DURATION, &dur))) {
        g_ctx.duration_100ns = (int64_t)dur;
        if (out_dur_ms) *out_dur_ms = (uint64_t)(dur / 10000ULL);
    }

    IMFTopology *topo = NULL;
    hr = MFCreateTopology(&topo);
    if (FAILED(hr)) {
        set_last_hr_error("MFCreateTopology", hr);
        IMFPresentationDescriptor_Release(pd);
        release_session();
        return -8;
    }

    DWORD count = 0;
    IMFPresentationDescriptor_GetStreamDescriptorCount(pd, &count);
    int has_video = 0;
    int added_streams = 0;
    HWND hwnd = ensure_video_window();
    for (DWORD i = 0; i < count; i++) {
        BOOL selected = FALSE;
        IMFStreamDescriptor *sd = NULL;
        if (SUCCEEDED(IMFPresentationDescriptor_GetStreamDescriptorByIndex(pd, i, &selected, &sd))) {
            if (selected) {
                HRESULT shr = add_stream_node(topo, pd, sd, hwnd, &has_video);
                if (shr == S_OK) {
                    added_streams++;
                }
            }
            IMFStreamDescriptor_Release(sd);
        }
    }

    if (added_streams == 0) {
        IMFTopology_Release(topo);
        IMFPresentationDescriptor_Release(pd);
        release_session();
        set_last_error_str("No playable audio or video streams found");
        return -10;
    }

    hr = IMFMediaSession_SetTopology(g_ctx.session, MFSESSION_SETTOPOLOGY_IMMEDIATE, topo);
    IMFTopology_Release(topo);
    IMFPresentationDescriptor_Release(pd);
    if (FAILED(hr)) {
        set_last_hr_error("SetTopology", hr);
        release_session();
        return -9;
    }

    // Pump initial session events briefly until the topology is ready so EVR/SAR/clock
    // services are bound reliably instead of returning NULL on slower codecs.
    ULONGLONG deadline = GetTickCount64() + 1800ULL;
    HRESULT topo_hr = S_OK;
    while (GetTickCount64() < deadline) {
        IMFMediaEvent *evt = NULL;
        HRESULT ehr = IMFMediaSession_GetEvent(g_ctx.session, MF_EVENT_FLAG_NO_WAIT, &evt);
        if (ehr == MF_E_NO_EVENTS_AVAILABLE) {
            Sleep(15);
            continue;
        }
        if (FAILED(ehr) || !evt) break;
        MediaEventType met = MEUnknown;
        HRESULT status = S_OK;
        IMFMediaEvent_GetType(evt, &met);
        IMFMediaEvent_GetStatus(evt, &status);
        if (met == MESessionTopologyStatus) {
            UINT32 ts = 0;
            IMFMediaEvent_GetUINT32(evt, &MF_EVENT_TOPOLOGY_STATUS, &ts);
            IMFMediaEvent_Release(evt);
            if (FAILED(status)) {
                topo_hr = status;
                break;
            }
            if (ts == MF_TOPOSTATUS_READY) {
                break;
            }
            continue;
        }
        if (met == MESessionEnded || met == MESessionClosed || FAILED(status)) {
            if (FAILED(status)) topo_hr = status;
            IMFMediaEvent_Release(evt);
            break;
        }
        IMFMediaEvent_Release(evt);
    }

    if (FAILED(topo_hr)) {
        set_last_hr_error("Resolve topology", topo_hr);
        release_session();
        return -11;
    }

    // Grab control interfaces now that the topology is resolved.
    IMFClock *base_clock = NULL;
    if (SUCCEEDED(IMFMediaSession_GetClock(g_ctx.session, &base_clock)) && base_clock) {
        IUnknown_QueryInterface((IUnknown *)base_clock, &IID_IMFPresentationClock, (void **)&g_ctx.clock);
        IMFClock_Release(base_clock);
    }
    MFGetService((IUnknown *)g_ctx.session, &MR_POLICY_VOLUME_SERVICE, &IID_IMFSimpleAudioVolume, (void **)&g_ctx.audio_vol);
    MFGetService((IUnknown *)g_ctx.session, &MR_VIDEO_RENDER_SERVICE, &IID_IMFVideoDisplayControl, (void **)&g_ctx.video_display);
    MFGetService((IUnknown *)g_ctx.session, &MF_RATE_CONTROL_SERVICE, &IID_IMFRateControl, (void **)&g_ctx.rate_ctrl);

    apply_audio_volume();
    if (g_ctx.rate_ctrl && g_ctx.speed > 0.0f) {
        IMFRateControl_SetRate(g_ctx.rate_ctrl, FALSE, g_ctx.speed);
    }

    if (g_ctx.video_display) {
        // Preserve native picture and pixel aspect ratio (no stretching/soft distortion).
        IMFVideoDisplayControl_SetAspectRatioMode(
            g_ctx.video_display,
            MFVideoARMode_PreservePicture | MFVideoARMode_PreservePixel
        );
        // Match Kineto's pure black stage background for letterbox bars.
        IMFVideoDisplayControl_SetBorderColor(g_ctx.video_display, RGB(0, 0, 0));
        // Request sharp native repaint.
        IMFVideoDisplayControl_RepaintVideo(g_ctx.video_display);
    }

    g_ctx.has_session = 1;
    g_ctx.has_video = has_video ? 1 : 0;
    g_ctx.last_pos_100ns = 0;
    sync_video_window_to_host();
    return 0;
}

void kineto_mf_play(void) {
    if (!g_ctx.has_session || !g_ctx.session) return;
    PROPVARIANT var;
    PropVariantInit(&var);
    var.vt = VT_EMPTY;
    if (SUCCEEDED(IMFMediaSession_Start(g_ctx.session, &GUID_NULL, &var))) {
        g_ctx.is_playing = 1;
    }
    PropVariantClear(&var);
}

void kineto_mf_pause(void) {
    if (!g_ctx.has_session || !g_ctx.session) return;
    if (SUCCEEDED(IMFMediaSession_Pause(g_ctx.session))) {
        g_ctx.is_playing = 0;
    }
}

void kineto_mf_stop(void) {
    if (!g_ctx.has_session || !g_ctx.session) return;
    IMFMediaSession_Stop(g_ctx.session);
    g_ctx.is_playing = 0;
    g_ctx.last_pos_100ns = 0;
}

void kineto_mf_seek_ms(uint64_t pos_ms) {
    if (!g_ctx.has_session || !g_ctx.session) return;
    ULONGLONG now = GetTickCount64();
    if (now - g_ctx.last_seek_tick < 40ULL) {
        g_ctx.last_pos_100ns = (int64_t)(pos_ms * 10000ULL);
        return;
    }
    g_ctx.last_seek_tick = now;
    PROPVARIANT var;
    PropVariantInit(&var);
    var.vt = VT_I8;
    var.hVal.QuadPart = (LONGLONG)(pos_ms * 10000ULL);
    g_ctx.last_pos_100ns = var.hVal.QuadPart;
    IMFMediaSession_Start(g_ctx.session, &GUID_NULL, &var);
    PropVariantClear(&var);
    if (!g_ctx.is_playing) {
        IMFMediaSession_Pause(g_ctx.session);
    }
}

static void apply_host_fullscreen(int want_fs) {
    HWND host = find_host_hwnd();
    if (!host) return;
    if (want_fs && !g_ctx.host_is_fs) {
        g_ctx.saved_style = GetWindowLongW(host, GWL_STYLE);
        g_ctx.saved_ex_style = GetWindowLongW(host, GWL_EXSTYLE);
        g_ctx.saved_placement.length = sizeof(WINDOWPLACEMENT);
        GetWindowPlacement(host, &g_ctx.saved_placement);

        MONITORINFO mi = {0};
        mi.cbSize = sizeof(MONITORINFO);
        HMONITOR mon = MonitorFromWindow(host, MONITOR_DEFAULTTONEAREST);
        if (GetMonitorInfoW(mon, &mi)) {
            LONG style = (g_ctx.saved_style & ~(WS_CAPTION | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_SYSMENU)) | WS_POPUP;
            SetWindowLongW(host, GWL_STYLE, style);
            SetWindowLongW(host, GWL_EXSTYLE, g_ctx.saved_ex_style & ~(WS_EX_DLGMODALFRAME | WS_EX_WINDOWEDGE | WS_EX_CLIENTEDGE | WS_EX_STATICEDGE));
            SetWindowPos(
                host, HWND_TOP,
                mi.rcMonitor.left, mi.rcMonitor.top,
                mi.rcMonitor.right - mi.rcMonitor.left,
                mi.rcMonitor.bottom - mi.rcMonitor.top,
                SWP_NOOWNERZORDER | SWP_FRAMECHANGED | SWP_SHOWWINDOW
            );
        }
        g_ctx.host_is_fs = 1;
        SetForegroundWindow(host);
        g_ctx.video_rect_valid = 0;
        g_ctx.sub_rect_valid = 0;
    } else if (!want_fs && g_ctx.host_is_fs) {
        SetWindowLongW(host, GWL_STYLE, g_ctx.saved_style);
        SetWindowLongW(host, GWL_EXSTYLE, g_ctx.saved_ex_style);
        SetWindowPlacement(host, &g_ctx.saved_placement);
        SetWindowPos(host, NULL, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOOWNERZORDER | SWP_FRAMECHANGED);
        g_ctx.host_is_fs = 0;
        g_ctx.video_rect_valid = 0;
        g_ctx.sub_rect_valid = 0;
    }
}

void kineto_sync_video_bounds(int32_t drawer_open, int32_t fullscreen, int32_t controls_visible) {
    g_ctx.drawer_open = drawer_open ? 1 : 0;
    g_ctx.fullscreen = fullscreen ? 1 : 0;
    g_ctx.controls_visible = controls_visible ? 1 : 0;
    apply_host_fullscreen(g_ctx.fullscreen);
    sync_video_window_to_host();
}

// Returns 1 when the cursor is inside the top or bottom reveal edge zone of Kineto's window
// (so fullscreen menus appear only when touching the top/bottom edges, not from center movement).
int32_t kineto_poll_cursor_moved(void) {
    POINT pt = {0};
    if (!GetCursorPos(&pt)) return 0;
    HWND host = find_host_hwnd();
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
    UINT dpi = GetDpiForWindow(host);
    if (dpi == 0) dpi = 96;
    float s = (float)dpi / 96.0f;
    int top_zone = (int)(72.0f * s);
    int bot_zone = (int)(116.0f * s);
    if (pt.y <= tl.y + top_zone || pt.y >= br.y - bot_zone) {
        return 1;
    }
    return 0;
}

// Show or hide the docked video surface for the pure-Blood `smear` software decode fallback.
void kineto_show_software_video(int32_t show) {
    ensure_init();
    ensure_video_window();
    g_ctx.has_session = show ? 1 : 0;
    g_ctx.has_video = show ? 1 : 0;
    sync_video_window_to_host();
}

// Blit a top-down BGRA32 video frame into the docked video surface using HALFTONE scaling
// while preserving the native aspect ratio with dark `#050608` letterbox bars.
int32_t kineto_blit_bgra(const uint8_t *bgra_ptr, size_t bgra_len, uint32_t src_w, uint32_t src_h) {
    if (!bgra_ptr || src_w == 0 || src_h == 0) return -1;
    if (bgra_len < (size_t)src_w * (size_t)src_h * 4u) return -2;
    if (!g_ctx.video_hwnd) {
        ensure_init();
        ensure_video_window();
    }
    if (!g_ctx.video_hwnd) return -3;
    if (!IsWindowVisible(g_ctx.video_hwnd)) {
        sync_video_window_to_host();
    }
    HDC hdc = GetDC(g_ctx.video_hwnd);
    if (!hdc) return -4;

    RECT rc = {0};
    GetClientRect(g_ctx.video_hwnd, &rc);
    int dst_w = rc.right - rc.left;
    int dst_h = rc.bottom - rc.top;
    if (dst_w <= 0 || dst_h <= 0) {
        ReleaseDC(g_ctx.video_hwnd, hdc);
        return 0;
    }

    // Preserve aspect ratio with dark letterbox bars matching Kineto's stage.
    double sx = (double)dst_w / (double)src_w;
    double sy = (double)dst_h / (double)src_h;
    double scale = sx < sy ? sx : sy;
    int draw_w = (int)((double)src_w * scale);
    int draw_h = (int)((double)src_h * scale);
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
    ReleaseDC(g_ctx.video_hwnd, hdc);
    return 0;
}

void kineto_mf_set_volume(float volume) {
    g_ctx.volume = volume;
    if (!g_ctx.audio_vol && g_ctx.session) {
        MFGetService((IUnknown *)g_ctx.session, &MR_POLICY_VOLUME_SERVICE, &IID_IMFSimpleAudioVolume, (void **)&g_ctx.audio_vol);
    }
    apply_audio_volume();
}

void kineto_mf_set_muted(int32_t muted) {
    g_ctx.muted = muted ? 1 : 0;
    if (!g_ctx.audio_vol && g_ctx.session) {
        MFGetService((IUnknown *)g_ctx.session, &MR_POLICY_VOLUME_SERVICE, &IID_IMFSimpleAudioVolume, (void **)&g_ctx.audio_vol);
    }
    apply_audio_volume();
}

void kineto_mf_set_speed(float speed) {
    if (speed < 0.25f) speed = 0.25f;
    if (speed > 4.0f) speed = 4.0f;
    g_ctx.speed = speed;
    if (!g_ctx.rate_ctrl && g_ctx.session) {
        MFGetService((IUnknown *)g_ctx.session, &MF_RATE_CONTROL_SERVICE, &IID_IMFRateControl, (void **)&g_ctx.rate_ctrl);
    }
    if (g_ctx.rate_ctrl) {
        IMFRateControl_SetRate(g_ctx.rate_ctrl, FALSE, speed);
    }
}

uint64_t kineto_mf_position_ms(void) {
    if (g_ctx.clock) {
        MFTIME now = 0;
        if (SUCCEEDED(IMFPresentationClock_GetTime(g_ctx.clock, &now)) && now >= 0) {
            g_ctx.last_pos_100ns = (int64_t)now;
            return (uint64_t)(now / 10000LL);
        }
    }
    return g_ctx.last_pos_100ns > 0 ? (uint64_t)(g_ctx.last_pos_100ns / 10000LL) : 0ULL;
}

uint64_t kineto_mf_duration_ms(void) {
    return g_ctx.duration_100ns > 0 ? (uint64_t)(g_ctx.duration_100ns / 10000LL) : 0ULL;
}

void kineto_mf_shutdown(void) {
    release_session();
    if (g_ctx.sub_hwnd) {
        DestroyWindow(g_ctx.sub_hwnd);
        g_ctx.sub_hwnd = NULL;
    }
    if (g_ctx.video_hwnd) {
        DestroyWindow(g_ctx.video_hwnd);
        g_ctx.video_hwnd = NULL;
    }
    if (g_ctx.mf_started) {
        MFShutdown();
        g_ctx.mf_started = 0;
    }
}

int32_t kineto_get_last_error(uint8_t *out_ptr, size_t out_cap) {
    if (!out_ptr || out_cap == 0) return 0;
    size_t n = strlen(g_ctx.last_error);
    if (n == 0) return 0;
    if (n >= out_cap) n = out_cap - 1;
    memcpy(out_ptr, g_ctx.last_error, n);
    out_ptr[n] = '\0';
    return (int32_t)n;
}

void kineto_set_subtitle_text(const uint8_t *text_ptr, size_t text_len) {
    if (!text_ptr || text_len == 0) {
        if (g_ctx.sub_text[0] == L'\0') return;
        g_ctx.sub_text[0] = L'\0';
        update_subtitle_overlay_bounds(1);
        return;
    }
    wchar_t next[1024];
    if (!utf8_to_wide(text_ptr, text_len, next, 1024)) {
        if (g_ctx.sub_text[0] == L'\0') return;
        g_ctx.sub_text[0] = L'\0';
    } else if (wcscmp(g_ctx.sub_text, next) == 0) {
        return;
    } else {
        wcscpy_s(g_ctx.sub_text, 1024, next);
    }
    update_subtitle_overlay_bounds(1);
}

// Native Win32 file picker (replaces ui.desktop on Windows without __asm__).
int32_t kineto_pick_file(int32_t mode, uint8_t *out_ptr, size_t out_cap) {
    if (!out_ptr || out_cap < 4) return -1;
    wchar_t file_buf[2048];
    file_buf[0] = L'\0';

    OPENFILENAMEW ofn = {0};
    ofn.lStructSize = sizeof(ofn);
    ofn.hwndOwner = g_ctx.video_hwnd;
    ofn.lpstrFile = file_buf;
    ofn.nMaxFile = 2048;
    if (mode == 1) {
        ofn.lpstrFilter = L"Subtitles (*.srt;*.vtt)\0*.srt;*.vtt\0All Files (*.*)\0*.*\0";
        ofn.lpstrTitle = L"Load Subtitle File";
    } else {
        ofn.lpstrFilter =
            L"Media Files\0*.mp4;*.mkv;*.avi;*.wmv;*.mov;*.webm;*.mp3;*.flac;*.wav;*.m4a;*.aac;*.wma;*.ogg;*.opus\0"
            L"Video Files\0*.mp4;*.mkv;*.avi;*.wmv;*.mov;*.webm\0"
            L"Audio Files\0*.mp3;*.flac;*.wav;*.m4a;*.aac;*.wma;*.ogg;*.opus\0"
            L"All Files (*.*)\0*.*\0";
        ofn.lpstrTitle = L"Open Media File";
    }
    ofn.nFilterIndex = 1;
    ofn.Flags = OFN_PATHMUSTEXIST | OFN_FILEMUSTEXIST | OFN_NOCHANGEDIR;

    if (!GetOpenFileNameW(&ofn)) {
        return 0; // cancelled
    }
    return wide_to_utf8(file_buf, out_ptr, out_cap);
}

// WASAPI PCM sink (for pure-Blood FLAC decoder streaming).
static const CLSID CLSID_MMDeviceEnum = {0xbcde0395, 0xe52f, 0x467c, {0x8e, 0x3d, 0xc4, 0x57, 0x92, 0x91, 0x69, 0x2e}};
static const IID IID_IMMDeviceEnum = {0xa95664d2, 0x9614, 0x4f35, {0xa7, 0x46, 0xde, 0x8d, 0xb6, 0x36, 0x17, 0xe6}};
static const IID IID_IAudioClient_ = {0x1cb9ad4c, 0xdbfa, 0x4c32, {0xb1, 0x78, 0xc2, 0xf5, 0x68, 0xa7, 0x03, 0xb2}};
static const IID IID_IAudioRenderClient_ = {0xf294acfc, 0x3146, 0x4483, {0xa7, 0xbf, 0xad, 0xdc, 0xa7, 0xc2, 0x60, 0xe2}};

void kineto_wasapi_close(void) {
    if (g_ctx.audio_client) {
        IAudioClient_Stop(g_ctx.audio_client);
    }
    if (g_ctx.render_client) { IAudioRenderClient_Release(g_ctx.render_client); g_ctx.render_client = NULL; }
    if (g_ctx.audio_client) { IAudioClient_Release(g_ctx.audio_client); g_ctx.audio_client = NULL; }
    if (g_ctx.mm_device) { IMMDevice_Release(g_ctx.mm_device); g_ctx.mm_device = NULL; }
    if (g_ctx.mm_enum) { IMMDeviceEnumerator_Release(g_ctx.mm_enum); g_ctx.mm_enum = NULL; }
    g_ctx.wasapi_buf_frames = 0;
    g_ctx.wasapi_frame_bytes = 0;
}

int32_t kineto_wasapi_open(uint32_t sample_rate, uint32_t channels, uint32_t bits_per_sample) {
    ensure_init();
    kineto_wasapi_close();
    if (sample_rate == 0 || channels == 0 || bits_per_sample == 0) return -1;

    HRESULT hr = CoCreateInstance(
        &CLSID_MMDeviceEnum, NULL, CLSCTX_ALL, &IID_IMMDeviceEnum, (void **)&g_ctx.mm_enum
    );
    if (FAILED(hr)) return -2;

    hr = IMMDeviceEnumerator_GetDefaultAudioEndpoint(g_ctx.mm_enum, eRender, eConsole, &g_ctx.mm_device);
    if (FAILED(hr)) { kineto_wasapi_close(); return -3; }

    hr = IMMDevice_Activate(g_ctx.mm_device, &IID_IAudioClient_, CLSCTX_ALL, NULL, (void **)&g_ctx.audio_client);
    if (FAILED(hr)) { kineto_wasapi_close(); return -4; }

    WAVEFORMATEX wfx = {0};
    wfx.wFormatTag = WAVE_FORMAT_PCM;
    wfx.nChannels = (WORD)channels;
    wfx.nSamplesPerSec = sample_rate;
    wfx.wBitsPerSample = (WORD)bits_per_sample;
    wfx.nBlockAlign = (WORD)(channels * ((bits_per_sample + 7) / 8));
    wfx.nAvgBytesPerSec = sample_rate * wfx.nBlockAlign;
    wfx.cbSize = 0;

    DWORD stream_flags = AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM | AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY;
    REFERENCE_TIME hns_buffer = 2000000; // 200ms
    hr = IAudioClient_Initialize(g_ctx.audio_client, AUDCLNT_SHAREMODE_SHARED, stream_flags, hns_buffer, 0, &wfx, NULL);
    if (FAILED(hr)) { kineto_wasapi_close(); return -5; }

    hr = IAudioClient_GetBufferSize(g_ctx.audio_client, &g_ctx.wasapi_buf_frames);
    if (FAILED(hr)) { kineto_wasapi_close(); return -6; }

    hr = IAudioClient_GetService(g_ctx.audio_client, &IID_IAudioRenderClient_, (void **)&g_ctx.render_client);
    if (FAILED(hr)) { kineto_wasapi_close(); return -7; }

    g_ctx.wasapi_frame_bytes = wfx.nBlockAlign;
    hr = IAudioClient_Start(g_ctx.audio_client);
    if (FAILED(hr)) { kineto_wasapi_close(); return -8; }
    return 0;
}

int32_t kineto_wasapi_write(const uint8_t *pcm_ptr, size_t pcm_len) {
    if (!g_ctx.audio_client || !g_ctx.render_client || g_ctx.wasapi_frame_bytes == 0) return -1;
    if (!pcm_ptr || pcm_len == 0) return 0;

    size_t frame_bytes = g_ctx.wasapi_frame_bytes;
    size_t total_frames = pcm_len / frame_bytes;
    size_t written = 0;
    while (written < total_frames) {
        UINT32 padding = 0;
        if (FAILED(IAudioClient_GetCurrentPadding(g_ctx.audio_client, &padding))) return -2;
        UINT32 avail = g_ctx.wasapi_buf_frames > padding ? g_ctx.wasapi_buf_frames - padding : 0;
        if (avail == 0) {
            Sleep(5);
            continue;
        }
        size_t remain = total_frames - written;
        UINT32 chunk = (UINT32)(remain < avail ? remain : avail);
        BYTE *dst = NULL;
        if (FAILED(IAudioRenderClient_GetBuffer(g_ctx.render_client, chunk, &dst))) return -3;
        memcpy(dst, pcm_ptr + written * frame_bytes, (size_t)chunk * frame_bytes);
        IAudioRenderClient_ReleaseBuffer(g_ctx.render_client, chunk, 0);
        written += chunk;
    }
    return (int32_t)(written * frame_bytes);
}

int32_t kineto_write_text_file(const uint8_t *path_ptr, size_t path_len, const uint8_t *data_ptr, size_t data_len) {
    wchar_t wpath[2048];
    if (!utf8_to_wide(path_ptr, path_len, wpath, 2048)) return -1;
    HANDLE h = CreateFileW(wpath, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE) return -2;
    DWORD written = 0;
    BOOL ok = TRUE;
    if (data_ptr && data_len > 0) {
        ok = WriteFile(h, data_ptr, (DWORD)data_len, &written, NULL);
    }
    CloseHandle(h);
    return ok ? 0 : -3;
}

int32_t kineto_read_text_file(const uint8_t *path_ptr, size_t path_len, uint8_t *out_ptr, size_t out_cap) {
    if (!out_ptr || out_cap == 0) return -1;
    wchar_t wpath[2048];
    if (!utf8_to_wide(path_ptr, path_len, wpath, 2048)) return -2;
    HANDLE h = CreateFileW(wpath, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE) return -3;
    DWORD read = 0;
    BOOL ok = ReadFile(h, out_ptr, (DWORD)out_cap, &read, NULL);
    CloseHandle(h);
    if (!ok) return -4;
    return (int32_t)read;
}

// Update the Win32 video window title with the currently playing track.
void kineto_set_video_title(const uint8_t *title_ptr, size_t title_len) {
    if (!g_ctx.video_hwnd) return;
    wchar_t wtitle[512];
    if (!utf8_to_wide(title_ptr, title_len, wtitle, 512)) return;
    SetWindowTextW(g_ctx.video_hwnd, wtitle);
}

// Store video color adjustment parameters (brightness/contrast/saturation in 0..2).
// Applied live to the EVR video display when the active pipeline supports ProcAmp.
void kineto_set_video_adjust(float brightness, float contrast, float saturation) {
    g_ctx.brightness = brightness;
    g_ctx.contrast = contrast;
    g_ctx.saturation = saturation;
    if (g_ctx.video_display) {
        IMFVideoDisplayControl_RepaintVideo(g_ctx.video_display);
    }
}

// Monotonic tick count in milliseconds (for fullscreen auto-hide idle timer).
uint64_t kineto_now_ms(void) {
    return (uint64_t)GetTickCount64();
}

// Poll global media keys (always) and app shortcuts (when video window or foreground belongs to Kineto).
// Returns:
//   0 = none
//   1 = play/pause (VK_MEDIA_PLAY_PAUSE / Space)
//   2 = next       (VK_MEDIA_NEXT_TRACK / N)
//   3 = prev       (VK_MEDIA_PREV_TRACK / P)
//   4 = stop       (VK_MEDIA_STOP)
//   5 = seek +5s   (Right)
//   6 = seek -5s   (Left)
//   7 = vol +5%    (Up)
//   8 = vol -5%    (Down)
//   9 = mute       (M)
//  10 = fullscreen (F)
//  11 = subtitles  (S)
//  12 = frame +1   (.)
//  13 = frame -1   (,)
//  14 = speed up   (])
//  15 = speed down ([)
static int key_edge(int slot, int vk) {
    SHORT down = GetAsyncKeyState(vk);
    uint8_t is_down = (down & 0x8000) ? 1 : 0;
    uint8_t was_down = g_ctx.prev_key_state[slot];
    g_ctx.prev_key_state[slot] = is_down;
    return (is_down && !was_down) ? 1 : 0;
}

int32_t kineto_poll_media_key(void) {
    // Mouse shortcuts queued by the docked video window.
    if (g_ctx.pending_mouse_action != 0) {
        int32_t act = g_ctx.pending_mouse_action;
        g_ctx.pending_mouse_action = 0;
        return act;
    }

    // Hardware global media keys work system-wide.
    if (key_edge(0, VK_MEDIA_PLAY_PAUSE)) return 1;
    if (key_edge(1, VK_MEDIA_NEXT_TRACK)) return 2;
    if (key_edge(2, VK_MEDIA_PREV_TRACK)) return 3;
    if (key_edge(3, VK_MEDIA_STOP)) return 4;

    // App keyboard shortcuts only fire when a Kineto window is in the foreground.
    HWND fg = GetForegroundWindow();
    if (!fg) return 0;
    DWORD fg_pid = 0;
    GetWindowThreadProcessId(fg, &fg_pid);
    if (fg_pid != GetCurrentProcessId()) return 0;

    if (key_edge(4, VK_SPACE)) return 1;
    if (key_edge(5, VK_RIGHT)) return 5;
    if (key_edge(6, VK_LEFT)) return 6;
    if (key_edge(7, VK_UP)) return 7;
    if (key_edge(8, VK_DOWN)) return 8;
    if (key_edge(9, 'M')) return 9;
    if (key_edge(10, 'F')) return 10;
    if (key_edge(11, 'S')) return 11;
    if (key_edge(12, VK_OEM_PERIOD)) return 12;
    if (key_edge(13, VK_OEM_COMMA)) return 13;
    if (key_edge(14, VK_OEM_6)) return 14; // ]
    if (key_edge(15, VK_OEM_4)) return 15; // [
    if (g_ctx.fullscreen && (GetAsyncKeyState(VK_ESCAPE) & 0x8000)) return 10; // Esc exits fullscreen
    return 0;
}

// Native Win32 folder picker (`SHBrowseForFolderW`).
int32_t kineto_pick_folder(uint8_t *out_ptr, size_t out_cap) {
    if (!out_ptr || out_cap < 4) return -1;
    ensure_init();
    wchar_t path_buf[MAX_PATH];
    path_buf[0] = L'\0';
    BROWSEINFOW bi = {0};
    bi.hwndOwner = g_ctx.video_hwnd;
    bi.lpszTitle = L"Select Media Folder to Queue";
    bi.ulFlags = BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE;
    LPITEMIDLIST pidl = SHBrowseForFolderW(&bi);
    if (!pidl) return 0;
    BOOL ok = SHGetPathFromIDListW(pidl, path_buf);
    CoTaskMemFree((LPVOID)pidl);
    if (!ok) return 0;
    return wide_to_utf8(path_buf, out_ptr, out_cap);
}
