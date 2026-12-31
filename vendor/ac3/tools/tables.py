"""Pull the tables out of the text of ETSI TS 102 366 V1.4.1 (made with pdftotext -layout) into one JSON file."""
import re, json, sys
L = open(sys.argv[1]).read().split("\n")
def find(pat, start=0):
    for i in range(start, len(L)):
        if re.search(pat, L[i]): return i
    raise SystemExit("not found " + pat)
body = find(r"^\s*6\.2\.3\s+Bit allocation tables\s*$")
hx = lambda s: int(s.replace("×", "x"), 16)
T = {}
# hearing threshold: two halves on a line, four numbers each
a = find(r"Table 6\.15", body); b = find(r"Table 6\.16", a)
h = [[0] * 50 for _ in range(3)]
for l in L[a:b]:
    w = l.split()
    if len(w) in (4, 8) and re.match(r"^\d+$", w[0]) and "×" in w[1]:
        for k in range(0, len(w), 4):
            for s in range(3): h[s][int(w[k])] = hx(w[k + 1 + s])
T["hth"] = h
a = find(r"Table 6\.14", body); b = find(r"Table 6\.15", a)
la = []
for l in L[a:b]:
    la += [hx(x) for x in re.findall(r"0×[0-9a-f]{4}", l)]
T["latab"] = la[:256]
def addr(title, stop, n):
    a = find(title, body); b = find(stop, a + 1); t = [None] * n
    for l in L[a:b]:
        w = l.split()
        if len(w) in (2, 4) and all(re.match(r"^\d+$", x) for x in w):
            for k in range(0, len(w), 2): t[int(w[k])] = int(w[k + 1])
    assert None not in t, (title, t)
    return t
T["baptab"] = addr(r"Table 6\.16", r"Table 6\.17", 64)
T["hebaptab"] = addr(r"Table E\.2\.1:", r"Table E\.2\.2:", 64)
# window
a = find(r"Table 6\.33: Transform window", body); b = find(r"Channel gain range code", a)
w = []
for l in L[a:b]: w += [float(x.replace(",", ".")) for x in re.findall(r"\d,\d{5}", l)]
assert len(w) == 256; T["window"] = w
# large mantissa remapping
a = find(r"Table E\.2\.6:", body); b = find(r"Transform equations", a)
rm = {}
hb = None
for l in L[a:b]:
    x = re.findall(r"0x[0-9a-f]{4}|N/A", l)
    if len(x) != 6: continue
    m = re.match(r"^\s*(\d+)\s+x", l)
    if m: hb = int(m.group(1))
    neg = "<" in l
    rm.setdefault(hb, {})["neg" if neg else "pos"] = [0 if y == "N/A" else int(y, 16) for y in x]
T["remap"] = {str(k): v for k, v in rm.items()}
# frame sizes: words for 32, 44.1 and 48 kHz
a = find(r"Table 4\.13: Frame size code table", 2000); fs = [None] * 38
for l in L[a:a + 80]:
    m = re.match(r"^\s*([01]{6}) \((\d+)\)\s+(\d+)\s+([\d ]+)$", l)
    if not m: continue
    r = re.split(r"\s{3,}", m.group(4).strip())
    r = [int(x.replace(" ", "")) for x in r]
    if fs[int(m.group(1), 2)] is None: fs[int(m.group(1), 2)] = [int(m.group(3))] + r
T["frames"] = fs
# vector tables
sizes = [4, 8, 16, 32, 128, 256, 512]
a = find(r"^\s*E\.3\s+AHT vector quantization tables\s*$", body); b = find(r"^\s*Annex F", a)
vq = []; rows = []
for l in L[a:b]:
    if re.search(r"Table E\.3\.\d", l): vq.append([]); continue
    m = re.match(r"^\s*(\d+)((?:\s+0x[0-9a-fA-F]{4}){6})\s*$", l)
    if m: vq[-1].append((int(m.group(1)), [int(x, 16) for x in m.group(2).split()]))
T["vq"] = vq_out = []
print([len(v) for v in vq], file=sys.stderr)
for v in vq:
    assert [i for i, _ in v] == list(range(len(v))), "order"
    vq_out.append([[x - 65536 if x > 32767 else x for x in r] for _, r in v])
# exponent strategies of a frame
a = find(r"Table E\.1\.9: Frame exponent", body); st = {}
for l in L[a:a + 90]:
    m = re.match(r"^\s*(\d+)((?:\s+(?:D15|D25|D45|R)){6})\s*$", l)
    if m: st[int(m.group(1))] = [{"R": 0, "D15": 1, "D25": 2, "D45": 3}[x] for x in m.group(2).split()]
T["strategy"] = [st[i] for i in range(32)]
json.dump(T, open(sys.argv[2], "w"))
print(len(la), fs[0], fs[37], fs[:4], T["remap"]["8"], T["hth"][0][:3], file=sys.stderr)
