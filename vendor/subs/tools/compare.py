"""Compares bbsubs and bbmkv with ffmpeg, mkvmerge/mkvextract and MP4Box, file by file.
compare.py BBSUBS BBMKV DIR FILM.mp4 [OUT.json] [ONLY]      DIR comes from material.py, FILM is any short film with picture and sound.
Every test gives rows (begin, end, text with the looks of every letter); the rows of both sides must be equal. Times may
differ by 1 ms, or by one unit of the target (10 ms in ASS). What differs is listed; known differences are explained in
docs/subs.md and counted under their name here."""
import concurrent.futures, json, os, random, re, shutil, subprocess, sys, tempfile
BBSUBS, BBMKV, DIR, FILM = [os.path.abspath(x) for x in sys.argv[1:5]]
OUT = sys.argv[5] if len(sys.argv) > 5 else None
ONLY = sys.argv[6] if len(sys.argv) > 6 else ""
FF = ["ffmpeg", "-v", "error", "-nostdin", "-y"]


def run(*a, ok=True):
    p = subprocess.run(a, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    if ok and p.returncode not in (0, 1 if a[0].startswith("mkv") else 0): raise RuntimeError(os.path.basename(a[0]) + ": " + p.stderr.decode("utf8", "replace").strip()[-200:])
    return p


def ms(h, m, s, f): return ((int(h or 0) * 60 + int(m)) * 60 + int(s)) * 1000 + int(f)


STAMP = re.compile(r"^(?:(\d+):)?(\d+):(\d+)[,.](\d{3}) --> (?:(\d+):)?(\d+):(\d+)[,.](\d{3})(.*)$")


def times(line):
    m = STAMP.match(line)
    if not m: return None
    g = m.groups()
    return ms(*g[0:4]), ms(*g[4:8])


NAMES = {"red": "ff0000", "blue": "0000ff", "yellow": "ffff00", "white": "ffffff"}


class Known(Exception):
    """The other program does something else here, for a reason that docs/subs.md explains."""


def letters(text, look=("", "")):
    """[(letter, styles, colour)] of text in SubRip."""
    out, styles, colours, i = [], [], [], 0
    while i < len(text):
        m = re.compile(r"</?([biusBIUS])>|<font([^>]*)>|</font>|\{\\an?\d+\}").match(text, i)
        if m:
            t = m.group(0).lower()
            if t[1:2] == "/" and t != "</font>":
                if t[2] in styles: styles.remove(t[2])
            elif t == "</font>":
                if colours: colours.pop()
            elif t.startswith("<font"):
                c = re.search(r'color="?#?(\w+)', t)
                colours.append(NAMES.get(c.group(1), c.group(1)) if c else colours[-1] if colours else "")
            elif t[0] == "<": styles.append(t[1])
            i = m.end()
            continue
        c = text[i]
        out.append((c, "".join(sorted(set(styles))), (colours[-1] if colours else "").replace("ffffff", "")))
        i += 1
    return out


def tidy(chars):
    """Without blanks at the ends of lines and empty lines. How a blank looks does not count."""
    lines, now = [], []
    for c in chars + [("\n", "", "")]:
        if c[0] == "\n":
            while now and now[-1][0] in " \t": now.pop()
            while now and now[0][0] in " \t": now.pop(0)
            if now: lines.append(now)
            now = []
        else: now.append((c[0], "", "") if c[0] in " \t\u00a0" else c)
    out = []
    for l in lines: out += ([("\n", "", "")] if out else []) + l
    return out


def rows_srt(text):
    lines, out = text.lstrip("\ufeff").replace("\r\n", "\n").split("\n"), []
    at = [i for i, l in enumerate(lines) if times(l)]
    for k, i in enumerate(at):
        end = at[k + 1] if k + 1 < len(at) else len(lines)
        body = lines[i + 1:end]
        if k + 1 < len(at) and body and re.fullmatch(r"\d+", body[-1]): body.pop()
        out.append((*times(lines[i]), tidy(letters("\n".join(body)))))
    return out


def rows_vtt(text, plain=False):
    """Titles of WebVTT; tags for classes, voices, languages and times are dropped."""
    out = []
    for block in re.split(r"\n\n+", text.replace("\r\n", "\n")):
        lines = block.split("\n")
        for i in (0, 1):
            t = times(lines[i]) if i < len(lines) else None
            if t:
                body = "\n".join(lines[i + 1:])
                body = re.sub(r"<c\.(\w+)>", lambda m: '<font color="%s">' % m.group(1), body).replace("</c>", "</font>")
                body = re.sub(r"</?(v|lang|ruby|rt)[ .>][^>]*>?|<[\d:.]+>", "", body)
                body = re.sub(r"<([biu])\.[^>]*>", r"<\1>", body)
                chars = letters(body)
                s = tidy(unescape(chars))
                out.append((*t, s))
                break
    return out


def unescape(chars):
    s, out, i = "".join(c[0] for c in chars), [], 0
    while i < len(chars):
        for k, v in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&nbsp;", "\u00a0")):
            if s.startswith(k, i):
                out.append((v, *chars[i][1:]))
                i += len(k)
                break
        else:
            out.append(chars[i])
            i += 1
    return out


def rows_ass(text):
    """Lines of ASS with the looks of overrides; the style of the line does not count."""
    out, form = [], None
    for l in text.replace("\r\n", "\n").split("\n"):
        if l.startswith("Format:"): form = [x.strip() for x in l[7:].split(",")]
        if not l.startswith("Dialogue:"): continue
        f = dict(zip(form, l[9:].split(",", len(form) - 1)))
        def t(x): h, m, s = x.strip().split(":"); return ms(h, m, s.split(".")[0], s.split(".")[1] + "0")
        chars, st, col, i = [], set(), "", 0
        body = f["Text"]
        while i < len(body):
            m = re.compile(r"\{[^}]*\}").match(body, i)
            if m and not (i and body[i - 1] == "\\"):
                for o in re.findall(r"\\([biusc]|1c)(&H[0-9A-Fa-f]+&|\d*)(?=[\\}])", m.group(0)):
                    if o[0] in "bius": (st.add if o[1] and int(o[1]) and int(o[1]) != 400 else st.discard)(o[0])
                    elif o[1]: h = o[1][2:-1].zfill(6)[-6:]; col = (h[4:6] + h[2:4] + h[0:2]).lower().replace("ffffff", "")
                    else: col = ""
                if r"\r" in m.group(0): st, col = set(), ""
                i = m.end()
            elif body.startswith((r"\N", r"\n"), i): chars.append(("\n", "", "")); i += 2
            elif body.startswith(r"\h", i): chars.append(("\u00a0", "", "")); i += 2
            elif body.startswith((r"\{", r"\}"), i): chars.append((body[i + 1], "".join(sorted(st)), col)); i += 2
            else: chars.append((body[i], "".join(sorted(st)), col)); i += 1
        out.append((t(f["Start"]), t(f["End"]), tidy(chars)))
    return out


READ = {"srt": rows_srt, "vtt": rows_vtt, "ass": rows_ass, "ssa": rows_ass}


def read(path):
    return READ[path.rsplit(".", 1)[1]](open(path, "rb").read().decode("utf8", "replace"))


def seen(rows): return [r for r in rows if r[1] > r[0] and r[2]]


def plain(rows): return [(a, b, "".join(c[0] for c in t)) for a, b, t in rows]


def no_colour(rows): return [(a, b, [(c[0], c[1].replace("s", ""), "") for c in t]) for a, b, t in rows]


def flat(rows): return [(a, b, " ".join(t.split())) for a, b, t in plain(rows)]


def low(rows): return [(a, b, " ".join("".join(c for c in t if ord(c) < 0x10000).split())) for a, b, t in rows]


T = {"ger": "deu"}  # ISO 639-2/T, which MP4 asks for


def order(rows): return sorted(rows, key=lambda r: (r[0], r[1], str(r[2])))


def hard(t):
    s, out, i = t, [], 0
    while i < len(s):
        if s[i][0] == "\\" and i + 1 < len(s) and s[i + 1][0] == "h": out.append(("\u00a0", "", "")); i += 2
        else: out.append(s[i]); i += 1
    return tidy(out)


LOOKS = {"Default": ("", "", "", ""), "Sign": ("b", "", "", "00FFFF"), "Quote": ("", "i", "", "")}


def explicit(line):
    """A line of ASS in the style Default with the looks of its own style as overrides, each closed before the next is
    opened. ffmpeg does not see that \\i0 and \\r change what a style says, and it ends a line at a small n."""
    f = line.split(",", 9)
    if not line.startswith("Dialogue") or len(f) < 10 or f[3] not in LOOKS: return line
    base = now = LOOKS[f[3]]
    shown, out = ("", "", "", ""), ""
    f[3] = "Default"
    for part in re.findall(r"\{[^}]*\}|\\\{|\\\}|[^{\\]+|\\.|.", f[9]):
        if part[0] != "{":
            if now != shown:
                out += "".join((r"{\c}", r"{\%s0}" % "ubi"[k - 1])[k > 0] for k, x in enumerate((shown[3], shown[2], shown[0], shown[1])) if x)
                out += "".join((r"{\%s1}" % x) for x in (now[1], now[0], now[2]) if x) + (r"{\c&H%s&}" % now[3] if now[3] else "")
                shown = now
            out += " " if part == r"\n" else part
            continue
        rest = ""
        for o in re.findall(r"\\[^\\}]+", part):
            m = re.fullmatch(r"\\(b|i|u|1?c|r)(\d*|&H[0-9A-Fa-f]+&)", o)
            if not m:
                rest += o
                continue
            k, v = m.groups()
            if k == "r": now = base
            elif k in "biu":
                n = "biu".index(k)
                now = tuple((k if v and int(v) not in (0, 400) else base[n] if not v else "") if x == n else now[x] for x in range(4))
            else: now = (*now[:3], v[2:-1] if v else base[3])
        if rest: out += "{" + rest + "}"
    f[9] = out
    return ",".join(f)


def until_next(rows):
    """A block of Matroska without a length is shown until the next one (RFC 9559, BlockDuration); at the end 5 seconds."""
    return [(a, b, t) if b > a else (a, min([x[0] for x in rows if x[0] > a] or [a + 5000]), t) for a, b, t in rows]


def join(rows):
    """What is seen at every moment: titles that overlap, one below the other in the order of their beginning."""
    rows = [r for r in rows if r[1] > r[0] and r[2]]
    rows.sort(key=lambda r: r[0])
    edges, out = sorted({x for r in rows for x in r[:2]}), []
    for a, b in zip(edges, edges[1:]):
        now = [r[2] for r in rows if r[0] <= a < r[1]]
        if now:
            t = []
            for x in now: t += ([("\n", "", "")] if t else []) + x
            out.append((a, b, t))
    return out


def differ(ours, theirs, slack=1):
    if len(ours) != len(theirs): return f"{len(ours)} titles, expected {len(theirs)}; first other: {next(((a, b) for a, b in zip(show(ours), show(theirs)) if a != b), None)}"
    for a, b in zip(ours, theirs):
        if abs(a[0] - b[0]) > slack or abs(a[1] - b[1]) > slack: return f"time {a[:2]} expected {b[:2]}"
        if a[2] != b[2]: return f"text at {a[0]}: {show([a])[0][2]!r} expected {show([b])[0][2]!r}"


def show(rows): return [(a, b, "".join(c[0] + ("" if not c[1] + c[2] else "[" + c[1] + c[2] + "]") for c in t)[:160] if not isinstance(t, str) else t[:160]) for a, b, t in rows]


def one(name):
    """All tests with one file: {test: None or what differs}."""
    res, src = {}, f"{DIR}/{name}"
    kind = name.rsplit(".", 1)[1]
    seed = random.Random(name)
    lang, tag = seed.choice([("ger", "de"), ("eng", "en"), ("por", "pt-BR"), ("jpn", "ja"), ("fra", "fr")])
    main, forced = seed.random() < .5, seed.random() < .5
    title = seed.choice(["", "Full", "Ünïcode & <x>", "Director's comments"])
    d = tempfile.mkdtemp(prefix="cmp", dir="/dev/shm")
    os.chdir(d)

    def test(k, f):
        try: res[k] = f()
        except Known as e: res[k] = "known: " + str(e)
        except Exception as e: res[k] = f"{type(e).__name__}: {e}"[:300]
    try:
        # What the file holds, by bbsubs; the first tests compare this itself.
        text = open(src, "rb").read()
        text = text.decode("utf-16" if text[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", "replace")
        # What the other programs get: the same in UTF-8, and with other words for what ffmpeg reads in another way.
        ref, ffref = f"{d}/ref.{kind}", f"{d}/ffref.{kind}"
        open(ref, "w", encoding="utf8", newline="").write(text)
        said = text
        if kind == "vtt": said = re.sub(r"<([biu])\.[^>]*>", r"<\1>", said)
        if kind == "ass":
            said = "\n".join(explicit(l) for l in said.split("\n"))
        open(ffref, "w", encoding="utf8", newline="").write(said)
        own = run(BBSUBS, "convert", src, "--to", "srt", "-o", "own.srt", ok=False)
        if own.returncode:
            res["refused"] = own.stderr.decode().strip().split("\n")[-1]
            return name, res
        have = rows_srt(open("own.srt", encoding="utf8").read())
        if kind == "srt": have = [(a, b if b >= a else min([x[0] for x in have if x[0] > a] or [a]), t) for a, b, t in have]

        def to(fmt):
            run(BBSUBS, "convert", src, "-o", "o." + fmt)
            if name.startswith("wpt_"): raise Known("the test files for WebVTT are judged by a browser, see webvtt.py")
            if name == "odd_order.ass": raise Known("ffmpeg does not read ASS with another order of fields")
            run(*FF, "-i", ffref, "f." + fmt)
            a, b = seen(read("o." + fmt)), seen(read("f." + fmt))
            # The sign for a hard blank in ASS, which ffmpeg leaves in the text of other formats.
            if fmt != "ass": b = [(x, y, hard(t)) for x, y, t in b]
            if kind == "vtt" and not b and ("STYLE" in text or "REGION" in text): raise Known("ffmpeg finds no titles in WebVTT with a block for styles or regions")
            if fmt == "vtt" or kind == "vtt": a, b = no_colour(a), no_colour(b)
            if name == "odd_tags.srt" and differ(plain(a), plain(b)) is None and differ([x for x in a if x[0] != 23000], [x for x in b if x[0] != 23000]) is None: raise Known("tags that are closed in the wrong order: ffmpeg closes both, bbsubs only the named one, as HTML does")
            if name == "odd_text.ass" and fmt != "ass" and not differ(a, [(x, y, [c for c in t if c[0] != "\\"]) for x, y, t in b], 10): raise Known("ffmpeg leaves the backslash of \\\\{ in the text")
            early = [r for r in a if r[1] < 36000000]
            if fmt == "ass" and len(early) < len(a) and not differ(order(early), order([r for r in b if r[1] < 35999990]), 10): raise Known("ffmpeg writes no times above 9:59:59.99 in ASS")
            if b and re.search(r"--> *\d+:\d+:\d+[,.]\d+[^\s\d]", text) and len(a) > len(b) and not differ([x for x in a if x[:2] in [y[:2] for y in b]], b, 10): raise Known("ffmpeg loses text that stands on the line of the times")
            if max(map(len, text.split("\n"))) > 4000 and differ(flat(a), flat(b), 10) is None: raise Known("ffmpeg breaks lines of more than 4,000 letters")
            if fmt == "ass" and "{not a tag}" in text and [x[:2] for x in a] == [x[:2] for x in b]: raise Known("ffmpeg writes { and } so that players hide the text between them")
            return differ(order(a), order(b), 10 if fmt == "ass" or kind in "assa" else 1)
        for fmt in ("srt", "ass", "vtt"):
            if fmt != kind: test("convert to " + fmt, lambda: to(fmt))

        def same_format():
            run(BBSUBS, "convert", src, "-o", "s." + kind)
            run(BBSUBS, "convert", "s." + kind, "-o", "s2." + kind)
            if open("s." + kind, "rb").read() != open("s2." + kind, "rb").read(): return "a second reading changes the file"
            run(BBSUBS, "convert", "s." + kind, "--to", "srt", "-o", "s.srt" if kind != "srt" else "s3.srt")
            return differ(read("s.srt" if kind != "srt" else "s3.srt"), rows_srt(open("own.srt", encoding="utf8").read()), 1)
        test("written and read again", same_format)

        # Matroska by two programs, read against both their readers.
        def mkv_marks(film, by):
            t = json.loads(run(BBSUBS, "list", film, "--json").stdout)["tracks"][-1]
            want = (tag if by == "mkvmerge" else lang, title, main, forced)
            got = (t["language"], t["name"], t["default"], t["forced"])
            return None if got == want or (by == "ffmpeg" and got[0] == lang and got[1:] == want[1:]) else f"marks {got} expected {want}"

        def merge():
            p = run("mkvmerge", "-q", "-o", "m.mkv", FILM, "--language", "0:" + tag, "--track-name", "0:" + title, "--default-track-flag", f"0:{int(main)}", "--forced-display-flag", f"0:{int(forced)}", ref, ok=False)
            if p.returncode > 1: raise Known("mkvmerge does not read the file")
            if run("mkvextract", "m.mkv", "tracks", "2:e." + kind, ok=False).returncode: raise Known("mkvextract does not read the track")
            run(BBSUBS, "extract", "m.mkv", "--track", "2", "-o", "x." + kind)
            if name == "odd_order.ass" and [x[:2] for x in read("x.ass")] == [x[:2] for x in read("e.ass")]: raise Known("mkvextract writes the fields in Matroska's order below a line that names another order")
            return differ(read("x." + kind), read("e." + kind)) or mkv_marks("m.mkv", "mkvmerge")
        test("mkvmerge: extract", merge)

        def ffmux():
            codec = {"srt": "subrip", "vtt": "webvtt"}.get(kind, "ass")
            dis = "+".join(x for x, y in (("default", main), ("forced", forced)) if y) or "0"
            if name == "odd_order.ass": raise Known("ffmpeg does not read ASS with another order of fields")
            run(*FF, "-i", FILM, "-i", ref, "-map", "0", "-map", "1", "-c", "copy", "-c:s", codec, "-metadata:s:s:0", "language=" + lang, "-metadata:s:s:0", "title=" + title, "-disposition:s:0", dis, "f.mkv")
            run(*FF, "-i", "f.mkv", "-map", "0:s", "-c", "copy", "fx." + {"subrip": "srt", "webvtt": "vtt"}.get(codec, "ass"))
            ext = {"subrip": "srt", "webvtt": "vtt"}.get(codec, "ass")
            run(BBSUBS, "extract", "f.mkv", "--track", "2", "-o", "ox." + ext)
            return differ(order(read("ox." + ext)), order(until_next(read("fx." + ext)))) or mkv_marks("f.mkv", "ffmpeg")
        test("ffmpeg MKV: extract", ffmux)

        # MP4 by bbsubs, read by ffmpeg and MP4Box.
        want = join(have)

        def add():
            a = [BBSUBS, "add", FILM, src, "--language", tag, "-o", "a.mp4"] + (["--name", title] if title else []) + (["--default"] if main else []) + (["--forced"] if forced else [])
            p = run(*a, ok=False)
            if p.returncode and not want: return None
            if p.returncode: return p.stderr.decode()[-200:]
            run(*FF, "-i", "a.mp4", "-map", "0:2", "-c:s", "srt", "ar.srt")
            s = json.loads(run("ffprobe", "-v", "error", "-show_streams", "-of", "json", "a.mp4").stdout)["streams"][-1]
            got = (s["tags"]["language"], s["tags"]["handler_name"], s["disposition"]["default"], s["disposition"]["forced"])
            exp = (T.get(lang, lang), title or "Subtitles", int(main), int(forced))
            return differ(no_s(rows_srt(open("ar.srt", encoding="utf8").read())), no_s(want)) or (None if got == exp else f"marks {got} expected {exp}")

        def no_s(rows): return [(a, b, [(c[0], c[1].replace("s", ""), c[2]) for c in t]) for a, b, t in rows]
        test("add: read by ffmpeg", add)

        def add_box():
            if not want: return None
            run("MP4Box", "-quiet", "-srt", "3", "a.mp4", "-out", "ab.srt")
            f = [x for x in os.listdir(".") if x.startswith("ab") or x.startswith("a_") and x.endswith(".srt")]
            a, b = plain(rows_srt(open(f[0], encoding="utf8").read())), plain(want)
            if differ(a, b) and any(ord(c) > 0xFFFF for c in text):
                a, b = low(a), low(b)
                if differ(a, b) is None: raise Known("MP4Box drops characters above U+FFFF when it writes SRT")
            if name == "odd_long.srt": raise Known("MP4Box breaks off at a text of 15,000 bytes")
            return differ(a, b)
        test("add: read by MP4Box", add_box)

        def again():
            if not want: return None
            run(BBSUBS, "extract", "a.mp4", "-o", "ag.srt")
            return differ(no_s(rows_srt(open("ag.srt", encoding="utf8").read())), no_s(want))
        test("add: read by bbsubs", again)

        def in_place():
            if not want: return None
            shutil.copy(FILM, "i.mp4")
            run(BBSUBS, "add", "i.mp4", src, "--in-place")
            run(BBSUBS, "extract", "i.mp4", "-o", "ip.srt")
            h = [run(*FF, "-i", x, "-map", "0:v", "-map", "0:a", "-c", "copy", "-f", "streamhash", "-").stdout for x in (FILM, "i.mp4", "a.mp4")]
            if h[0] != h[1] or h[0] != h[2]: return "picture or sound changed"
            return None if open("ip.srt").read() == open("ag.srt").read() else "other titles in place"
        test("add: in place, picture and sound", in_place)

        def wvtt():
            if not want: return None
            run(BBSUBS, "add", FILM, src, "--as", "wvtt", "-o", "w.mp4")
            run(BBSUBS, "extract", "w.mp4", "--track", "2", "-o", "w.vtt")
            run(BBSUBS, "convert", src, "-o", "wo.vtt")
            a, b = open("w.vtt", encoding="utf8").read(), open("wo.vtt", encoding="utf8").read()
            x, y = order(seen(rows_vtt(a))), order(seen(rows_vtt(b)))
            run("MP4Box", "-quiet", "-raw", "3", "w.mp4", "-out", "wr.vtt")
            box = differ(order(seen(read("wr.vtt"))), order(seen(read("w.vtt"))))
            if box: return "MP4Box reads: " + box
            sets = lambda s: sorted(re.findall(r"--> \S+ (.+)", s))
            return differ(x, y) or (None if len(sets(a)) <= len(sets(b)) and set(sets(a)) <= set(sets(b)) else "settings differ")
        test("add as wvtt: read by bbsubs", wvtt)

        # MP4 by ffmpeg and MP4Box, read by bbsubs and ffmpeg.
        def ffmp4():
            if run(*FF, "-i", FILM, "-i", ref, "-map", "0", "-map", "1", "-c", "copy", "-c:s", "mov_text", "-metadata:s:s:0", "language=" + lang, "fm.mp4", ok=False).returncode: raise Known("ffmpeg cannot write such lengths to MP4")
            run(*FF, "-i", "fm.mp4", "-map", "0:2", "-c:s", "srt", "fm.srt")
            run(BBSUBS, "extract", "fm.mp4", "-o", "fo.srt")
            return differ(seen(rows_srt(open("fo.srt", encoding="utf8").read())), seen(rows_srt(open("fm.srt", encoding="utf8").read())))
        test("ffmpeg MP4: extract", ffmp4)

        def box():
            if kind not in ("srt", "vtt"): return None
            shutil.copy(FILM, "g.mp4")
            if run("MP4Box", "-quiet", "-add", f"{ref}:lang={lang}", "g.mp4", ok=False).returncode: raise Known("MP4Box does not read the file")
            f = json.loads(run(BBSUBS, "list", "g.mp4", "--json").stdout)["tracks"]
            if not f: return None
            run(BBSUBS, "extract", "g.mp4", "--track", "2", "-o", "go." + kind)
            if kind == "srt":
                run(*FF, "-i", "g.mp4", "-map", "0:2", "-c:s", "srt", "gf.srt")
                # Samples shorter than a millisecond stand for titles at the same time.
                a, b = seen(read("go.srt")), seen(read("gf.srt"))
                if len(a) == len(b) + 1 and not differ(a[:-1], b) and not differ(a[-1:], seen(have)[-1:]): raise Known("ffmpeg gives the last title of a track by MP4Box no length")
                return differ(a, b)
            run("MP4Box", "-quiet", "-raw", "3", "g.mp4", "-out", "gr.vtt")
            if not os.path.exists("gr.vtt"): raise Known("MP4Box makes a track that it does not write out again")
            return differ(order(seen(read("go.vtt"))), order(seen(read("gr.vtt"))))
        test("MP4Box MP4: extract", box)

        def bbmkv():
            # mkvmerge reads some odd files in its own way, so its track counts and not the file.
            if not os.path.exists("e." + kind) or run(BBSUBS, "extract", "m.mkv", "--track", "2", "-o", "mk.srt", ok=False).returncode: return None
            if name == "wpt_arrows.vtt": raise Known("its titles hold lines of times, which the SRT of this comparison cannot carry")
            want = join(rows_srt(open("mk.srt", encoding="utf8").read()))
            if not want: return None
            run(BBMKV, "mp4", "m.mkv", "-o", "b.mp4")
            run(*FF, "-i", "b.mp4", "-map", "0:2", "-c:s", "srt", "b.srt")
            s = json.loads(run("ffprobe", "-v", "error", "-show_streams", "-of", "json", "b.mp4").stdout)["streams"][-1]
            got, exp = (s["tags"]["language"], s["disposition"]["default"], s["disposition"]["forced"]), (T.get(lang, lang), int(main), int(forced))
            return differ(no_s(rows_srt(open("b.srt", encoding="utf8").read())), no_s(want)) or (None if got == exp else f"marks {got} expected {exp}")
        test("bbmkv: read by ffmpeg", bbmkv)
        return name, res
    finally:
        os.chdir("/")
        shutil.rmtree(d)


if __name__ == "__main__":
    names = sorted(x for x in os.listdir(DIR) if "." in x and ONLY in x)
    with concurrent.futures.ProcessPoolExecutor(4) as p: all_ = dict(p.map(one, names, chunksize=2))
    count = {}
    for n, r in all_.items():
        for k, v in r.items():
            c = count.setdefault(k, [0, 0, 0])
            c[0 if v is None else 1 if v.startswith("known: ") else 2] += 1
    known = {}
    for n, r in all_.items():
        for k, v in r.items():
            if v and v.startswith("known: "): known.setdefault((k, v[7:]), []).append(n)
            elif v is not None: print(f"{n} | {k} | {v}")
    for (k, v), n in known.items(): print(f"known, {k}: {v}: {len(n)} files, such as {n[0]}")
    print(f"\n{len(all_)} files")
    for k, c in count.items(): print(f"{k}: {c[0]} equal, {c[1]} known, {c[2]} not")
    if OUT: json.dump({"files": len(all_), "count": count, "not equal": {n: {k: v for k, v in r.items() if v} for n, r in all_.items() if any(r.values())}}, open(OUT, "w"), indent=1, ensure_ascii=False)
