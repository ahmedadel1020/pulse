// Shared by the C files in this folder. They implement the `kineto_*` functions declared in
// `platform/win_sys.blood`; `kw_*` names are internal to this folder.
//
// State lives in one `kw_ctx`, without locks: Blood calls every entry point from the UI thread.
// The thumbnail worker uses only its own state in `thumbnails.c`.
#ifndef KINETO_INTERNAL_H
#define KINETO_INTERNAL_H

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
#include <audiopolicy.h>
#include <shlobj.h>
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define KINETO_MAX_HOLES 8
#define KINETO_THUMB_PX 96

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
    // See kineto_mf_missing_audio.
    int missing_audio;
    int fullscreen;
    // Points from each host client edge to the video surface, computed by `chrome_layout`.
    int inset_left;
    int inset_top;
    int inset_right;
    int inset_bottom;
    int corner_radius;
    // Points the subtitle strip sits above the bottom of the video, clear of floating controls.
    int subtitle_lift;
    // Rounded [x, y, w, h, radius] cut-outs in host client points. The UI under the video shows through.
    float holes[KINETO_MAX_HOLES * 5];
    int hole_count;
    int region_dirty;
    // Points at the top of the host that drag the window, and [x, y, w, h] controls inside them.
    float title_h;
    float title_rects[KINETO_MAX_HOLES * 4];
    int title_rect_count;
    POINT last_cursor;
    RECT last_sub_rect;
    int sub_rect_valid;
    RECT last_video_rect;
    int video_rect_valid;
    int pending_mouse_action;
    // Windows takes up to seconds for one jump, so only one runs at a time and the newest target waits.
    int starts_pending;      // Start calls that have not reported back.
    int seek_active;
    int ended;               // Playback reached the end and nothing has been started since.
    int seek_queued;
    int seek_settling;       // Done, but the clock may not show the new place yet.
    int64_t seek_target_100ns;
    ULONGLONG seek_tick;
    wchar_t sub_text[1024];
    // See kineto_set_subtitle_style.
    wchar_t sub_font[LF_FACESIZE];
    int sub_size;
    int sub_position;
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
    ISimpleAudioVolume *wasapi_volume;
    UINT32 wasapi_buf_frames;
    UINT32 wasapi_frame_bytes;
    UINT32 wasapi_rate;

    // Global media key edge tracking (works even when the EVR video window has focus).
    uint8_t prev_key_state[17];
    float brightness;
    float contrast;
    float saturation;
    int hotkeys_init;
} KinetoWinCtx;

extern KinetoWinCtx kw_ctx;

// context.c
void kw_ensure_init(void);
void kw_set_last_error_str(const char *msg);
void kw_set_last_hr_error(const char *stage, HRESULT hr);
int kw_utf8_to_wide(const uint8_t *src, size_t src_len, wchar_t *dst, int dst_cap);
int32_t kw_wide_to_utf8(const wchar_t *src, uint8_t *dst, size_t dst_cap);

// host_window.c
HWND kw_find_host_hwnd(void);
int kw_window_dpi(HWND hwnd);
float kw_window_scale(HWND hwnd);

// video_window.c
void kw_sync_video_window_to_host(void);
void kw_pump_session(void);
IMFByteStream *kw_open_patched_file(const wchar_t *wpath, const uint8_t *header, size_t header_len, uint64_t resume_at);
void kw_show_just_above(HWND hwnd, HWND base, int x, int y, int w, int h);
HWND kw_ensure_video_window(void);

// subtitle_overlay.c
void kw_update_subtitle_overlay_bounds(int force_repaint);
void kw_ensure_subtitle_window(void);

// wasapi.c
void kw_apply_wasapi_volume(void);

// media_session.c
float kw_effective_volume(void);
uint64_t kineto_mf_duration_ms(void);

#endif
