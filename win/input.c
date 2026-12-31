// Media keys, keyboard shortcuts, and mouse actions queued by the video window.
#include "kineto_internal.h"

// Returns 1 on the poll where the key goes down.
static int key_edge(int slot, int vk) {
    SHORT down = GetAsyncKeyState(vk);
    uint8_t is_down = (down & 0x8000) ? 1 : 0;
    uint8_t was_down = kw_ctx.prev_key_state[slot];
    kw_ctx.prev_key_state[slot] = is_down;
    return (is_down && !was_down) ? 1 : 0;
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
//  16 = settings   (right-click on the video)
int32_t kineto_poll_media_key(void) {
    // Mouse shortcuts queued by the docked video window.
    if (kw_ctx.pending_mouse_action != 0) {
        int32_t act = kw_ctx.pending_mouse_action;
        kw_ctx.pending_mouse_action = 0;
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
    if (key_edge(16, VK_F11)) return 10;
    if (key_edge(11, 'S')) return 11;
    if (key_edge(12, VK_OEM_PERIOD)) return 12;
    if (key_edge(13, VK_OEM_COMMA)) return 13;
    if (key_edge(14, VK_OEM_6)) return 14; // ]
    if (key_edge(15, VK_OEM_4)) return 15; // [
    if (kw_ctx.fullscreen && (GetAsyncKeyState(VK_ESCAPE) & 0x8000)) return 10; // Esc exits fullscreen
    return 0;
}
