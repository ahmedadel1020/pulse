"""Writes a Matroska file again in a form that today's programs no longer make.

Usage: remake.py IN OUT [strip] [lace=ebml|xiph|fixed] [open] [tracks-last] [groups] [fill] [scale=N]
  strip        takes the bytes that all packets of a track have in common off their front
  lace=KIND    puts the packets of sound tracks together, up to eight in a block; fixed only equal sizes
  open         segment and clusters do not say how long they are
  tracks-last  the list of tracks stands behind the clusters
  groups       block groups instead of simple blocks
  fill         checksums that are zero, empty space and unknown elements everywhere
  scale=N      N nanoseconds in a tick instead of what the file has
ffmpeg reads the result to check this program: it must find the packets of the input.
"""
import sys

SEGMENT, INFO, TRACKS, CLUSTER, CUES, SEEK = 0x18538067, 0x1549A966, 0x1654AE6B, 0x1F43B675, 0x1C53BB6B, 0x114D9B74
CRC = b"\xbf\x84\0\0\0\0"
FILL = CRC + b"\xec\x85abcde" + b"\x42\x99\x83xyz"


def number(d, at, keep):
    n = 9 - d[at].bit_length()
    v = int.from_bytes(d[at:at + n], "big")
    return (v if keep else v & ((1 << 7 * n) - 1)), at + n, (not keep and v & ((1 << 7 * n) - 1) == (1 << 7 * n) - 1)


def children(d, at, end):
    while at < end:
        i, a, _ = number(d, at, True)
        n, a, unknown = number(d, a, False)
        stop = end if unknown else min(end, a + n)
        yield i, a, stop
        at = stop


def size(n):
    k = 1
    while n >= (1 << 7 * k) - 1:
        k += 1
    return (n | 1 << 7 * k).to_bytes(k, "big")


