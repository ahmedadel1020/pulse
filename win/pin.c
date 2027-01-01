// Turns the PIN of the private videos into something that can be saved without giving it away.
#include "kineto_internal.h"
#include <bcrypt.h>

#define PIN_ROUNDS 200000

int32_t kineto_random_bytes(uint8_t *out, uint64_t len) {
    return out && len <= 1024 && !BCryptGenRandom(NULL, out, (ULONG)len, BCRYPT_USE_SYSTEM_PREFERRED_RNG);
}

// Slow on purpose, so that trying all PINs takes long. Returns 0 when it did not work.
int32_t kineto_pin_hash(const uint8_t *pin, uint64_t pin_len, const uint8_t *salt, uint64_t salt_len, uint8_t *out, uint64_t out_len) {
    BCRYPT_ALG_HANDLE alg = NULL;
    if (!pin || !salt || !out || pin_len > 64 || salt_len > 64 || out_len > 64) return 0;
    if (BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, NULL, BCRYPT_ALG_HANDLE_HMAC_FLAG)) return 0;
    int ok = !BCryptDeriveKeyPBKDF2(alg, (PUCHAR)pin, (ULONG)pin_len, (PUCHAR)salt, (ULONG)salt_len, PIN_ROUNDS, out, (ULONG)out_len, 0);
    BCryptCloseAlgorithmProvider(alg, 0);
    return ok;
}
