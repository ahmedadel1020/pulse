#!/usr/bin/env python3
"""Makes streams that try to waste time or memory: python3 -I make_hostile.py DIRECTORY SEED.h265

SEED is any small valid stream with start codes. A decoder should end with a message (or the seed's pictures) quickly and with little memory.
"""
import os
import random
import re
import sys

out, seed = sys.argv[1], open(sys.argv[2], "rb").read()
os.makedirs(out, exist_ok=True)
marks = [m.start() for m in re.finditer(b"\0\0\1", seed)] + [len(seed)]
units = [seed[a:e] for a, e in zip(marks, marks[1:])]
kind = lambda u: u[3] >> 1 & 63
sets = [u for u in units if 32 <= kind(u) <= 34]
slices = [u for u in units if kind(u) < 32]
rnd = random.Random(1)


def write(name, data):
    with open(os.path.join(out, name + ".h265"), "wb") as f:
        f.write(data)


write("zeros", b"\0\0\1" + sets[0][3:] + bytes(100_000_000))
write("empty-units", b"".join(sets) + b"\0\0\1" * 20_000_000)
write("tiny-units", b"".join(sets) + b"\0\0\1\x40\1" * 10_000_000)
write("threes", b"".join(sets) + b"\0\0\1\x26\1\x80" + b"\0\0\3" * 30_000_000)
write("ones", b"".join(sets) + slices[0][:8] + b"\xff" * 50_000_000)
write("random-slices", b"".join(sets) + b"".join(slices[0][:7] + rnd.randbytes(200) for _ in range(100_000)))
write("many-sets", (b"".join(sets) + slices[0]) * 3000)
# Parameter sets that change every time, so that nothing can be reused.
pps = next(u for u in sets if kind(u) == 34)
write("changing-sets", b"".join(b"".join(sets) + pps[:-1] + bytes([pps[-1]]) + b"\0" * (i % 5) + b"\1" * (i % 3) + slices[0] for i in range(3000)))
write("first-slices", b"".join(sets) + b"".join(slices[0][:40] for _ in range(300_000)))
write("one-slice-long", b"".join(sets) + slices[0] + slices[0][3:] * 5000)
print(len(os.listdir(out)), "files")
