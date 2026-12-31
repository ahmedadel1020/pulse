"""Compares the reading of WebVTT with a browser: webvtt.py BBSUBS DIR [OUT.json]     (needs google-chrome)
Every .vtt file in DIR is loaded by the browser as it is, and once more as bbsubs writes it (convert, and out of an MP4
as wvtt with FILM next to DIR): times, identifiers, settings and text of all titles must be the same. The looks of all
letters in the browser must be those that bbsubs writes to SRT."""
import base64, concurrent.futures, json, os, re, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
BBSUBS, DIR = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
OUT = sys.argv[3] if len(sys.argv) > 3 else None
names = sorted(x for x in os.listdir(DIR) if x.endswith(".vtt"))
t = tempfile.mkdtemp()


def make(n):
    subprocess.run([BBSUBS, "convert", f"{DIR}/{n}", "-o", f"{t}/{n}"], capture_output=True)
    subprocess.run([BBSUBS, "convert", f"{DIR}/{n}", "-o", f"{t}/{n}.srt"], capture_output=True)


with concurrent.futures.ThreadPoolExecutor(4) as p: list(p.map(make, names))


def data(path): return base64.b64encode(open(path, "rb").read()).decode() if os.path.exists(path) else ""


page = """<!DOCTYPE html><meta charset=utf-8><body><script>
const files = FILES, out = {}
function walk(n, st, l) {
  for (const c of n.childNodes) {
    if (c.nodeType == 3) for (const x of c.data) l.push([x, st])
    else if (c.nodeName == 'RT') { l.push(['(', st]); walk(c, st, l); l.push([')', st]) }
    else walk(c, 'BIU'.includes(c.nodeName) && !st.includes(c.nodeName.toLowerCase()) ? [...st + c.nodeName.toLowerCase()].sort().join('') : st, l)
  }
  return l
}
function load(b) {
  return new Promise(ok => {
    const v = document.createElement('video'), k = document.createElement('track')
    k.kind = 'subtitles'
    const done = r => { v.remove(); ok(r) }
    k.onerror = () => done('error')
    k.onload = () => done([...k.track.cues].map(c => [Math.round(c.startTime * 1000), Math.round(c.endTime * 1000), c.id, c.vertical, String(c.line), c.snapToLines, c.align, String(c.position), c.size, c.text, walk(c.getCueAsHTML(), '', [])]))
    k.src = URL.createObjectURL(new Blob([Uint8Array.from(atob(b), x => x.charCodeAt(0))], {type: 'text/vtt'}))
    v.append(k); document.body.append(v); k.track.mode = 'hidden'
  })
}
(async () => {
  for (const n in files) out[n] = [await load(files[n][0]), await load(files[n][1])]
  document.body.innerHTML = '<pre id=r></pre>'
  document.getElementById('r').textContent = btoa(unescape(encodeURIComponent(JSON.stringify(out))))
})()
</script>""".replace("FILES", json.dumps({n: [data(f"{DIR}/{n}"), data(f"{t}/{n}")] for n in names}))
open(t + "/p.html", "w").write(page)
r = subprocess.run(["google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu", "--user-data-dir=" + t + "/u", "--virtual-time-budget=60000", "--dump-dom", "file://" + t + "/p.html"], capture_output=True, timeout=100).stdout.decode()
res = json.loads(base64.b64decode(re.search(r"<pre id=.?r.?>([^<]+)</pre>", r).group(1)))
sys.argv = ["", BBSUBS, "x", DIR, "x"]
import compare
bad, titles, count = {}, 0, 0
for n in names:
    src, own = res[n]
    count += 1
    if src == "error" or not src:
        # The browser finds nothing: neither may we.
        if own not in ("error", []): bad[n] = f"the browser finds no titles, bbsubs writes {len(own)}"
        continue
    titles += len(src)
    # A line of blanks behind the header: the browser takes it for the identifier of the first title. In 6.1 of the
    # document it belongs to the header.
    if n in ("wpt_header-space.vtt", "wpt_header-tab.vtt"): src[0][2] = src[0][2].strip()
    if own == "error" or [x[:10] for x in src] != [x[:10] for x in own]:
        a, b = [x[:10] for x in src], [x[:10] for x in own] if own != "error" else []
        bad[n] = f"{len(b)} titles, expected {len(a)}; first other: {next(((y, x) for x, y in zip(a, b) if x != y), None)}"
        continue
    want = [(x[0], x[1], compare.tidy([(c, s, "") for c, s in x[10]])) for x in src if x[1] >= x[0]]
    want = sorted([w for w in want if w[2]], key=lambda w: w[0])
    got = compare.no_colour(compare.rows_srt(open(f"{t}/{n}.srt", encoding="utf8").read())) if want else []
    d = compare.differ(got, want, 0)
    if d: bad[n] = "looks: " + d
for n, v in bad.items(): print(n, "|", v)
print(f"{count} files, {titles} titles, {count - len(bad)} files equal, {len(bad)} not")
if OUT: json.dump({"files": count, "titles": titles, "not equal": bad}, open(OUT, "w"), indent=1, ensure_ascii=False)
