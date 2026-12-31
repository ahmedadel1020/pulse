#!/usr/bin/env python3
"""Times commands in turn: speed.py RUNS OUT.jsonl NAME=COMMAND ...
Like libs/opus/bench/speed.py, and it watches how much processor time the host takes away from the virtual machine ("steal" in
/proc/stat). A round in which that was more than LIMIT (3 %) of one processor during any command is written down and measured
again, for all commands alike, up to MOST (60) rounds. NEW.wav in a command is the new file, removed before each run. One round of
warm-up is not counted."""
import json, os, statistics, subprocess, sys, time
LIMIT, MOST = float(os.environ.get("LIMIT", 0.03)), int(os.environ.get("MOST", 60))
OUT = "/dev/shm/speed_new.wav"
def stolen(): return int(open("/proc/stat").readline().split()[8]) / os.sysconf("SC_CLK_TCK")
def once(cmd):
    if os.path.exists(OUT): os.remove(OUT)
    z, a = stolen(), time.perf_counter()
    p = subprocess.Popen(["/usr/bin/time", "-o", "/tmp/speed-mb", "-f", "%M", "bash", "-c", "exec " + cmd.replace("NEW.wav", OUT)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _, status, u = os.wait4(p.pid, 0); p.returncode = 0
    s = time.perf_counter() - a; z = stolen() - z
    size = os.path.getsize(OUT) if os.path.exists(OUT) else 0
    if status or ("NEW.wav" in cmd and not size): sys.exit(f"failed: {cmd}")
    if os.path.exists(OUT): os.remove(OUT)
    return dict(seconds=round(s, 4), cpu=round(u.ru_utime + u.ru_stime, 3), mb=round(int(open("/tmp/speed-mb").read().split()[-1]) / 1024, 1), stolen=round(z, 2), bytes=size)
def main():
    runs, book = int(sys.argv[1]), sys.argv[2]; cmds = [a.split("=", 1) for a in sys.argv[3:]]; good = []; n = 0
    with open(book, "a") as f:
        while len(good) < runs and n < MOST:
            time.sleep(1); row = [once(c) for _, c in cmds]; fine = all(r["stolen"] <= LIMIT * r["seconds"] for r in row)
            for (name, c), r in zip(cmds, row): f.write(json.dumps(dict(r, name=name, round=n, counted=fine and n > 0, command=c)) + "\n")
            f.flush()
            if fine and n > 0: good.append(row)
            n += 1
    print(f"{len(good)} rounds counted of {n}")
    if not good: return
    base = statistics.median(r[0]["seconds"] for r in good)
    for i, (name, _) in enumerate(cmds):
        q = [r[i] for r in good]; s = [r["seconds"] for r in q]; m = statistics.median(s)
        print(f"{name:34} {m:7.3f} s ({min(s):.3f} to {max(s):.3f})  cpu {statistics.median(r['cpu'] for r in q):6.2f}  {max(r['mb'] for r in q):6.1f} MB  {m / base:6.2f} times the first")
main()
