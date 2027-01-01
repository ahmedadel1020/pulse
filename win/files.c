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
        ofn.lpstrFilter = L"Subtitles (*.srt;*.vtt;*.ass;*.ssa)\0*.srt;*.vtt;*.ass;*.ssa\0All Files (*.*)\0*.*\0";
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

// Guesses the code page of text that is not UTF-8.
static UINT guess_code_page(const uint8_t *text, size_t len) {
    size_t letters = 0, alef = 0, run = 0, longest = 0;
    for (size_t i = 0; i < len; i++) {
        if (text[i] < 0xC0) { run = 0; continue; }
        letters++;
        if (text[i] == 0xC7) alef++;
        if (++run > longest) longest = run;
    }
    // Western languages have accented letters only one or two at a time.
    if (longest < 4) return 1252;
    // 0xC7 is alef in Arabic, its most common letter, and a rare capital in Cyrillic.
    return alef * 20 > letters ? 1256 : 1251;
}

// Reads a whole text file as UTF-8, converting UTF-16 and older Windows code pages.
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
    return kw_make_utf8(out_ptr, read, out_cap);
}

// Converts `read` bytes of text in place. Returns the new length, or a negative number.
int32_t kw_make_utf8(uint8_t *out_ptr, DWORD read, size_t out_cap) {
    int utf16 = read >= 2 && out_ptr[0] == 0xFF && out_ptr[1] == 0xFE;
    if (!utf16 && (read == 0 || MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, (const char *)out_ptr, (int)read, NULL, 0) > 0)) {
        return (int32_t)read;
    }
    wchar_t *wide = (wchar_t *)malloc(((size_t)read + 1) * sizeof(wchar_t));
    if (!wide) return -5;
    int count;
    if (utf16) {
        count = (int)(read / 2) - 1;
        memcpy(wide, out_ptr + 2, (size_t)count * sizeof(wchar_t));
    } else {
        count = MultiByteToWideChar(guess_code_page(out_ptr, read), 0, (const char *)out_ptr, (int)read, wide, (int)read);
    }
    int written = count > 0 ? WideCharToMultiByte(CP_UTF8, 0, wide, count, (char *)out_ptr, (int)out_cap, NULL, NULL) : 0;
    free(wide);
    return written > 0 ? written : -6;
}

int32_t kineto_write_text_file(const uint8_t *path_ptr, size_t path_len, const uint8_t *data_ptr, size_t data_len) {
    wchar_t wpath[2048];
    if (!kw_utf8_to_wide(path_ptr, path_len, wpath, 2048)) return -1;
    HANDLE h = CreateFileW(wpath, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE && GetLastError() == ERROR_PATH_NOT_FOUND) {
        // The first save: the folder does not exist yet.
        wchar_t dir[2048];
        wcscpy(dir, wpath);
        wchar_t *slash = wcsrchr(dir, L'\\');
        wchar_t *forward = wcsrchr(dir, L'/');
        if (!slash || (forward && forward > slash)) slash = forward;
        if (slash) {
            *slash = L'\0';
            CreateDirectoryW(dir, NULL);
            h = CreateFileW(wpath, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
        }
    }
    if (h == INVALID_HANDLE_VALUE) return -2;
    DWORD written = 0;
    BOOL ok = TRUE;
    if (data_ptr && data_len > 0) {
        ok = WriteFile(h, data_ptr, (DWORD)data_len, &written, NULL);
    }
    CloseHandle(h);
    return ok ? 0 : -3;
}
