#!/usr/bin/env python3
"""The same file for 1 to 4 threads: threads.py BBAC3 WORK STREAM ... > threads.json"""
import hashlib, json, os, subprocess, sys
BB, W = sys.argv[1:3]; os.makedirs(W, exist_ok=True); out = []; o = W + "/t.wav"
for f in sys.argv[3:]:
    for more in ([], ["--channels", "2"], ["--channels", "1", "--drc", "heavy", "--format", "s24"], ["--format", "f32", "--drc", "off"]):
        sums = []
        for n in (1, 2, 3, 4):
            r = subprocess.run([BB, "decode", f, "-o", o, "--threads", str(n)] + more, capture_output=True, text=True); assert r.returncode == 0, r.stderr
            h = hashlib.sha256()
            with open(o, "rb") as x:
                while b := x.read(1 << 20): h.update(b)
            sums.append(h.hexdigest()[:16])
        out.append({"file": os.path.basename(f), "options": " ".join(more), "equal": len(set(sums)) == 1, "sha256": sums[0]}); j = json.loads(r.stdout)
    out[-1].update(tools=j["tools"], frames=j["frames"], bad=j["bad_frames"], junk=j["junk_bytes"])
os.remove(o)
print(json.dumps({"cases": len(out), "equal": sum(x["equal"] for x in out), "each": out}, indent=0))
