"""Times bbmkv against ffmpeg and ffprobe.

Usage: bench.py BBMKV WORK_DIR OUT.json [MEMORY_DIR] [--before EARLIER_BBMKV] [--copying]
An earlier version takes part in the race. With --copying only the two large files are timed.
Makes three files in WORK_DIR unless they are there: "big", 2 GB with 72 Mb/s, "film", 2 GB with the length of
a film, and "long", an hour of tiny packets. Every command runs once to warm up and then ten times, in turns
with its rivals, and the one that starts changes. Before each run, outside the measured time, the output
file is removed, written data is flushed and the input is read into memory. The rows named "flushed" count
the time until the new file is on the disk, those named "to memory" write into MEMORY_DIR, a file system in
memory. "cached" is the smallest part of the input that was in memory before a measured run.
"""
import ctypes
import json
import mmap
import os
import resource
import statistics
import subprocess
import sys
import time


def make(path, *args):
    if not os.path.exists(path):
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *args, path], check=True)


def cached(paths):
    """How much of the files is in the page cache, from 0 to 1."""
    libc = ctypes.CDLL(None, use_errno=True)
    here = total = 0
    for path in paths:
        size = os.path.getsize(path)
        pages = (size + mmap.PAGESIZE - 1) // mmap.PAGESIZE
        with open(path, "rb") as f, mmap.mmap(f.fileno(), size, flags=mmap.MAP_PRIVATE, prot=mmap.PROT_READ | mmap.PROT_WRITE) as m:
            found = (ctypes.c_ubyte * pages)()
            start = ctypes.c_char.from_buffer(m)
            if libc.mincore(ctypes.byref(start), ctypes.c_size_t(size), found):
                raise OSError(ctypes.get_errno(), "mincore")
            del start
        here += sum(x & 1 for x in found)
        total += pages
    return here / total


def warm(paths):
    """Reads the files until they are in the page cache, as far as that is possible."""
    for _ in range(4):
        share = cached(paths)
        if share == 1:
            break
        for path in paths:
            with open(path, "rb") as f:
                while f.read(1 << 24):
                    pass
    return cached(paths)


def timed(args, new, flush):
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    start = time.perf_counter()
    subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    if flush:
        fd = os.open(new, os.O_RDONLY)
        os.fsync(fd)
        os.close(fd)
    wall = time.perf_counter() - start
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    return wall, after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime


def race(name, rivals, inputs, new=None, flush=False):
    runs, share = {k: [] for k in rivals}, 1
    for turn in range(11):
        order = list(rivals)
        for k in order[turn % len(order):] + order[:turn % len(order)]:
            args = rivals[k]
            if new and os.path.exists(new):
                os.remove(new)
            os.sync()
            here = warm(inputs)
            if turn:
                share = min(share, here)
            t = timed(args, new, flush)
            if turn:
                runs[k].append(t)
    if new and os.path.exists(new):
        os.remove(new)
    row = {"name": name, "cached": round(share, 4), "commands": {k: " ".join(v) for k, v in rivals.items()},
           "wall_s": {k: [round(x[0], 4) for x in v] for k, v in runs.items()},
           "cpu_s": {k: [round(x[1], 4) for x in v] for k, v in runs.items()}}
    row["median_wall_s"] = {k: round(statistics.median(v), 4) for k, v in row["wall_s"].items()}
    row["median_cpu_s"] = {k: round(statistics.median(v), 4) for k, v in row["cpu_s"].items()}
    ours = row["median_wall_s"]["bbmkv"]
    row["ratio"] = {k: round(ours / v, 3) for k, v in row["median_wall_s"].items() if k != "bbmkv"}
    row["range_wall_s"] = {k: [min(v), max(v)] for k, v in row["wall_s"].items()}
    print(name, "| wall", row["median_wall_s"], "| range", row["range_wall_s"], "| cpu", row["median_cpu_s"], "| ratio", row["ratio"], "| cached", row["cached"], flush=True)
    return row


