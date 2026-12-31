#!/usr/bin/env python3
"""Random streams that use the tools which ffmpeg's encoder leaves out: synthetic.py BBAC3 WORK FROM TO > synthetic.json
Each is decoded by bbac3, by the model (tools/model.py) and by ffmpeg. For ffmpeg the streams keep away from what version 6.1.1 does in
another way than the standard (see docs/ac3.md); tools that it does not decode at all are compared with the model alone."""
import json, os, subprocess, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.join(HERE, "..", "tools"); sys.path.insert(0, TOOLS)
import random, make, sevenone
BB, W = sys.argv[1:3]; os.makedirs(W, exist_ok=True)
WAV = {(7, 0): "02134", (7, 1): "021534", (3, 0): "021", (3, 1): "0213", (5, 0): "0213", (5, 1): "02143", (4, 1): "0132", (6, 1): "01423"}
def ours(f):
    r = subprocess.run([BB, "decode", f, "-o", f + ".wav", "--drc", "off", "--format", "f32"], capture_output=True, text=True); assert r.returncode == 0, r.stderr
    b = open(f + ".wav", "rb").read(); n = b[22]; os.remove(f + ".wav"); j = json.loads(r.stdout); assert j["bad_frames"] == 0, r.stderr
    return np.frombuffer(b[b.index(b"data") + 8:], "<f4").reshape(-1, n).astype("f8") * 32768
def theirs(f, k, n):
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-drc_scale", "0", "-f", k, "-i", f, "-f", "f32le", f + ".ff"], capture_output=True, text=True)
    x = np.fromfile(f + ".ff", "<f4").astype("f8") * 32768; os.remove(f + ".ff")
    return x.reshape(-1, n) if len(x) % n == 0 else x[:0].reshape(-1, n), r.stderr[:200]
def one(a):
    kind, seed = a; rng = random.Random(kind + str(seed)); f = os.path.join(W, "%s%d" % (kind, seed)); k = "ac3" if kind == "ac3" else "eac3"
    if kind == "7.1":
        sevenone.LONG = True; sevenone.write(f, str(seed), 4, "sides+rear"); m = np.fromfile(f + ".f32", "<f4").reshape(-1, 10)[:, [0, 2, 1, 5, 8, 9, 6, 7]]; os.remove(f + ".f32"); seen = {}; o = {}
    else:
        o = dict(ext=int(k == "eac3"), calm=1, nofour=1, acmod=rng.randrange(8), lfeon=rng.randrange(2), fscod=rng.randrange(3))
        if k == "ac3": o.update(frmsizecod=rng.randrange(20, 38), snr=rng.randrange(20, 45))
        else: o.update(numblkscod=rng.choice([0, 1, 2, 3, 3, 3]), snr=rng.randrange(10, 40))
        if kind == "model": o.update(acmod=rng.randrange(2, 8), nofour=0, snroffststr=[0, 1, 2], p_ecplinu=0.7, ecplbegf=range(6), ecplendf=range(0, 16), p_spx=rng.choice([0, 0.6]))
        while True:
            try: d, m, seen, _ = make.stream("%s%d" % (kind, seed), o, 6); break
            except make.Damaged: o["ecplbegf"] = 0
        open(f, "wb").write(d); q = WAV.get((o["acmod"], o["lfeon"])); m = m[:, [int(x) for x in q]] if q else m
    x = ours(f); m = m.astype("f8") * 32768; r = {"kind": kind, "seed": seed, "acmod": o.get("acmod", 7), "lfe": o.get("lfeon", 1), "tools": sorted(seen), "level": round(float(np.sqrt((m ** 2).mean()))), "to_model": round(float(abs(x - m).max()), 4)}
    if kind != "model":
        y, e = theirs(f, k, x.shape[1]); r["to_ffmpeg"] = round(float(abs(x - y).max()), 4) if len(x) == len(y) else "other length"
        if e: r["ffmpeg_says"] = e
    os.remove(f); return r
if __name__ == "__main__":
    a, b = int(sys.argv[3]), int(sys.argv[4]); jobs = [(k, s) for s in range(a, b) for k in ("ac3", "eac3", "eac3", "model") if k != "x"]
    jobs = [(k, 2 * s + i if k == "eac3" else s) for s in range(a, b) for i, k in ((0, "ac3"), (0, "eac3"), (1, "eac3"), (0, "model"))] + [("7.1", s) for s in range(a, a + (b - a) // 4)]
    with ProcessPoolExecutor(4) as p: res = list(p.map(one, jobs))
    out = {}
    for k in ("ac3", "eac3", "7.1", "model"):
        q = [r for r in res if r["kind"] == k]; tools = {}
        for r in q:
            for t in r["tools"]: tools[t] = tools.get(t, 0) + 1
        out[k] = {"streams": len(q), "highest_to_model": max(r["to_model"] for r in q), "streams_by_tool": tools}
        if k != "model": v = [r["to_ffmpeg"] for r in q]; w = [x for x in v if isinstance(x, float)]; out[k].update(highest_to_ffmpeg=max(w), over_1_step=[r for r in q if not isinstance(r["to_ffmpeg"], float) or r["to_ffmpeg"] > 1])
    print(json.dumps(dict(out, each=res), indent=0))
