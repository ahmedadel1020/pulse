"""Checks the files that "bbmp4 pack" writes.

Usage: check_pack.py BBMP4 WORK_DIR OUT.json FILE...
A packed file is right if its headers come before its media data and it has no fragments, ffprobe lists
the same packets as for the source (compared by MD5, with sizes and flags), all times moved by the
same amount, and ffmpeg decodes it without a message that the source does not cause too. If only the
flags differ, the file counts as explained: compare.py names the cases in which ffprobe itself reads
a flag from another place than the tables.

ffprobe stops at the first missing packet of any track, so it reads a source that was cut off one
track at a time. The rest of a packet at the end of such a file (flag C) does not count. For
AHEAD see check_cut.py.
"""
import json
import os
import re
import struct
import subprocess
import sys

AHEAD = {"frag_cmaf.mp4": 0.08, "frag_negative.mp4": 0.08, "smooth.ismv": 0.08}


def run(*args):
    return subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=600)


def plain(text):
    return {re.sub(r"0x[0-9a-f]+|-?\d+", "N", x).strip().split("] ")[-1] for x in text.splitlines() if "Last message repeated" not in x}


def listing(path, *more):
    r = run("ffprobe", "-v", "error", *more, "-show_packets", "-show_data_hash", "md5", "-of", "json",
            "-show_entries", "packet=stream_index,codec_type,pts_time,duration_time,size,flags,data_hash", path)
    try:
        return json.loads(r.stdout or "{}").get("packets", []), plain(r.stderr)
    except json.JSONDecodeError:
        return [], plain(r.stderr)


def repeats(tracks):
    """Whether two packets have the same time; ffmpeg complains about any copy of such a file."""
    return any(a[0] == b[0] for part in tracks.values() for a, b in zip(part, part[1:]))


def packets(path, incomplete=False):
    if incomplete:
        streams = run("ffprobe", "-v", "quiet", "-show_entries", "stream=index", "-of", "csv=p=0", path).stdout.split()
        parts = [listing(path, "-select_streams", s.strip(",")) for s in streams]
        listed, errors = [p for x in parts for p in x[0]], set().union(*[x[1] for x in parts])
    else:
        listed, errors = listing(path)
    tracks = {}
    for p in listed:
        if "C" not in p["flags"]:
            tracks.setdefault(p["stream_index"], []).append(
                (float(p.get("pts_time", "nan")), p.get("size"), p.get("data_hash"), p["flags"][:2], p.get("codec_type")))
    return tracks, errors


def top(path):
    """Types of the boxes at the top level, in their order."""
    out, at, size = [], 0, os.path.getsize(path)
    with open(path, "rb") as f:
        while at + 8 <= size:
            f.seek(at)
            n, kind = struct.unpack(">I4s", f.read(8))
            if n == 1:
                n = struct.unpack(">Q", f.read(8))[0]
            out.append(kind.decode("latin-1"))
            if n < 8:
                break
            at += n
    return out


def decode(path):
    return plain(run("ffmpeg", "-nostdin", "-v", "error", "-i", path, "-map", "0:v?", "-map", "0:a?", "-fps_mode", "passthrough", "-enc_time_base:v", "demux", "-f", "null", "-").stderr)


def check(new, path, incomplete, left_out):
    old, known = packets(path, incomplete)
    if not old:
        return None, {}
    problems, more = [], {}
    boxes = top(new)
    if "moof" in boxes or ("mdat" in boxes and boxes.index("moov") > boxes.index("mdat")):
        problems.append("boxes: " + " ".join(boxes))
    now, errors = packets(new)
    if errors - known:
        problems.append("ffprobe: " + "; ".join(sorted(errors - known))[:200])
    # Tracks that were left out move the numbers of the others.
    expected = [old[t] for t in sorted(old) if t not in left_out]
    if len(now) != len(expected):
        problems.append("%d tracks with packets, source %d" % (len(now), len(expected)))
    shifts = []
    ahead = AHEAD.get(re.sub(r"_[37]0\.", ".", os.path.basename(path)), 0)
    for t, (a, b) in enumerate(zip(expected, [now[t] for t in sorted(now)])):
        flags = [(p[3], q[3]) for p, q in zip(a, b) if p[3] != q[3]]
        if flags:
            more.setdefault("reasons", []).append("track %d: %d packets with other flags" % (t, len(flags)))
        for name, i in [("packets", 2), ("sizes", 1)]:
            if [p[i] for p in a] != [p[i] for p in b]:
                problems.append("track %d: other %s (%d, source %d)" % (t, name, len(b), len(a)))
        shifts += [x[0] - y[0] - (ahead if x[4] == "video" else 0) for x, y in zip(a, b) if x[0] == x[0] and y[0] == y[0]]
    if shifts:
        more.update(moved=round(min(shifts), 6), apart=round(max(shifts) - min(shifts), 6))
        if more["apart"] > 0.001:
            problems.append("times moved by %.6f to %.6f" % (min(shifts), max(shifts)))
    messages = decode(new)
    if repeats(old):
        messages = {m for m in messages if "non monotonically increasing dts" not in m}
    if messages and messages - decode(path):
        problems.append("ffmpeg: " + "; ".join(sorted(messages))[:200])
    more["packets"] = sum(map(len, now.values()))
    return problems, more


def main():
    tool, work, out = sys.argv[1:4]
    os.makedirs(work, exist_ok=True)
    results = []
    for path in sys.argv[4:]:
        new = os.path.join(work, "packed" + os.path.splitext(path)[1])
        if os.path.exists(new):
            os.remove(new)
        r = run(tool, "pack", path, "-o", new)
        row = {"file": "/".join(path.split("/")[-2:])}
        if r.returncode:
            row.update(status="refused", error=r.stderr.strip()[:300])
        else:
            incomplete = "warning" in r.stderr
            left_out = {int(x) for x in re.findall(r"track (\d+) is not in", r.stderr)}
            problems, more = check(new, path, incomplete, left_out)
            row.update(status="unreadable" if problems is None else "wrong" if problems else "explained" if "reasons" in more else "right", problems=problems or [], incomplete=incomplete,
                       same_size=os.path.getsize(new) == os.path.getsize(path), **more)
        results.append(row)
        if row["status"] != "right" or row["incomplete"]:
            print(row, flush=True)
    json.dump(results, open(out, "w"), indent=1)
    for s in ["right", "explained", "wrong", "refused", "unreadable"]:
        print(s, sum(r["status"] == s for r in results))


main()
