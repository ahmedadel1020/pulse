#!/usr/bin/env python3
"""Files that ask for much work with few bytes: hostile.py BBAC3 WORK STREAM.eac3 > hostile.json"""
import json, os, struct, subprocess, sys, time
BB, W, S = sys.argv[1:4]; os.makedirs(W, exist_ok=True); res = {}; o = "/dev/null"
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools")); import model
def go(name, f):
    a = time.perf_counter(); p = subprocess.Popen(["/usr/bin/time", "-o", W + "/time", "-f", "%M", BB, "decode", f, "-o", o], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True); out = p.stdout.read(); err = p.stderr.read(); p.wait(); mb = int(open(W + "/time").read().split()[-1]) / 1024  # of a child of Python itself, wait4 would give Python's
    res[name] = dict(file_mb=round(os.path.getsize(f) / 1e6, 1), seconds=round(time.perf_counter() - a, 2), mb=round(mb, 1), exit=p.returncode, says=(err or out)[:160].strip()); os.remove(f)
def put(name, b): f = W + "/" + name; open(f, "wb").write(b); return f
good = open(S, "rb").read(); one = next(model.frames(good))
go("32 MB of sync words", put("a.ac3", b"\x0b\x77" * 16_000_000))
go("32 MB of headers without frames behind them", put("b.ac3", one + bytes([0x0b, 0x77, 0x07, 0xff, 0x3f, 0x80]) * 5_300_000))
go("a good frame and a million frames of 16 bytes", put("c.ac3", one + bytes([0x0b, 0x77, 0x00, 0x07, one[4], 0x80] + [0] * 10) * 1_000_000))
f = put("d.ac3", one)
with open(f, "r+b") as x: x.truncate(2_000_000_000)
go("a good frame and 2 GB of zeros", f)
# an MP4 whose chunk offsets all name the same place
m = W + "/m.mp4"; subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", S, "-c", "copy", m], check=True); b = bytearray(open(m, "rb").read())
def grow(kind, body):
    """Replaces the box `kind` and lengthens the boxes around it."""
    global b; i = b.index(kind) - 4; n = struct.unpack(">I", b[i:i + 4])[0]; new = struct.pack(">I", 8 + len(body)) + kind + body; d = len(new) - n; b[i:i + n] = new
    for k in (b"moov", b"trak", b"mdia", b"minf", b"stbl"): j = b.index(k) - 4; b[j:j + 4] = struct.pack(">I", struct.unpack(">I", b[j:j + 4])[0] + d)
i = b.index(b"stco"); first = b[i + 12:i + 16]; i = b.index(b"stsz"); size, count = struct.unpack(">II", b[i + 8:i + 16]); size = size or struct.unpack(">I", b[i + 16:i + 20])[0]
N = 1_000_000
grow(b"stco", struct.pack(">II", 0, N) + bytes(first) * N); grow(b"stsc", struct.pack(">IIIII", 0, 1, 1, 1, 1)); grow(b"stsz", struct.pack(">III", 0, len(one), N)); grow(b"stts", struct.pack(">IIII", 0, 1, N, 1536))
go("an MP4 with a million chunks at the same place", put("e.mp4", bytes(b)))
grow(b"stsz", struct.pack(">III", 0, 0, 0)); grow(b"stsz", struct.pack(">III", 0, 0, N) + bytes(4 * N))
go("an MP4 with a million empty packets", put("g.mp4", bytes(b)))
os.remove(m); print(json.dumps(res, indent=1))
