"""Times moving the media data of large files: bbmp4 against an earlier version, ffmpeg and cp.

Usage: bench_copy.py NEW OLD WORK_DIR OUT_DIR OUT.json [--flush] [--shared] [--runs N] [JOB...]
WORK_DIR has the files of bench.py (big.mp4, fragments.mp4, part0.mp4 to part9.mp4), and long.mp4 and small.mp4,
which are made here. The new files go to OUT_DIR. Every command runs once to warm up and then N times (10), in turns with its
rivals, and the one that starts changes. Before each run the old output is removed, written data is flushed and
the input is read, so that it is in the page cache; "cached" is the smallest part of it that was there. With
--flush the time counts until the new file is on the disk. --shared is for file systems that share blocks: the
rivals are the earlier version, one ffmpeg command and `cp --reflink=always`. Memory is the largest use of a single run.
"""
import ctypes
import json
import mmap
import os
import statistics
import subprocess
import sys
import time

FF = ["ffmpeg", "-nostdin", "-v", "error", "-y"]


def cached(paths):
    libc, here, total = ctypes.CDLL(None, use_errno=True), 0, 0
    for path in paths:
        size = os.path.getsize(path)
        pages = (size + mmap.PAGESIZE - 1) // mmap.PAGESIZE
        with open(path, "rb") as f, mmap.mmap(f.fileno(), size, flags=mmap.MAP_PRIVATE, prot=mmap.PROT_READ | mmap.PROT_WRITE) as m:
            found = (ctypes.c_ubyte * pages)()
            start = ctypes.c_char.from_buffer(m)
            if libc.mincore(ctypes.byref(start), ctypes.c_size_t(size), found):
                raise OSError(ctypes.get_errno(), "mincore")
            del start
        here += sum(bytes(found)[i] & 1 for i in range(0, pages, 16))
        total += len(range(0, pages, 16))
    return here / total


def warm(paths):
    buffer = bytearray(1 << 22)
    for _ in range(3):
        if cached(paths) == 1:
            return 1
        for path in paths:
            with open(path, "rb", buffering=0) as f:
                while f.readinto(buffer):
                    pass
    return cached(paths)


def timed(args, new, flush):
    start = time.perf_counter()
    p = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _, status, u = os.wait4(p.pid, 0)
    p.returncode = os.waitstatus_to_exitcode(status)
    if flush and new:
        fd = os.open(new, os.O_RDONLY)
        os.fsync(fd)
        os.close(fd)
    wall = time.perf_counter() - start
    if p.returncode:
        raise SystemExit(f"failed: {args}")
    return wall, u.ru_utime + u.ru_stime, u.ru_maxrss * 1024


