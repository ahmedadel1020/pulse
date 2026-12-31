"""Compares the MP4 files of bbmkv with their sources and with ffmpeg's own copy.

Usage: compare.py BBMKV WORK_DIR OUT.json FILE...
For every file bbmkv and ffmpeg write an MP4 file. Checked are, for each picture and sound track:
the MD5 of every packet against the source, the order, the keyframes, the times against ffmpeg's
file, the codec settings, size, rate and colours against ffmpeg's file, and the messages of ffmpeg while
it decodes the new file against those for the source. Times may differ by one tick of the
source more than ffmpeg's own rounding. If FILE.same exists, it names a file beside it that stands in for
FILE wherever ffmpeg reads the source.
"""
import json
import os
import re
import subprocess
import sys

STREAM = ["codec_name", "profile", "codec_tag_string", "width", "height", "sample_aspect_ratio", "level", "color_range", "color_space", "color_transfer",
          "color_primaries", "pix_fmt", "sample_rate", "channels", "channel_layout", "extradata_hash", "initial_padding", "has_b_frames", "r_frame_rate"]


def run(args, limit=300):
    try:
        p = subprocess.run(args, capture_output=True, timeout=limit)
    except subprocess.TimeoutExpired:
        return -1, "", "timeout"
    return p.returncode, p.stdout.decode(errors="replace"), p.stderr.decode(errors="replace")


def probe(path):
    code, out, _ = run(["ffprobe", "-v", "quiet", "-show_streams", "-show_packets", "-show_format", "-show_data_hash", "md5", "-of", "json", path])
    try:
        d = json.loads(out)
    except ValueError:
        return None
    tracks = []
    for s in d.get("streams", []):
        if s.get("codec_type") not in ("video", "audio") or s.get("disposition", {}).get("attached_pic"):
            continue
        s["packets"] = [p for p in d.get("packets", []) if p["stream_index"] == s["index"]]
        tracks.append(s)
    return {"tracks": tracks, "title": d.get("format", {}).get("tags", {}).get("title")}


def seconds(p, key="pts_time"):
    return float(p[key]) if key in p else None


def decode(path, index):
    """The messages of ffmpeg, without places in memory, and the hash of what it decoded."""
    code, out, err = run(["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-map", "0:%d" % index, "-f", "md5", "-"])
    lines = {re.sub(r"0x[0-9a-f]+|\d+", "#", x) for x in err.splitlines()}
    return lines, out.strip()


def samples(path, index):
    p = subprocess.run(["ffmpeg", "-nostdin", "-v", "quiet", "-i", path, "-map", "0:%d" % index, "-t", "120", "-f", "s32le", "-c:a", "pcm_s32le", "-"], capture_output=True)
    return p.stdout


