"""Times ways of copying in turns, with copy_ways.c.

Usage: copy_ways.py COPY_WAYS IN OUT RUNS "STRIPE_KB WAY THREADS PIECE_KB SPACE"...
For example "32768 0 1 4096 0" is the old way of bbmp4, and "32768 15 4 128 2" the new one.
"""
import os
import re
import statistics
import subprocess
import sys


def main():
    exe, source, out, runs, ways = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5:]
    with open(source, "rb") as f:
        while f.read(1 << 24):
            pass
    got = {w: [] for w in ways}
    for turn in range(runs):
        k = turn % len(ways)
        for w in ways[k:] + ways[:k]:
            stripe, way, threads, piece, space = w.split()
            if os.path.exists(out):
                os.remove(out)
            os.sync()
            r = subprocess.run([exe, way, threads, piece, source, out, space], env={**os.environ, "SLAB": stripe}, capture_output=True, text=True, check=True).stdout
            got[w].append(tuple(map(float, re.findall(r"(?:wall|sys) ([\d.]+)", r))))
    os.remove(out)
    print("stripe way threads piece space   wall, median (range)   processor in the kernel")
    for w, v in got.items():
        x = sorted(a[0] for a in v)
        print(f"{w:24} {statistics.median(x):.2f} ({x[0]:.2f}-{x[-1]:.2f})  {statistics.median(a[1] for a in v):.2f}")


main()