def el(i, body):
    return i.to_bytes((i.bit_length() + 7) // 8, "big") + size(len(body)) + body


def uint(d, a, b):
    return int.from_bytes(d[a:b], "big")


def num(v):
    return v.to_bytes(max(1, (v.bit_length() + 7) // 8), "big")


def laced(kind, packets):
    head = bytes([len(packets) - 1])
    if kind == 1:
        for p in packets[:-1]:
            head += b"\xff" * (len(p) // 255) + bytes([len(p) % 255])
    if kind == 3:
        head += size(len(packets[0]))
        for a, b in zip(packets, packets[1:-1]):
            v, k = len(b) - len(a), 1
            while not -(1 << 7 * k - 1) < v < 1 << 7 * k - 1:
                k += 1
            head += ((v + (1 << 7 * k - 1) - 1) | 1 << 7 * k).to_bytes(k, "big")
    return head + b"".join(packets)


def main():
    d = open(sys.argv[1], "rb").read()
    o = dict((x.split("=") + [True])[:2] for x in sys.argv[3:])
    top = list(children(d, 0, len(d)))
    header, (_, sa, sb) = d[:top[0][2]], next(x for x in top if x[0] == SEGMENT)
    parts = list(children(d, sa, sb))
    info = next(x for x in parts if x[0] == INFO)
    tick = next((uint(d, a, b) for i, a, b in children(d, info[1], info[2]) if i == 0x2AD7B1), 1000000)
    entries = [(i, a, b) for i, a, b in children(d, *next(x for x in parts if x[0] == TRACKS)[1:]) if i == 0xAE]
    kinds, steps = {}, {}
    for _, a, b in entries:
        x = {i: (p, q) for i, p, q in children(d, a, b)}
        kinds[uint(d, *x[0xD7])] = uint(d, *x[0x83])
        steps[uint(d, *x[0xD7])] = uint(d, *x[0x23E383]) if 0x23E383 in x else 0
    blocks = []
    for i, a, b in parts:
        if i != CLUSTER:
            continue
        base = 0
        for j, p, q in children(d, a, b):
            if j == 0xE7:
                base = uint(d, p, q)
            if j not in (0xA3, 0xA0):
                continue
            rest, key = b"", None
            if j == 0xA0:
                key = True
                for k, r, s in list(children(d, p, q)):
                    if k == 0xA1:
                        p, q = r, s
                    else:
                        rest += el(k, d[r:s])
                        key = key and k != 0xFB
            track, x, _ = number(d, p, False)
            when = base + int.from_bytes(d[x:x + 2], "big", signed=True)
            if d[x + 2] & 6:
                sys.exit("the input has laces")
            blocks.append([track, when, d[x + 2] & 0x80 != 0 if key is None else key, [d[x + 3:q]], rest])
    fronts = {}
    if "strip" in o:
        for t in kinds:
            ps = [b[3][0] for b in blocks if b[0] == t]
            low, high = min(ps), max(ps)
            n = 0
            while n < len(low) and n < len(high) and low[n] == high[n]:
                n += 1
            fronts[t] = low[:n]
        print("taken off:", {t: x.hex() for t, x in fronts.items()})
    kind = {"xiph": 1, "fixed": 2, "ebml": 3}.get(o.get("lace"), 0)
    if kind:
        out, waiting = [], {}
        for b in blocks:
            w = waiting.get(b[0])
            if w and not b[4] and len(w[3]) < 8 and (kind != 2 or len(w[3][0]) == len(b[3][0])):
                w[3].append(b[3][0])
                continue
            out.append(b)
            waiting[b[0]] = b if kinds[b[0]] == 2 and not b[4] else None
        blocks = out
    fill = FILL if "fill" in o else b""
    new = int(o.get("scale", tick))
    tracks = b""
    for _, a, b in entries:
        body, me = b"", 0
        for i, p, q in children(d, a, b):
            if i == 0xD7:
                me = uint(d, p, q)
            if i != 0x9C:
                body += fill + el(i, d[p:q])
        if fronts.get(me):
            body += el(0x6D80, el(0x6240, el(0x5034, el(0x4254, b"\3") + el(0x4255, fronts[me]))))
        tracks += fill + el(0xAE, body)
    tracks = el(TRACKS, tracks)
    body = el(INFO, fill + b"".join(el(i, d[a:b]) for i, a, b in children(d, info[1], info[2]) if i not in (0x2AD7B1, 0xBF)) + el(0x2AD7B1, num(new)))
    seek = lambda at: el(SEEK, el(0x4DBB, el(0x53AB, TRACKS.to_bytes(4, "big")) + el(0x53AC, at.to_bytes(8, "big"))))
    if "tracks-last" in o:
        # Its place is filled in at the end; ffmpeg does not find the list without it.
        body = seek(0) + body
    else:
        body += tracks
    cluster, base = b"", None

    def flush():
        if base is None:
            return b""
        inner = fill + el(0xE7, num(base)) + cluster
        return CLUSTER.to_bytes(4, "big") + (b"\x01" + b"\xff" * 7 if "open" in o else size(len(inner))) + inner

    for t, when, key, packets, rest in blocks:
        when = round(when * tick / new)
        if base is None or not -30000 < when - base < 30000 or len(cluster) > 500000 or (kinds[t] == 1 and key and len(cluster) > 100000):
            body += flush() + fill
            cluster, base = b"", when
        n = len(fronts.get(t, b""))
        packets = [p[n:] for p in packets]
        simple = "groups" not in o and not rest
        lace = kind if len(packets) > 1 else 0
        head = size(t) + (when - base).to_bytes(2, "big", signed=True) + bytes([(0x80 if key and simple else 0) | lace << 1])
        data = head + (laced(lace, packets) if lace else packets[0])
        if simple:
            cluster += fill + el(0xA3, data)
        else:
            if not key and b"\xfb" not in rest:
                rest += el(0xFB, b"\xff")
            cluster += el(0xA0, fill + el(0xA1, data) + rest)
    body += flush()
    if "tracks-last" in o:
        body = seek(len(body)) + body[len(seek(0)):] + tracks
    open(sys.argv[2], "wb").write(header + SEGMENT.to_bytes(4, "big") + (b"\x01" + b"\xff" * 7 if "open" in o else size(len(body))) + body)


main()
