"""Makes the subtitle files for compare.py: material.py DIR [SEED]   (DIR/raw keeps the downloads)
Real ones: the translations of the open films Sintel and Tears of Steel, (CC) Blender Foundation, CC BY 3.0, from
https://download.blender.org/durian/subs/ and https://download.blender.org/demo/movies/ToS/subtitles/, in UTF-8, also
turned into ASS and WebVTT with styles. Test files for WebVTT: web-platform-tests, 3-Clause BSD Licence. The others are
made here. With SEED only made ones, by that seed."""
import json, os, random, re, subprocess, sys, time, urllib.request
out = sys.argv[1]
seed = int(sys.argv[2]) if len(sys.argv) > 2 else 0
raw = out + "/raw"
os.makedirs(raw, exist_ok=True)
SINTEL, TOS = "https://download.blender.org/durian/subs/", "https://download.blender.org/demo/movies/ToS/subtitles/"
REAL = [("sintel_afr", "cp1252"), ("sintel_bg", "cp1251"), ("sintel_hu", "cp1250"), ("sintel_lv", "cp1257"), ("sintel_pl", "cp1250"), ("sintel_da", "cp1252"), ("sintel_swe", "cp1252"), ("sintel_chs", "gb18030"), ("TOS-no", "utf-16")]
REAL += [(n, "utf-8-sig") for n in "sintel_cz sintel_eo sintel_fi_ps sintel_gl sintel_gr sintel_hr sintel_id sintel_jp sintel_ko sintel_la sintel_mk sintel_nb_NO sintel_nl sintel_ro sintel_ru sintel_sk sintel_sr sintel_tr sintel_uk sintel_vi sintel_zh TOS-CZ TOS-Dansk TOS-GK TOS-HU TOS-de TOS-en TOS-es TOS-fr-Goofy TOS-it TOS-nl TOS-ru TOS-JP TOS-PL-please-review".split()]
r = random.Random(seed or 7)
WORDS = "a I we of to in it no so the and was for but his her not you all one out day get has him how man new now old see two way who boy did its let put say she too use that with have this will your from they know want been good much some time very when come here just like long make many over such take than them well were always because children different important nothing everything Füße kůň русский Ελληνικά 日本語 😀 naïve".split()
HEAD = open(os.path.dirname(os.path.abspath(__file__)) + "/styles.ass").read()


