"""The hashes of pictures that an encoder puts into a stream (decoded picture hash, D.3.19), and those of decoded pictures."""
import hashlib
import re


def announced(path):
    """The hashes of all pictures in the stream, sorted: three planes with 16 bytes each."""
    d = open(path, "rb").read()
    marks = [m.end() for m in re.finditer(b"\0\0\1", d)] + [len(d) + 3]
    out = []
    for a, e in zip(marks, marks[1:]):
        # A message behind the picture (unit 40) with payload type 132: 1 byte for the kind (0 is MD5) and the hashes.
        if d[a] >> 1 & 63 == 40:
            u = d[a:e].replace(b"\0\0\3", b"\0\0")
            if u[2] == 132 and u[4] == 0:
                out.append(u[5:53])
    return sorted(out)


def found(path, size, step):
    """The hashes of the pictures in a raw file, sorted."""
    w, h = size
    y, c = w * h * step, w * h // 4 * step
    d = open(path, "rb").read()
    out = []
    for at in range(0, len(d), y + 2 * c):
        out.append(b"".join(hashlib.md5(p).digest() for p in (d[at:at + y], d[at + y:at + y + c], d[at + y + c:at + y + 2 * c])))
    return sorted(out)
