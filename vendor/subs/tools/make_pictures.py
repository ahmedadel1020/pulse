"""Writes a small .sup file with pictures (PGS): make_pictures.py OUT.sup
The segments follow the public descriptions of the format: a presentation composition, a window, a palette, an object
in run lengths and an end for each picture, and a composition without objects to take it away."""
import struct, sys


def seg(pts, kind, data): return b"PG" + struct.pack(">IIBH", pts, 0, kind, len(data)) + data


def rle(rows):
    out = b""
    for row in rows:
        x = 0
        while x < len(row):
            n = 1
            while x + n < len(row) and row[x + n] == row[x] and n < 16383: n += 1
            c = row[x]
            if c == 0: out += bytes([0, n]) if n < 64 else bytes([0, 0x40 | n >> 8, n & 255])
            elif n < 3: out += bytes([c]) * n
            else: out += bytes([0, 0x80 | n, c]) if n < 64 else bytes([0, 0xC0 | n >> 8, n & 255, c])
            x += n
        out += b"\0\0"
    return out


out, W, H = b"", *(int(v) for v in (sys.argv[2:4] or (1920, 1080)))
for i in range(12):
    t, w, h = 90000 * (1 + 3 * i), W * (15 + 2 * i) // 96, 60
    rows = [[0 if (x // (5 + i) + y // 7) % 3 == 0 else 1 + (x // 20 + y // 10) % 3 for x in range(w)] for y in range(h)]
    data = rle(rows)
    x, y = (W - w) // 2, H - 100
    win = bytes([1, 0]) + struct.pack(">HHHH", x, y, w, h)
    out += seg(t, 0x16, struct.pack(">HHBHBBBB", W, H, 0x10, 2 * i, 0x80, 0, 0, 1) + struct.pack(">HBBHH", 0, 0, 0x40 if i % 4 == 3 else 0, x, y))
    out += seg(t, 0x17, win)
    out += seg(t, 0x14, bytes([0, 0]) + b"".join(bytes(e) for e in [(1, 235, 128, 128, 255), (2, 16, 128, 128, 255), (3, 120, 90, 200, 200)]))
    out += seg(t, 0x15, struct.pack(">HBB", 0, i, 0xC0) + (len(data) + 4).to_bytes(3, "big") + struct.pack(">HH", w, h) + data)
    out += seg(t, 0x80, b"")
    e = t + 90000 * 2
    out += seg(e, 0x16, struct.pack(">HHBHBBBB", W, H, 0x10, 2 * i + 1, 0, 0, 0, 0)) + seg(e, 0x17, win) + seg(e, 0x80, b"")
open(sys.argv[1], "wb").write(out)
