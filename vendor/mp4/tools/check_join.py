"""Checks the files that "bbmp4 join" writes.

Usage: check_join.py BBMP4 WORK_DIR OUT.json parts PARTS_DIR
       check_join.py BBMP4 WORK_DIR OUT.json twice FILE...
The first form joins 2, 10 and 100 of the files that make_parts.sh made, and the odd ones there. The
second form joins every given file with itself.

A joined file is right if ffprobe lists the packets of all sources one after the other (compared by
MD5), ffmpeg decodes it without a message that a source does not cause too, and all shown packets of
one source moved by the same time. Hidden sound in front of a later file may be missing. The last is measured for every source, so sound and picture that
drift apart show up as a growing difference. "apart" is the largest one, "apart_at_end" that of the
last source. For AHEAD see check_cut.py.

If only the messages of the decoder are new, ffmpeg joins the same files with its concat demuxer. A join
is "explained" when that copy causes the same messages: the files themselves cannot follow each other.
"""
import glob
import json
import os
import re
import subprocess
import sys


AHEAD = {"frag_cmaf.mp4": 0.08, "frag_negative.mp4": 0.08, "smooth.ismv": 0.08}


def run(*args):
    return subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=600)


def plain(text):
    lines = [re.sub(r"0x[0-9a-f]+|-?\d+", "N", x).strip() for x in text.splitlines() if "Last message repeated" not in x]
    return {x.split("] ")[-1] for x in lines}


def packets(path, incomplete=False):
    """Packets by track, numbered per kind: (time, duration, MD5, keyframe, hidden, decode time)."""
    if incomplete:
        # ffprobe stops at the first missing packet of any track, so it gets one track at a time.
        streams = run("ffprobe", "-v", "quiet", "-show_entries", "stream=index", "-of", "csv=p=0", path).stdout.split()
        parts = [read(path, "-select_streams", s.strip(",")) for s in streams]
        return {(kind, i): p for x in parts for (kind, _), p in x[0].items() for i in [0]}, set().union(*[x[1] for x in parts])
    return read(path)


def read(path, *more):
    r = run("ffprobe", "-v", "error", *more, "-show_packets", "-show_data_hash", "md5", "-of", "json",
            "-show_entries", "packet=stream_index,codec_type,pts_time,dts,duration_time,flags,data_hash", path)
    tracks = {}
    try:
        listed = json.loads(r.stdout or "{}").get("packets", [])
    except json.JSONDecodeError:
        listed = []
    for p in listed:
        if p.get("codec_type") not in ("video", "audio", "subtitle") or "pts_time" not in p or "C" in p["flags"]:
            continue
        tracks.setdefault((p["codec_type"], p["stream_index"]), []).append(
            (float(p["pts_time"]), float(p.get("duration_time", 0)), p["data_hash"], "K" in p["flags"], "D" in p["flags"], int(p.get("dts", 0))))
    named, seen = {}, {}
    for kind, index in sorted(tracks, key=lambda k: k[1]):
        seen[kind] = seen.get(kind, -1) + 1
        named[(kind, seen[kind])] = tracks[(kind, index)]
    return named, plain(r.stderr)


def rising(part):
    return all(b[5] > a[5] for a, b in zip(part, part[1:]))


def fits(whole, part, may_drop):
    """How many hidden packets at the start of whole are not in part, or None if part is another one."""
    a, b = [p[2] for p in whole], [p[2] for p in part]
    for drop in range(len(whole) if may_drop else 1):
        if a[drop:] == b[:len(a) - drop]:
            return drop
        if not whole[drop][4]:
            break
    return None


def decode(path):
    r = run("ffmpeg", "-nostdin", "-v", "error", "-stats", "-i", path, "-map", "0:v?", "-map", "0:a?", "-fps_mode", "passthrough", "-enc_time_base:v", "demux", "-f", "null", "-")
    lines = r.stderr.replace("\r", "\n").splitlines()
    frames = [int(m.group(1)) for m in (re.search(r"frame=\s*(\d+)", x) for x in lines) if m]
    return plain("\n".join(x for x in lines if not re.search(r"(frame|size)=", x))), frames[-1] if frames else 0


KNOWN = {}


def source(path, incomplete):
    if path not in KNOWN:
        listed, errors = packets(path, incomplete)
        messages, frames = decode(path)
        KNOWN[path] = listed, errors | messages, frames
    return KNOWN[path]


def by_ffmpeg(new, files):
    """The messages that ffmpeg's own copy of the joined files causes."""
    listed, copy = new + ".txt", new + ".ffmpeg" + os.path.splitext(new)[1]
    with open(listed, "w") as f:
        f.writelines("file '%s'\n" % os.path.abspath(x) for x in files)
    run("ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", listed, "-map", "0:v?", "-map", "0:a?", "-c", "copy", copy)
    messages = decode(copy)[0]
    for x in (listed, copy):
        if os.path.exists(x):
            os.remove(x)
    return messages


