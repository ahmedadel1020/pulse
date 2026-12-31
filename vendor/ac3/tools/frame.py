"""Check words of a syncframe (6.10.1), and streams without noise."""
import sys
def crc_table():
    t = []
    for b in range(256):
        v = b << 8
        for _ in range(8): v = (v << 1) ^ 0x18005 if v & 0x8000 else v << 1
        t.append(v & 0xffff)
    return t
TAB = crc_table()
def crc(b, v=0):
    for x in b: v = (v << 8 & 0xffff) ^ TAB[v >> 8 ^ x]
    return v
def seal(fr):
    """Sets the check words. Returns a frame whose crc2 is not the sync word."""
    fr = bytearray(fr); n = len(fr); ext = fr[5] >> 3 > 10
    if not ext:
        w = n // 2; five = (w >> 1) + (w >> 3)
        fr[2:4] = b"\0\0"
        v = crc(fr[4:five * 2])
        for _ in range((five * 2 - 4) * 8 + 16): v = (v ^ 0x18005) >> 1 if v & 1 else v >> 1
        fr[2:4] = v.to_bytes(2, "big")
        assert crc(fr[2:five * 2]) == 0
    v = crc(fr[2:n - 2])
    if v == 0x0b77: fr[n - 3] ^= 1; v = crc(fr[2:n - 2])
    fr[n - 2:] = v.to_bytes(2, "big")
    assert crc(fr[2:]) == 0
    return bytes(fr)
def good(fr): return crc(fr[2:]) == 0
def calm(fr):
    """The same frame without noise: every dither flag off, every blend of the spectral extension at its lowest. Frames of E-AC-3 that
    leave the flags out get them, and grow. Bins without bits in the hybrid transform cannot be silenced."""
    import model
    class Copy(model.Bits):
        def __init__(s, d): super().__init__(d); s.out = []; s.where = {}
        def get(s, n, want=None):
            v = super().get(n)
            if n:
                line = sys._getframe(1); src = LINES[line.f_lineno - 1]
                if n == 11 and "size" not in s.where: s.where["size"] = len(s.out)
                if "dithe = r.get(" in src: s.where["flag"] = len(s.out)
                if n == 5 and "spxblnd" in src and "bl = r.get" in src: v = 31
                s.out.append((n, v))
            return v
        def dither(s, nf, there):
            if there:
                for i in range(1, nf + 1): s.out[-i] = (1, 0)
            else: s.out += [(1, 0)] * nf
    r = Copy(fr); d = model.Decoder(); f, _, _ = d.frame(r)
    if f["ext"]: r.out[r.where["flag"]] = (1, 1)
    used = sum(n for n, _ in r.out); size = len(fr)
    if f["ext"]:
        size = max(size, (used + 18 + 15) // 16 * 2); n, _ = r.out[r.where["size"]]; r.out[r.where["size"]] = (11, size // 2 - 1)
    v = 0
    for n, x in r.out: v = v << n | x
    v <<= size * 8 - used
    return seal(v.to_bytes(size, "big")), d.seen
if __name__ == "__main__":
    # frame.py IN OUT [FRAMES [FIRST]]
    import model
    LINES = open(model.__file__).read().split("\n")
    out = []; bad = 0; seen = {}; most = int(sys.argv[3]) if len(sys.argv) > 3 else 1 << 60; first = int(sys.argv[4]) if len(sys.argv) > 4 else 0
    for i, fr in enumerate(model.frames(open(sys.argv[1], "rb").read())):
        if i < first: continue
        if i >= first + most: break
        bad += not good(fr)
        b, s = calm(fr); out.append(b)
        for k in s: seen[k] = seen.get(k, 0) + s[k]
    open(sys.argv[2], "wb").write(b"".join(out))
    print(len(out), "frames,", bad, "wrong check words", seen)
