"""Times bbsubs against other programs: bench.py BBSUBS BIG_DIR OUT.json KIND [RUNS]     (BIG_DIR from make_big.sh)
KIND: ways (looks for the fastest command of ffmpeg), warm, cold, add. The programs take turns and the one that starts
changes; one round to warm up does not count. Nothing else may run. Before each run the old output is removed, written data
is flushed, and the input is read into memory (warm, add) or all memory for files is emptied (cold, needs sudo)."""
import json, os, statistics, subprocess, sys, time
BB, B, OUT, KIND = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]) + "/", os.path.abspath(sys.argv[3]), sys.argv[4]
RUNS = int(sys.argv[5]) if len(sys.argv) > 5 else 10
FF, o = ["ffmpeg", "-v", "error", "-nostdin", "-y"], B + "out"


def cached(f):
    s = subprocess.run(["fincore", "-b", "-n", "-o", "RES", f], capture_output=True, text=True).stdout.strip()
    return int(s or 0) / os.path.getsize(f)


def prepare(f, cold):
    for x in ("srt", "mp4", "mkv"):
        if os.path.exists(f"{o}.{x}"): os.remove(f"{o}.{x}")
    if cold: subprocess.run("sync; echo 3 | sudo tee /proc/sys/vm/drop_caches > /dev/null", shell=True, check=True)
    else:
        os.sync()
        if cached(f) <= 0.999:
            # Pages of other files that were used often would push this one out again.
            subprocess.run("echo 3 | sudo tee /proc/sys/vm/drop_caches > /dev/null", shell=True, check=True)
            for _ in range(2): subprocess.run(["cat", f], stdout=subprocess.DEVNULL)


def once(cmd, f, cold=False, flush=False):
    prepare(f, cold)
    have = cached(f)
    t = time.perf_counter()
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _, st, ru = os.wait4(p.pid, 0)
    s = time.perf_counter() - t
    if st: raise SystemExit("failed: " + " ".join(cmd))
    r = {"s": s, "cpu": ru.ru_utime + ru.ru_stime, "MB": ru.ru_maxrss / 1024, "cached": have}
    if flush:
        os.sync()
        r["disk"] = time.perf_counter() - t
    return r


def table(name, f, ways, cold=False, flush=False, runs=RUNS):
    names, res = list(ways), {k: [] for k in ways}
    for i in range(runs + 1):
        for k in names[i % len(names):] + names[:i % len(names)]:
            r = once(ways[k], f, cold, flush)
            if i: res[k].append(r)
    out = {}
    for k in names:
        s = sorted(r["s"] for r in res[k])
        out[k] = {"command": " ".join(ways[k]).replace(B, "").replace(BB, "bbsubs"), "median": statistics.median(s), "low": s[0], "high": s[-1], "cpu": statistics.median(r["cpu"] for r in res[k]), "MB": max(r["MB"] for r in res[k]), "least cached": min(r["cached"] for r in res[k]), "runs": s}
        if flush: d = sorted(r["disk"] for r in res[k]); out[k] |= {"disk median": statistics.median(d), "disk low": d[0], "disk high": d[-1]}
        x = out[k]
        print(f"{name} | {k} | {x['median']:.3f} ({x['low']:.3f} to {x['high']:.3f}) s | cpu {x['cpu']:.2f} | {x['MB']:.0f} MB" + (f" | on disk {x['disk median']:.2f}" if flush else "") + f" | cached {x['least cached']:.3f}", flush=True)
    all_ = json.load(open(OUT)) if os.path.exists(OUT) else {}
    all_[name] = out
    json.dump(all_, open(OUT, "w"), indent=1)


def extract(f, copy=True):
    c = ["-map", "0:s:0"] + (["-c", "copy"] if copy else []) + [o + ".srt"]
    d = ["-discard:v", "all", "-discard:a", "all"]
    return {"plain": FF + ["-i", f, "-map", "0:s:0", o + ".srt"], "copy": FF + ["-i", f] + c, "probe 32": FF + ["-probesize", "32", "-analyzeduration", "0", "-i", f] + c, "discard": FF + d + ["-i", f] + c,
            "discard, probe 32": FF + d + ["-probesize", "32", "-i", f] + c, "vn an": FF + ["-vn", "-an", "-probesize", "32", "-i", f] + c, "one thread": FF + ["-threads", "1"] + d + ["-probesize", "32", "-i", f] + c, "nobuffer": FF + ["-fflags", "nobuffer"] + d + ["-probesize", "32", "-i", f] + c}