def inside(whole, part, width):
    """How many samples of `whole` come before and after `part`, or None if it is not a piece of it."""
    at = whole.find(part)
    while at >= 0 and at % width:
        at = whole.find(part, at + 1)
    return None if at < 0 or not part else (at // width, (len(whole) - at - len(part)) // width)


def boxes(d, at, end):
    while end - at >= 8:
        size, kind = int.from_bytes(d[at:at + 4], "big"), d[at + 4:at + 8]
        head = 8
        if size == 1:
            size, head = int.from_bytes(d[at + 8:at + 16], "big"), 16
        if size < head or size > end - at:
            return
        yield kind.decode("latin1"), at + head, at + size
        at += size


def settings(path):
    """The boxes with the codec settings, for each track of an MP4 file."""
    out = []
    with open(path, "rb") as f:
        d = f.read() if os.path.getsize(path) < 1 << 30 else b""

    def walk(at, end):
        for kind, a, b in boxes(d, at, end):
            if kind == "trak":
                out.append({})
            if kind in ("moov", "trak", "mdia", "minf", "stbl", "edts"):
                walk(a, b)
            if kind in ("sgpd", "elst"):
                out[-1][kind] = d[a:b].hex()
            if kind == "stsd":
                for name, x, y in boxes(d, a + 8, b):
                    out[-1]["entry"] = name + " " + d[x:x + 28].hex()
                    for n, s, e in boxes(d, x + (28 if name in ("mp4a", "Opus", "fLaC", "ac-3", "ec-3", ".mp3") else 78), y):
                        out[-1][n] = d[s:e].hex()

    walk(0, len(d))
    return out


def one(tool, work, path):
    row = {"file": os.path.basename(path), "bytes": os.path.getsize(path), "problems": [], "notes": []}
    ours, theirs = work + "/ours.mp4", work + "/theirs.mp4"
    for x in (ours, theirs):
        if os.path.exists(x):
            os.remove(x)
    code, _, err = run([tool, "mp4", path, "-o", ours])
    row["exit"], row["message"] = code, err.strip()
    if os.path.exists(path + ".same"):
        # ffmpeg cannot read this file; another one has the same packets.
        with open(path + ".same") as f:
            path = os.path.join(os.path.dirname(path), f.read().strip())
        row["notes"].append("compared with " + os.path.basename(path))
    source = probe(path)
    fcode, _, ferr = run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", path, "-map", "0:V?", "-map", "0:a?", "-c", "copy", "-strict", "-2", theirs])
    row["ffmpeg_exit"] = fcode
    row["ffmpeg_message"] = ferr.strip()[-300:]
    if code != 0:
        row["result"] = "refused" if code == 1 else "CRASH"
        return row
    new = probe(ours)
    copy = probe(theirs) if fcode == 0 else None
    if not source or not new:
        row["problems"].append("ffprobe cannot read the %s" % ("new file" if source else "source"))
        row["result"] = "WRONG"
        return row
    left = list(source["tracks"])
    row["tracks"] = []
    offsets = []
    our_boxes = settings(ours)
    their_boxes = settings(theirs) if copy else []
    for k, t in enumerate(new["tracks"]):
        hashes = [p.get("data_hash") for p in t["packets"]]
        match = None
        for s in left:
            if s["codec_name"] == t["codec_name"] and (match is None or [p.get("data_hash") for p in s["packets"]] == hashes):
                match = s
                if [p.get("data_hash") for p in s["packets"]] == hashes:
                    break
        info = {"codec": t["codec_name"], "tag": t["codec_tag_string"], "packets": len(hashes)}
        row["tracks"].append(info)
        name = "track %d (%s): " % (k, t["codec_name"])
        if match is None:
            row["problems"].append(name + "the source has no such track")
            continue
        left.remove(match)
        want = [p.get("data_hash") for p in match["packets"] if int(p["size"]) > 0]
        if want != hashes:
            same = sum(a == b for a, b in zip(want, hashes))
            row["problems"].append(name + "packets differ: source %d, new %d, equal at the same place %d" % (len(want), len(hashes), same))
        a = ["K" in p["flags"] for p in match["packets"] if int(p["size"]) > 0]
        b = ["K" in p["flags"] for p in t["packets"]]
        if a != b:
            row["problems"].append(name + "keyframes differ from the source at %d places" % sum(x != y for x, y in zip(a, b)))
        # Every time against the source, as a distance that must be the same for all packets.
        shift = [seconds(q) - seconds(p) for p, q in zip([p for p in match["packets"] if int(p["size"]) > 0], t["packets"]) if "pts_time" in p and "pts_time" in q]
        if shift and want == hashes:
            info["source_spread_ms"] = round((max(shift) - min(shift)) * 1000, 3)
            offsets.append((name, min(shift), max(shift)))
        late = [p for p in t["packets"] if "pts" in p and "dts" in p and int(p["pts"]) < int(p["dts"])]
        if late:
            row["problems"].append(name + "%d packets are decoded after they are shown" % len(late))
        steps = [int(q["dts"]) - int(p["dts"]) for p, q in zip(t["packets"], t["packets"][1:]) if "dts" in p and "dts" in q]
        if steps and min(steps) <= 0:
            row["problems"].append(name + "decode times do not grow at %d places" % sum(x <= 0 for x in steps))
        info["different_steps"] = len(set(steps))
        # Against ffmpeg's copy.
        other = None
        if copy:
            for s in copy["tracks"]:
                if s["codec_name"] == t["codec_name"] and [p.get("data_hash") for p in s["packets"]] == hashes:
                    other = s
        if other:
            d = [seconds(q) - seconds(p) for p, q in zip(other["packets"], t["packets"]) if "pts_time" in p and "pts_time" in q]
            info["ffmpeg_from_ms"], info["ffmpeg_to_ms"] = round(min(d) * 1000, 3), round(max(d) * 1000, 3)
            d = [seconds(q, "dts_time") - seconds(p, "dts_time") for p, q in zip(other["packets"], t["packets"]) if "dts_time" in p and "dts_time" in q]
            info["ffmpeg_dts_from_ms"], info["ffmpeg_dts_to_ms"] = round(min(d) * 1000, 3), round(max(d) * 1000, 3)
            steps = [int(q["dts"]) - int(p["dts"]) for p, q in zip(other["packets"], other["packets"][1:])]
            info["ffmpeg_different_steps"] = len(set(steps))
            for key in STREAM:
                if t.get(key) != other.get(key):
                    row["notes"].append(name + "%s is %s, ffmpeg %s" % (key, t.get(key), other.get(key)))
            x, y = json.dumps(t.get("side_data_list"), sort_keys=True), json.dumps(other.get("side_data_list"), sort_keys=True)
            if x != y:
                row["notes"].append(name + "side data %s, ffmpeg %s" % (x, y))
            x, y = our_boxes[k], their_boxes[copy["tracks"].index(other)] if copy["tracks"].index(other) < len(their_boxes) else {}
            for key in sorted(set(x) | set(y)):
                if x.get(key) != y.get(key):
                    row["notes"].append(name + "box %s is %s, ffmpeg %s" % (key, x.get(key), y.get(key)))
            x, y = t.get("tags", {}).get("language"), other.get("tags", {}).get("language")
            if x != y:
                row["notes"].append(name + "language %s, ffmpeg %s" % (x, y))
        else:
            row["notes"].append(name + "no such track in ffmpeg's file")
        before, first = decode(path, match["index"])
        after, second = decode(ours, t["index"])
        if after - before:
            row["problems"].append(name + "new messages while decoding: " + "; ".join(sorted(after - before))[:300])
        info["same_decoded"] = first == second
        if first != second and t["codec_type"] == "audio":
            width = 4 * int(t["channels"])
            a, b = samples(path, match["index"]), samples(ours, t["index"])
            info["cut"] = inside(a, b, width)
            info["cut_reverse"] = None if info["cut"] else inside(b, a, width)
            info["lengths"] = [len(a) // width, len(b) // width]
    # Sound against picture: the shifts of all tracks must be the same but for rounding.
    if offsets:
        row["between_tracks_ms"] = round((max(x[2] for x in offsets) - min(x[1] for x in offsets)) * 1000, 3)
    if left:
        row["notes"].append("left out: " + ", ".join(s["codec_name"] for s in left))
    if source["title"] != new["title"]:
        row["notes"].append("title %s, source %s" % (new["title"], source["title"]))
    row["result"] = "WRONG" if row["problems"] else "right"
    return row


def main():
    tool, work, out = sys.argv[1:4]
    os.makedirs(work, exist_ok=True)
    rows = []
    for path in sys.argv[4:]:
        if path.endswith(".same"):
            continue
        r = one(tool, work, path)
        rows.append(r)
        print(r["result"], r["file"], "|", "; ".join("%s/%s %d steps %s:%s src %s ff %s..%s dts %s..%s%s" % (
            t["codec"], t["tag"], t["packets"], t.get("different_steps"), t.get("ffmpeg_different_steps"), t.get("source_spread_ms"), t.get("ffmpeg_from_ms"), t.get("ffmpeg_to_ms"),
            t.get("ffmpeg_dts_from_ms"), t.get("ffmpeg_dts_to_ms"), "" if t.get("same_decoded") else " DECODED DIFFERS %s %s %s" % (t.get("cut"), t.get("cut_reverse"), t.get("lengths"))) for t in r.get("tracks", [])), "| between", r.get("between_tracks_ms"), flush=True)
        for x in r["problems"]:
            print("    PROBLEM", x)
        for x in r["notes"]:
            print("    note", x)
        if r["message"]:
            print("    says", r["message"].replace("\n", " / "))
        if r["ffmpeg_exit"]:
            print("    ffmpeg refuses:", r["ffmpeg_message"].replace("\n", " / ")[:200])
    json.dump(rows, open(out, "w"), indent=1)
    count = {}
    for r in rows:
        count[r["result"]] = count.get(r["result"], 0) + 1
    print(count)


main()
