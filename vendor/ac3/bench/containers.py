#!/usr/bin/env python3
"""Streams in MP4 and Matroska, whole and trimmed: containers.py BBAC3 WORK STREAM.ac3 STREAM.eac3
The samples must be those of the elementary stream; for trimmed MP4 files the piece that ffmpeg keeps too."""
import json, os, subprocess, sys
import numpy as np
BB, W = sys.argv[1:3]; os.makedirs(W, exist_ok=True); res = {}
def run(*a): return subprocess.run(a, capture_output=True, text=True)
def wav(f, *o):
    r = run(BB, "decode", f, "-o", W + "/c.wav", *o)
    if r.returncode: return None, r.stderr.strip()
    b = open(W + "/c.wav", "rb").read(); return b[b.index(b"data") + 8:], json.loads(r.stdout)
def element(i, b): return i + (0x0100000000000000 | len(b)).to_bytes(8, "big") + b
def stripped(f, kind, out, drop):
    """A small Matroska file whose packets leave out their first bytes (ContentCompAlgo 3)."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools")); import model
    h = bytes.fromhex; n = lambda i, v, w=1: element(h(i), v.to_bytes(w, "big")); fr = list(model.frames(open(f, "rb").read()))
    assert all(x[:len(drop)] == drop for x in fr)
    pack = element(h("6d80"), element(h("6240"), n("5031", 0) + n("5032", 1) + n("5033", 0) + element(h("5034"), n("4254", 3) + element(h("4255"), drop))))
    track = element(h("ae"), n("d7", 1) + n("73c5", 1) + n("83", 2) + element(h("86"), b"A_EAC3" if kind == "eac3" else b"A_AC3") + pack + element(h("e1"), element(h("b5"), h("473b8000")) + n("9f", 6)))
    body = element(h("1549a966"), n("2ad7b1", 1000000, 4)) + element(h("1654ae6b"), track)
    for i in range(0, len(fr), 30): body += element(h("1f43b675"), n("e7", i * 32, 4) + b"".join(element(h("a3"), b"\x81" + (k * 32).to_bytes(2, "big") + b"\x80" + x[len(drop):]) for k, x in enumerate(fr[i:i + 30])))
    open(out, "wb").write(element(h("1a45dfa3"), n("4286", 1) + n("42f7", 1) + n("42f2", 4) + n("42f3", 8) + element(h("4282"), b"matroska") + n("4287", 4) + n("4285", 2)) + element(h("18538067"), body))
for f in sys.argv[3:]:
    k = f.rsplit(".", 1)[1]; plain, _ = wav(f); assert plain, _
    for name, args in {"mp4": ["-c", "copy"], "fragmented.mp4": ["-c", "copy", "-movflags", "frag_keyframe+empty_moov+default_base_moof+delay_moov", "-frag_duration", "200000"], "mov": ["-c", "copy"], "mkv": ["-c", "copy"], "mka": ["-c", "copy"],
                       "video.mp4": None, "video.mkv": None}.items():
        o = W + "/x." + name
        if args is None: r = run("ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=20", "-i", f, "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "copy", o)
        else: r = run("ffmpeg", "-v", "error", "-y", "-i", f, *args, o)
        d, info = wav(o)
        res[k + " " + name] = "equal" if d == plain else ("%s bytes instead of %d; %s; %s" % (d and len(d), len(plain), info, r.stderr[:200]))
    b = open(f, "rb").read()
    for m in (2, 3) if k == "eac3" else (2,):
        stripped(f, k, W + "/s.mkv", b[:m]); d, info = wav(W + "/s.mkv"); r = run("ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-of", "csv=p=0", W + "/s.mkv")
        res[k + " mkv without the first %d bytes of each packet" % m] = "equal" if d == plain else [d and len(d), len(plain), str(info)[:300], r.stdout + r.stderr]
    o = W + "/cut.mp4"; run("ffmpeg", "-v", "error", "-y", "-ss", "1.0", "-t", "2.0", "-i", W + "/x.mp4", "-c", "copy", o)
    d, info = wav(o, "--format", "f32", "--drc", "off")
    run("ffmpeg", "-v", "error", "-y", "-drc_scale", "0", "-i", o, "-f", "f32le", W + "/cut.f32"); t = np.fromfile(W + "/cut.f32", "<f4")
    res[k + " cut.mp4 samples, bbac3 and ffmpeg"] = [len(d) // 4 if d else info, len(t)]
print(json.dumps(res, indent=0))