def at(ms, sep=",", hours=True):
    h = "%02d:" % (ms // 3600000) if hours or ms >= 3600000 else ""
    return h + "%02d:%02d%s%03d" % (ms // 60000 % 60, ms // 1000 % 60, sep, ms % 1000)


def cs(ms):
    return "%d:%02d:%02d.%02d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms // 10 % 100)


def words(n):
    return " ".join(r.choice(WORDS) for _ in range(n))


def save(name, body, code="utf-8"):
    with open(f"{out}/{name}", "wb") as f:
        f.write(body if isinstance(body, bytes) else body.encode(code))


def srt(rows, end="\n"):
    return end.join(f"{i + 1}{end}{at(a)} --> {at(b)}{end}{t}{end}" for i, (a, b, t) in enumerate(rows))


def marked(kind, depth=0):
    """Random text with markup that is right for the format, sometimes with odd parts."""
    s = ""
    for _ in range(r.randint(1, 4)):
        w = words(r.randint(1, 4))
        x = r.random()
        if kind == "srt":
            s += (f"<i>{w}</i>" if x < .15 else f"<b>{w}</b>" if x < .25 else f"<u>{w}</u>" if x < .3 else f'<font color="#{r.randint(0, 0xffffff):06x}">{w}</font>' if x < .4
                  else f"<b><i>{w}</i></b>" if x < .45 else f"{w} <3 & {w}" if x < .5 else w)
        elif kind == "vtt":
            s += (f"<i>{w}</i>" if x < .15 else f"<b>{w}</b>" if x < .25 else f"<u>{w}</u>" if x < .3 else f"<c.yellow>{w}</c>" if x < .35 else f"<v Bob Smith>{w}</v>" if x < .4
                  else f"<i.loud>{w}</i>" if x < .45 else f"{w} &lt;3 &amp; {w}&nbsp;x" if x < .5 else f"<lang en>{w}</lang>" if x < .52 else w)
        else:
            s += (rf"{{\i1}}{w}{{\i0}}" if x < .15 else rf"{{\b1}}{w}{{\b0}}" if x < .25 else rf"{{\u1}}{w}{{\u0}}" if x < .3 else rf"{{\c&H{r.randint(0, 0xffffff):06X}&}}{w}{{\r}}" if x < .4
                  else rf"{{\pos({r.randint(0, 300)},{r.randint(0, 200)})\fad(100,100)}}{w}" if x < .45 else rf"{{\k20}}{w}{{\kf30}} {w}" if x < .5 else rf"{{\an8\blur2}}{w}" if x < .53 else f"{w}, {w}" if x < .6 else w)
        s += r.choice([" ", " ", "\n" if kind != "ass" else r"\N"])
    return s.strip().removesuffix(r"\N") or "x"


def times(n, step=(0, 3000), long=(1, 4000), start=0):
    t, rows = start, []
    for _ in range(n):
        t += r.randint(*step)
        rows.append((t, t + r.randint(*long)))
    return rows


def vtt(rows, head="WEBVTT", settings=True):
    b = head + "\n"
    for i, (a, e, t) in enumerate(rows):
        b += "\n"
        if r.random() < .1: b += "NOTE " + words(3) + "\n\n"
        if r.random() < .2: b += f"cue {i}\n"
        x = r.choice(["", "", "", " line:0", " align:start position:10%", " line:85% size:50%", " vertical:rl"]) if settings else ""
        b += f"{at(a, '.', r.random() < .5)} --> {at(e, '.')}{x}\n{t}\n"
    return b


def ass(rows, shuffle=False):
    lines = [f"Dialogue: {r.randint(0, 2)},{cs(a)},{cs(e)},{r.choice(['Default', 'Default', 'Sign', 'Quote'])},{r.choice(['', '', 'Bob'])},0,0,0,,{t}" for a, e, t in rows]
    if shuffle: r.shuffle(lines)
    return HEAD + "\n".join(lines) + "\n"


def made(k):
    """A family of random files."""
    n = r.randint(5, 60)
    save(f"r{k}_plain.srt", srt([(a, b, "\n".join(words(r.randint(1, 8)) for _ in range(r.randint(1, 3)))) for a, b in times(n, (500, 4000), (300, 500))], r.choice(["\n", "\r\n"])))
    save(f"r{k}_over.srt", srt([(a, b, marked("srt")) for a, b in times(n)]))
    save(f"r{k}_late.srt", srt([(a, b, marked("srt")) for a, b in times(n, start=r.randint(3_000_000, 90_000_000))]))
    save(f"r{k}_plain.vtt", vtt([(a, b, words(5)) for a, b in times(n, (500, 4000), (300, 500))]))
    save(f"r{k}_over.vtt", vtt([(a, b, marked("vtt")) for a, b in times(n)]))
    save(f"r{k}_plain.ass", ass([(a, b, words(5)) for a, b in times(n, (500, 4000), (300, 500))]))
    save(f"r{k}_over.ass", ass([(a, b, marked("ass")) for a, b in times(n, long=(20, 4000))], shuffle=True))


if seed:
    for k in range(15): made(k)
    print(len([x for x in os.listdir(out) if x != "raw"]), "files")
    sys.exit()
for name, code in REAL:
    f = f"{raw}/{name}.srt"
    if not os.path.exists(f):
        urllib.request.urlretrieve((TOS if name.startswith("TOS") else SINTEL) + name + ".srt", f)
        time.sleep(1)
    text = open(f, "rb").read().decode(code)
    save(name + ".srt", text)
    # The same titles in the other formats, with styles.
    rows = []
    for m in re.finditer(r"(\d+):(\d+):(\d+)[,.](\d+) *--> *(\d+):(\d+):(\d+)[,.](\d+)[^\n]*\n(.*?)(?=\n\s*\n|\Z)", text.replace("\r\n", "\n").replace("\r", "\n"), re.S):
        g = [int(x) for x in m.groups()[:8]]
        t = re.sub(r"<[^>]*>", "", m.group(9)).strip()
        if t and "-->" not in t: rows.append((((g[0] * 60 + g[1]) * 60 + g[2]) * 1000 + g[3], ((g[4] * 60 + g[5]) * 60 + g[6]) * 1000 + g[7], t))
    if rows:
        save(name + ".vtt", vtt([(a, b, t.replace("&", "&amp;").replace("<", "&lt;")) for a, b, t in rows]))
        save(name + ".ass", ass([(a // 10 * 10, b // 10 * 10, t.replace("\n", r"\N")) for a, b, t in rows]))
for k in range(5): made(k)
# One case each of what is odd in files that people have.
odd = {
    "short": srt([(i * 100, i * 100 + r.choice([0, 0, 1, 20, 40, 60]), str(i) + " x") for i in range(100)]),
    "touch": srt([(i * 40, i * 40 + 40, f"n{i}") for i in range(300)]),
    "backwards": srt([(1000, 2000, "one"), (6000, 5000, "ends before it begins"), (7000, 8000, "three"), (3000, 4000, "earlier")]),
    "cr": srt([(1000, 2000, "one\rtwo"), (3000, 4000, "42"), (5000, 6000, "end")], "\r"),
    "bom": "\ufeff" + srt([(1000, 2000, "one"), (3000, 4000, "two")]),
    "gaps": "\n\n1\n00:00:01,000 --> 00:00:02,000\nfirst\n\nsecond after a gap\n\n\n\n\n2\n00:00:03,000 --> 00:00:04,000\n\n\nafter gaps\n77\n00:00:05,000 --> 00:00:06,000\nx\n\n3\n00:00:07,000 --> 00:00:08,000\n\n4\n00:00:09,000 --> 00:00:10,000\nend\n",
    "nonumbers": "1\n00:00:01,000 --> 00:00:02,000\nfirst\n\n00:00:03,000 --> 00:00:04,000\nsecond\n00:00:05.500 --> 00:00:06.250\nthird with points\n\n0:0:7,5 --> 0:0:8,50\nshort stamps\n",
    "tags": srt([(1000, 2000, "plain <i>leaned</i> <u>under</u> <s>struck</s> end"), (3000, 4000, '<font color="#ff0000">red</font> <font color=blue>blue</font> white'), (5000, 6000, "I <3 you & me"),
                 (9000, 10000, "<i>open to the end\nnext line"), (11000, 12000, "{\\an8}above"), (15000, 16000, "{\\an1}left"), (17000, 18000, "{\\an6}right middle\nx"), (19000, 20000, "<B>BIG</B> <I>tags</I>"),
                 (21000, 22000, '<font face="Arial" size="20">face</font>'), (23000, 24000, "<b>one <i>two</b> three</i> four")]),
    "coordinates": "1\n00:00:01,000 --> 00:00:02,000  X1:100 X2:200 Y1:10 Y2:20\nplaced\n\n2\n00:00:03,000 --> 00:00:04,000\nnot\n",
    "long": srt([(1000, 5000, " ".join(["word"] * 3000)), (6000, 7000, "after")]),
    "hours": srt([(100 * 3600000 + 5, 100 * 3600000 + 2005, "late"), (123 * 3600000, 123 * 3600000 + 999, "later")]),
    "one": srt([(0, 1, "x")]),
    "zero": srt([(0, 1500, "at the very beginning"), (1500, 3000, "directly behind")]),
    "same": srt([(1000, 3000, "one"), (1000, 3000, "two"), (1000, 2000, "three"), (3000, 4000, "four")]),
    "arabic": srt([(1000, 2000, "\u202bمرحبا\u202c بالعالم"), (3000, 4000, "שלום \u200fעולם")]),
    "astral": srt([(1000, 2000, "😀 <i>𝒜𝓈𝓉𝓇𝒶𝓁</i> e\u0301 👩‍👩‍👧"), (3000, 4000, "<b>後</b>ろ")]),
    "equalsign": srt([(1000, 2000, "a = b -- c -> d"), (3000, 4000, "12 --> 13"), (5000, 6000, "{not a tag} [x]")]),
}
for k, v in odd.items(): save(f"odd_{k}.srt", v)
save("odd_utf16.srt", srt([(1000, 2000, "Füße, Žluťoučký kůň"), (3000, 4000, "Ελληνικά и русский 😀")]), "utf-16")
save("odd_plain.vtt", "WEBVTT - title\nKind: captions\n\nSTYLE\n::cue(b) { color: red }\n\nREGION\nid:bill\nwidth:40%\n\nNOTE a remark\nin two lines\n\nname\n00:01.000 --> 00:02.000 align:start line:0\n<v Bob>Hi <c.red>there</c> <i>you</i> &amp; &lt;x&gt;&nbsp;y <00:01.500>sing\n\n00:00:03.000 --> 00:00:04.000\n- one\n- two\n\nNOTE at the end\n")
save("odd_hours.vtt", "WEBVTT\n\n100:00:00.000 --> 100:00:02.000\nlate\n")
save("odd_crlf.vtt", "WEBVTT\r\n\r\n1\r\n00:00:01.000 --> 00:00:02.000\r\none\r\ntwo\r\n\r\n00:00:03.000 --> 00:00:04.000\r\nx\r\n")
save("odd_order.ass", HEAD.replace("Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text", "Start, End, Style, Text") + "Dialogue: 0:00:01.00,0:00:02.00,Sign,one, with comma\nDialogue: 0:00:03.00,0:00:04.00,Nowhere,two\n")
save("odd_text.ass", HEAD + "".join(f"Dialogue: 0,{cs(1000 + i * 2000)},{cs(2000 + i * 2000)},Default,,0,0,0,,{t}\n" for i, t in enumerate([r"a\Nb\nc\hd", r"{\b700}heavy{\b400}light", r"{comment}text{\i1}", r"{\an7}{\an3}first place counts", r"{\i1\b1}both{\r}none", r"{\fnComic Sans MS\fs30}face", r"\{brace\}", r"{\alpha&H80&}half", r"{\1c&HFF0000&}blue"])))
save("odd_ssa.ssa", "[Script Info]\nScriptType: v4.00\nPlayResY: 480\n\n[V4 Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, TertiaryColour, BackColour, Bold, Italic, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, AlphaLevel, Encoding\nStyle: Default,Arial,20,16777215,65535,65535,-2147483640,0,0,1,3,0,2,30,30,30,0,0\nStyle: Up,Arial,20,65535,65535,65535,-2147483640,-1,0,1,3,0,6,30,30,30,0,0\n\n[Events]\nFormat: Marked, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\nDialogue: Marked=0,0:00:01.00,0:00:02.00,Default,Cher,0000,0000,0000,,Hello, there\nDialogue: Marked=0,0:00:03.00,0:00:04.00,Up,,0000,0000,0000,,above\\Nline\n")
base = "repos/web-platform-tests/wpt/contents/webvtt/parsing/file-parsing/tests/support"
if not os.path.exists(raw + "/wpt"):
    os.makedirs(raw + "/wpt")
    for x in json.loads(subprocess.check_output(["gh", "api", base])):
        if x["name"].endswith(".vtt"): urllib.request.urlretrieve(x["download_url"], raw + "/wpt/" + x["name"])
for x in os.listdir(raw + "/wpt"): save("wpt_" + x, open(raw + "/wpt/" + x, "rb").read())
print(len([x for x in os.listdir(out) if x != "raw"]), "files")
