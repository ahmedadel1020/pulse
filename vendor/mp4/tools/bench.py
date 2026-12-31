"""Times bbmp4 against ffprobe and ffmpeg.

Usage: bench.py BBMP4 WORK_DIR OUT.json [EARLIER_BBMP4]
Makes a file with over 100,000 packets, one of 2 GB, the same in fragments and in ten parts in WORK_DIR,
unless they are there. Every command runs once to warm up and then ten times, in turns with its rival,
and the one that starts changes. Before each run, outside the measured time, the output file is
removed, written data is flushed and the input is read into memory. The rows
named "flushed" count the time until the new file is on the disk. "cached" is the smallest part of the
input that was in memory before a measured run. An earlier bbmp4 takes part in what it can do.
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
    row = {"name": name, "cached": round(share, 4), "commands": {k: " ".join(v) for k, v in rivals.items()},
           "wall_s": {k: [round(x[0], 4) for x in v] for k, v in runs.items()},
           "cpu_s": {k: [round(x[1], 4) for x in v] for k, v in runs.items()}}
    row["median_wall_s"] = {k: round(statistics.median(v), 4) for k, v in row["wall_s"].items()}
    ours = row["median_wall_s"]["bbmp4"]
    row["ratio"] = {k: round(ours / v, 3) for k, v in row["median_wall_s"].items() if k != "bbmp4"}
    row["range_wall_s"] = {k: [min(v), max(v)] for k, v in row["wall_s"].items()}
    print(name, row["median_wall_s"], "ratio", row["ratio"], "cached", row["cached"], flush=True)
    return row


def main():
    tool, work, out = sys.argv[1:4]
    os.makedirs(work, exist_ok=True)
    long, big = work + "/long.mp4", work + "/big.mp4"
    make(long, "-f", "lavfi", "-i", "testsrc2=s=64x64:r=25", "-f", "lavfi", "-i", "sine=r=48000", "-t", "3600",
         "-c:v", "libx264", "-preset", "ultrafast", "-bf", "2", "-c:a", "aac", "-b:a", "32k")
    make(big, "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=25,noise=alls=40:allf=t", "-f", "lavfi", "-i", "sine=r=48000", "-t", "240",
         "-c:v", "libx264", "-preset", "ultrafast", "-b:v", "72M", "-minrate", "72M", "-maxrate", "72M", "-bufsize", "72M", "-g", "50", "-c:a", "aac", "-b:a", "128k")
    pieces = work + "/fragments.mp4"
    make(pieces, "-i", big, "-c", "copy", "-movflags", "+frag_keyframe+empty_moov+default_base_moof")
    if not os.path.exists(work + "/part0.mp4"):
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", big, "-c", "copy", "-f", "segment", "-segment_time", "24",
                        "-reset_timestamps", "1", work + "/part%d.mp4"], check=True)
    parts = [work + "/part%d.mp4" % i for i in range(10)]
    with open(work + "/parts.txt", "w") as f:
        f.writelines("file '%s'\n" % os.path.abspath(p) for p in parts)
    fields = "packet=stream_index,pts,dts,duration,size,pos,flags"
    count = subprocess.run([tool, "probe", long, "--packets"], capture_output=True, text=True).stdout.count('"dts"')
    info = {"packets": count, "big_bytes": os.path.getsize(big), "parts_bytes": sum(map(os.path.getsize, parts)), "nproc": os.cpu_count(),
            "ffmpeg": subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True).stdout.splitlines()[0]}
    print(info, flush=True)
    new, sound = work + "/new.mp4", work + "/new.m4a"
    # An earlier version gets the same arguments.
    earlier = lambda args: {"bbmp4": args, "bbmp4 before": [sys.argv[4], *args[1:]]} if len(sys.argv) > 4 else {"bbmp4": args}
    rows = [
        race("list packets", {
            **earlier([tool, "probe", long, "--packets"]),
            "ffprobe, same fields": ["ffprobe", "-v", "error", "-show_entries", fields, "-of", "compact", long],
            "ffprobe, all fields": ["ffprobe", "-v", "error", "-show_packets", "-of", "compact", long]}, [long]),
        race("cut 10 s to 230 s", {
            **earlier([tool, "cut", big, "--from", "10", "--to", "230", "-o", new]),
            "ffmpeg": ["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", "10", "-to", "230", "-i", big, "-c", "copy", new]}, [big], new),
        race("cut 100 s to 110 s", {
            **earlier([tool, "cut", big, "--from", "100", "--to", "110", "-o", new]),
            "ffmpeg": ["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", "100", "-to", "110", "-i", big, "-c", "copy", new]}, [big], new),
        race("sound", {
            **earlier([tool, "audio", big, "-o", sound]),
            "ffmpeg": ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", big, "-vn", "-c", "copy", sound]}, [big], sound),
    ]
    join = {"bbmp4": [tool, "join", *parts, "-o", new],
            "ffmpeg": ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", work + "/parts.txt", "-c", "copy", new]}
    pack = {k: (x, {"bbmp4": [tool, "pack", x, "-o", new],
                "ffmpeg": ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", x, "-c", "copy", "-movflags", "+faststart", new]})
            for k, x in [("headers at the end", big), ("fragments", pieces)]}
    for flush in (False, True):
        end = ", flushed" if flush else ""
        rows.append(race("join ten files to 2 GB" + end, join, parts, new, flush))
        for k, (x, rivals) in pack.items():
            rows.append(race("pack 2 GB, " + k + end, rivals, [x], new, flush))
    json.dump({"info": info, "rows": rows}, open(out, "w"), indent=1)


main()
