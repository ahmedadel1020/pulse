"""Checks the files that "bbmp4 cut" and "bbmp4 audio" write.

Usage: check_cut.py BBMP4 WORK_DIR OUT.json FILE...
Each new file must be read by ffprobe and decoded by ffmpeg without a message that the source does
not cause too, hold an unbroken run of the source's packets (compared by MD5), and keep sound and
picture together to within one audio packet. Text tracks are only checked for their packets.

ffprobe adds the largest negative composition offset to the picture of a fragmented file, but not to
the sound. AHEAD holds that offset, in seconds, for the generated files that have one; it is taken off
again. A source that gives two packets the same time makes ffmpeg complain about any copy of it, so
that message does not count for such a source.

ffprobe stops at the first missing packet of any track, so a source that was cut off is read one track
at a time, without the rest of a packet at its end (flag C).
"""
import json
import os
import re
import subprocess
import sys


AHEAD = {"frag_cmaf.mp4": 0.08, "frag_negative.mp4": 0.08, "smooth.ismv": 0.08}


def run(*args):
    return subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=300)


def packets(path, incomplete=False):
    """Packets by track type: (time in seconds, duration, MD5, keyframe, discarded)."""
    if incomplete:
        streams = run("ffprobe", "-v", "quiet", "-show_entries", "stream=index", "-of", "csv=p=0", path).stdout.split()
        parts = [read(path, "-select_streams", s.strip(",")) for s in streams]
        return {k: v for x in parts for k, v in x[0].items()}, set().union(*[x[1] for x in parts])
    return read(path)


def read(path, *more):
    r = run("ffprobe", "-v", "error", *more, "-show_packets", "-show_data_hash", "md5", "-of", "json",
            "-show_entries", "packet=stream_index,codec_type,pts_time,duration_time,flags,data_hash", path)
    tracks = {}
    try:
        listed = json.loads(r.stdout or "{}").get("packets", [])
    except json.JSONDecodeError:
        # ffprobe prints an unfinished document for some files that it cannot open.
        listed = []
    for p in listed:
        if "pts_time" not in p or "C" in p["flags"]:
            continue
        tracks.setdefault((p["codec_type"], p["stream_index"]), []).append(
            (float(p["pts_time"]), float(p.get("duration_time", 0)), p["data_hash"], "K" in p["flags"], "D" in p["flags"]))
    return tracks, plain(r.stderr)


def plain(text):
    """The messages of ffmpeg or ffprobe, without the numbers and addresses that change."""
    return {re.sub(r"0x[0-9a-f]+|-?\d+", "N", line).strip() for line in text.splitlines() if "Last message repeated" not in line}


def find(whole, part):
    """Where the hashes of part start in whole, or None."""
    a, b = [p[2] for p in whole], [p[2] for p in part]
    for i in range(len(a) - len(b) + 1):
        if a[i:i + len(b)] == b:
            return i
    return None


def raw(path):
    """The sound of a file as one string of bytes, for PCM: ffprobe chooses its packets freely."""
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-map", "0:a:0", "-c", "copy", "-f", "data", "-"], capture_output=True, timeout=300)
    return r.stdout


def codec(path):
    return run("ffprobe", "-v", "quiet", "-select_streams", "a:0", "-show_entries", "stream=codec_name", "-of", "csv=p=0", path).stdout.strip()


def check(new, source, incomplete):
    """Compares the packets of a new file with its source."""
    problems, shifts, numbers = [], {}, []
    old, known = packets(source, incomplete)
    if not old:
        return None, 0, []
    ahead = AHEAD.get(os.path.basename(source), 0)
    repeats = any(a[0] == b[0] for whole in old.values() for a, b in zip(whole, whole[1:]))
    now, errors = packets(new)
    if errors - known:
        problems.append("ffprobe: " + "; ".join(sorted(errors - known))[:200])
    decode = lambda path: set(line.split("] ")[-1] for line in plain( run("ffmpeg", "-nostdin", "-v", "error", "-i", path, "-map", "0:v?", "-map", "0:a?", "-f", "null", "-").stderr))
    messages = decode(new)
    if repeats:
        messages = {m for m in messages if "non monotonically increasing dts" not in m}
    if messages and messages - decode(source):
        problems.append("ffmpeg: " + "; ".join(sorted(messages))[:200])
    if not now:
        problems.append("no packets")
    for key, part in now.items():
        for old_key, whole in old.items():
            if old_key[0] != key[0]:
                continue
            at = find(whole, part)
            if at is not None:
                shifts[key] = [round(whole[at + i][0] - part[i][0] - (ahead if key[0] == "video" else 0), 6) for i in range(len(part))]
                numbers.append("%s %d: %d packets" % (key[0], key[1], len(part)))
                break
        else:
            if key[0] == "audio" and codec(new).startswith("pcm") and raw(new) and raw(new) in raw(source):
                numbers.append("%s %d: PCM, the same bytes" % key)
                continue
            problems.append("%s %d is not a run of the source's packets" % key)
        if key[0] == "video" and part and not part[0][3]:
            problems.append("the picture does not start with a keyframe")
    frame = max([p[1] for k, part in now.items() if k[0] == "audio" for p in part] or [0.025])
    spread = [x for k, v in shifts.items() if k[0] != "subtitle" for x in v]
    drift = max(spread) - min(spread) if spread else 0
    if drift > frame:
        problems.append("sound and picture moved apart by %.4f s" % drift)
    return problems, round(drift, 6), numbers


def main():
    tool, work, out = sys.argv[1:4]
    os.makedirs(work, exist_ok=True)
    results = []
    # "unreadable" are files for which ffprobe lists no packets, so there is nothing to compare with.
    for path in sys.argv[4:]:
        jobs = [("cut %s %s" % r, ["cut", path, "--from", r[0], "--to", r[1], "-o"], "mp4") for r in [("0", "1.5"), ("2.5", "4.25"), ("1", "100")]]
        jobs.append(("audio", ["audio", path, "-o"], "m4a"))
        for name, args, end in jobs:
            new = os.path.join(work, "out." + end)
            if os.path.exists(new):
                os.remove(new)
            r = run(tool, *args, new)
            row = {"file": "/".join(path.split("/")[-2:]), "job": name}
            if r.returncode != 0:
                row.update(status="refused", error=r.stderr.strip()[:300])
            else:
                problems, drift, numbers = check(new, path, "is incomplete" in r.stderr)
                status = "unreadable" if problems is None else "wrong" if problems else "right"
                row.update(status=status, problems=problems or [], drift=drift, packets=numbers)
            results.append(row)
    json.dump(results, open(out, "w"), indent=1)
    for r in results:
        if r["status"] != "right":
            print(r["status"], r["file"], r["job"], r.get("error", ""), r.get("problems", ""))
    for s in ["right", "wrong", "refused", "unreadable"]:
        print(s, sum(r["status"] == s for r in results))
    print("largest drift", max([r.get("drift", 0) for r in results]))


main()
