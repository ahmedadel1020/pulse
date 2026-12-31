"""Prints the tables of docs/loudness.md from the raw results: report.py RESULTS_DIR"""
import json, statistics as st, sys

R = sys.argv[1]
CLIPS = ["speech", "music", "peaks", "sparse", "film"]


def load(n):
    return json.load(open(f"{R}/{n}"))


def table(runs, job, clips=CLIPS, keep=lambda n: True, title=None):
    runs = [dict(r, name=r["name"].replace(", measuring only", "")) for r in runs if r["job"] == job and keep(r["name"])]
    names = list(dict.fromkeys(r["name"] for r in runs))
    med = lambda c, n: st.median([r["wall"] for r in runs if r["clip"] == c and r["name"] == n] or [float("nan")])
    count = max(r["run"] for r in runs)
    print(f"\n### {title or job}: seconds, median (lowest to highest) of {count} runs\n")
    print("| clip | " + " | ".join(names) + " |" + "\n|" + "---|" * (len(names) + 1))
    for c in clips:
        cells = []
        for n in names:
            w = [r["wall"] for r in runs if r["clip"] == c and r["name"] == n]
            cells.append(f"{st.median(w):.2f} ({min(w):.2f} to {max(w):.2f})" if w else "")
        print(f"| {c} | " + " | ".join(cells) + " |")
    others = [n for n in names if not n.startswith("bbloud")]
    ours = "bbloud"
    print("\n| times faster | " + " | ".join(others) + " | quickest |" + "\n|" + "---|" * (len(others) + 2))
    col = {n: [] for n in others + ["best"]}
    for c in clips:
        v = {n: med(c, n) / med(c, ours) for n in others}
        good = [x for x in v.values() if x == x]
        for n in others:
            if v[n] == v[n]:
                col[n].append(v[n])
        col["best"].append(min(good))
        print(f"| {c} | " + " | ".join(f"{v[n]:.2f}" if v[n] == v[n] else "" for n in others) + f" | {min(good):.2f} |")
    print("| median | " + " | ".join(f"{st.median(col[n]):.2f}" for n in others + ["best"]) + " |")
    print("| lowest | " + " | ".join(f"{min(col[n]):.2f}" for n in others + ["best"]) + " |")
    cpu = {n: sum(st.median([r["cpu"] for r in runs if r["clip"] == c and r["name"] == n] or [0]) for c in clips) for n in names}
    print("\nprocessor seconds, all clips together: " + ", ".join(f"{n} {v:.1f}" for n, v in cpu.items()))


a = load("speed.json")
for j in ("measure", "level", "one"):
    table(a["runs"], j)
print("\nffmpeg's limiter as tuned:")
for k, v in a["notes"].items():
    print(f"- {k}: `{v['filter']}` gives {v['loudness']} LUFS, {v['true_peak']} dBTP")
b = load("speed-short.json")
table(b["runs"], "loudnorm")
two = ["speech", "music"]
table(b["runs"], "aac", two, lambda n: n in ("bbloud", "ffmpeg"), "AAC to AAC, whole job")
table(b["runs"], "aac", two, lambda n: n.endswith("measuring only"), "AAC, decoding and measuring only")
for c in two:
    print(f"decoding alone, {c}: {st.median([r['wall'] for r in b['runs'] if r['clip'] == c and r['name'] == 'decoding only']):.2f} s")
table(load("speed-one-level.json")["runs"], "onelevel")

print("\n### Measuring, against ffmpeg and against the plain calculation\n")
print("| clip | I | range | true peak | minus ffmpeg: I | range | true peak | minus plain: I | ffmpeg minus plain: I |\n|" + "---|" * 9)
rows = load("compare.json")
for r in rows:
    if r["job"] == "measure":
        x, d = r["bbloud"], r["difference"]
        print(f"| {r['clip']} {r['note']} | {x['integrated']} | {x['range']} | {x['true_peak']} | {d['integrated']:+.3f} | {d['range']:+.2f} | {d['true_peak']:+.3f} | {x['integrated'] - r['exact']:+.3f} | {r['ffmpeg']['integrated'] - r['exact']:+.3f} |")
print("\n### Levelling, result measured by ffmpeg\n\n| clip | target | method | gain dB | most taken by the limiter dB | loudness off LU | true peak over the limit dB |\n|" + "---|" * 7)
for r in rows:
    if r["job"] == "level":
        x = r["bbloud"]
        print(f"| {r['clip']} | {r['target']} | {x['method']} | {x['gain_db']} | {x['limiter_max_db']} | {r['loudness_off']:+.3f} | {r['peak_over']:+.3f} |")
q = load("quality.json")
ways = list(dict.fromkeys(r["way"] for r in q))
print("\n### Limiters\n\n| sine | " + " | ".join(ways) + " |\n|" + "---|" * (len(ways) + 1))
for hz in dict.fromkeys(r["hz"] for r in q if r["test"] == "sine"):
    print(f"| {hz} Hz | " + " | ".join(next(f"{r['distortion_db']} dB, {r['below_limit_db'] + 0.0:.2f} dB below" for r in q if r.get("hz") == hz and r["way"] == w) for w in ways) + " |")
print("\n| clip, target | " + " | ".join(ways) + " |\n|" + "---|" * (len(ways) + 1))
for c in dict.fromkeys(r["clip"] for r in q if r["test"] == "clip"):
    v = [next(r for r in q if r.get("clip") == c and r["way"] == w) for w in ways]
    print(f"| {c}, {v[0]['target']} | " + " | ".join(f"{r['loudness']} LUFS, {r['true_peak']} dBTP" for r in v) + " |")
