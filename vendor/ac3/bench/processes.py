"""Starts the real tool on damaged files and measures it: processes.py BBAC3 FUZZ SEEDS_DIR FIRST SECONDS OUT.json
After libs/opus/bench/processes.py. A run is a fault when the exit status is not 0 or 1, when it takes more than 5 s or more than 256 MB,
says nothing, or leaves a file behind after refusing."""
import json, os, subprocess, sys, tempfile, time

exe, fuzz, seeds, out = (os.path.abspath(sys.argv[i]) for i in (1, 2, 3, 6))
first, end = int(sys.argv[4]), time.time() + float(sys.argv[5])
files = done = 0
slowest = largest = 0.0
faults = []


def save():
    json.dump(dict(files=files, accepted=done, slowest_seconds=round(slowest, 3), largest_mb=round(largest, 1), faults=faults), open(out, "w"), indent=1)


with tempfile.TemporaryDirectory(dir="/dev/shm") as t:
    os.chdir(t)
    while time.time() < end:
        i = first + files
        files += 1
        r = subprocess.run([fuzz, seeds, str(i), "1"], capture_output=True, timeout=60)
        if r.returncode:
            faults.append(dict(input=i, why=f"in memory: {r.returncode} {r.stderr[-300:]!r}"))
        if os.path.exists("out"):
            os.remove("out")
        a = time.perf_counter()
        p = subprocess.Popen(["/usr/bin/time", "-q", "-o", "mb", "-f", "%M", exe, "decode", "fuzz-input", "-o", "out"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        text = p.stderr.read()
        _, status, u = os.wait4(p.pid, 0)
        p.returncode = 0
        s, mb = time.perf_counter() - a, int(open("mb").read().split()[-1]) / 1024
        slowest, largest = max(slowest, s), max(largest, mb)
        code = os.waitstatus_to_exitcode(status)
        done += code == 0
        why = [w for w, x in ((f"exit {code}", code not in (0, 1)), (f"{s:.1f} s", s > 5), (f"{mb:.0f} MB", mb > 256), ("a file is left", code == 1 and os.path.exists("out")), ("no message", code == 1 and not text)) if x]
        if why:
            faults.append(dict(input=i, why=why, text=text[-300:].decode("latin1")))
        if files % 100 == 0:
            save()
save()
