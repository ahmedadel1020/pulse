"""Checks that cut, audio and join keep AAC sound at its exact place when a file gives the encoder's delay as
the metadata item iTunSMPB, as an edit list, or both.

Usage: check_delay.py BBMP4 WORK_DIR OUT.json [--fdkaac]
Needs ffmpeg and numpy. ffmpeg's own encoder makes the sound with an edit list; this script makes two more files from
it, one with the item in place of the edit list and one with both, so the packets are the same in all three. With --fdkaac
the files come from fdkaac in its modes -G 0 (item), 1 (edit list) and 2 (both).
FFmpeg decodes each new file, which has no item any more, and the sound is compared with the
source: `late` is by how many samples it is late (the place where both agree best), `length` is how many samples
the edit list shows. The error is that of the encoder as long as it is as small as in the whole file.
A decoder that ignores times plays the hidden packets between joined files. So of a joined file only the first
part is compared in this way; for the second one its first packet that is heard must start where the first file
ends. In every job the packets that are heard must have the same times and sizes in all three modes.
"""
import json
import os
import subprocess
import sys

import numpy as np


def run(*args):
    r = subprocess.run(args, capture_output=True)
    if r.returncode:
        raise SystemExit(f"{args}: {r.stderr.decode()[-300:]}")
    return r


def sound(path):
    return np.frombuffer(run("ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-f", "f32le", "-").stdout, "<f4").astype(float)


def late(new, old):
    """By how many samples `new` comes after `old`."""
    n = min(len(new), len(old))
    f = np.fft.irfft(np.fft.rfft(new[:n], 2 * n) * np.conj(np.fft.rfft(old[:n], 2 * n)))
    k = int(np.argmax(f))
    return k if k < n else k - 2 * n


def shown(tool, path):
    """The length of the edit list in samples, from the boxes themselves."""
    d = open(path, "rb").read()
    scale = lambda kind: int.from_bytes(d[d.find(kind) + 16:d.find(kind) + 20], "big")
    if b"elst" not in d:
        return None
    at, total = d.find(b"elst") + 12, 0
    for i in range(int.from_bytes(d[at - 4:at], "big")):
        length, start = int.from_bytes(d[at + 12 * i:at + 12 * i + 4], "big"), int.from_bytes(d[at + 12 * i + 4:at + 12 * i + 8], "big", signed=True)
        total += length if start >= 0 else 0
    return total * scale(b"mdhd") / scale(b"mvhd")


def heard(tool, path):
    """Time, duration and size of every packet that is not hidden."""
    text = run(tool, "probe", path, "--packets").stdout.decode()
    j = json.loads(text)
    list_ = j["packets"] if isinstance(j.get("packets"), list) else [p for t in j["tracks"] for p in t["packets"]]
    return [(p["pts"], p["duration"], p["size"]) for p in list_ if not p.get("hidden")]


def box(kind, *content):
    body = b"".join(content)
    return (len(body) + 8).to_bytes(4, "big") + kind + body


def split(d):
    """The boxes in `d`: (kind, whole box)."""
    out, at = [], 0
    while at < len(d):
        n = int.from_bytes(d[at:at + 4], "big")
        out.append((d[at + 4:at + 8], d[at:at + n]))
        at += n
    return out


def with_item(path, new, length, keep_edits):
    """Gives a file of ffmpeg the item iTunSMPB, and takes its edit list away unless it is kept."""
    d = open(path, "rb").read()
    boxes = split(d)
    assert boxes[-1][0] == b"moov"
    i = d.rfind(b"elst")
    delay = int.from_bytes(d[i + 16:i + 20], "big")
    j = d.rfind(b"stsz")
    count = int.from_bytes(d[j + 12:j + 16], "big")
    text = b" 00000000 %08X %08X %016X" % (delay, count * 1024 - delay - length, length) + b" 00000000" * 8
    item = box(b"----", box(b"mean", bytes(4), b"com.apple.iTunes"), box(b"name", bytes(4), b"iTunSMPB"), box(b"data", bytes([0, 0, 0, 1, 0, 0, 0, 0]), text))
    user = box(b"udta", box(b"meta", bytes(4), box(b"ilst", item)))
    parts = []
    for kind, b in split(boxes[-1][1][8:]):
        if kind == b"trak":
            inner = [x for k, x in split(b[8:]) if keep_edits or k != b"edts"]
            b = box(b"trak", *inner)
        if kind != b"udta":
            parts.append(b)
    open(new, "wb").write(b"".join(b for _, b in boxes[:-1]) + box(b"moov", *parts, user))


