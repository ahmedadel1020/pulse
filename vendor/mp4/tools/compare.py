"""Compares "bbmp4 probe --packets" with ffprobe, packet by packet.

Usage: compare.py BBMP4 OUT.json FILE...
Packets are compared per track, in the order in which each tool lists them for that track.

ffprobe stops at the first missing packet of any track. For a file that was cut off it is therefore
asked for one track at a time. It also lists the rest of a packet at the end of such a file, with the
flag C; these are counted as "cut_packets" and not compared.
"""
import json
import subprocess
import sys

FIELDS = ["pts", "dts", "duration", "size", "pos", "key", "hidden"]


def ffprobe(path, *stream):
    entries = "packet=stream_index,pts,dts,duration,size,pos,flags"
    run = subprocess.run(
        ["ffprobe", "-v", "error", *stream, "-show_entries", entries, "-of", "compact=p=0:nk=1", path],
        capture_output=True, text=True, timeout=120)
    tracks = {}
    cut = 0
    for line in run.stdout.splitlines():
        v = line.rstrip("|").split("|")
        if len(v) < 7:
            continue
        if "C" in v[6]:
            cut += 1
            continue
        nums = [None if x == "N/A" else int(x) for x in v[1:6]]
        tracks.setdefault(int(v[0]), []).append(tuple(nums) + ("K" in v[6], "D" in v[6]))
    streams = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_streams", "-of", "json", path],
        capture_output=True, text=True, timeout=120).stdout
    try:
        info = json.loads(streams).get("streams", [])
    except json.JSONDecodeError:
        info = []
    return tracks, info, run.returncode, run.stderr.strip(), cut


def bbmp4(tool, path):
    run = subprocess.run([tool, "probe", path, "--packets"], capture_output=True, text=True, timeout=120)
    if run.returncode != 0:
        return None, None, run.returncode, run.stderr.strip(), False
    doc = json.loads(run.stdout)
    tracks = {}
    for p in doc["packets"]:
        tracks.setdefault(p["track"], []).append(
            (p["pts"], p["dts"], p["duration"], p["size"], p["position"], p["keyframe"], p["hidden"]))
    return tracks, doc["tracks"], 0, "", doc.get("incomplete", False)


def info_differences(ours, theirs):
    out = []
    for t in ours:
        s = next((s for s in theirs if s["index"] == t["track"]), None)
        if s is None:
            out.append("track %d: not a stream for ffprobe" % t["track"])
            continue
        pairs = [("codec", t["codec"], s.get("codec_name")), ("language", t["language"], s.get("tags", {}).get("language", "und"))]
        if t["type"] == "video":
            pairs += [("width", t["width"], s.get("width")), ("height", t["height"], s.get("height")),
                      ("frame_rate", t["frame_rate"], s.get("avg_frame_rate"))]
        if t["type"] == "audio":
            pairs += [("sample_rate", t["sample_rate"], int(s.get("sample_rate", 0))), ("channels", t["channels"], s.get("channels"))]
        pairs.append(("duration", t["duration"], s.get("duration_ts")))
        out += ["track %d: %s %s, ffprobe %s" % (t["track"], n, a, b) for n, a, b in pairs if a != b]
    return out


def close(a, b):
    """Whether two lists hold the same packets: every field equal but the duration."""
    return len(a) == len(b) and all(x[:2] + x[3:6] == y[:2] + y[3:6] for x, y in zip(a, b))


