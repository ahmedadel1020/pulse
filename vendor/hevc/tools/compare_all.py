#!/usr/bin/env python3
"""Compares bbhevc with ffmpeg over all files of a directory, four at a time.

    python3 -I compare_all.py BBHEVC DIRECTORY [-- OPTIONS FOR BBHEVC]

Both have to give the same bytes. Every line has the name, "ok" or "BAD", the number of pictures and the format; for a file that
differs, the first picture that does. When the stream has the encoder's own hash of every picture, a difference is settled by them: the
line then says "ok, ffmpeg wrong" if bbhevc has all of the encoder's pictures and ffmpeg has not.
"""
import concurrent.futures
import hashlib
import json
import os
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hashes import announced, found

KINDS = (".mp4", ".mov", ".m4v", ".h265", ".265", ".hevc", ".bit")


def sums(cmd, size):
    """The hash of each picture that a command writes, its status and its message."""
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out = []
    while b := p.stdout.read(size):
        out.append((hashlib.md5(b).hexdigest(), len(b)))
    said = p.stderr.read().decode(errors="replace").strip()
    return out, p.wait(), said


def run(path):
    q = subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json", "-select_streams", "v:0", "-show_streams", path], capture_output=True)
    s = (json.loads(q.stdout or b"{}").get("streams") or [{}])[0]
    form = s.get("pix_fmt", "yuv420p")
    ten = "10" in form
    size = s.get("width", 0) * s.get("height", 0) * 3 // 2 * (2 if ten else 1)
    if not size:
        return path, False, "no video"
    want, _, _ = sums(["ffmpeg", "-v", "error", "-i", path, "-map", "0:v:0", "-fps_mode", "passthrough", "-pix_fmt", form, "-f", "rawvideo", "-"], size)
    got, status, said = sums([tool, "decode", path, "-o", "-"] + extra, size)
    what = "%d pictures %dx%d %s" % (len(want), s["width"], s["height"], form)
    if want == got and status == 0 and want:
        return path, True, what
    with tempfile.TemporaryDirectory(dir="/dev/shm") as t:
        raw, bits = os.path.join(t, "o.yuv"), os.path.join(t, "o.h265")
        subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-map", "0:v:0", "-c", "copy", "-bsf:v", "hevc_mp4toannexb", "-f", "hevc", bits], capture_output=True)
        subprocess.run([tool, "decode", path, "-o", raw] + extra, capture_output=True)
        if os.path.exists(bits) and os.path.exists(raw):
            hashes, shape = announced(bits), (s["width"], s["height"])
            if hashes and len(hashes) == len(want) and found(raw, shape, 2 if ten else 1) == hashes:
                return path, None, what
    first = next((i for i, (a, b) in enumerate(zip(want, got)) if a != b), min(len(want), len(got)))
    return path, False, "%s; %d from bbhevc, first difference at picture %d; status %d %s" % (what, len(got), first, status, said[:200])


if __name__ == "__main__":
    args = sys.argv[1:]
    extra = []
    if "--" in args:
        extra = args[args.index("--") + 1:]
        args = args[:args.index("--")]
    tool, top = args
    files = sorted(os.path.join(d, f) for d, _, fs in os.walk(top) for f in fs if f.lower().endswith(KINDS))
    bad = theirs = 0
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        for path, right, what in pool.map(run, files):
            bad += right is False
            theirs += right is None
            print("%s\t%s\t%s" % (os.path.relpath(path, top), "ok" if right else "BAD" if right is False else "ok, ffmpeg wrong", what), flush=True)
    print("%d files, %d not equal; in %d more ffmpeg's pictures are not the encoder's, but those of bbhevc are" % (len(files), bad, theirs))
    sys.exit(1 if bad else 0)
