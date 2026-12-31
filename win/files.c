// File and folder pickers, and small text files.
#include "kineto_internal.h"

// Native Win32 file picker (replaces ui.desktop on Windows without __asm__).
int32_t kineto_pick_file(int32_t mode, uint8_t *out_ptr, size_t out_cap) {
    if (!out_ptr || out_cap < 4) return -1;
    wchar_t file_buf[2048];
    file_buf[0] = L'\0';

    OPENFILENAMEW ofn = {0};
    ofn.lStructSize = sizeof(ofn);
    ofn.hwndOwner = kw_ctx.video_hwnd;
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
    return kw_wide_to_utf8(file_buf, out_ptr, out_cap);
}

// Native Win32 folder picker (`SHBrowseForFolderW`).
int32_t kineto_pick_folder(uint8_t *out_ptr, size_t out_cap) {
    if (!out_ptr || out_cap < 4) return -1;
    kw_ensure_init();
    wchar_t path_buf[MAX_PATH];
    path_buf[0] = L'\0';
    BROWSEINFOW bi = {0};
    bi.hwndOwner = kw_ctx.video_hwnd;
    bi.lpszTitle = L"Select Media Folder to Queue";
    bi.ulFlags = BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE;
    LPITEMIDLIST pidl = SHBrowseForFolderW(&bi);
    if (!pidl) return 0;
    BOOL ok = SHGetPathFromIDListW(pidl, path_buf);
    CoTaskMemFree((LPVOID)pidl);
    if (!ok) return 0;
    return kw_wide_to_utf8(path_buf, out_ptr, out_cap);
}

int32_t kineto_read_text_file(const uint8_t *path_ptr, size_t path_len, uint8_t *out_ptr, size_t out_cap) {
    if (!out_ptr || out_cap == 0) return -1;
    wchar_t wpath[2048];
    if (!kw_utf8_to_wide(path_ptr, path_len, wpath, 2048)) return -2;
    HANDLE h = CreateFileW(wpath, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE) return -3;
    DWORD read = 0;
    BOOL ok = ReadFile(h, out_ptr, (DWORD)out_cap, &read, NULL);
    CloseHandle(h);
    if (!ok) return -4;
    return (int32_t)read;
}

int32_t kineto_write_text_file(const uint8_t *path_ptr, size_t path_len, const uint8_t *data_ptr, size_t data_len) {
    wchar_t wpath[2048];
    if (!kw_utf8_to_wide(path_ptr, path_len, wpath, 2048)) return -1;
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