def reasons(a, b, codec):
    """Names the rules that account for all differences of a track; an empty list means none does."""
    if not b:
        return ["ffprobe-lists-nothing"]
    if codec.startswith("pcm"):
        # One packet is one sample here and about 1024 samples there; the bytes must be the same.
        same = sum(p[3] for p in a) == sum(p[3] for p in b) and a[0][4] == b[0][4] and a[-1][4] + a[-1][3] == b[-1][4] + b[-1][3]
        return ["pcm-grouping"] if same else []
    found = []
    seen_a = [p for p in a if not p[6]]
    seen_b = [p for p in b if not p[6]]
    if len(a) != len(b) or [p[3:5] for p in a] != [p[3:5] for p in b]:
        # One tool lists more packets that are not shown. Those that are shown must be the same.
        if [p[3:5] for p in seen_a] != [p[3:5] for p in seen_b]:
            return []
        found.append("unseen-packets")
        a, b = seen_a, seen_b
    if any(x[6] != y[6] for x, y in zip(a, b)):
        found.append("hidden-flag")
    shifts = {(x[0] - y[0], x[1] - y[1]) for x, y in zip(a, b) if None not in y[:2]}
    if any(p != d for p, d in shifts) or len(shifts) > 2:
        return []
    if shifts != {(0, 0)}:
        found.append("constant-shift")
    if any(x[5] != y[5] for x, y in zip(a, b)):
        found.append("key-flag")
    if any(x[2] != y[2] for x, y in zip(a, b)):
        found.append("duration")
    return found


def compare(tool, path):
    theirs, streams, code, error, cut = ffprobe(path)
    ours, tracks, our_code, our_error, incomplete = bbmp4(tool, path)
    if incomplete:
        theirs, cut = {}, 0
        for s in streams:
            part = ffprobe(path, "-select_streams", str(s["index"]))
            theirs.update(part[0])
            cut += part[4]
    result = {"file": "/".join(path.split("/")[-2:]), "ffprobe_packets": sum(map(len, theirs.values()))}
    if code or error:
        result["ffprobe_error"] = error[:300]
    if our_code:
        result.update(status="refused", error=our_error)
        return result
    result["packets"] = sum(map(len, ours.values()))
    if incomplete:
        result.update(incomplete=True, missing=sum(t["missing"] for t in tracks), cut_packets=cut)
    result["codecs"] = [t["codec"] for t in tracks]
    result["info"] = info_differences(tracks, streams)
    differences = []
    for t in sorted(set(ours) | set(theirs)):
        a, b = ours.get(t, []), theirs.get(t, [])
        if a == b:
            continue
        fields = {}
        first = None
        for i, (x, y) in enumerate(zip(a, b)):
            for name, u, v in zip(FIELDS, x, y):
                if u != v:
                    fields[name] = fields.get(name, 0) + 1
                    if first is None:
                        first = "packet %d: %s, ffprobe %s" % (i, list(x), list(y))
        codec = next((x["codec"] for x in tracks if x["track"] == t), "")
        row = {"track": t, "packets": len(a), "ffprobe": len(b), "fields": fields, "first": first}
        row["reasons"] = ["not-a-track"] if codec == "" or (not a and b) else reasons(a, b, codec)
        if "duration" in fields and close(a, b):
            # How often our duration is the distance to the next packet that ffprobe itself prints.
            other = [i for i in range(len(a)) if a[i][2] != b[i][2]]
            row["duration_is_next_dts"] = sum(i + 1 < len(b) and a[i][2] == b[i + 1][1] - b[i][1] for i in other)
            row["duration_of_last"] = len(a) - 1 in other
        differences.append(row)
    result["differences"] = differences
    result["status"] = "equal" if not differences else "explained" if all(d["reasons"] for d in differences) else "unexplained"
    return result


def main():
    args = [a for a in sys.argv[1:] if a != "-v"]
    tool, out = args[:2]
    results = [compare(tool, path) for path in args[2:]]
    json.dump(results, open(out, "w"), indent=1)
    for r in results:
        print(r["status"], r["file"], r.get("packets", "-"), r["ffprobe_packets"], r.get("error", ""))
        for d in r.get("differences", []):
            print("    track %d: %s %s" % (d["track"], ", ".join(d["reasons"]) or "no rule fits: %s" % d["first"], d["fields"]))
        if "-v" in sys.argv:
            for i in r.get("info", []):
                print("    " + i)
    for s in ["equal", "explained", "unexplained", "refused"]:
        print(s, sum(r["status"] == s for r in results), "incomplete", sum(r["status"] == s and "incomplete" in r for r in results))


main()
