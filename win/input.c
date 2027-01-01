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

// Like key_edge, and again every `every_ms` while the key is held.
static int key_repeat(int slot, int vk, int every_ms) {
    ULONGLONG now = GetTickCount64();
    if (key_edge(slot, vk)) {
        kw_ctx.key_repeat_at[slot] = now + 400;
        return 1;
    }
    if (!kw_ctx.prev_key_state[slot] || now < kw_ctx.key_repeat_at[slot]) return 0;
    kw_ctx.key_repeat_at[slot] = now + every_ms;
    return 1;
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
//   7 = vol +5%    (Up, or the wheel over the video)
//   8 = vol -5%    (Down, or the wheel)
//   9 = mute       (M)
//  10 = fullscreen (F)
//  11 = subtitles  (S)
//  12 = frame +1   (.)
//  13 = frame -1   (,)
//  14 = speed up   (])
//  15 = speed down ([)
//  16 = settings   (right-click on the video)
//  17 = small player (I)
//  18 = picture size (C)
//  19 = save picture (P)
//  20 = repeat a part (L)
//  21 = skip the intro (K)
// With `typing`, a text field has the keyboard and the app shortcuts rest.
int32_t kineto_poll_media_key(int32_t typing) {
    // Mouse shortcuts queued by the docked video window.
    if (kw_ctx.pending_mouse_action != 0) {
        int32_t act = kw_ctx.pending_mouse_action;
        kw_ctx.pending_mouse_action = kw_ctx.next_mouse_action;
        kw_ctx.next_mouse_action = 0;
        return act;
    }

    if (kw_ctx.wheel >= WHEEL_DELTA) { kw_ctx.wheel -= WHEEL_DELTA; return 7; }
    if (kw_ctx.wheel <= -WHEEL_DELTA) { kw_ctx.wheel += WHEEL_DELTA; return 8; }

    // Hardware global media keys work system-wide.
    if (key_edge(0, VK_MEDIA_PLAY_PAUSE)) return 1;
    if (key_edge(1, VK_MEDIA_NEXT_TRACK)) return 2;
    if (key_edge(2, VK_MEDIA_PREV_TRACK)) return 3;
    if (key_edge(3, VK_MEDIA_STOP)) return 4;

    if (typing) {
        kw_ctx.typed = 1;
        return 0;
    }
    if (kw_ctx.typed) {
        // The key that closed the field, or another one from it, is not a shortcut.
        for (int vk = VK_BACK; vk < 0xFF; vk++) if (GetAsyncKeyState(vk) & 0x8000) return 0;
        kw_ctx.typed = 0;
    }

    // App keyboard shortcuts only fire when a Kineto window is in the foreground.
    HWND fg = GetForegroundWindow();
    if (!fg) return 0;
    DWORD fg_pid = 0;
    GetWindowThreadProcessId(fg, &fg_pid);
    if (fg_pid != GetCurrentProcessId()) return 0;

    if (key_edge(4, VK_SPACE)) return 1;
    if (key_repeat(5, VK_RIGHT, 250)) return 5;
    if (key_repeat(6, VK_LEFT, 250)) return 6;
    if (key_repeat(7, VK_UP, 100)) return 7;
    if (key_repeat(8, VK_DOWN, 100)) return 8;
    if (key_edge(9, 'M')) return 9;
    if (key_edge(10, 'F')) return 10;
    if (key_edge(16, VK_F11)) return 10;
    if (key_edge(11, 'S')) return 11;
    if (key_edge(12, VK_OEM_PERIOD)) return 12;
    if (key_edge(13, VK_OEM_COMMA)) return 13;
    if (key_edge(14, VK_OEM_6)) return 14; // ]
    if (key_edge(15, VK_OEM_4)) return 15; // [
    if (key_edge(17, 'I')) return 17;
    if (key_edge(18, 'C')) return 18;
    if (key_edge(19, 'P')) return 19;
    if (key_edge(20, 'L')) return 20;
    if (key_edge(21, 'K')) return 21;
    if (kw_ctx.fullscreen && (GetAsyncKeyState(VK_ESCAPE) & 0x8000)) return 10; // Esc exits fullscreen
    return 0;
}
