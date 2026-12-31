"""Files made by hand to waste time or memory: hostile.py BBSUBS FILM.mp4 [OUT.json]
Every command must end within 5 seconds and stay below 1.2 GB, with a result or a message."""
import json, os, resource, struct, subprocess, sys, tempfile, time
BB, FILM = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
d = tempfile.mkdtemp(dir="/dev/shm")
os.chdir(d)
M = 1 << 20
FIRST = "1\n00:00:01,000 --> 00:00:02,000\n"


def stamp(ms, p=","): return "%02d:%02d:%02d%s%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, p, ms % 1000)


def cues(n, long, step=1, text="x"): return "".join(f"{i}\n{stamp(i * step)} --> {stamp(i * step + long)}\n{text}\n\n" for i in range(n))


HEAD = "[Script Info]\n\n[V4+ Styles]\nFormat: Name, Bold\n"
EV = "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
texts = {
    "angle.srt": lambda: FIRST + "<" * (20 * M), "tags.srt": lambda: FIRST + "<i" * (10 * M), "fonts.srt": lambda: FIRST + "<font color=red>" * (2 * M),
    "attribute.srt": lambda: FIRST + "<font " + "color " * (5 * M) + ">x", "braces.srt": lambda: FIRST + "{\\" * (10 * M), "lines.srt": lambda: FIRST + "\n" * (60 * M), "backslash.srt": lambda: FIRST + "\\N" * (10 * M),
    "arrows.srt": lambda: "0:0:0 --> 0:0:1\n" * (4 * M), "many.srt": lambda: cues(500_000, 1), "overlap.srt": lambda: cues(100_000, 80_000_000), "overlap_some.srt": lambda: cues(400_000, 60), "same.srt": lambda: cues(300_000, 1000, 0),
    "digits.srt": lambda: "1" * (60 * M), "times.srt": lambda: "9" * 40 + ":0:0,0 --> 0:0:1,0\nx\n", "empty.srt": lambda: "", "blank.srt": lambda: " " * (30 * M), "zeros.srt": lambda: "\0" * (30 * M), "big.srt": lambda: "x" * (70 * M),
    "angle.vtt": lambda: "WEBVTT\n\n00:01.000 --> 00:02.000\n" + "<" * (20 * M), "deep.vtt": lambda: "WEBVTT\n\n00:01.000 --> 00:02.000\n" + "<b>" * (8 * M), "shut.vtt": lambda: "WEBVTT\n\n00:01.000 --> 00:02.000\n" + "<b></b>" * (4 * M),
    "and.vtt": lambda: "WEBVTT\n\n00:01.000 --> 00:02.000\n" + "&" * (30 * M), "settings.vtt": lambda: "WEBVTT\n\n00:01.000 --> 00:02.000 " + "line:1 " * (5 * M) + "\nx\n", "notes.vtt": lambda: "WEBVTT\n\n" + "NOTE\nx\n\n" * (5 * M),
    "stamps.vtt": lambda: "WEBVTT\n\n" + "".join(f"{stamp(i, '.')} --> {stamp(i + 500, '.')}\n<00:00:01.000>x\n\n" for i in range(100_000)),
    "styles.ass": lambda: HEAD + "".join(f"Style: s{i},1\n" for i in range(400_000)) + "\n" + EV + "".join(f"Dialogue: 0,0:00:00.00,0:00:01.00,s{i},,0,0,0,,x\n" for i in range(300_000)),
    "braces.ass": lambda: HEAD + EV + "Dialogue: 0,0:00:00.00,0:00:01.00,s,,0,0,0,," + "{" * (30 * M), "over.ass": lambda: HEAD + EV + "Dialogue: 0,0:00:00.00,0:00:01.00,s,,0,0,0,,{" + "\\fnA" * (5 * M) + "}x",
    "faces.ass": lambda: HEAD + EV + "Dialogue: 0,0:00:00.00,0:00:01.00,s,,0,0,0,," + "".join("{\\fnF%d}x" % i for i in range(1_000_000)), "commas.ass": lambda: HEAD + EV + "Dialogue: " + "," * (30 * M),
    "format.ass": lambda: HEAD + EV + "Format: " + "Text," * (10 * M) + "\n",
}


def el(i, b, size=None): return i + ((size if size is not None else len(b)) | 1 << 56).to_bytes(8, "big") + b


def mkv(codec, clusters, extra=b"", seek=b""):
    track = el(b"\xae", el(b"\xd7", b"\1") + el(b"\x83", b"\x11") + el(b"\x86", codec) + extra)
    return el(b"\x1a\x45\xdf\xa3", el(b"\x42\x82", b"matroska")) + el(b"\x18\x53\x80\x67", el(b"\x15\x49\xa9\x66", b"") + el(b"\x16\x54\xae\x6b", track) + clusters)


def block(t, data): return el(b"\xa0", el(b"\xa1", b"\x81" + struct.pack(">h", t) + b"\0" + data) + el(b"\x9b", b"\1"))