def main():
    args = sys.argv[1:]
    flush = "--flush" in args
    runs = int(args[args.index("--runs") + 1]) if "--runs" in args else 10
    if "--runs" in args:
        del args[args.index("--runs"):args.index("--runs") + 2]
    shared = "--shared" in args
    args = [a for a in args if a not in ("--flush", "--shared")]
    tool, old, work, target, out, want = *args[:5], args[5:]
    w, o = lambda x: os.path.join(work, x), os.path.join(target, "new.mp4")
    parts = [w(f"part{i}.mp4") for i in range(10)]
    big, pieces, small, long = w("big.mp4"), w("fragments.mp4"), w("small.mp4"), w("long.mp4")
    if not os.path.exists(small):
        subprocess.run([*FF, "-i", big, "-t", "0.1", "-c", "copy", small], check=True)
    if not os.path.exists(long):
        subprocess.run([*FF, "-f", "lavfi", "-i", "testsrc2=s=64x64:r=25", "-f", "lavfi", "-i", "sine=r=48000", "-t", "3600", "-c:v", "libx264", "-preset", "ultrafast",
                        "-bf", "2", "-c:a", "aac", "-b:a", "32k", long], check=True)
    with open(w("parts.txt"), "w") as f:
        f.writelines(f"file '{os.path.abspath(p)}'\n" for p in parts)
    both = lambda *a: {"new": [tool, *a], "old": [old, *a]}
    copy = lambda *a: [*FF, *a, "-c", "copy"]
    block = ["-blocksize", "1048576"]
    room = ["-moov_size", "1000000"]
    jobs = {
        "cut 220 s": ({**both("cut", big, "--from", "10", "--to", "230", "-o", o), "ffmpeg": [*copy("-ss", "10", "-to", "230", "-i", big), o],
                       "ffmpeg, large writes": [*copy("-ss", "10", "-to", "230", "-i", big), *block, o], "cp": ["cp", "--reflink=never", big, o]}, [big]),
        "join ten files": ({**both("join", *parts, "-o", o), "ffmpeg": [*copy("-f", "concat", "-safe", "0", "-i", w("parts.txt")), o],
                            "ffmpeg, large writes": [*copy("-f", "concat", "-safe", "0", "-i", w("parts.txt")), *block, o], "cp": ["cp", "--reflink=never", big, o]}, parts),
        "pack": ({**both("pack", big, "-o", o), "ffmpeg, faststart": [*copy("-i", big), "-movflags", "+faststart", o],
                  "ffmpeg, room reserved": [*copy("-i", big), *room, o], "ffmpeg, room, large writes": [*copy("-i", big), *room, *block, o], "cp": ["cp", "--reflink=never", big, o]}, [big]),
        "pack fragments": ({**both("pack", pieces, "-o", o), "ffmpeg, room reserved": [*copy("-i", pieces), *room, o]}, [pieces]),
        "cut 10 s": ({**both("cut", big, "--from", "100", "--to", "110", "-o", o), "ffmpeg": [*copy("-ss", "100", "-to", "110", "-i", big), o]}, [big]),
        "sound": (both("audio", big, "-o", o), [big]),
        "list": (both("probe", long, "--packets"), [long]),
        "1 MB cut": (both("cut", small, "--from", "0", "--to", "9", "-o", o), [small]),
        "1 MB pack": (both("pack", small, "-o", o), [small]),
        "1 MB join": (both("join", small, small, "-o", o), [small]),
    }
    rows = []
    for name in want or jobs:
        rivals, inputs = jobs[name]
        if shared:
            best = [k for k in rivals if k.startswith("ffmpeg") and "faststart" not in k][0]
            rivals = {k: rivals[k] for k in ("new", "old", best)} | {"cp, shared blocks": ["cp", "--reflink=always", big, o]}
        got, share = {k: [] for k in rivals}, 1
        # Tiny jobs are over in milliseconds: more runs, and no flushing of the whole system between them.
        tiny = name.startswith("1 MB") or name in ("list", "sound")
        count = runs * 10 if tiny else runs
        for turn in range(count + 1):
            order = list(rivals)
            for k in order[turn % len(order):] + order[:turn % len(order)]:
                if os.path.exists(o):
                    os.remove(o)
                if not tiny:
                    os.sync()
                here = warm(inputs) if not tiny or turn == 0 else 1
                t = timed(rivals[k], None if name == "list" else o, flush)
                if turn:
                    share = min(share, here)
                    got[k].append(t)
        row = {"job": name, "to": subprocess.run(["findmnt", "-n", "-o", "FSTYPE", "-T", target], capture_output=True, text=True).stdout.strip(), "flushed": flush, "runs": count,
               "cached": round(share, 4), "commands": {k: " ".join(v) for k, v in rivals.items()}, "wall_s": {k: [round(x[0], 4) for x in v] for k, v in got.items()},
               "cpu_s": {k: [round(x[1], 4) for x in v] for k, v in got.items()}, "most_bytes": {k: max(x[2] for x in v) for k, v in got.items()}}
        rows.append(row)
        print(f"{name}, to {row['to']}{', flushed' if flush else ''}, cached {row['cached']}")
        base = statistics.median(row["wall_s"]["new"])
        for k in rivals:
            v = row["wall_s"][k]
            print(f"    {k:28} {statistics.median(v):8.4f} s ({min(v):.4f} to {max(v):.4f})  processor {statistics.median(row['cpu_s'][k]):.3f} s  {row['most_bytes'][k] / 1e6:6.1f} MB  {statistics.median(v) / base:5.2f} x", flush=True)
        json.dump({"nproc": os.cpu_count(), "rows": rows}, open(out, "w"), indent=1)
        if os.path.exists(o):
            os.remove(o)


main()
