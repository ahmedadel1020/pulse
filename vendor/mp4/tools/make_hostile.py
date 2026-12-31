"""Writes files that are correct in form but ask for as much work or memory as they can.

Usage: make_hostile.py OUT_DIR
Random damage seldom finds these, because several tables must agree with each other.
"""
import os
import struct
import sys


def box(kind, *parts):
    body = b"".join(parts)
    return struct.pack(">I4s", len(body) + 8, kind.encode()) + body


def full(kind, version, flags, *parts):
    return box(kind, struct.pack(">I", version << 24 | flags), *parts)


def table(*rows):
    return struct.pack(">I", len(rows)) + b"".join(struct.pack(">" + "I" * len(r), *r) for r in rows)


MATRIX = struct.pack(">9I", 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)


def track(number, handler, packets, size, stsc, offsets, edits=(), rate=1000, delta=1):
    entry = (box("raw ", struct.pack(">6xHHHIHHHHI", 1, 0, 0, 0, 1, 8, 0, 0, rate << 16)) if handler == b"soun"
             else box("jpeg", struct.pack(">6xH16xHHIIIH32xHH", 1, 16, 16, 0x480000, 0x480000, 0, 1, 24, 0xFFFF)))
    stbl = box("stbl", full("stsd", 0, 0, struct.pack(">I", 1), entry), full("stts", 0, 0, table((packets, delta))),
               full("stsc", 0, 0, table(*stsc)), full("stsz", 0, 0, struct.pack(">II", size, packets)),
               full("stco", 0, 0, table(*[(o,) for o in offsets])))
    kind = full("smhd", 0, 0, bytes(4)) if handler == b"soun" else full("vmhd", 0, 1, bytes(8))
    minf = box("minf", kind, box("dinf", full("dref", 0, 0, struct.pack(">I", 1), full("url ", 0, 1))), stbl)
    length = min(packets * delta, 0x7FFFFFFF)
    mdia = box("mdia", full("mdhd", 0, 0, struct.pack(">IIIIHH", 0, 0, rate, length, 0x55C4, 0)),
               full("hdlr", 0, 0, struct.pack(">I4s12x", 0, handler), b"x\0"), minf)
    tkhd = full("tkhd", 0, 3, struct.pack(">IIIII8xHHHH", 0, 0, number, 0, length, 0, 0, 0, 0), MATRIX, struct.pack(">II", 16 << 16, 16 << 16))
    elst = box("edts", full("elst", 0, 0, table(*edits))) if edits else b""
    return box("trak", tkhd, elst, mdia)


def movie(*tracks):
    mvhd = full("mvhd", 0, 0, struct.pack(">IIIIIH10x", 0, 0, 1000, 1000, 0x10000, 0x100), MATRIX, bytes(24), struct.pack(">I", 99))
    return box("moov", mvhd, *tracks)


def save(path, media, moov, *more):
    """A file whose media data is a hole: it takes no space on the disk."""
    with open(path, "wb") as f:
        f.write(box("ftyp", b"isom", struct.pack(">I", 512), b"isom"))
        f.write(struct.pack(">I4sQ", 1, b"mdat", media + 16))
        f.seek(media, 1)
        f.write(moov)
        for x in more:
            f.write(x)


def front(path, moov):
    """A file with its headers in front that ends right behind them."""
    with open(path, "wb") as f:
        f.write(box("ftyp", b"isom", struct.pack(">I", 512), b"isom") + moov + struct.pack(">I4s", 1000, b"mdat") + bytes(100))


def rebuilt(data, entry):
    """A trak box in which `entry` takes the place of "@"; the boxes around it get their new sizes."""
    at = data.index(b"@", data.index(b"stsd"))
    data = data[:at] + entry + data[at + 1:]
    for kind in [b"trak", b"mdia", b"minf", b"stbl", b"stsd"]:
        x = data.index(kind) - 4
        size = struct.unpack_from(">I", data, x)[0] + len(entry) - OLD_ENTRY
        data = data[:x] + struct.pack(">I", size) + data[x + 4:]
    return data


