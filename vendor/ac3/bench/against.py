#!/usr/bin/env python3
"""bbac3 against ffmpeg, as 32 bit float samples.

against.py BBAC3 WORK SOURCE.wav NAME=STREAM ... > against.json

1. Files by ffmpeg's encoders: 14 layouts, 3 sampling rates, AC-3 and E-AC-3, bit rates from the lowest useful one to the highest.
2. The streams that are named, FRAMES frames of each.
Every stream is also written again without noise (tools/frame.py). Without noise both decoders must give the same sound; with noise
the two sorts of noise, sound minus sound without noise, must be equally loud in each of eight parts of the spectrum; parts where
ffmpeg's noise is below a tenth of a step are left out.
ffmpeg spoils one block of a stream, the first in which long and short transforms stand side by side. So the noise-free stream is
decoded twice in a row, and the second pass counts; the first is reported apart."""
import json, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.join(HERE, "..", "tools")
BB, WORK, SOURCE = sys.argv[1:4]
FRAMES = int(os.environ.get("FRAMES", 94))
os.makedirs(WORK, exist_ok=True)
LAYOUTS = {"mono": 1, "stereo": 2, "3.0(back)": 3, "3.0": 3, "quad(side)": 4, "4.0": 4, "5.0(side)": 5, "FC+LFE": 2, "2.1": 3, "FL+FR+LFE+BC": 4, "3.1": 4, "FL+FR+LFE+SL+SR": 5, "4.1": 5, "5.1(side)": 6}
KBITS = {1: [64, 128, 320], 2: [96, 192, 448], 3: [128, 256, 640], 4: [160, 320, 640], 5: [192, 384, 640]}
def run(*a): return subprocess.run(a, check=True, capture_output=True, text=True)
def samples(path):
    b = open(path, "rb").read(); i = 12
    while b[i:i + 4] != b"data":
        if b[i:i + 4] == b"fmt ": n = int.from_bytes(b[i + 10:i + 12], "little")
        i += 8 + int.from_bytes(b[i + 4:i + 8], "little")
    return np.frombuffer(b[i + 8:], "<f4").reshape(-1, n).astype("f8")
def both(f, kind, tag, drc):
    a, b = f + "." + tag + ".a.wav", f + "." + tag + ".b"
    run(BB, "decode", f, "-o", a, "--format", "f32", "--drc", "on" if drc else "off")
    run("ffmpeg", "-v", "error", "-y", "-drc_scale", str(int(drc)), "-f", kind, "-i", f, "-f", "f32le", b)
    x = samples(a); y = np.fromfile(b, "<f4").reshape(-1, x.shape[1]).astype("f8")
    os.remove(a); os.remove(b)
    return x * 32768, y * 32768
def bands(x):
    m = len(x) // 1024; s = (abs(np.fft.rfft(x[:m * 1024].T.reshape(-1, 1024) * np.hanning(1024), axis=1)) ** 2).mean(0)
    return np.array([s[1 + 64 * i:65 + 64 * i].sum() for i in range(8)])
def judge(name, f, kind):
    q = f + ".calm"
    info = run(sys.executable, os.path.join(TOOLS, "frame.py"), f, q, str(FRAMES)).stdout.strip()
    one = open(q, "rb").read(); open(q, "wb").write(one + one)
    r = {"name": name, "tools": info}
    for drc in (False, True):
        x, y = both(q, kind, "q", drc)
        r["same_length"] = r.get("same_length", True) and len(x) == len(y)
        d = abs(x - y).reshape(-1, 256, x.shape[1]).max((1, 2)); h = len(d) // 2
        r["drc_on" if drc else "drc_off"] = {"highest": round(float(d[h:].max()), 4), "rms": round(float(np.sqrt(((x - y)[h * 256:] ** 2).mean())), 5), "blocks_off_in_first_pass": int((d[:h] > 1).sum()), "level_rms": round(float(np.sqrt((y ** 2).mean())), 1)}
        if not drc: calm = (x[:len(x) // 2], y[:len(y) // 2])
    x, y = both(f, kind, "n", False); m = min(len(calm[0]), len(x), len(y))
    skip = 256 * (int(np.argmax(d[:h] > 1)) + 1) if (d[:h] > 1).any() else 0
    na, nb = bands((x[:m] - calm[0][:m])[skip:]), bands((y[:m] - calm[1][:m])[skip:])
    level = bands(y[:m][skip:])
    r["noise_db"] = [round(float(10 * np.log10(a / b)), 2) if a > 0 and b > 2000 else None for a, b in zip(na, nb)]
    r["noise_total_db"] = round(float(10 * np.log10(na.sum() / nb.sum())), 2) if nb.sum() > 2000 and na.sum() > 0 else None
    r["noise_below_sound_db"] = [round(float(10 * np.log10(b / l)), 1) if b > 0 and l > 0 else None for b, l in zip(nb, level)]
    os.remove(q)
    return r
def made(job):
    i, layout, rate, kind = job
    n = LAYOUTS[layout]; k = KBITS[min(n - ("LFE" in layout or layout.endswith(".1") or layout.endswith(".1(side)")), 5)][i % 3]
    if kind == "ac3" and rate == 32000 and k < 64: k = 64
    f = os.path.join(WORK, "%s-%d-%s-%d.%s" % (kind, rate, layout.replace("(", "_").replace(")", ""), k, kind))
    # every file starts somewhere else in the source
    run("ffmpeg", "-v", "error", "-y", "-ss", str(i * 7 % 40), "-t", "%.3f" % (FRAMES * 1536 / rate), "-i", SOURCE, "-af", "aresample=%d,aformat=channel_layouts=%s" % (rate, layout), "-c:a", kind, "-b:a", "%dk" % k, "-f", kind, f)
    r = judge(os.path.basename(f), f, kind); os.remove(f)
    return r
def given(a):
    name, path = a.split("=", 1)
    kind = "eac3" if path.endswith("eac3") else "ac3"
    sys.path.insert(0, TOOLS); import model
    f = os.path.join(WORK, name + "." + kind); out = []
    # frames from 500 on, if there are so many: films begin with silence
    data = open(path, "rb").read(); all_ = list(model.frames(data)); first = min(500, max(0, len(all_) - FRAMES))
    open(f, "wb").write(b"".join(all_[first:first + FRAMES]))
    r = judge(name, f, kind); os.remove(f)
    return r
jobs = [(i, l, r, k) for i, (k, r, l) in enumerate((k, r, l) for k in ("ac3", "eac3") for r in (48000, 44100, 32000) for l in LAYOUTS)]
if os.environ.get("MADE") == "0": jobs = []
with ThreadPoolExecutor(4) as p: res = list(p.map(made, jobs)) + list(p.map(given, sys.argv[4:]))
hi = [max(r["drc_off"]["highest"], r["drc_on"]["highest"]) for r in res]
noise = [abs(x) for r in res for x in r["noise_db"] if x is not None]
print(json.dumps({"files": len(res), "highest": max(hi), "over_1_step": [r["name"] for r, h in zip(res, hi) if h > 1], "other_length": [r["name"] for r in res if not r["same_length"]],
    "highest_rms": max(max(r["drc_off"]["rms"], r["drc_on"]["rms"]) for r in res), "blocks_off_in_first_pass": sum(r["drc_off"]["blocks_off_in_first_pass"] for r in res),
    "noise_total_db_highest": max(abs(r["noise_total_db"]) for r in res if r["noise_total_db"] is not None), "noise_db_median": round(float(np.median(noise)), 3), "noise_db_highest": max(noise), "each": res}, indent=0))
