"""Checks the times that bbmkv makes against files whose times are known exactly.

Usage: roundtrip.py BBMKV WORK_DIR OUT.json
Makes MP4 files of five minutes with many picture and sound rates, puts them into Matroska with ffmpeg and
with mkvmerge, which round every time to a millisecond, and turns those back into MP4 with bbmkv and with
"ffmpeg -c copy". Every packet's time is compared with the first file as an exact fraction. "off" is the
largest difference between packets of one track, "apart" the largest difference in how sound and picture
lie against each other, both in milliseconds.
"""
import json
import os
import subprocess
import sys
from fractions import Fraction

RATES = ["12", "15", "24000/1001", "24", "25", "30000/1001", "30", "48", "50", "60000/1001", "60", "120000/1001", "120"]
SOUNDS = [("aac", 48000), ("aac", 44100), ("aac", 22050), ("libopus", 48000), ("ac3", 48000), ("flac", 44100), ("libmp3lame", 44100)]


def run(*args):
    p = subprocess.run(args, capture_output=True, text=True)
    if p.returncode and not (args[0] == "mkvmerge" and p.returncode == 1):
        sys.exit(" ".join(args) + ": " + p.stderr + p.stdout)
    return p.stdout


def times(path):
    d = json.loads(run("ffprobe", "-v", "error", "-show_streams", "-show_packets", "-of", "json", path))
    out = {}
    for s in d["streams"]:
        base = Fraction(s["time_base"])
        ps = [p for p in d["packets"] if p["stream_index"] == s["index"]]
        out[s["codec_type"]] = ([int(p["pts"]) * base for p in ps], [int(p["dts"]) * base for p in ps], [int(p["size"]) for p in ps])
    return out


def compare(first, new):
    row, shifts = {}, []
    for kind in first:
        a, b = first[kind], new[kind]
        if a[2] != b[2]:
            return {"error": "%s packets differ: %d and %d" % (kind, len(a[2]), len(b[2]))}
        d = [y - x for x, y in zip(a[0], b[0])]
        e = [y - x for x, y in zip(a[1], b[1])]
        steps = {y - x for x, y in zip(b[1], b[1][1:])}
        row[kind] = {"packets": len(d), "off_ms": float(max(d) - min(d)) * 1000, "dts_off_ms": float(max(e) - min(e)) * 1000, "steps": len(steps)}
        shifts += [min(d), max(d)]
    row["apart_ms"] = float(max(shifts) - min(shifts)) * 1000
    return row


def main():
    tool, work, out = sys.argv[1:4]
    os.makedirs(work, exist_ok=True)
    cases = [(r, SOUNDS[i % len(SOUNDS)]) for i, r in enumerate(RATES)] + [("30000/1001", s) for s in SOUNDS]
    rows = []
    for rate, (codec, hz) in cases:
        source = work + "/source.mp4"
        run("ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=64x64:r=" + rate, "-f", "lavfi", "-i", "sine=r=%d" % hz, "-t", "300",
            "-c:v", "libx264", "-preset", "ultrafast", "-bf", "3", "-c:a", codec, "-b:a", "48k", "-strict", "-2", source)
        first = times(source)
        for program in ("ffmpeg", "mkvmerge"):
            middle = work + "/middle.mkv"
            if program == "ffmpeg":
                run("ffmpeg", "-nostdin", "-v", "error", "-y", "-i", source, "-c", "copy", middle)
            else:
                run("mkvmerge", "-q", "-o", middle, source)
            p = subprocess.run([tool, "mp4", middle, "-o", work + "/ours.mp4"], capture_output=True, text=True)
            if p.returncode:
                rows.append({"rate": rate, "sound": "%s %d" % (codec, hz), "matroska by": program, "refused": p.stderr.strip()})
                print(rate, codec, hz, "by", program, "|", p.stderr.strip(), flush=True)
                continue
            run("ffmpeg", "-nostdin", "-v", "error", "-y", "-i", middle, "-c", "copy", "-strict", "-2", work + "/theirs.mp4")
            row = {"rate": rate, "sound": "%s %d" % (codec, hz), "matroska by": program, "bbmkv": compare(first, times(work + "/ours.mp4")), "ffmpeg": compare(first, times(work + "/theirs.mp4"))}
            rows.append(row)
            show = lambda x: x.get("error") or "picture off %.3f (dts %.3f, %d steps), sound off %.3f (%d steps), apart %.3f" % (
                x["video"]["off_ms"], x["video"]["dts_off_ms"], x["video"]["steps"], x["audio"]["off_ms"], x["audio"]["steps"], x["apart_ms"])
            print(rate, row["sound"], "by", program, "| bbmkv:", show(row["bbmkv"]), "| ffmpeg:", show(row["ffmpeg"]), flush=True)
    json.dump(rows, open(out, "w"), indent=1)


main()
