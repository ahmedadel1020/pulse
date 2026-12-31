// Shared state, startup, error text, and UTF-8 conversion.
#include "kineto_internal.h"

// Volume and speed start here, not in `kw_ensure_init`, so that saved values set before it are kept.
KinetoWinCtx kw_ctx = { .volume = 0.85f, .speed = 1.0f };

void kw_ensure_init(void) {
    if (kw_ctx.initialized) return;
    CoInitializeEx(NULL, COINIT_APARTMENTTHREADED);
    if (SUCCEEDED(MFStartup(MF_VERSION, MFSTARTUP_NOSOCKET))) {
        kw_ctx.mf_started = 1;
    }
    kw_ctx.initialized = 1;
}

void kw_set_last_error_str(const char *msg) {
    if (!msg) { kw_ctx.last_error[0] = '\0'; return; }
    snprintf(kw_ctx.last_error, sizeof(kw_ctx.last_error), "%s", msg);
}

void kw_set_last_hr_error(const char *stage, HRESULT hr) {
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
    snprintf(kw_ctx.last_error, sizeof(kw_ctx.last_error), "%s: %s (0x%08X)", stage, hint, (unsigned int)hr);
}

int32_t kineto_get_last_error(uint8_t *out_ptr, size_t out_cap) {
    if (!out_ptr || out_cap == 0) return 0;
    size_t n = strlen(kw_ctx.last_error);
    if (n == 0) return 0;
    if (n >= out_cap) n = out_cap - 1;
    memcpy(out_ptr, kw_ctx.last_error, n);
    out_ptr[n] = '\0';
    return (int32_t)n;
}

int kw_utf8_to_wide(const uint8_t *src, size_t src_len, wchar_t *dst, int dst_cap) {
    if (!src || src_len == 0 || !dst || dst_cap <= 1) return 0;
    int n = MultiByteToWideChar(CP_UTF8, 0, (const char *)src, (int)src_len, dst, dst_cap - 1);
    if (n <= 0) return 0;
    dst[n] = L'\0';
    return n;
}

int32_t kw_wide_to_utf8(const wchar_t *src, uint8_t *dst, size_t dst_cap) {
    if (!src || !dst || dst_cap == 0) return -1;
    int n = WideCharToMultiByte(CP_UTF8, 0, src, -1, (char *)dst, (int)dst_cap, NULL, NULL);
    if (n <= 1) return -1;
    return (int32_t)(n - 1); // exclude trailing NUL
}

// Monotonic tick count in milliseconds (for fullscreen auto-hide idle timer).
uint64_t kineto_now_ms(void) {
    return (uint64_t)GetTickCount64();
}
