// Shared by the C files in this folder. They implement the `kineto_*` functions declared in
// `platform/win_sys.blood`; `kw_*` names are internal to this folder.
//
// State lives in one `kw_ctx`, without locks: Blood calls every entry point from the UI thread.
// The workers in `thumbnails.c` and `web_link.c` use only their own state.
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
#include <mftransform.h>
#include <mfreadwrite.h>
#include <mferror.h>
#include <evr.h>
#include <propvarutil.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <audiopolicy.h>
#include <shellapi.h>
#include <shlobj.h>
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define KINETO_MAX_HOLES 8
#define KINETO_THUMB_W 320
#define KINETO_THUMB_H 180
#define KINETO_EQ_BANDS 5
#define KINETO_EQ_CHANNELS 8

// The equalizer for one stream. See equalizer.c.
typedef struct {
    int rate, channels;
    float db[KINETO_EQ_BANDS]; // In use now, on the way to the settings.
    double coef[KINETO_EQ_BANDS][5];
    double past[KINETO_EQ_BANDS][KINETO_EQ_CHANNELS][2];
    float boost; // In use now, on the way to the setting.
    float gain;  // Of the limiter.
} KwEqualizer;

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
    int mini; // See mini_player.c.
    int picture_fit; // 0 shows all of the picture, 1 fills the window and cuts off the rest, 2 stretches.
    // The next session draws video as Windows does, whatever the settings.
    int plain_video;
    // The next session plays sound without the equalizer.
    int plain_audio;
    int has_audio;
    // The audio track to play, counted from 1, or 0 for the first one in `audio_language`, if there is any.
    int audio_wanted;
    wchar_t audio_language[16];
    // The track that plays, counted from 1. 0 when the file has no sound that can be played.
    int audio_number;
    // Where the last jump went, for the audio delay.
    volatile LONG64 play_from_100ns;
    int has_equalizer;       // The sound of the session goes through it.
    // What the open file was opened with. See kineto_mf_needs_reopen.
    int tried_own_renderer;
    int tried_equalizer;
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
    int next_mouse_action; // Comes after it.
    int wheel; // Turned and not yet handled, in WHEEL_DELTA units.
    // Windows takes up to seconds for one jump, so only one runs at a time and the newest target waits.
    int starts_pending;      // Start calls that have not reported back.
    int seek_active;
    int ended;               // Playback reached the end and nothing has been started since.
    int seek_queued;
    int seek_settling;       // Done, but the clock may not show the new place yet.
    int64_t seek_target_100ns;
    ULONGLONG seek_tick;
    // Anime4K gets no frames from a paused session, so a jump while paused plays silently until one arrives.
    int still_active;
    ULONGLONG still_tick;
    wchar_t sub_text[1024];
    // Shows above the other one, a little smaller.
    wchar_t sub_second[1024];
    // See kineto_set_subtitle_style.
    wchar_t sub_font[LF_FACESIZE];
    int sub_size;
    int sub_position;
    uint32_t sub_color; // 0xRRGGBB
    int sub_background; // How much of the picture the color behind the text covers, in percent.
    uint32_t sub_back_color; // 0xRRGGBB
    int sub_edge; // 0 is none, 1 an outline, and 2 a shadow.
    int sub_bold;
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
    UINT32 wasapi_bits;
    KwEqualizer wasapi_eq;

    // Global media key edge tracking (works even when the EVR video window has focus).
    uint8_t prev_key_state[22];
    ULONGLONG key_repeat_at[22];
    int typed; // Keys that are still down were typed into a text field.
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
void kw_take_drop(HDROP drop);
int kw_window_dpi(HWND hwnd);
float kw_window_scale(HWND hwnd);

// video_window.c
void kw_sync_video_window_to_host(void);
void kw_pump_session(void);
// Replacement for the start of the file being opened, or no bytes.
typedef struct {
    const uint8_t *bytes;
    size_t len;
    uint64_t resume_at;
} HeaderPatch;
HRESULT kw_resolve_file(const wchar_t *wpath, const HeaderPatch *patch, IMFMediaSource **out);
void kw_seek_picture_file(const wchar_t *from, const HeaderPatch *patch);
int kw_copy_open_file(wchar_t **from, HeaderPatch *patch, uint8_t **copy);
IMFByteStream *kw_open_patched_file(const wchar_t *wpath, const uint8_t *header, size_t header_len, uint64_t resume_at);
void kw_show_just_above(HWND hwnd, HWND base, int x, int y, int w, int h);
HWND kw_ensure_video_window(void);
double kw_video_aspect(void);
void kw_fit_picture(int fit, double aspect, int win_w, int win_h, int *w, int *h);
void kw_size_video(int w, int h);

// mini_player.c
void kw_sync_mini(void);
int kw_mini_mouse(UINT msg);

// held_picture.c
// The video window gets this from the render thread, with the window of the renderer, after its first frame.
#define KW_FIRST_FRAME (WM_APP + 1)
int kw_holding(void);
void kw_release_picture(void);
void kw_size_held_picture(int w, int h);

// subtitle_overlay.c
void kw_update_subtitle_overlay_bounds(int force_repaint);
void kw_ensure_subtitle_window(void);

// web_link.c
int kw_is_link(const wchar_t *path);
HRESULT kw_take_link(const wchar_t *url, IMFMediaSource **out);
void kw_forget_link(void);

// wasapi.c
void kw_apply_wasapi_volume(void);

// equalizer.c
int kw_eq_wanted(void);
void kw_eq_start(KwEqualizer *eq, int rate, int channels);
void kw_eq_flush(KwEqualizer *eq);
void kw_eq_process(KwEqualizer *eq, float *pcm, size_t frames);
IMFTransform *kw_eq_create_transform(void);

// files.c
int32_t kw_make_utf8(uint8_t *bytes, DWORD size, size_t cap);

// lead_filter.c
IMFTransform *kw_create_lead_filter(void);

// graphics_decoder.c
struct ID3D11Texture2D;
struct IDXGIAdapter;
struct IDXGIAdapter *kw_fast_adapter(void);
void kw_prepare_graphics_decoder(void);
void kw_stop_graphics_decoder(void);
void kw_decode_on_graphics_card(IMFTransform *decoder, IMFTransform *next);
IMFSample *kw_plain_frame(IMFSample *sample, int w, int h, int ten_bits, struct ID3D11Texture2D **staging);

// anime4k.c
int kw_a4k_wanted(void);
IMFActivate *kw_a4k_create_sink(IMFStreamDescriptor *sd);
int kw_a4k_start(IMFMediaSession *session, HWND parent);
void kw_a4k_prepare(void);
void kw_a4k_stop(void);
void kw_a4k_fail(void);
int kw_a4k_running(void);
HWND kw_a4k_window(void);
void kw_a4k_jump(int64_t time, int still);
int kw_a4k_leads_up(LONGLONG time, LONGLONG duration);
int kw_a4k_still_done(void);
void kw_a4k_end_still(void);
void kw_a4k_shutdown(void);
void kw_a4k_resize(int w, int h);
void kw_a4k_set_fit(int fit);
double kw_a4k_aspect(void);
uint8_t *kw_a4k_picture(int *w, int *h);

// media_session.c
float kw_effective_volume(void);
uint64_t kineto_mf_duration_ms(void);

#endif