def check(new, files, incomplete):
    problems, known, row = [], set(), {}
    sources = []
    for f in files:
        listed, messages, _ = source(f, incomplete)
        sources.append(listed)
        known |= messages
    if not all(sources):
        return None, {}
    now, errors = packets(new)
    messages, frames = decode(new)
    if not all(rising(part) for listed in sources for part in listed.values()):
        # A source that gives two packets the same time makes ffmpeg complain about any copy.
        messages = {m for m in messages if "non monotonically increasing dts" not in m}
    if (errors | messages) - known:
        fresh = (errors | messages) - known
        words = "; ".join(sorted(fresh))[:300]
        if fresh <= by_ffmpeg(new, files):
            row["reasons"] = ["ffmpeg's own join causes the same: " + words]
        else:
            problems.append("message: " + words)
    if set(now) != set(sources[0]):
        problems.append("tracks %s, source %s" % (sorted(now), sorted(sources[0])))
    moved = [{} for _ in files]
    for key, part in now.items():
        at = 0
        for k, listed in enumerate(sources):
            whole = listed.get(key, [])
            drop = fits(whole, part[at:], True)
            if drop is None:
                problems.append("%s %d: other packets than file %d" % (key + (k,)))
                break
            if drop:
                row["hidden_left_out"] = row.get("hidden_left_out", 0) + drop
                whole = whole[drop:]
            if [p[3] for p in whole] != [p[3] for p in part[at:at + len(whole)]]:
                row.setdefault("reasons", []).append("%s %d: ffprobe reads the keyframe flags of file %d from another place" % (key + (k,)))
            ahead = AHEAD.get(os.path.basename(files[k]), 0) if key[0] == "video" else 0
            shifts = [b[0] - a[0] + ahead for a, b in zip(whole, part[at:]) if not a[4]]
            if shifts:
                moved[k][key] = (min(shifts), max(shifts))
            at += len(whole)
        else:
            if at != len(part):
                problems.append("%s %d: %d packets too many" % (key + (len(part) - at,)))
        if not rising(part) and all(rising(s.get(key, [])) for s in sources):
            problems.append("%s %d: decode times do not rise" % key)
        row.setdefault("packets", {})["%s %d" % key] = len(part)
    apart = [max(b for _, b in m.values()) - min(a for a, _ in m.values()) if m else 0 for m in moved]
    row["apart"], row["apart_at_end"] = round(max(apart), 6), round(apart[-1], 6)
    row["frames"], row["frames_in_sources"] = frames, sum(source(f, incomplete)[2] for f in files)
    sound = [p[1] for k, part in now.items() if k[0] == "audio" for p in part]
    limit = max(sound) if sound else 0.025
    if max(apart) > limit:
        problems.append("sound and picture are %.4f s apart" % max(apart))
    ends = {k[0]: max(p[0] + p[1] for p in part if not p[4]) for k, part in now.items() if part}
    row["ends"] = {k: round(v, 6) for k, v in ends.items()}
    return problems, row


def main():
    tool, work, out, mode = sys.argv[1:5]
    os.makedirs(work, exist_ok=True)
    jobs = []
    if mode == "parts":
        root = sys.argv[5]
        for name in ["h264", "hevc", "h264_frag", "hevc_frag"]:
            files = sorted(glob.glob("%s/%s/*.mp4" % (root, name)))
            jobs += [("%s, %d files" % (name, n), files[:n]) for n in (2, 10, 100)]
        a, b = root + "/h264/", root + "/h264_frag/"
        jobs.append(("ordinary and fragments mixed", [(a if i % 2 else b) + "%03d.mp4" % i for i in range(10)]))
        jobs.append(("cut by ffmpeg between keyframes", sorted(glob.glob(root + "/trimmed/*.mp4"))))
        jobs.append(("29.97 frames, 44100 Hz", sorted(glob.glob(root + "/ntsc/*.mp4")) * 5))
        jobs.append(("another time scale", [a + "000.mp4", root + "/other/timescale.mp4", a + "001.mp4"]))
        for f in ["size", "rate", "channels", "profile", "silent", "two_sounds", "mp3", "turned"]:
            jobs.append(("does not fit: " + f, [a + "000.mp4", "%s/other/%s.mp4" % (root, f)]))
        jobs.append(("does not fit: hevc", [a + "000.mp4", root + "/hevc/000.mp4"]))
    else:
        jobs = [("/".join(f.split("/")[-2:]), [f, f]) for f in sys.argv[5:]]
    results = []
    for name, files in jobs:
        new = os.path.join(work, "joined" + os.path.splitext(files[0])[1])
        if os.path.exists(new):
            os.remove(new)
        r = run(tool, "join", *files, "-o", new)
        row = {"job": name, "files": len(files)}
        if r.returncode:
            row.update(status="refused", error=r.stderr.strip()[:300].replace(os.path.dirname(os.path.dirname(files[0])) + "/", ""))
        else:
            problems, more = check(new, files, "is incomplete" in r.stderr)
            row.update(status="unreadable" if problems is None else "wrong" if problems else "explained" if "reasons" in more else "right", problems=problems or [], **more)
            if "warning" in r.stderr:
                row["warning"] = [x for x in r.stderr.splitlines() if "warning" in x][0].split(": ", 1)[-1][-200:]
        results.append(row)
        print(row["status"], name, row.get("error", ""), row.get("problems", "") or row.get("reasons", ""), "(warned)" if "warning" in row else "", "apart %s, at the end %s" % (row["apart"], row["apart_at_end"]) if "apart" in row else "",
              row.get("frames", ""), row.get("frames_in_sources", ""), flush=True)
    json.dump(results, open(out, "w"), indent=1)
    for s in ["right", "explained", "wrong", "refused", "unreadable"]:
        print(s, sum(r["status"] == s for r in results))


main()
