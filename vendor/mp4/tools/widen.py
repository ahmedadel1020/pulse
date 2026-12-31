"""Rewrites an MP4 file with co64 chunk offsets and a 64 bit mdat size.

Usage: widen.py IN OUT. Only for plain files with one moov and one mdat.
"""
import struct
import sys

CONTAINERS = {b"moov", b"trak", b"mdia", b"minf", b"stbl"}


def boxes(data):
    at = 0
    while at + 8 <= len(data):
        size, kind = struct.unpack_from(">I4s", data, at)
        assert size >= 8, "only 32 bit sizes in the input"
        yield kind, at, data[at + 8:at + size]
        at += size


def box(kind, body):
    return struct.pack(">I4s", len(body) + 8, kind) + body


def widen(data, shift):
    out = b""
    for kind, _, body in boxes(data):
        if kind in CONTAINERS:
            out += box(kind, widen(body, shift))
        elif kind == b"stco":
            count = struct.unpack_from(">I", body, 4)[0]
            offsets = struct.unpack_from(">%dI" % count, body, 8)
            out += box(b"co64", body[:8] + struct.pack(">%dQ" % count, *(o + shift for o in offsets)))
        else:
            out += box(kind, body)
    return out


def main():
    data = open(sys.argv[1], "rb").read()
    top = list(boxes(data))
    kinds = [kind for kind, _, _ in top]
    moov = top[kinds.index(b"moov")][2]
    front = kinds.index(b"moov") < kinds.index(b"mdat")
    grown = len(widen(moov, 0)) - len(moov)
    shift = 8 + (grown if front else 0)
    out = b""
    for kind, _, body in top:
        if kind == b"moov":
            out += box(kind, widen(body, shift))
        elif kind == b"mdat":
            out += struct.pack(">I4sQ", 1, b"mdat", len(body) + 16) + body
        else:
            out += box(kind, body)
    open(sys.argv[2], "wb").write(out)


main()
