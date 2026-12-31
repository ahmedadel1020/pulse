"""Makes the test sounds: media.py DIR [SECONDS]

speech   bursts of a voice-like buzz with pauses, mono sound in two channels, 16 bit
music    chords, drums and hiss, wide stereo, 24 bit
peaks    quiet sound with a loud click or a loud note now and then, 16 bit
sparse   digital silence with short sounds, 32 bit float
film     5.1 with dialogue, effects at the sides and a strong low-frequency channel, 24 bit
Everything comes from fixed seeds, so the files are the same on every machine with the same numpy."""
import sys, struct, numpy as np

RATE = 48000


def write_wav(path, x, kind="s16", rate=RATE, mask=None):
    """x: frames x channels, full scale 1; or a list of such pieces, which are taken one by one."""
    pieces = x if isinstance(x, list) else [x]
    n, ch = sum(len(p) for p in pieces), pieces[0].shape[1]
    size = {"s16": 2, "s24": 3, "s32": 4, "f32": 4}[kind]
    tag = 3 if kind == "f32" else 1
    base = struct.pack("<HHIIHH", tag, ch, rate, rate * ch * size, ch * size, size * 8)
    if mask is None:
        fmt = base
    else:
        fmt = struct.pack("<H", 0xFFFE) + base[2:] + struct.pack("<HHI", 22, size * 8, mask)
        fmt += struct.pack("<H", tag) + bytes.fromhex("000000001000800000aa00389b71")
    data = n * ch * size
    with open(path, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", 4 + 8 + len(fmt) + 8 + data) + b"WAVEfmt " + struct.pack("<I", len(fmt)) + fmt)
        f.write(b"data" + struct.pack("<I", data))
        for y in (p[i:i + (1 << 20)] for p in pieces for i in range(0, len(p), 1 << 20)):
            if kind == "f32":
                f.write(y.astype("<f4").tobytes())
                continue
            full = 2.0 ** (size * 8 - 1)
            v = np.clip(np.round(y * full), -full, full - 1).astype("<i4")
            f.write(v.astype("<i2").tobytes() if kind == "s16" else v.tobytes() if kind == "s32"
                    else v.reshape(-1).view("u1").reshape(-1, 4)[:, :3].tobytes())


def smooth_noise(rng, n, every):
    """Slow random movement between 0 and 1."""
    k = n // every + 2
    return np.interp(np.arange(n) / every, np.arange(k), rng.random(k)).astype("f4")


def voice(rng, n):
    f = 110 + 60 * smooth_noise(rng, n, 9000)
    ph = np.cumsum(f / RATE)
    x = np.zeros(n, "f4")
    for h in range(1, 24):
        formant = np.exp(-((h * 130 - 600) / 500.0) ** 2) + 0.4 * np.exp(-((h * 130 - 2300) / 700.0) ** 2) + 0.02
        x += (formant * np.sin(2 * np.pi * h * ph)).astype("f4")
    x += 0.15 * rng.standard_normal(n).astype("f4") * smooth_noise(rng, n, 4000) ** 3
    syllable = np.clip(smooth_noise(rng, n, 5000) * 2 - 0.6, 0, 1)
    phrase = (smooth_noise(rng, n, 60000) > 0.3).astype("f4")
    phrase = np.convolve(phrase, np.ones(960, "f4") / 960, "same")
    return x * syllable * phrase


def speech(rng, n):
    v = voice(rng, n) * 0.12
    return np.stack([v, v], 1) + 0.0004 * rng.standard_normal((n, 1)).astype("f4")


def music(rng, n):
    t = np.arange(n) / RATE
    out = np.zeros((n, 2), "f4")
    beat = RATE // 2
    roots = [55.0, 73.4, 82.4, 65.4]
    for k, r in enumerate(roots):
        on = ((np.arange(n) // (beat * 4)) % 4 == k).astype("f4")
        on = np.convolve(on, np.ones(480, "f4") / 480, "same")
        for m, a in ((1, 0.5), (2, 0.3), (3, 0.25), (5, 0.15), (8, 0.1), (12, 0.06)):
            p = rng.random()
            out[:, 0] += (a * on * np.sin(2 * np.pi * r * m * t)).astype("f4")
            out[:, 1] += (a * on * np.sin(2 * np.pi * r * m * 1.003 * t + p)).astype("f4")
    since = (np.arange(n) % beat) / RATE
    kick = np.sin(2 * np.pi * (50 * since + 8 * (1 - np.exp(-since * 30)))) * np.exp(-since * 14)
    hat = rng.standard_normal((n, 2)).astype("f4") * (np.exp(-((np.arange(n) % (beat // 2)) / RATE) * 60)[:, None]).astype("f4")
    level = 0.3 + 0.7 * smooth_noise(rng, n, RATE * 20)
    return (0.22 * out + 0.5 * kick[:, None].astype("f4") + 0.1 * hat) * level[:, None] * 0.7


def peaks(rng, n):
    x = np.stack([voice(rng, n), voice(rng, n)], 1) * 0.02 + 0.001 * rng.standard_normal((n, 2)).astype("f4")
    at = int(RATE * 1.5)
    k = 0
    while at + RATE < n:
        if k % 2 == 0:
            d = np.exp(-np.arange(RATE // 8) / 300.0) * rng.standard_normal(RATE // 8)
            x[at:at + RATE // 8, k // 2 % 2] += (0.9 * d / np.abs(d).max()).astype("f4")
        else:
            m = RATE // 4
            w = np.hanning(m) * np.sin(2 * np.pi * (180 * (1 + k % 7)) * np.arange(m) / RATE)
            x[at:at + m] += (0.8 * w).astype("f4")[:, None]
        at += int(RATE * (3 + 6 * rng.random()))
        k += 1
    return np.clip(x, -0.99, 0.99)


def sparse(rng, n):
    x = np.zeros((n, 2), "f4")
    at = RATE
    while at + RATE < n:
        m = int(RATE * (0.05 + 0.4 * rng.random()))
        w = np.hanning(m) * np.sin(2 * np.pi * (200 + 3000 * rng.random()) * np.arange(m) / RATE) * (0.05 + 0.6 * rng.random())
        x[at:at + m] += w.astype("f4")[:, None] * np.array([1, 0.3 + rng.random() * 0.7], "f4")
        at += int(RATE * (2 + 8 * rng.random()))
    return x


def film(rng, n):
    m = music(rng, n)
    x = np.zeros((n, 6), "f4")
    x[:, 0:2] = 0.4 * m
    x[:, 2] = 0.12 * voice(rng, n)
    x[:, 3] = 0.6 * np.sin(2 * np.pi * 40 * np.arange(n) / RATE) * smooth_noise(rng, n, RATE * 3) ** 2
    x[:, 4:6] = 0.25 * m[:, ::-1] + 0.02 * rng.standard_normal((n, 2)).astype("f4") * smooth_noise(rng, n, RATE * 5)[:, None]
    return x


CLIPS = {"speech": (speech, "s16", None), "music": (music, "s24", None), "peaks": (peaks, "s16", None),
         "sparse": (sparse, "f32", None), "film": (film, "s24", 0x3F)}

if __name__ == "__main__":
    folder, seconds = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 3600
    for i, (name, (make, kind, mask)) in enumerate(CLIPS.items()):
        rng = np.random.default_rng(100 + i)
        ten = [make(rng, RATE * min(60, seconds - s)) for s in range(0, min(seconds, 600), 60)]
        # A long file repeats ten minutes. The pieces are the same objects, so an hour needs no more memory.
        parts = (ten * (seconds // 600 + 1))[:(seconds + 59) // 60]
        write_wav(f"{folder}/{name}.wav", parts, kind, mask=mask)
        print(name, seconds, "s", kind, flush=True)
