#!/usr/bin/env python3
"""Makes HEVC test files with x265 in many settings.

    python3 make_clips.py DIRECTORY [SOURCE]

Needs ffmpeg with libx265. Without SOURCE the pictures are ffmpeg's test pattern with noise and motion; with it they are
taken from that video and scaled. Files that exist already are kept.
"""
import concurrent.futures
import os
import subprocess
import sys

JOBS = []


def add(name, x265="", preset="medium", size="416x240", frames=50, ten=False, ext="mp4", more=()):
    JOBS.append((name, size, frames, preset, x265, ten, ext, list(more)))


PRESETS = ["ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"]
for p in PRESETS:
    add("preset-" + p, preset=p)
    add("preset-%s-10" % p, preset=p, ten=True)
for t in ["grain", "animation", "fastdecode", "zerolatency", "psnr"]:
    add("tune-" + t, more=["-tune", t])
for q in [2, 20, 51]:
    add("qp-%d" % q, "qp=%d" % q)
    add("qp-%d-10" % q, "qp=%d" % q, ten=True)
for b in [0, 1, 8, 16]:
    add("bframes-%d" % b, "bframes=%d:b-adapt=0" % b)
add("no-pyramid", "bframes=4:b-pyramid=0:b-adapt=0")
for r in [1, 4, 6]:
    add("ref-%d" % r, "ref=%d:bframes=3" % r, preset="slow")
for n in [2, 4]:
    add("slices-%d" % n, "slices=%d" % n, size="640x480")
add("wavefront", "wpp=1", size="640x480")
add("wavefront-ctu16", "wpp=1:ctu=16", size="640x480")
add("no-wavefront", "wpp=0", size="640x480")
FADE = ["-vf", "fade=in:0:25,fade=out:25:25"]
add("weightp", "weightp=1:bframes=0", more=FADE)
add("weightb", "weightp=1:weightb=1:bframes=4", more=FADE)
add("weightb-10", "weightp=1:weightb=1:bframes=4", more=FADE, ten=True)
add("no-weights", "weightp=0:weightb=0", more=FADE)
add("open-gop", "keyint=12:min-keyint=12:open-gop=1:bframes=4")
add("closed-gop", "keyint=12:min-keyint=12:open-gop=0:bframes=4")
# Not with keyint=1: x265 names such files by a profile of the range extensions, which bbhevc refuses.
add("nearly-intra-only", "keyint=2:min-keyint=1:bframes=0")
add("nearly-intra-only-10", "keyint=2:min-keyint=1:bframes=0", ten=True)
add("intra-refresh", "intra-refresh=1:keyint=25")
add("constrained-intra", "constrained-intra=1:bframes=2")
for c in [16, 32, 64]:
    add("ctu-%d" % c, "ctu=%d" % c)
add("min-cu-32", "ctu=64:min-cu-size=32")
add("min-cu-16", "ctu=32:min-cu-size=16")
add("max-tu-4", "ctu=32:max-tu-size=4")
add("max-tu-8-deep", "max-tu-size=8:tu-inter-depth=4:tu-intra-depth=4")
add("deep-trees", "tu-inter-depth=4:tu-intra-depth=4:rect=1:amp=1", preset="slow")
add("rect-amp", "rect=1:amp=1:limit-modes=0")
add("no-deblock", "deblock=0:no-deblock=1")
add("deblock-6", "deblock=6,6")
add("deblock--6", "deblock=-6,-6")
add("no-sao", "no-sao=1")
add("sao-non-deblock", "sao-non-deblock=1")
add("lossless", "lossless=1", frames=12)
add("lossless-10", "lossless=1", frames=12, ten=True)
add("cu-lossless", "cu-lossless=1:qp=6")
add("tskip", "tskip=1:qp=30")
add("tskip-10", "tskip=1:qp=30", ten=True)
add("scaling-list", "scaling-list=default")
add("scaling-list-10", "scaling-list=default", ten=True)
add("no-signhide", "signhide=0")
add("no-strong-smoothing", "strong-intra-smoothing=0:keyint=5")
add("no-tmvp", "no-temporal-mvp=1")
add("merge-1", "max-merge=1")
add("merge-5", "max-merge=5:me=star:subme=7")
add("merge-level", "pmode=1:pme=1")
add("qg-8", "qg-size=8:aq-mode=3:aq-strength=2")
add("qg-32", "qg-size=32:aq-mode=2")
add("qg-8-10", "qg-size=8:aq-mode=3:aq-strength=2", ten=True)
add("chroma-offsets", "cbqpoffs=-12:crqpoffs=12")
add("chroma-offsets-high", "cbqpoffs=9:crqpoffs=-7:qp=44")
add("temporal-layers", "temporal-layers=3:bframes=4")
add("long-search", "merange=500:me=umh")
add("hrd", "vbv-maxrate=300:vbv-bufsize=300:bitrate=300:hrd=1:aud=1")
add("field", "field=1:interlace=tff")
add("annexb", "repeat-headers=1", ext="h265")
add("annexb-repeat", "repeat-headers=1:keyint=10:bframes=3", ext="h265")
add("annexb-eos", "eob=1:eos=1:keyint=15", ext="h265")
for size in ["16x16", "18x18", "66x50", "176x144", "322x182", "638x358", "854x480", "1280x720", "1920x1080", "1080x1920", "3840x2160"]:
    n = 50 if int(size.split("x")[0]) < 1000 else 10
    add("size-" + size, size=size, frames=n)
    add("size-%s-10" % size, size=size, frames=n, ten=True, preset="fast")
    if int(size.split("x")[0]) < 400:
        add("size-%s-slow" % size, size=size, frames=n, preset="veryslow")


def make(job):
    name, size, frames, preset, x265, ten, ext, more = job
    path = os.path.join(out, name + "." + ext)
    if os.path.exists(path):
        return None
    w, h = size.split("x")
    if clip:
        source, filters = ["-i", clip], "scale=%s:%s" % (w, h)
    else:
        source = ["-f", "lavfi", "-i", "testsrc2=s=416x240:r=25,noise=alls=10:allf=t,rotate=0.02*n:ow=iw:oh=ih"]
        filters = "scale=%s:%s" % (w, h)
    if "-vf" in more:
        i = more.index("-vf")
        filters += "," + more[i + 1]
        more = more[:i] + more[i + 2:]
    part = path + ".part"
    p = subprocess.run(["ffmpeg", "-v", "error", "-y"] + source + ["-frames:v", str(frames), "-vf", filters, "-an", "-c:v", "libx265", "-preset", preset, "-pix_fmt", "yuv420p10le" if ten else "yuv420p", "-tag:v", "hvc1", "-x265-params", "log-level=error:hash=1" + (":" + x265 if x265 else "")] + more + ["-f", "mp4" if ext == "mp4" else "hevc", part], capture_output=True, text=True)
    if p.returncode or not os.path.exists(part):
        return "%s: %s" % (name, p.stderr.strip()[-200:])
    os.rename(part, path)
    return None


out = sys.argv[1]
clip = sys.argv[2] if len(sys.argv) > 2 else None
os.makedirs(out, exist_ok=True)
with concurrent.futures.ThreadPoolExecutor(4) as pool:
    for said in pool.map(make, JOBS):
        if said:
            print(said)
print("%d files in %s" % (len(os.listdir(out)), out))