def encode(mode, rate, samples, fdkaac):
    if fdkaac:
        run("fdkaac", "-S", "-G", str(mode), "-b", "96000", "-o", "in.m4a", "in.wav")
        return
    run("ffmpeg", "-nostdin", "-v", "error", "-y", "-i", "in.wav", "-c:a", "aac", "-b:a", "96k", "edits.m4a")
    if mode == 1:
        os.replace("edits.m4a", "in.m4a")
    else:
        with_item("edits.m4a", "in.m4a", samples, mode == 2)


def main():
    tool, work, out = sys.argv[1:4]
    fdkaac = "--fdkaac" in sys.argv
    os.makedirs(work, exist_ok=True)
    os.chdir(work)
    rows, bad, seen = [], 0, {}
    for rate, channels, seconds in ((44100, 2, 7.3), (48000, 1, 5.1), (16000, 1, 4.7)):
        run("ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"aevalsrc='0.4*sin(2*PI*(200+300*t)*t)+0.1*(random(0)-0.5)':s={rate}:d={seconds}",
            "-ac", str(channels), "-bitexact", "in.wav")
        source = sound("in.wav")
        for mode in (0, 1, 2):
            encode(mode, rate, len(source), fdkaac)
            half = rate * 2
            jobs = {"audio": (["audio", "in.m4a"], [source]), "cut from the start": (["cut", "in.m4a", "--from", "0", "--to", "1000"], [source]),
                    "cut 0 to 2 s": (["cut", "in.m4a", "--from", "0", "--to", "2"], [source[:half]]),
                    "cut from 2 s": (["cut", "in.m4a", "--from", "2", "--to", "1000"], None),
                    "join twice": (["join", "in.m4a", "in.m4a"], [source, source])}
            for name, (args, want) in jobs.items():
                r = subprocess.run([tool, *args, "-o", "new.m4a"], capture_output=True, text=True)
                row = {"rate": rate, "mode": mode, "job": name}
                if r.returncode:
                    row["error"] = r.stderr
                    bad += 1
                else:
                    if want is None:
                        # The cut starts at a packet; the message says where, in milliseconds.
                        start = float(r.stderr.split("cut from ")[1].split()[0])
                        at = round(start * rate / 1024) * 1024
                        want = [source[at:]]
                    got = sound("new.m4a")
                    row["length"], row["source"] = shown(tool, "new.m4a"), sum(map(len, want))
                    row["late"], row["error_first_1024"], row["error_rest"] = [], [], []
                    p = 0
                    for w in want:
                        g = got[p:p + len(w)]
                        k = late(g, w)
                        row["late"].append(k)
                        n = min(len(g), len(w))
                        e = g[:n] - w[:n]
                        row["error_first_1024"].append(round(float(np.sqrt((e[:1024] ** 2).mean())), 4))
                        row["error_rest"].append(round(float(np.sqrt((e[1024:n - 2048] ** 2).mean())), 4))
                        p += len(w)
                    # The packets with their times in the new file, those that are heard.
                    packets = [x for x in heard(tool, "new.m4a")]
                    row["same_as_other_modes"] = packets == seen.setdefault((rate, name), packets)
                    row["ok"] = row["length"] == row["source"] and row["late"][0] == 0 and row["same_as_other_modes"]
                    if name == "join twice":
                        row["second_starts"] = [t for t, _, _ in packets if t >= len(source)][0]
                        row["ok"] = row["ok"] and row["second_starts"] == len(source)
                    bad += not row["ok"]
                rows.append(row)
                print(row, flush=True)
    json.dump({"rows": rows, "bad": bad}, open(out, "w"), indent=1)
    print(len(rows), "jobs,", bad, "wrong")


main()
