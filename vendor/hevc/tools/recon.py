#!/usr/bin/env python3
"""Compares what bbhevc, ffmpeg and libde265 make of a stream with what the encoder had: x265 writes the MD5 of every picture that it
reconstructed into the stream (decoded picture hash, D.3.19).

    python3 -I recon.py BBHEVC [DIRECTORY]

Needs ffmpeg, x265 and libde265-dec265. One line for each setting; "=" means that all planes of all pictures have the encoder's hashes.
"""
import concurrent.futures
import os
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hashes import announced, found

SIZE = "416x240"
FRAMES = 30
SETTINGS = ["ctu=%d%s" % (c, o) for c in (16, 32, 64) for o in ("", " bframes=0", " no-sao=1", " no-deblock=1",  " qp=30 tskip=1", " amp=1 rect=1 tu-inter-depth=4 tu-intra-depth=4", " weightb=1 ref=5", " cu-lossless=1 qp=8", " scaling-list=default")]
FLAGS = {"no-sao", "no-deblock", "tskip", "amp", "rect", "weightb", "cu-lossless", "wpp"}


def one(job):
    setting, ten, top = job
    name = os.path.join(top, setting.replace(" ", "_").replace("=", "-") + ("-10" if ten else "-8"))
    y4m = os.path.join(top, "in10.y4m" if ten else "in8.y4m")
    args = ["x265", "--log-level", "none", "--no-progress", "-D", "10" if ten else "8", y4m, "-o", name + ".h265", "--hash", "1"]
    for o in setting.split():
        k, v = o.split("=")
        args += (["--" + k] if v == "1" else ["--no-" + k]) if k in FLAGS else ["--" + k, v]
    try:
        p = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        return setting, ten, None, "x265 hangs"
    if p.returncode or not os.path.exists(name + ".h265"):
        return setting, ten, None, "x265 ended with status %d" % p.returncode
    want = announced(name + ".h265")
    out = {}
    for tool, cmd in {"bbhevc": [bb, "decode", name + ".h265", "-o", name + ".yuv"], "ffmpeg": ["ffmpeg", "-v", "error", "-y", "-i", name + ".h265", "-fps_mode", "passthrough", "-f", "rawvideo", name + ".yuv"], "libde265": ["libde265-dec265", "-q", name + ".h265", "-o", name + ".yuv"]}.items():
        subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        out[tool] = os.path.exists(name + ".yuv") and len(want) == FRAMES and found(name + ".yuv", tuple(map(int, SIZE.split("x"))), 2 if ten else 1) == want
        if os.path.exists(name + ".yuv"):
            os.remove(name + ".yuv")
    return setting, ten, out, ""


bb = sys.argv[1]
top = sys.argv[2] if len(sys.argv) > 2 else tempfile.mkdtemp()
os.makedirs(top, exist_ok=True)
for ten in (False, True):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=%s:r=25,noise=alls=10:allf=t,rotate=0.02*n:ow=iw:oh=ih" % SIZE, "-frames:v", str(FRAMES), "-pix_fmt", "yuv420p10le" if ten else "yuv420p", "-strict", "-1", os.path.join(top, "in10.y4m" if ten else "in8.y4m")], check=True)
wrong = {}
print("setting\tbits\tbbhevc\tffmpeg\tlibde265")
with concurrent.futures.ThreadPoolExecutor(4) as pool:
    for setting, ten, out, why in pool.map(one, [(s, t, top) for s in SETTINGS for t in (False, True)]):
        if out is None:
            print("%s\t%d\tnot encoded: %s" % (setting, 10 if ten else 8, why))
            continue
        for k, v in out.items():
            wrong[k] = wrong.get(k, 0) + (not v)
        print("%s\t%d\t%s" % (setting, 10 if ten else 8, "\t".join("=" if v else "DIFFERS" for v in out.values())), flush=True)
print("different from the encoder: " + ", ".join("%s %d" % x for x in wrong.items()))
