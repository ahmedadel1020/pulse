// Takes the user to a page in their browser, and notices when they copy its answer.
#include "kineto_internal.h"
#include <shellapi.h>

// Only for addresses that Pulse itself holds.
void kineto_open_page(const uint8_t *url, size_t len) {
    wchar_t wide[512];
    if (len >= 512 || kw_utf8_to_wide(url, len, wide, 512) <= 0 || wcsncmp(wide, L"https://", 8) != 0) return;
    ShellExecuteW(NULL, L"open", wide, NULL, NULL, SW_SHOWNORMAL);
}

// Another number whenever something was copied.
uint32_t kineto_copied_number(void) {
    return GetClipboardSequenceNumber();
}

// The copied text as UTF-8. Returns its length, 0 when it is no text or too long, and -1 while another program uses it.
int32_t kineto_copied_text(uint8_t *out_ptr, size_t out_cap) {
    if (!IsClipboardFormatAvailable(CF_UNICODETEXT)) return 0;
    if (!OpenClipboard(NULL)) return -1;
    int32_t n = 0;
    HANDLE data = GetClipboardData(CF_UNICODETEXT);
    const wchar_t *text = data ? GlobalLock(data) : NULL;
    if (text) {
        size_t room = GlobalSize(data) / sizeof(wchar_t), len = wcsnlen(text, room);
        // Three bytes at most for each.
        if (len < room && len * 3 < out_cap) n = kw_wide_to_utf8(text, out_ptr, out_cap);
        GlobalUnlock(data);
    }
    CloseClipboard();
    return n < 0 ? 0 : n;
}

// Shows Pulse above the browser. Windows may refuse to give it the keyboard, and then its button in the taskbar flashes.
void kineto_come_forward(void) {
    HWND host = kw_find_host_hwnd();
    if (!host) return;
    if (IsIconic(host)) ShowWindow(host, SW_RESTORE);
    const UINT keep = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE;
    SetWindowPos(host, HWND_TOPMOST, 0, 0, 0, 0, keep);
    SetWindowPos(host, HWND_NOTOPMOST, 0, 0, 0, 0, keep);
    SetForegroundWindow(host);
}