def main():
    args = sys.argv[1:]
    copying = "--copying" in args
    before = args[args.index("--before") + 1] if "--before" in args else None
    if before:
        del args[args.index("--before"):args.index("--before") + 2]
    args = [a for a in args if a != "--copying"]
    tool, work, out = args[:3]
    memory = args[3] if len(args) > 3 else None
    os.makedirs(work, exist_ok=True)
    big, film, long = work + "/big.mkv", work + "/film.mkv", work + "/long.mkv"
    x264 = ["-c:v", "libx264", "-preset", "ultrafast"]
    make(big, "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=25,noise=alls=40:allf=t", "-f", "lavfi", "-i", "sine=r=48000", "-t", "240",
         *x264, "-b:v", "72M", "-minrate", "72M", "-maxrate", "72M", "-bufsize", "72M", "-g", "50", "-c:a", "aac", "-b:a", "128k")
    # The picture is noise at 2.3 Mb/s, so that two hours are 2 GB.
    make(film, "-f", "lavfi", "-i", "testsrc2=s=320x180:r=24000/1001,noise=alls=60:allf=t", "-f", "lavfi", "-i", "sine=r=48000", "-t", "7200",
         *x264, "-bf", "2", "-b:v", "2300k", "-minrate", "2300k", "-maxrate", "2300k", "-bufsize", "2300k", "-g", "48", "-c:a", "aac", "-b:a", "128k")
    make(long, "-f", "lavfi", "-i", "testsrc2=s=64x64:r=25", "-f", "lavfi", "-i", "sine=r=48000", "-t", "3600", *x264, "-bf", "2", "-c:a", "aac", "-b:a", "32k")
    info = {"nproc": os.cpu_count(), "ffmpeg": subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True).stdout.splitlines()[0], "files": {}}
    for path in (big, film, long):
        text = subprocess.run([tool, "probe", path, "--packets"], capture_output=True, text=True).stdout
        info["files"][os.path.basename(path)] = {"bytes": os.path.getsize(path), "packets": text.count('"dts"')}
    print(info, flush=True)

    def copy(path, new):
        ff = ["ffmpeg", "-nostdin", "-v", "error", "-y"]
        return {"bbmkv": [tool, "mp4", path, "-o", new], **({"bbmkv before": [before, "mp4", path, "-o", new]} if before else {}),
                "ffmpeg": [*ff, "-i", path, "-c", "copy", new],
                "ffmpeg, small probe": [*ff, "-probesize", "32", "-i", path, "-c", "copy", new],
                "ffmpeg, large blocks": [*ff, "-blocksize", "1048576", "-i", path, "-c", "copy", new],
                "ffmpeg +faststart": [*ff, "-i", path, "-c", "copy", "-movflags", "+faststart", new],
                "cp": ["cp", path, new]}

    fields = "packet=stream_index,pts,dts,duration,size,pos,flags"
    new = work + "/new.mp4"
    rows = []
    for flush in (False, True):
        end = ", flushed" if flush else ""
        for path in (big, film) if copying else (big, film, long):
            rows.append(race(os.path.basename(path)[:-4] + " to MP4" + end, copy(path, new), [path], new, flush))
    if memory:
        for path in (big, film):
            new = memory + "/new.mp4"
            rows.append(race(os.path.basename(path)[:-4] + " to MP4, to memory", copy(path, new), [path], new))
    if copying:
        json.dump({"info": info, "rows": rows}, open(out, "w"), indent=1)
        return
    rows.append(race("list packets of long", {
        "bbmkv": [tool, "probe", long, "--packets"],
        "ffprobe, same fields": ["ffprobe", "-v", "error", "-show_entries", fields, "-of", "compact", long],
        "ffprobe, all fields": ["ffprobe", "-v", "error", "-show_packets", "-of", "compact", long]}, [long]))
    json.dump({"info": info, "rows": rows}, open(out, "w"), indent=1)


main()
