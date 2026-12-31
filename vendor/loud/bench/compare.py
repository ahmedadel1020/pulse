"""Compares bbloud with ffmpeg on many clips: compare.py BBLOUD MEDIA_DIR OUT.json

Measuring: the clips of media.py, and one of them in every sample format, at many sampling rates and with 1 to 8 channels.
Levelling: every clip to several targets; ffmpeg measures the result.
A third number for the integrated loudness is computed here with numpy, in the plainest way.
ffmpeg's numbers come from the metadata of its ebur128 filter, which has more digits than its summary."""
import json, os, re, struct, subprocess, sys, tempfile
import numpy as np
from scipy.signal import lfilter, resample_poly
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from media import write_wav, CLIPS, RATE

BB, M, OUT = os.path.abspath(sys.argv[1]), sys.argv[2], sys.argv[3]
T = tempfile.mkdtemp()


def ours(path):
    return json.loads(subprocess.run([BB, "measure", path], check=True, capture_output=True, text=True).stdout)


def theirs(path):
    """Integrated loudness, range and true peak by ffmpeg."""
    e = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-nostdin", "-i", path, "-af",
                        "ebur128=peak=true:framelog=quiet:metadata=1,ametadata=print:file=-", "-f", "null", "-"],
                       check=True, capture_output=True, text=True)
    last, top = {}, 0.0
    for line in e.stdout.splitlines():
        k, _, v = line.partition("=")
        if k.startswith("lavfi.r128."):
            last[k[11:]] = v
    tail = e.stderr[e.stderr.rindex("Summary:"):]
    peak = float(re.search(r"Peak:\s+(\S+)", tail).group(1))
    tops = [float(v) for k, v in last.items() if k.startswith("true_peaks_ch")]
    if tops and max(tops) > 0:
        fine = 20 * np.log10(max(tops))
        # Only trust the finer number when it agrees with the summary.
        if abs(fine - peak) < 0.06:
            peak = fine
    return dict(integrated=float(last["I"]), range=float(last["LRA"]), true_peak=round(float(peak), 3))


def exact(path):
    """Integrated loudness computed here: brought to 48 kHz, filtered with the numbers of BS.1770 in one run, gated."""
    x, rate, mask = read_wav(path)
    if rate != 48000:
        g = np.gcd(rate, 48000)
        x = resample_poly(x, 48000 // g, rate // g, axis=0, window=("kaiser", 10.0))
    y = lfilter([1.53512485958697, -2.69169618940638, 1.19839281085285], [1, -1.69065929318241, 0.73248077421585], x, axis=0)
    y = lfilter([1, -2, 1], [1, -1.99004745483398, 0.99007225036621], y, axis=0)
    bits = [b for b in range(32) if mask >> b & 1][:x.shape[1]]
    side = {9, 10} if mask & 0x600 else {4, 5}
    w = np.array([0 if b == 3 else 1.41 if b in side else 1 for b in bits] or [1])
    e = (y ** 2) @ w
    e = e[:len(e) // 4800 * 4800].reshape(-1, 4800).mean(1)
    z = (e[:-3] + e[1:-2] + e[2:-1] + e[3:]) / 4
    z = z[z > 10 ** ((-70 + 0.691) / 10)]
    z = z[z > z.mean() / 10]
    return round(float(-0.691 + 10 * np.log10(z.mean())), 3)


def read_wav(path):
    b = open(path, "rb").read()
    fmt = b.index(b"fmt ") + 8
    tag, ch, rate, _, _, bits = struct.unpack("<HHIIHH", b[fmt:fmt + 16])
    mask = struct.unpack("<I", b[fmt + 20:fmt + 24])[0] if tag == 0xFFFE else {1: 4, 2: 3}[ch]
    if tag == 0xFFFE:
        tag = struct.unpack("<H", b[fmt + 24:fmt + 26])[0]
    at = b.index(b"data", fmt)
    d = b[at + 8:at + 8 + struct.unpack("<I", b[at + 4:at + 8])[0]]
    if bits == 24:
        u = np.frombuffer(d, "u1").reshape(-1, 3)
        v = np.zeros((len(u), 4), "u1")
        v[:, 1:] = u
        x = v.view("<i4")[:, 0] / 2.0 ** 31
    else:
        x = np.frombuffer(d, "<f4").astype("f8") if tag == 3 else np.frombuffer(d, f"<i{bits // 8}") / 2.0 ** (bits - 1)
    return x.reshape(-1, ch), rate, mask


rows = []


def measure(name, path, note=""):
    a, b = ours(path), theirs(path)
    d = {k: None if a[k] is None else round(a[k] - b[k], 3) for k in b}
    x = exact(path)
    rows.append(dict(job="measure", clip=name, bbloud=a, ffmpeg=b, exact=x, difference=d, note=note))
    print(f"measure {name:<18} I {a['integrated']!s:>7} {d['integrated']!s:>7}  LRA {a['range']!s:>6} {d['range']!s:>7}  TP {a['true_peak']!s:>6} {d['true_peak']!s:>7}  exact I: bbloud {a['integrated'] - x:+.3f} ffmpeg {b['integrated'] - x:+.3f} {note}", flush=True)


for c in CLIPS:
    measure(c, f"{M}/{c}.wav")

music = CLIPS["music"][0](np.random.default_rng(1), RATE * 40)
for kind in ("s16", "s24", "s32", "f32"):
    write_wav(f"{T}/k.wav", music, kind)
    measure("music " + kind, f"{T}/k.wav")
for rate in (8000, 11025, 16000, 22050, 32000, 44100, 88200, 96000, 176400, 192000):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"{T}/k.wav", "-ar", str(rate), "-c:a", "pcm_s24le", f"{T}/r.wav"], check=True)
    measure(f"music {rate} Hz", f"{T}/r.wav")
