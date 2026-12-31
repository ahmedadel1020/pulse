"""Starts the real bbsubs on damaged files: processes.py BBSUBS FUZZ SEEDS_DIR FIRST SECONDS OUT.json"""
import collections, json, os, subprocess, sys, tempfile, time
bb, fuzz, seeds, first, seconds, out = *sys.argv[1:4], int(sys.argv[4]), float(sys.argv[5]), sys.argv[6]
os.chdir(tempfile.mkdtemp(dir="/dev/shm"))
end, n, status, slowest, most, bad = time.time() + seconds, first, collections.Counter(), 0, 0, []
while time.time() < end:
    subprocess.run([fuzz, seeds, str(n), "1"], capture_output=True, timeout=60)
    film = open("fuzz-input", "rb").read(8)
    film = film[:4] == b"\x1a\x45\xdf\xa3" or film[4:8] in (b"ftyp", b"moov", b"mdat", b"free")
    for a in ((["list", "fuzz-input"], ["extract", "fuzz-input", "--all", "-o", "all"], ["add", "fuzz-input", seeds + "/a.srt", "-o", "o.mp4"], ["add", "fuzz-input", seeds + "/a.srt", "--in-place"]) if film else (["convert", "fuzz-input", "-o", "o.vtt"], ["add", seeds + "/base.mp4", "fuzz-input", "-o", "o.mp4"])):
        t = time.time()
        p = subprocess.Popen([bb, *a], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        _, st, ru = os.wait4(p.pid, 0)
        s, code = time.time() - t, os.waitstatus_to_exitcode(st)
        status[code] += 1
        slowest, most = max(slowest, s), max(most, ru.ru_maxrss)
        if code not in (0, 1) or s > 5: bad.append([n, a[0], code, round(s, 2)])
    for x in os.listdir("."): os.remove(x)
    n += 1
json.dump({"inputs": n - first, "status": dict(status), "slowest seconds": round(slowest, 3), "most memory KB": most, "bad": bad}, open(out, "w"), indent=1)
print(n - first, "inputs", dict(status), "slowest", round(slowest, 3), "s, most memory", most, "KB, bad", bad[:5])
