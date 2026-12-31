"""The limiter of bbloud beside those of ffmpeg: quality.py BBLOUD MEDIA_DIR OUT.json

Sine: 40 s of a quiet 997 Hz tone, then 5 s of a loud tone, then 20 s of the quiet one. The file is raised by 6 LU, which
pushes the loud tone far over -1.5 dBTP. Looked at are the middle 3 s of the loud tone: everything that is not the tone
itself (distortion), and how far the tone is below the limit.
Clips: the same gain for all, then loudness and true peak of the result."""
import json, os, re, subprocess, sys, tempfile
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from media import write_wav, RATE

BB, M, OUT = os.path.abspath(sys.argv[1]), sys.argv[2], sys.argv[3]
T = tempfile.mkdtemp()
LIMIT = -1.5
LIN = 10 ** (LIMIT / 20)
FF = ["ffmpeg", "-hide_banner", "-nostats", "-nostdin", "-y"]
rows = []


def loudness(p):
    e = subprocess.run(FF + ["-i", p, "-af", "ebur128=peak=true:framelog=quiet", "-f", "null", "-"], check=True, capture_output=True, text=True).stderr
    e = e[e.rindex("Summary:"):]
    return float(re.search(r"I:\s+(\S+)", e).group(1)), float(re.search(r"Peak:\s+(\S+)", e).group(1))


def loudnorm(src, dst, to):
    e = subprocess.run(FF + ["-i", src, "-af", f"loudnorm=I={to}:TP={LIMIT}:LRA=20:print_format=json", "-f", "null", "-"], check=True, capture_output=True, text=True).stderr
    m = json.loads(e[e.rindex("{"):])
    f = (f"loudnorm=I={to}:TP={LIMIT}:LRA=20:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
         f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,aresample=48000")
    subprocess.run(FF + ["-v", "error", "-i", src, "-af", f, "-c:a", "pcm_f32le", dst], check=True)


def ways(src, to):
    """The same file by every limiter; yields name and result."""
    r = json.loads(subprocess.run([BB, "level", "--to", str(to), "--peak", str(LIMIT), src, "-o", f"{T}/o.wav"], check=True, capture_output=True, text=True).stdout)
    yield "bbloud", r, f"{T}/o.wav"
    g = f"volume={r['gain_db']}dB"
    lim = f"alimiter=limit={LIN}:level=0:latency=1"
    for name, f in (("alimiter", f"{g},{lim}"), ("alimiter at 192 kHz", f"{g},aresample=192000,{lim},aresample=48000")):
        subprocess.run(FF + ["-v", "error", "-i", src, "-af", f, "-c:a", "pcm_f32le", f"{T}/o.wav"], check=True)
        yield name, r, f"{T}/o.wav"
    loudnorm(src, f"{T}/o.wav", to)
    yield "loudnorm, two passes", r, f"{T}/o.wav"


def read_f32(p):
    d = subprocess.run(FF + ["-v", "error", "-i", p, "-f", "f32le", "-"], check=True, capture_output=True).stdout
    return np.frombuffer(d, "<f4").reshape(-1, 2)[:, 0].astype("f8")


for hz in (30, 50, 100, 1000, 5000):
    t = np.arange(RATE * 65) / RATE
    a = np.where((t >= 40) & (t < 45), 10 ** (-4 / 20), 0.1)
    x = a * np.sin(2 * np.pi * np.where((t >= 40) & (t < 45), hz, 997) * t)
    write_wav(f"{T}/s.wav", np.repeat(x[:, None], 2, 1), "f32")
    to = round(json.loads(subprocess.run([BB, "measure", f"{T}/s.wav"], check=True, capture_output=True, text=True).stdout)["integrated"] + 6, 2)
    for name, r, p in ways(f"{T}/s.wav", to):
        y = read_f32(p)[RATE * 41:RATE * 44]
        w = 2 * np.pi * hz * np.arange(len(y)) / RATE
        basis = np.stack([np.sin(w), np.cos(w)], 1)
        c, *_ = np.linalg.lstsq(basis, y, rcond=None)
        rest = y - basis @ c
        size = np.hypot(*c)
        rows.append(dict(test="sine", hz=hz, way=name, gain=r["gain_db"], distortion_db=round(10 * np.log10(np.mean(rest ** 2) / (size ** 2 / 2)), 1),
                         below_limit_db=round(LIMIT - 20 * np.log10(size), 2)))
        print(rows[-1], flush=True)

for clip, to in (("music", -14), ("peaks", -16), ("film", -14), ("speech", -14)):
    for name, r, p in ways(f"{M}/{clip}.wav", to):
        i, tp = loudness(p)
        rows.append(dict(test="clip", clip=clip, way=name, target=to, gain=r["gain_db"], loudness=i, true_peak=tp))
        print(rows[-1], flush=True)
json.dump(rows, open(OUT, "w"), indent=0)