rng = np.random.default_rng(2)
wide = np.concatenate([CLIPS["music"][0](rng, RATE * 30) for _ in range(4)], 1) * 0.5
for ch, mask, note in ((1, 4, ""), (3, 7, ""), (4, 0x33, "quad"), (5, 0x37, "5.0"), (6, 0x3F, "5.1, back pair"), (6, 0x60F, "5.1, side pair"),
                       (7, 0x70F, "6.1"), (8, 0x63F, "7.1")):
    write_wav(f"{T}/c.wav", wide[:, :ch], "s24", RATE, mask)
    measure(f"{ch} channels {mask:X}", f"{T}/c.wav", note)

# Sound in one pair of loudspeakers only: where the weights of the two programs differ.
for ch, mask, on, note in ((8, 0x63F, (0, 1), "7.1, front only"), (8, 0x63F, (6, 7), "7.1, side only"), (8, 0x63F, (4, 5), "7.1, behind only"), (7, 0x70F, (4,), "6.1, behind only")):
    x = np.zeros((RATE * 30, ch), "f4")
    x[:, on] = wide[:, :len(on)]
    write_wav(f"{T}/c.wav", x, "s24", RATE, mask)
    measure(f"{ch} channels {mask:X}", f"{T}/c.wav", note)

for c in CLIPS:
    for to in (-23, -16, -14):
        r = json.loads(subprocess.run([BB, "level", "--to", str(to), "--peak", "-1.5", f"{M}/{c}.wav", "-o", f"{T}/l.wav"], check=True, capture_output=True, text=True).stdout)
        b = theirs(f"{T}/l.wav")
        off, over = round(b["integrated"] - to, 3), round(b["true_peak"] + 1.5, 3)
        rows.append(dict(job="level", clip=c, target=to, bbloud=r, ffmpeg=b, loudness_off=off, peak_over=over))
        print(f"level   {c:<8} to {to} {r['method']:<16} gain {r['gain_db']:>6} limiter {r['limiter_max_db']:>5} passes {r['passes']} reached {r['reached']!s:<5} ffmpeg: loudness off {off:>6}, peak {'over' if over > 0 else 'under'} the limit by {abs(over)}", flush=True)
json.dump(rows, open(OUT, "w"), indent=0)