def add(f, s):
    m = ["-map", "0", "-map", "1", "-c", "copy", "-c:s", "mov_text", o + ".mp4"]
    p = ["-probesize", "32"]
    return {"plain": FF + ["-i", f, "-i", s] + m, "probe 32": FF + p + ["-i", f, "-i", s] + m, "no flush": FF + p + ["-i", f, "-i", s, "-flush_packets", "0"] + m, "interleave 0": FF + p + ["-i", f, "-i", s, "-max_interleave_delta", "0"] + m,
            "discard none, large queue": FF + p + ["-thread_queue_size", "4096", "-i", f, "-i", s] + m, "fragments": FF + p + ["-i", f, "-i", s, "-movflags", "+frag_keyframe+empty_moov"] + m}


if KIND == "ways":
    for x in ("heavy", "light"): table(f"ways, extract, {x}.mkv", f"{B}{x}-subs.mkv", extract(f"{B}{x}-subs.mkv"), runs=3)
    table("ways, extract, heavy.mp4", f"{B}heavy-subs.mp4", {k: v for k, v in extract(f"{B}heavy-subs.mp4", False).items() if k != "copy"}, runs=3)
if KIND == "ways-add": table("ways, add, heavy.mp4", B + "heavy.mp4", add(B + "heavy.mp4", B + "heavy.srt") | {"MP4Box": ["MP4Box", "-quiet", "-add", B + "heavy.srt", "-out", o + ".mp4", B + "heavy.mp4"]}, runs=2)
BEST, BEST4 = ("copy", "discard, probe 32", "vn an"), ("plain", "discard, probe 32", "vn an")
if KIND in ("warm", "cold"):
    for x, e in (("heavy", "mkv"), ("light", "mkv"), ("heavy", "mp4"), ("light", "mp4")):
        f = f"{B}{x}-subs.{e}"
        w = extract(f, e == "mkv")
        ways = {"bbsubs": [BB, "extract", f, "-o", o + ".srt"]} | {"ffmpeg, " + k: w[k] for k in (BEST if e == "mkv" else BEST4)[:3 if KIND == "warm" else 2]}
        if e == "mkv" and KIND == "warm": ways["mkvextract"] = ["mkvextract", f, "tracks", "2:" + o + ".srt"]
        table(f"{KIND}, extract, {x}.{e}", f, ways, KIND == "cold")
if KIND == "add":
    f, s = B + "heavy.mp4", B + "heavy.srt"
    w = add(f, s)
    table("add, heavy.mp4", f, {"bbsubs -o": [BB, "add", f, s, "-o", o + ".mp4"]} | {"ffmpeg, " + k: w[k] for k in (sys.argv[6].split(";") if len(sys.argv) > 6 else ("plain", "probe 32"))}, flush=True)
if KIND == "in-place":
    # The film itself changes, so every run adds one more track to the same copy.
    s, res = B + "heavy.srt", {}
    for name, make in (("headers behind", ["cp", B + "heavy.mp4", o + ".mp4"]), ("headers in front", ["MP4Box", "-quiet", "-inter", "500", "-out", o + ".mp4", B + "heavy.mp4"])):
        subprocess.run(make, check=True)
        os.sync()
        runs = []
        for i in range(RUNS + 1):
            t = time.perf_counter()
            subprocess.run([BB, "add", o + ".mp4", s, "--in-place"], check=True, stderr=subprocess.DEVNULL)
            runs.append(time.perf_counter() - t)
        runs = sorted(runs[1:])
        n = subprocess.run([BB, "list", o + ".mp4"], capture_output=True).stdout.count(b"\n")
        res[name] = {"median": statistics.median(runs), "low": runs[0], "high": runs[-1], "tracks in the end": n}
        print("in place |", name, "|", res[name], flush=True)
        os.remove(o + ".mp4")
    all_ = json.load(open(OUT))
    all_["add in place, heavy.mp4"] = res
    json.dump(all_, open(OUT, "w"), indent=1)