OLD_ENTRY = 36


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    at = 44
    # Two billion packets of one byte in one chunk.
    save(out + "/one_byte_packets.mov", 2_000_000_000, movie(track(1, b"soun", 2_000_000_000, 1, [(1, 2_000_000_000, 1)], [at])))
    # The same with packets that all lie alone, so that each needs its own chunk.
    n = 2_000_000
    save(out + "/lonely_packets.mov", 2 * n + 16, movie(track(1, b"soun", n, 1, [(1, 1, 1)], [at + 2 * i for i in range(n)])))
    # Packets of no size, which no limit on bytes stops.
    save(out + "/empty_packets.mov", 1000, movie(track(1, b"soun", 0xFFFFFFFF, 0, [(1, 0xFFFFFFFF, 1)], [at])))
    # Every edit shows every packet.
    n = 300_000
    save(out + "/many_edits.mov", n, movie(track(1, b"soun", n, 1, [(1, n, 1)], [at], [(n, 0, 0x10000)] * 3500)))
    # Many tracks that all name the same bytes.
    save(out + "/many_tracks.mov", 100_000, movie(*[track(i + 1, b"soun", 100_000, 1, [(1, 100_000, 1)], [at]) for i in range(200)]))
    # Every chunk holds the whole file.
    save(out + "/same_chunk.mov", 1_000_000, movie(track(1, b"soun", 100_000, 1_000_000, [(1, 1, 1)], [at] * 100_000)))
    # Boxes that are small in the file and large in memory.
    plain = track(1, b"soun", 4, 1, [(1, 4, 1)], [at])
    save(out + "/empty_tracks.mov", 1000, box("moov", *[box("trak")] * 6_000_000))
    save(out + "/tiny_tracks.mov", 1000, movie(*[track(i + 1, b"soun", 0, 1, [], []) for i in range(100_000)]))
    save(out + "/empty_fragments.mov", 1000, movie(plain), box("moof") * 30_000_000)
    head = full("tfhd", 0, 0x20000, struct.pack(">I", 1))
    save(out + "/empty_runs.mov", 1000, movie(plain), box("moof", box("traf", head, full("trun", 0, 0, struct.pack(">I", 0)) * 3_000_000)))
    save(out + "/most_runs.mov", 1000, movie(plain), box("moof", box("traf", head, full("trun", 0, 0, struct.pack(">I", 0)) * 750_000)), box("moof", box("free", bytes(38_000_000))))
    # One packet in each run, none next to another, so that a copy needs every table at its longest.
    single = b"".join(full("trun", 0, 1, struct.pack(">Ii", 1, 1000 + 2 * i)) for i in range(740_000))
    head = full("tfhd", 0, 0x19, struct.pack(">IQII", 1, 0, 1, 1))
    save(out + "/lonely_fragments.mov", 2_000_000, movie(plain), box("moof", box("traf", head, single)), box("moof", box("free", bytes(35_000_000))))
    save(out + "/many_fragments.mov", 1000, movie(*[track(i + 1, b"soun", 4, 1, [(1, 4, 1)], [at]) for i in range(256)]),
         box("moof", *[box("traf", full("tfhd", 0, 0x20000, struct.pack(">I", 256)), full("trun", 0, 0, struct.pack(">I", 0)))] * 740_000))
    save(out + "/most_edits.mov", 1000, movie(track(1, b"soun", 4, 1, [(1, 4, 1)], [at], [(1, 0, 0x10000)] * 100_000)))
    save(out + "/more_edits.mov", 1000, movie(track(1, b"soun", 4, 1, [(1, 4, 1)], [at], [(1, 0, 0x10000)] * 4_000_000)))
    # Files that were cut off: the headers in front, and next to nothing of what they name.
    n = 4_000_000_000
    front(out + "/missing_packets.mov", movie(track(1, b"soun", n, 1, [(1, n, 1)], [2_000_000])))
    front(out + "/missing_chunks.mov", movie(track(1, b"soun", 10_000_000, 1, [(1, 1, 1)], [4_000_000_000] * 10_000_000)))
    front(out + "/missing_tracks.mov", movie(*[track(i + 1, b"soun", n, 7, [(1, n, 1)], [2_000_000]) for i in range(256)]))
    # Every second packet is there, so the walk stops and starts again a million times.
    offsets = [x for i in range(700_000) for x in (at + 2 * i, 4_000_000_000)]
    save(out + "/every_second.mov", 1_400_016, movie(track(1, b"soun", len(offsets), 1, [(1, 1, 1)], offsets)))
    # Runs in fragments that claim four billion packets each.
    run = full("trun", 0, 1, struct.pack(">Ii", 0xFFFFFFFF, 0x7FFFFFFF))
    head = full("tfhd", 0, 0x20018, struct.pack(">III", 1, 0, 1))
    save(out + "/missing_runs.mov", 1000, movie(plain), box("moof", box("traf", head, run * 700_000)))
    # Tables of places that must grow to 64 bits, in a file of 5 GB.
    n = 10_000_000
    save(out + "/wide_places.mov", 5_000_000_000, movie(track(1, b"soun", n, 1, [(1, 1, 1)], [at + 2 * i for i in range(n)])))
    # A sample entry with a million boxes, which join compares.
    many = plain.replace(box("raw ", struct.pack(">6xHHHIHHHHI", 1, 0, 0, 0, 1, 8, 0, 0, 1000 << 16)), b"@")
    entry = box("raw ", struct.pack(">6xHHHIHHHHI", 1, 0, 0, 0, 1, 8, 0, 0, 1000 << 16), *[box("x%03d" % (i % 1000)) for i in range(4_000_000)])
    save(out + "/many_boxes.mov", 1000, movie(rebuilt(many, entry)))
    # As many edits as allowed, in fragments, each with a pause before it.
    edits = [(1, -1 & 0xFFFFFFFF, 0x10000), (1, 0, 0x10000)] * 49_000
    one = full("trun", 0, 1, struct.pack(">Ii", 4, 8))
    save(out + "/fragment_edits.mov", 1000, movie(track(1, b"soun", 4, 1, [(1, 4, 1)], [at], edits)), box("moof", box("traf", head, one)))
    # Times at the edge of what fits.
    save(out + "/long_packets.mov", 100_000, movie(track(1, b"soun", 100_000, 1, [(1, 100_000, 1)], [at], rate=1, delta=0xFFFFFFFF)))


main()