import zlib
films = {
    "blocks.mkv": lambda: mkv(b"S_TEXT/UTF8", el(b"\x1f\x43\xb6\x75", el(b"\xe7", b"\0") + block(1, b"x") * 700_000)),
    "clusters.mkv": lambda: mkv(b"S_TEXT/UTF8", el(b"\x1f\x43\xb6\x75", el(b"\xe7", b"\0")) * 2_000_000),
    "bomb.mkv": lambda: mkv(b"S_TEXT/UTF8", el(b"\x1f\x43\xb6\x75", el(b"\xe7", b"\0") + block(1, zlib.compress(b"x" * (15 * M))) * 200), el(b"\x6d\x80", el(b"\x62\x40", el(b"\x50\x34", el(b"\x42\x54", b"\0"))))),
    "pbomb.mkv": lambda: mkv(b"S_HDMV/PGS", el(b"\x1f\x43\xb6\x75", el(b"\xe7", b"\0") + block(1, zlib.compress(b"\x15\xff\xff" + b"x" * (15 * M))) * 300), el(b"\x6d\x80", el(b"\x62\x40", el(b"\x50\x34", el(b"\x42\x54", b"\0"))))),
    "noise.mkv": lambda: mkv(b"S_TEXT/UTF8", el(b"\x1f\x43\xb6\x75", el(b"\xe7", b"\0")) + b"\x1f\x43\xb6\x00" * (10 * M)),
    "nolength.mkv": lambda: mkv(b"S_TEXT/UTF8", el(b"\x1f\x43\xb6\x75", el(b"\xe7", b"\0") + el(b"\xa3", b"\x81\0\0\0x") * 400_000)),
    "laces.mkv": lambda: mkv(b"S_TEXT/UTF8", el(b"\x1f\x43\xb6\x75", el(b"\xe7", b"\0") + el(b"\xa3", b"\x81\0\0\2" + b"\xfe" + b"\0" * 254) * 60_000)),
}


def box(k, b): return struct.pack(">I", len(b) + 8) + k + b


def movie(samples, size, dur, edits=1, entry=b"tx3g", chunk=None, data=b"\0\1x" * 10):
    n = samples
    ftyp = box(b"ftyp", b"isom\0\0\0\0isom")
    stbl = box(b"stbl", box(b"stsd", struct.pack(">II", 0, 1) + box(entry, b"\0" * 7 + b"\1" + b"\0" * 38)) + box(b"stts", struct.pack(">IIII", 0, 1, n, dur)) + box(b"stsc", struct.pack(">IIIII", 0, 1, 1, chunk or 1, 1))
               + box(b"stsz", struct.pack(">III", 0, size, n)) + box(b"stco", struct.pack(">II", 0, n if not chunk else 1) + struct.pack(">I", 32) * (n if not chunk else 1)))
    mdia = box(b"mdia", box(b"mdhd", struct.pack(">IIIIIHH", 0, 0, 0, 1000, n * dur & 0xffffffff, 0x55c4, 0)) + box(b"hdlr", b"\0" * 8 + b"sbtl" + b"\0" * 13) + box(b"minf", stbl))
    elst = box(b"edts", box(b"elst", struct.pack(">II", 0, edits) + struct.pack(">IiI", 0x7fffffff, 0, 65536) * edits))
    trak = box(b"trak", box(b"tkhd", struct.pack(">IIIII", 3, 0, 0, 1, 0) + b"\0" * 64) + elst + mdia)
    moov = box(b"moov", box(b"mvhd", struct.pack(">IIIII", 0, 0, 0, 1000, 1) + b"\0" * 80) + trak)
    return ftyp + box(b"mdat", data) + moov


films |= {
    "same.mp4": lambda: movie(1_900_000, 3, 1), "edits.mp4": lambda: movie(100_000, 3, 1, 1000), "alledits.mp4": lambda: movie(2000, 3, 1, 90_000), "toomany.mp4": lambda: movie(5_000_000, 3, 1),
    "large.mp4": lambda: movie(16, 4 * M, 1, 1, chunk=16, data=b"\xff\xff" + b"x" * (70 * M)), "web.mp4": lambda: movie(300_000, 64, 1, entry=b"wvtt", data=box(b"vttc", box(b"payl", b"y" * 40)) + b"\0" * 100),
}
res = {}


def run(name, *a):
    t = time.time()
    before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    p = subprocess.Popen([BB, *a], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    err = p.stderr.read()
    _, st, ru = os.wait4(p.pid, 0)
    s = time.time() - t
    code = os.waitstatus_to_exitcode(st)
    ok = s < 5 and ru.ru_maxrss < 1_200_000 and code in (0, 1) and b"trap" not in err
    res[name + " " + a[0]] = {"seconds": round(s, 2), "MB": ru.ru_maxrss // 1024, "status": code, "ok": ok}
    said = err.decode("utf8", "replace").strip().split("\n")[-1][-110:] if code else ""
    if not ok or s > 1.5 or ru.ru_maxrss > 500_000 or "-v" in sys.argv: print(f"{'' if ok else 'BAD '}{name} {a[0]}: {s:.2f} s, {ru.ru_maxrss // 1024} MB, status {code} {said}", flush=True)


for name, make in texts.items():
    b = make().encode()
    open(name, "wb").write(b)
    run(name, "convert", name, "-o", "out." + ("ass" if name.endswith("srt") else "srt"))
    run(name, "shift", name, "--by", "1", "-o", "out2.vtt")
    run(name, "add", FILM, name, "-o", "out.mp4")
    os.remove(name)
for name, make in films.items():
    open(name, "wb").write(make())
    run(name, "list", name)
    run(name, "extract", name, "--all", "-o", "o")
    run(name, "convert", name, "-o", "out.vtt")
    if name.endswith("mp4"):
        open("s.srt", "w").write(FIRST + "x\n")
        run(name, "add", name, "s.srt", "-o", "out.mp4")
    for x in os.listdir("."): os.remove(x)
bad = [k for k, v in res.items() if not v["ok"]]
print(f"{len(res)} commands, {len(bad)} bad, slowest {max(v['seconds'] for v in res.values())} s, most memory {max(v['MB'] for v in res.values())} MB")
if len(sys.argv) > 3 and sys.argv[3] != "-v": json.dump(res, open(sys.argv[3], "w"), indent=1)
os.rmdir(d) if not os.listdir(d) else None
