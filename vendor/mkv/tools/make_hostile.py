"""Writes files that are correct in form but ask for as much work or memory as they can.

Usage: make_hostile.py OUT_DIR
Random damage seldom finds these, because several numbers must agree with each other.
"""
import os
import sys

SEGMENT, INFO, TRACKS, CLUSTER, ATTACHMENTS = 0x18538067, 0x1549A966, 0x1654AE6B, 0x1F43B675, 0x1941A469
MB = 1 << 20


def size(n, k=0):
    k = k or next(k for k in range(1, 9) if n < (1 << 7 * k) - 1)
    return (n | 1 << 7 * k).to_bytes(k, "big")


def name(i):
    return i.to_bytes((i.bit_length() + 7) // 8, "big")


def el(i, *body):
    body = b"".join(body)
    return name(i) + size(len(body)) + body


def num(i, v, n=0):
    return el(i, v.to_bytes(n or max(1, (v.bit_length() + 7) // 8), "big"))


HEAD = el(0x1A45DFA3, el(0x4282, b"matroska"))
OPEN = name(SEGMENT) + b"\x01" + b"\xff" * 7
FACTS = el(INFO, num(0x2AD7B1, 1000000))


def picture(number=1, codec=b"V_MPEG4/ISO/AVC", settings=b"\1\x4d\0\x1e\xff\xe1\0", more=b""):
    return el(0xAE, num(0xD7, number), num(0x83, 1), el(0x86, codec), el(0x63A2, settings), el(0xE0, num(0xB0, 64), num(0xBA, 64)), more)


def sound(number=1, codec=b"A_AAC", settings=b"\x11\x90", more=b""):
    return el(0xAE, num(0xD7, number), num(0x83, 2), el(0x86, codec), el(0x63A2, settings), el(0xE1), more)


def block(time, data, number=1, flags=0x80):
    return el(0xA3, size(number), time.to_bytes(2, "big", signed=True), bytes([flags]), data)


def cluster(time, *blocks):
    return el(CLUSTER, num(0xE7, time), *blocks)


def save(path, *parts):
    """An int stands for that many zero bytes, which take no space on the disk."""
    with open(path, "wb") as f:
        for p in (HEAD, OPEN, FACTS) + parts:
            if isinstance(p, int):
                f.seek(p, 1)
            else:
                f.write(p)
        f.truncate()


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    # The most packets allowed and more, as small as they can be, alone and in laces.
    many = b"".join(cluster(k * 1000, b"".join(block(i, b"x") for i in range(1000))) for k in range(1499))
    save(out + "/most_packets.mkv", el(TRACKS, picture()), many)
    save(out + "/more_packets.mkv", el(TRACKS, picture()), many, many)
    lace = block(0, b"\xff" + bytes(256), flags=0x84)
    save(out + "/most_laces.mka", el(TRACKS, sound()), b"".join(cluster(k * 21, lace) for k in range(5800)))
    save(out + "/more_laces.mka", el(TRACKS, sound()), b"".join(cluster(k * 21, lace) for k in range(200_000)))
    # The same for sound that is looked into, and pictures that never come in order.
    toc = block(0, b"\xff" + b"\xf8" * 256, flags=0x84)
    head = b"OpusHead\1\2\0\0\x80\xbb\0\0\0\0\0"
    save(out + "/most_opus.mka", el(TRACKS, sound(codec=b"A_OPUS", settings=head)), b"".join(cluster(k, toc) for k in range(5800)))
    save(out + "/backwards.mkv", el(TRACKS, picture()), b"".join(cluster(1_000_000 - k * 700, b"".join(block(-i, b"x") for i in range(1000))) for k in range(1400)))
    # A front of 40 MB before every packet: the new file would have 60 TB.
    front = el(0x6D80, el(0x6240, el(0x5034, num(0x4254, 3), el(0x4255, bytes(40 * MB)))))
    save(out + "/long_front.mkv", el(TRACKS, picture(more=front)), many)
    save(out + "/long_front_opus.mka", el(TRACKS, sound(codec=b"A_OPUS", settings=head, more=front)), b"".join(cluster(k, toc) for k in range(5800)))
    # Headers at their limit and behind it, and many small things in them.
    save(out + "/long_settings.mkv", el(TRACKS, picture(settings=b"\1" * (47 * MB))), cluster(0, block(0, b"x")))
    save(out + "/longer_settings.mkv", el(TRACKS, picture(settings=b"\1" * (49 * MB))), cluster(0, block(0, b"x")))
    save(out + "/huge_tracks.mkv", name(TRACKS) + size(60_000 * MB, 8), 60_000 * MB)
    save(out + "/empty_elements.mkv", el(TRACKS, picture(), b"\xec\x80" * (20 * MB)), cluster(0, block(0, b"x")))
    save(out + "/most_tracks.mkv", el(TRACKS, *[picture(i + 1) for i in range(256)]), *[cluster(i, *[block(0, b"x", k + 1) for k in range(100)]) for i in range(10_000)])
    save(out + "/more_tracks.mkv", el(TRACKS, picture() * 500_000), cluster(0, block(0, b"x")))
    save(out + "/long_names.mkv", el(TRACKS, *[picture(i + 1, more=el(0x536E, b"n" * 180_000)) for i in range(250)]), cluster(0, *[block(0, b"x", k + 1) for k in range(250)]))
    save(out + "/many_attachments.mkv", el(TRACKS, picture()), el(ATTACHMENTS, el(0x61A7, el(0x466E, b"a" * 1000)) * 100_000), cluster(0, block(0, b"x")))
    # Work without packets: damage everywhere, false starts of clusters, clusters without anything.
    save(out + "/only_damage.mkv", el(TRACKS, picture()), b"\0" * (400 * MB))
    save(out + "/false_clusters.mkv", el(TRACKS, picture()), (name(CLUSTER) + b"\x84\xe7\x81\0\0") * (20 * MB))
    save(out + "/almost_clusters.mkv", el(TRACKS, picture()), name(CLUSTER) * (60 * MB))
    save(out + "/empty_clusters.mkv", el(TRACKS, picture()), cluster(0) * (20 * MB))
    save(out + "/empty_blocks.mkv", el(TRACKS, picture()), cluster(0, block(0, b"")) * (8 * MB))
    save(out + "/far_tracks.mkv", cluster(0) * (20 * MB), el(TRACKS, picture()))
    save(out + "/no_tracks.mkv", cluster(0) * (20 * MB))
    save(out + "/unknown_elements.mkv", el(TRACKS, picture()), b"\x42\x99\x80" * (50 * MB))
    # HEVC packets of the smallest parts, and E-AC-3 packets of the smallest frames.
    hevc = b"\1" + bytes(20) + b"\0\0"
    save(out + "/hevc_parts.mkv", el(TRACKS, picture(codec=b"V_MPEGH/ISO/HEVC", settings=hevc)), *[cluster(k, block(0, b"\2\x46\1" * 100_000)) for k in range(500)])
    frame = b"\x0b\x77\x40\x02\x3f\x80"
    save(out + "/eac3_frames.mka", el(TRACKS, sound(codec=b"A_EAC3", settings=b"")), *[cluster(k * 32, block(0, frame * 100_000)) for k in range(500)])
    # Times at the edge of what fits.
    save(out + "/late_times.mkv", el(TRACKS, picture()), *[cluster((1 << 63) + k * (1 << 38), block(0, b"x")) for k in range(1000)])
    save(out + "/long_ticks.mkv", el(INFO, num(0x2AD7B1, 10**12)), el(TRACKS, picture()), *[cluster(k * 1000, block(0, b"x")) for k in range(1100)])
    # A packet of 3 GB, which MP4 cannot hold.
    save(out + "/large_packet.mkv", el(TRACKS, picture()), name(CLUSTER) + size(3000 * MB + 30, 8) + num(0xE7, 0) + name(0xA3) + size(3000 * MB + 4, 8) + b"\x81\0\0\x80", 3000 * MB)


main()
