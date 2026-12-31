"""AC-3 and E-AC-3 written down a second time, slowly, from ETSI TS 102 366 V1.4.1.

The same code reads a stream or makes one: a source of bits either takes a field from a file, or is told a value (or draws one) and
keeps it. A made stream is therefore valid by this model, and another decoder that agrees with the decoded sound agrees on the
syntax too. Noise (dither, spectral extension) is left out: zero stands in its place.

usage: model.py decode IN OUT.f32        channels as in the stream, 32 bit float
"""
import json, math, os, sys
import numpy as np

T = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tables.json")))
VQ = [np.array(v, dtype=np.float64) / 32768 for v in T["vq"]]
VQ_BITS = [2, 3, 4, 5, 7, 8, 9]
NFCH = [2, 1, 2, 3, 3, 4, 4, 5]
RATES = [48000, 44100, 32000]
SLOWDEC, FASTDEC = [0x0f, 0x11, 0x13, 0x15], [0x3f, 0x53, 0x67, 0x7b]
SLOWGAIN, DBPB = [0x540, 0x4d8, 0x478, 0x410], [0, 0x700, 0x900, 0xb00]
FLOOR = [0x2f0, 0x2b0, 0x270, 0x230, 0x1f0, 0x170, 0x0f0, -2048]
BNDSZ = [1] * 28 + [3] * 7 + [6] * 6 + [12] * 4 + [24] * 5
BNDTAB = [sum(BNDSZ[:i]) for i in range(50)]
MASKTAB = [b for b in range(50) for _ in range(BNDSZ[b])] + [0] * 3
ECPLSUB = [13, 19, 25, 31] + list(range(37, 254, 12))
DEFCPL = [0] * 8 + [1, 0, 1, 1, 0, 1, 1, 1, 1, 1]
DEFSPX = [0] * 8 + [1, 0, 1, 0, 1, 0, 1, 0, 1]
DEFECPL = [0] * 9 + [1, 0, 1, 0, 1, 0, 1, 1, 1, 0, 1, 1, 1]
SYM = {1: 3, 2: 5, 3: 7, 4: 11, 5: 15}
MBITS = {3: 3, 5: 4, 6: 5, 7: 6, 8: 7, 9: 8, 10: 9, 11: 10, 12: 11, 13: 12, 14: 14, 15: 16}
HBITS = {8: 3, 9: 4, 10: 5, 11: 6, 12: 7, 13: 8, 14: 9, 15: 10, 16: 11, 17: 12, 18: 14, 19: 16}
spxtab = lambda s: 25 + 12 * s


# with QUIRK=1 in the environment, vector table 4 as ffmpeg 6.1.1 has it: without its first row
QUIRK = int(os.environ.get("QUIRK", 0))
class Damaged(Exception): pass


class Bits:
    """Reads fields; `want` is ignored."""
    making = False
    def __init__(s, data): s.v = int.from_bytes(data, "big"); s.n = len(data) * 8; s.at = 0
    def touched(s, *a): return False
    def get(s, n, want=None):
        if n == 0: return 0
        s.at += n
        if s.at > s.n: raise Damaged("end of frame")
        return (s.v >> (s.n - s.at)) & ((1 << n) - 1)


class Maker:
    """Keeps fields. `want` is a value, a list to choose from, or a function; None draws any value."""
    making = True
    def __init__(s, rng): s.v = []; s.at = 0; s.rng = rng
    def get(s, n, want=None):
        if n == 0: return 0
        if callable(want): want = want()
        if want is None or want is False: want = s.rng.getrandbits(n)
        elif isinstance(want, (list, tuple, range)): want = s.rng.choice(want)
        want = int(want)
        assert 0 <= want < 1 << n, (n, want)
        s.v.append((n, want)); s.at += n
        return want
    def bytes(s, size):
        x = 0
        for n, v in s.v: x = x << n | v
        assert s.at <= size * 8
        return (x << (size * 8 - s.at)).to_bytes(size, "big")


def logadd(a, b):
    c = a - b
    return (a if c >= 0 else b) + T["latab"][min(abs(c) >> 1, 255)]


def lowcomp(a, b0, b1, k):
    if k < 7: return 384 if b0 + 256 == b1 else max(0, a - 64) if b0 > b1 else a
    if k < 20: return 320 if b0 + 256 == b1 else max(0, a - 64) if b0 > b1 else a
    return max(0, a - 128)


def allocate(exp, start, end, p, fgain, snroffset, fscod, delta, leaks, lfe, table):
    psd = [0] * 256
    for k in range(start, end): psd[k] = 3072 - (exp[k] << 7)
    b0, b1 = MASKTAB[start], MASKTAB[end - 1] + 1
    bnd = [0] * 51
    k = start
    for b in range(b0, b1):
        last = min(BNDTAB[b] + BNDSZ[b], end)
        bnd[b] = psd[k]; k += 1
        while k < last: bnd[b] = logadd(bnd[b], psd[k]); k += 1
    ex = [0] * 50
    fast, slow = leaks
    if b0 == 0:
        lc = lowcomp(0, bnd[0], bnd[1], 0); ex[0] = bnd[0] - fgain - lc
        lc = lowcomp(lc, bnd[1], bnd[2], 1); ex[1] = bnd[1] - fgain - lc
        begin = 7
        for b in range(2, 7):
            if not (b1 == 7 and b == 6): lc = lowcomp(lc, bnd[b], bnd[b + 1], b)
            fast, slow = bnd[b] - fgain, bnd[b] - p["sgain"]
            ex[b] = fast - lc
            if not (b1 == 7 and b == 6) and bnd[b] <= bnd[b + 1]: begin = b + 1; break
        for b in range(begin, min(b1, 22)):
            if not (b1 == 7 and b == 6): lc = lowcomp(lc, bnd[b], bnd[b + 1], b)
            fast = max(fast - p["fdecay"], bnd[b] - fgain); slow = max(slow - p["sdecay"], bnd[b] - p["sgain"])
            ex[b] = max(fast - lc, slow)
        begin = 22
    else: begin = b0
    for b in range(begin, b1):
        fast = max(fast - p["fdecay"], bnd[b] - fgain); slow = max(slow - p["sdecay"], bnd[b] - p["sgain"])
        ex[b] = max(fast, slow)
    mask = [0] * 50
    for b in range(b0, b1):
        if bnd[b] < p["dbknee"]: ex[b] += (p["dbknee"] - bnd[b]) >> 2
        mask[b] = max(ex[b], T["hth"][fscod][b])
    if delta:
        b = b0  # for the coupling channel the first offset counts from its own first band
        for off, ln, ba in delta:
            b += off
            d = (ba - 3) * 128 if ba >= 4 else (ba - 4) * 128
            for _ in range(ln):
                if b >= 50: raise Damaged("delta bit allocation")
                mask[b] += d; b += 1
    bap = [0] * 256
    k = start
    for b in range(b0, b1):
        m = max(mask[b] - snroffset - p["floor"], 0) & 0x1fe0
        m += p["floor"]
        for k in range(max(start, BNDTAB[b]), min(BNDTAB[b] + BNDSZ[b], end)):
            bap[k] = table[min(63, max(0, (psd[k] - m) >> 5))]
    return bap


class Mantissas:
    """Quantized values; groups go on from channel to channel within a block."""
    def __init__(s, r): s.r = r; s.left = {1: [], 2: [], 4: []}
    def get(s, bap):
        if bap == 0: return 0.0
        if bap in s.left:
            if not s.left[bap]:
                n, base, count = {1: (5, 3, 3), 2: (7, 5, 3), 4: (7, 11, 2)}[bap]
                g = s.r.get(n, range(base ** count))
                if g >= base ** count: raise Damaged("group")
                s.left[bap] = [g // base ** k % base for k in range(count)]
            m = s.left[bap].pop()
            return (2 * m - SYM[bap] + 1) / SYM[bap]
        if bap in (3, 5):
            m = s.r.get(MBITS[bap], range(SYM[bap]))
            if m >= SYM[bap]: raise Damaged("mantissa")
            return (2 * m - SYM[bap] + 1) / SYM[bap]
        n = MBITS[bap]
        m = s.r.get(n)
        return (m - (1 << n) if m >> (n - 1) else m) / (1 << (n - 1))


def signed(m, n): return (m - (1 << n) if m >> (n - 1) else m) / (1 << (n - 1))


def fraction(x): return (x - 65536 if x > 32767 else x) / 32768


def adaptive(r, heb, start, end):
    """The six values of each bin of a channel with the adaptive hybrid transform."""
    out = np.zeros((6, 256))
    mode = r.get(2, r.choose("gaqmod") if r.making else None)
    stop = 12 if mode < 2 else 17
    active = [k for k in range(start, end) if 7 < heb[k] < stop]
    gain = {}
    if mode in (1, 2):
        for k in active: gain[k] = r.get(1) * mode * 2 or 1
    elif mode == 3:
        for i in range(0, len(active), 3):
            g = r.get(5, range(27))
            if g > 26: raise Damaged("gains")
            for k, m in zip(active[i:i + 3], (g // 9, g % 9 // 3, g % 3)): gain[k] = 1 << m
    for k in range(start, end):
        h = heb[k]
        if r.making and h == 4 and r.o.get("nofour"): raise Damaged("empty bin")  # ffmpeg 6.1.1 has another table for these
        if h == 0:
            if r.making and r.o.get("calm", 1): raise Damaged("empty bin")  # ffmpeg puts noise there whatever the dither flag says
            continue
        if h < 8:
            i = r.get(VQ_BITS[h - 1])
            if QUIRK and h == 4: out[:, k] = VQ[3][i + 1] if i < 31 else 0
            else: out[:, k] = VQ[h - 1][i]
            continue
        n, g = HBITS[h], gain.get(k, 1)
        for j in range(6):
            if g == 1:
                x = signed(r.get(n, r.making and (lambda: r.rng.choice([v for v in (r.rng.getrandbits(n), r.rng.getrandbits(n), 0) if v != 1 << (n - 1)]))), n); col = 0
            else:
                small = n - 1 if g == 2 else n - 2
                m = r.get(small)
                if m != 1 << (small - 1):
                    out[j, k] = signed(m, small) / g; continue
                large = n - 1 if g == 2 else n
                x = signed(r.get(large), large); col = 2 if g == 2 else 4
            c = T["remap"][str(h)]["neg" if x < 0 else "pos"]
            out[j, k] = x + fraction(c[col]) * x + fraction(c[col + 1])
    j, m = np.arange(6), np.arange(6)
    c = np.cos(j[None, :] * (2 * m[:, None] + 1) * math.pi / 12) * math.sqrt(2)
    c[:, 0] = 1.0
    return c @ out


# The transforms, straight from the pseudo code of 6.9.4.
def bessel(x):
    s = t = 1.0
    for k in range(1, 80): t *= (x / 2 / k) ** 2; s += t
    return s
def kbd(n, alpha):
    w = [bessel(math.pi * alpha * math.sqrt(1 - (2 * i / n - 1) ** 2)) for i in range(n + 1)]
    c = np.cumsum(w)
    return np.sqrt(c[:n] / c[n])
W = kbd(256, 5.0)
assert max(abs(W - np.array(T["window"]))) < 6e-6

def half(X, M):
    """y[n] of steps 2 to 4 for 2 M lines."""
    k = np.arange(M)
    tw = -np.exp(2j * math.pi * (8 * k + 1) / (32 * M))
    Z = (X[2 * M - 1 - 2 * k] + 1j * X[2 * k]) * tw
    return np.fft.ifft(Z) * M * tw

def inverse(X, short):
    x = np.zeros(512); n = np.arange(64); w = W
    if not short:
        y = half(X, 128); r, i = y.real, y.imag
        x[2 * n] = -i[64 + n] * w[2 * n]; x[2 * n + 1] = r[63 - n] * w[2 * n + 1]
        x[128 + 2 * n] = -r[n] * w[128 + 2 * n]; x[129 + 2 * n] = i[127 - n] * w[129 + 2 * n]
        x[256 + 2 * n] = -r[64 + n] * w[255 - 2 * n]; x[257 + 2 * n] = i[63 - n] * w[254 - 2 * n]
        x[384 + 2 * n] = i[n] * w[127 - 2 * n]; x[385 + 2 * n] = -r[127 - n] * w[126 - 2 * n]
    else:
        a, b = half(X[0::2], 64), half(X[1::2], 64)
        x[2 * n] = -a.imag[n] * w[2 * n]; x[2 * n + 1] = a.real[63 - n] * w[2 * n + 1]
        x[128 + 2 * n] = -a.real[n] * w[128 + 2 * n]; x[129 + 2 * n] = a.imag[63 - n] * w[129 + 2 * n]
        x[256 + 2 * n] = -b.real[n] * w[255 - 2 * n]; x[257 + 2 * n] = b.imag[63 - n] * w[254 - 2 * n]
        x[384 + 2 * n] = b.imag[n] * w[127 - 2 * n]; x[385 + 2 * n] = -b.real[63 - n] * w[126 - 2 * n]
    return x


def gain_word(b):
    """dynrng: x is a signed number of three bits, y five bits behind a leading one."""
    return 2.0 ** ((b >> 5) - 8 * (b >> 7) + 1) * (32 + (b & 31)) / 64


class Decoder:
    def __init__(s, drc=False): s.delay = {}; s.drc = drc; s.seen = {}

    def note(s, k, n=1): s.seen[k] = s.seen.get(k, 0) + n

    def exponents(s, r, exp, first, start, strategy, groups):
        """`first` is the absolute exponent; exp[start...] is filled."""
        size = {1: 1, 2: 2, 3: 4}[strategy]
        e, k = first, start
        for g in range(groups):
            if r.making:
                v = 0; x = e
                for _ in range(3):
                    d = r.step(x, k); x += d; v = v * 5 + d + 2
                v = r.get(7, v)
            else: v = r.get(7)
            if v > 124: raise Damaged("exponent group")
            for d in (v // 25 - 2, v % 25 // 5 - 2, v % 5 - 2):
                e += d
                if not 0 <= e <= 24: raise Damaged("exponent")
                for _ in range(size):
                    if k < 256: exp[k] = e
                    k += 1

    def frame(s, r):
        """One syncframe; returns (info, coefficients of blocks and channels, block switches)."""
        q = r.choose if r.making else lambda *a: None
        r.get(16, 0x0b77)
        a = r.at
        f = {}
        if r.making: ext = q("ext")
        else:
            bsid = r.v >> (r.n - a - 29) & 31
            if bsid > 16 or bsid in (9, 10): raise Damaged("bsid")
            ext = bsid > 10
        f["ext"] = ext
        one = lambda k: r.get(1, q(k))
        if not ext:
            r.get(16, 0)
            fs = r.get(2, q("fscod")); f["code"] = r.get(6, q("frmsizecod"))
            if fs > 2 or f["code"] > 37: raise Damaged("syncinfo")
            f["bsid"] = r.get(5, q("bsid")); r.get(3)
            ac = r.get(3, q("acmod"))
            if ac & 1 and ac != 1: f["cmix"] = r.get(2)
            if ac & 4: f["smix"] = r.get(2)
            if ac == 2: r.get(2)
            lfe = one("lfeon")
            for _ in range(2 if ac == 0 else 1):
                f.setdefault("dialnorm", r.get(5))
                if one("compre"): f["compr"] = r.get(8)
                if r.get(1): r.get(8)
                if r.get(1): r.get(7)
            r.get(2)
            if one("xbsi1e"): f["mix"] = r.get(14)
            if one("xbsi2e"): r.get(14)
            if one("addbsie"):
                for _ in range(r.get(6, range(8)) + 1): r.get(8)
            blocks, kind = 6, 0
            expstre, ahte, snrstr = 1, 0, 2
            blkswe = dithe = bamode = frmfg = dba = skipe = 1
            spxatt = None
            size = T["frames"][f["code"]][1 + (2, 1, 0)[fs]] * 2
        else:
            kind = r.get(2, q("strmtyp"))
            if kind == 3: raise Damaged("stream type")
            f["sub"] = r.get(3, q("substreamid"))
            words = r.get(11, q("frmsiz")) + 1; size = words * 2
            fs = r.get(2, q("fscod"))
            if fs == 3: raise Damaged("sampling rate")
            nb = r.get(2, q("numblkscod")); blocks = (1, 2, 3, 6)[nb]
            ac = r.get(3, q("acmod")); lfe = one("lfeon"); f["bsid"] = r.get(5, q("bsid"))
            for _ in range(2 if ac == 0 else 1):
                f.setdefault("dialnorm", r.get(5))
                if one("compre"): f["compr"] = r.get(8)
            if kind == 1 and one("chanmape"): f["map"] = r.get(16, q("chanmap"))
            if one("mixmdate"): s.mixing(r, f, ac, lfe, kind, nb, blocks)
            if one("infomdate"):
                r.get(3); r.get(2)
                if ac == 2: r.get(4)
                if ac >= 6: r.get(2)
                for _ in range(2 if ac == 0 else 1):
                    if r.get(1): r.get(8)
                if fs < 3: r.get(1)
            if kind == 0 and nb != 3: r.get(1)
            if kind == 2 and (nb == 3 or r.get(1)): r.get(6)
            if one("addbsie"):
                for _ in range(r.get(6, range(8)) + 1): r.get(8)
        f.update(rate=RATES[fs], acmod=ac, lfe=lfe, blocks=blocks, size=size, kind=kind)
        nf = NFCH[ac]; CPL, LFE = nf + 1, nf
        chans = range(nf)
        chans_lfe = range(nf + lfe)
        cplstre = [0] * 6; cplinu = [0] * 6; cplexp = [0] * 6
        chexp = [[0] * (nf + 1) for _ in range(6)]
        aht = {}
        trans = {}
        if ext:
            if nb == 3: expstre = one("expstre"); ahte = one("ahte")
            else: expstre, ahte = 1, 0
            snrstr = r.get(2, q("snroffststr"))
            if snrstr == 3: raise Damaged("snroffststr")
            transe = one("transproce"); blkswe = one("blkswe"); dithe = r.get(1, q("dithflage")); bamode = one("bamode")
            frmfg = one("frmfgaincode"); dba = one("dbaflde"); skipe = one("skipflde"); spxe = one("spxattene")
            if ac > 1:
                for b in range(blocks):
                    cplstre[b] = 1 if b == 0 else r.get(1, q("cplstre", expstre))
                    cplinu[b] = r.get(1, q("cplinu", b and not cplinu[0])) if cplstre[b] else cplinu[b - 1]
            if expstre:
                for b in range(blocks):
                    if cplinu[b]: cplexp[b] = r.get(2, q("expstr", b, b == 0 or cplstre[b], CPL))
                    for c in chans: chexp[b][c] = r.get(2, q("expstr", b, b == 0 or cplstre[b], c))
            else:
                if ac > 1 and sum(cplinu): cplexp = T["strategy"][r.get(5, q("frmcplexpstr", cplinu))]
                for c in chans:
                    row = T["strategy"][r.get(5, q("frmchexpstr", c))]
                    for b in range(6): chexp[b][c] = row[b]
            if lfe:
                for b in range(blocks): chexp[b][LFE] = r.get(1, 1 if r.making and b == 0 else q("lfeexpstr"))
            if kind == 0 and (nb == 3 or r.get(1)):
                for c in chans: r.get(5)
            if ahte:
                regs = sum(1 for b in range(6) if cplstre[b] or cplexp[b])
                aht[CPL] = one("aht") if sum(cplinu) == 6 and regs == 1 else 0
                for c in chans_lfe: aht[c] = one("aht") if sum(1 for b in range(6) if chexp[b][c]) == 1 else 0
            if snrstr == 0: coarse = r.get(6, q("csnroffst")); fine = r.get(4, q("fsnroffst"))
            if transe:
                for c in chans:
                    if one("chintransproc"): trans[c] = (r.get(10, q("transprocloc")) * 4, r.get(8)); s.note("transient pre-noise")
            spxatt = [None] * nf
            if spxe:
                for c in chans:
                    if r.get(1): spxatt[c] = r.get(5)
            if nb and one("blkstrtinfoe"): r.get((blocks - 1) * (4 + math.ceil(math.log2(size // 2))))
        f["trans"] = trans
        coef = np.zeros((blocks, nf + lfe, 256)); sw = [[0] * (nf + 1) for _ in range(blocks)]
        dyn = [0, 0]
        spxinu = 0; chinspx = [0] * nf; firstspx = [1] * nf; spxstr = list(DEFSPX); spxco = {}; spxbl = {}
        firstcpl = [1] * nf; firstleak = 1; chincpl = [0] * nf; phase = 0; phs = [0] * 18; cplstr = list(DEFCPL); ecplstr = list(DEFECPL); ecpl = 0
        cplco = {}; cplof = {}; cpls = cple = 0
        endmant = {c: 0 for c in chans}; endmant[LFE] = 7
        exp = {c: [0] * 256 for c in range(nf + 2)}
        ba = {}; snr = {}; fgain = {}; delta = {c: None for c in range(nf + 2)}
        remat = [0] * 4
        hadspx = hadcpl = False
        ahtdata = {}
        begf = ebegf = spxbeg = 0
        for b in range(blocks):
            fresh = b == 0
            if r.making: r.frozen = b > 0 and aht.get(CPL, 0)
            for c in chans: sw[b][c] = r.get(1, q("blksw", b, c)) if blkswe else 0
            at = r.at
            dith = [one("dithflag") if dithe else 1 for c in chans]
            if any(dith): s.note("dither")
            if hasattr(r, "dither"): r.dither(nf, dithe)
            for k in range(2 if ac == 0 else 1):
                if one("dynrnge"): dyn[k] = r.get(8)
                # nothing sent in block 0 means zero, which stands from the start
            if ext:
                if fresh or r.get(1, q("spxstre", all(chexp[b][c] for c in chans) and (not cplinu[b] or (cplstre[b] and cplexp[b])))):
                    spxinu = one("spxinu")
                    if spxinu:
                        chinspx = [1] if ac == 1 else [one("chinspx") for _ in chans]
                        spxstrt = r.get(2, q("spxstrtf")); spxbegf = r.get(3, q("spxbegf", spxstrt)); spxendf = r.get(3, q("spxendf", spxbegf))
                        spxbeg = spxbegf + 2 if spxbegf < 6 else spxbegf * 2 - 3
                        spxend = spxendf + 5 if spxendf < 3 else spxendf * 2 + 3
                        if spxbeg >= spxend or spxstrt >= spxbeg: raise Damaged("spectral extension")
                        if r.get(1, q("spxbndstrce", b and not hadspx)):
                            for k in range(spxbeg + 1, spxend): spxstr[k] = r.get(1, q("spxbndstrc", k, spxend))
                        spxsz = [12]
                        for k in range(spxbeg + 1, spxend):
                            if spxstr[k]: spxsz[-1] += 12
                            else: spxsz.append(12)
                        s.note("spectral extension"); hadspx = True
                    else: chinspx = [0] * nf; firstspx = [1] * nf
                spxnew = r.making and (fresh or spxmark != (spxinu, spxbeg if spxinu else 0, spxinu and tuple(spxsz))); spxmark = (spxinu, spxbeg if spxinu else 0, spxinu and tuple(spxsz))
                if spxinu:
                    for c in chans:
                        if chinspx[c]:
                            new = 1 if firstspx[c] else r.get(1, 1 if r.making and len(spxco[c]) != len(spxsz) else q("spxcoe", spxnew)); firstspx[c] = 0
                            if new:
                                bl = r.get(5, q("spxblnd")); ms = r.get(2, q("mstrspxco")); co = []; mid = spxtab(spxbeg); nb_ = []
                                for z in spxsz:
                                    e = r.get(4, q("spxcoexp")); m = r.get(2)
                                    co.append((m / 4 if e == 15 else (m + 4) / 8) / 2.0 ** (e + 3 * ms))
                                    nb_.append(min(1.0, max(0.0, (mid + z / 2) / spxtab(spxend) - bl / 32))); mid += z
                                spxco[c] = co; spxbl[c] = nb_
                        else: firstspx[c] = 1
            else:
                cplstre[b] = r.get(1, 1 if r.making and fresh else q("cplstre", 1))
                if fresh and not cplstre[b]: raise Damaged("coupling strategy missing")
                cplinu[b] = (r.get(1, q("cplinu", False)) if cplstre[b] else cplinu[b - 1])
                if r.making: assert not (ac < 2 and cplinu[b])
            if cplstre[b]:
                old = (cpls, cple)
                if cplinu[b]:
                    ecpl = one("ecplinu") if ext else 0
                    if ext and ac == 2: chincpl = [1, 1]
                    else: chincpl = r.pair(nf) if r.making else [r.get(1) for _ in chans]
                    if sum(chincpl) < 2 and not ext: raise Damaged("fewer than two channels in coupling")
                    if ecpl:
                        s.note("enhanced coupling")
                        ebegf = r.get(4, q("ecplbegf"))
                        lo = ebegf * 2 if ebegf < 3 else ebegf + 2 if ebegf < 13 else ebegf * 2 - 10
                        hi = (spxbegf + 5 if spxbegf < 6 else spxbegf * 2) if spxinu else r.get(4, q("ecplendf")) + 7
                        if lo >= hi: raise Damaged("enhanced coupling")
                        if r.get(1):
                            for k in range(max(9, lo + 1), hi): ecplstr[k] = r.get(1)
                        cpls, cple = ECPLSUB[lo], ECPLSUB[hi]
                        cplsz = []
                        for k in range(lo, hi):
                            z = ECPLSUB[k + 1] - ECPLSUB[k]
                            if k > lo and k > 8 and ecplstr[k]: cplsz[-1] += z
                            else: cplsz.append(z)
                    else:
                        if ac == 2: phase = one("phsflginu")
                        begf = r.get(4, q("cplbegf", spxbegf if ext and spxinu else None))
                        if ext and spxinu: endf = spxbegf - 2 if spxbegf < 6 else spxbegf * 2 - 7
                        else: endf = r.get(4, q("cplendf", begf))
                        ns = 3 + endf - begf
                        if ns < 1: raise Damaged("coupling")
                        if not ext: cplstr = [0] * 18
                        if not ext or r.get(1, q("cplbndstrce", b and not hadcpl)):
                            for k in range(begf + 1, begf + ns): cplstr[k] = r.get(1)
                        cpls = 37 + 12 * begf; cple = 37 + 12 * (endf + 3)
                        cplsz = []
                        for k in range(begf, begf + ns):
                            if k > begf and cplstr[k]: cplsz[-1] += 12
                            else: cplsz.append(12)
                        s.note("coupling"); hadcpl = True
                else: chincpl = [0] * nf; firstcpl = [1] * nf; firstleak = 1; phase = 0; ecpl = 0
            cc = 0
            if cplinu[b]:
                if ecpl: r.get(1)
                seenfirst = False
                stale = lambda c: cplof.get(c) != (ecpl, len(cplsz))  # coordinates for other bands cannot be used again (4.5)
                for c in chans:
                    if not chincpl[c]: firstcpl[c] = 1; continue
                    need = firstcpl[c]; firstcpl[c] = 0
                    if ecpl:
                        p1 = 1 if need else r.get(1, 1 if r.making and stale(c) else None)
                        rs = 0 if not seenfirst else 1 if need else r.get(1)
                        if p1:
                            cplco[c] = []
                            for _ in cplsz:
                                v = r.get(5, q("ecplamp"))
                                cplco[c].append(0.0 if v == 31 else (0x20 if v == 0 else (0x1b, 0x17, 0x13, 0x10)[(v - 1) % 4]) / 32 / 2 ** ((v - 1) // 4 if v else 0))
                        if rs:
                            for _ in range(9 * (len(cplsz) - 1)): r.get(1)
                        if seenfirst: r.get(1)
                        seenfirst = True
                    else:
                        new = 1 if ext and need else r.get(1, 1 if r.making and (need or stale(c)) else q("cplcoe"))
                        if new:
                            cc = 1
                            ms = r.get(2, q("mstrcplco")); cplco[c] = []
                            for _ in cplsz:
                                e = r.get(4, q("cplcoexp")); m = r.get(4)
                                cplco[c].append((m / 16 if e == 15 else (m + 16) / 32) / 2.0 ** (e + 3 * ms) * 8)
                        elif need: raise Damaged("coupling coordinates missing")
                for c in chans:
                    if chincpl[c]: cplof[c] = (ecpl, len(cplco[c]))
                if ac == 2 and phase and cc:
                    phs = [r.get(1) for _ in cplsz]; s.note("phase flags")
            if ac == 2:
                if (ext and fresh) or r.get(1, 1 if r.making and fresh else q("rematstr")):
                    if cplinu[b]:
                        if ecpl: n = 0 if ebegf == 0 else 1 if ebegf == 1 else 2 if ebegf == 2 else 3 if ebegf < 5 else 4
                        else: n = 2 if begf == 0 else 3 if begf < 3 else 4
                    elif spxinu: n = 3 if spxbegf < 2 else 4
                    else: n = 4
                    remat = [r.get(1) for _ in range(n)] + [0] * (4 - n)
                elif fresh: raise Damaged("rematrixing")
            if not ext:
                if cplinu[b]: cplexp[b] = r.get(2, q("expstr", b, fresh or not cplinu[b - 1] or (cplstre[b] and old != (cpls, cple)), CPL))
                for c in chans: chexp[b][c] = r.get(2, q("expstr", b, fresh or (cplstre[b] and r.touched(c, chincpl, cpls)), c))
                if lfe: chexp[b][LFE] = r.get(1, 1 if r.making and fresh else q("lfeexpstr"))
            if r.making: r.touched(None, chincpl, cpls)
            for c in chans:
                if chexp[b][c]:
                    if chincpl[c]: endmant[c] = cpls
                    elif chinspx[c]: endmant[c] = spxtab(spxbeg)
                    else:
                        w = r.get(6, q("chbwcod", c))
                        if w > 60: raise Damaged("bandwidth")
                        endmant[c] = (w + 12) * 3 + 37
                elif fresh: raise Damaged("exponents missing")
                if chincpl[c] and endmant[c] != cpls: raise Damaged("old exponents for another bandwidth")
                if chinspx[c] and not chincpl[c] and endmant[c] != spxtab(spxbeg): raise Damaged("old exponents for another bandwidth")
            if cplinu[b] and cplexp[b]:
                first = r.get(4, q("cplabsexp")) * 2
                s.exponents(r, exp[CPL], first, cpls, cplexp[b], (cple - cpls) // {1: 3, 2: 6, 3: 12}[cplexp[b]])
            for c in chans:
                if chexp[b][c]:
                    first = r.get(4, q("absexp")); exp[c][0] = first; e = endmant[c]
                    s.exponents(r, exp[c], first, 1, chexp[b][c], {1: (e - 1) // 3, 2: (e + 2) // 6, 3: (e + 8) // 12}[chexp[b][c]])
                    r.get(2)
            if lfe and chexp[b][LFE]:
                first = r.get(4, q("absexp")); exp[LFE][0] = first
                s.exponents(r, exp[LFE], first, 1, 1, 2)
            if bamode:
                if r.get(1, 1 if r.making and fresh else q("baie")):
                    ba = dict(sdecay=SLOWDEC[r.get(2)], fdecay=FASTDEC[r.get(2)], sgain=SLOWGAIN[r.get(2)], dbknee=DBPB[r.get(2)], floor=FLOOR[r.get(3, q("floorcod"))])
                elif fresh: raise Damaged("bit allocation")
            else: ba = dict(sdecay=SLOWDEC[2], fdecay=FASTDEC[1], sgain=SLOWGAIN[1], dbknee=DBPB[2], floor=FLOOR[7])
            who = ([CPL] if cplinu[b] else []) + list(chans_lfe)
            turned = r.making and cplinu[b] and (fresh or not cplinu[b - 1])  # nothing of the coupling channel may come from before (4.5)
            if snrstr == 0:
                for c in who: snr[c] = fine
            elif (ext and fresh) or r.get(1, 1 if r.making and (fresh or turned or any(c not in snr for c in who)) else q("snroffste")):
                coarse = r.get(6, q("csnroffst"))
                if snrstr == 1:
                    v = r.get(4, q("fsnroffst"))
                    for c in range(nf + 2): snr[c] = v
                else:
                    for c in who:
                        snr[c] = r.get(4, q("fsnroffst"))
                        if not ext: fgain[c] = (r.get(3) + 1) * 128
            elif fresh: raise Damaged("offsets")
            if ext:
                if frmfg and r.get(1, 1 if turned and not fresh else q("fgaincode")):
                    for c in who: fgain[c] = (r.get(3) + 1) * 128
                else:
                    if fresh or not frmfg: fgain = {c: 0x280 for c in range(nf + 2)}
                if kind == 0 and r.get(1): r.get(10)
            if cplinu[b]:
                if (ext and firstleak) or r.get(1, 1 if r.making and firstleak else q("cplleake")):
                    leaks = (r.get(3) * 256 + 768, r.get(3) * 256 + 768)
                elif firstleak: raise Damaged("leaks")
                firstleak = 0
            if fresh: delta = {c: None for c in range(nf + 2)}; active = {c: False for c in range(nf + 2)}
            if dba and r.get(1, 1 if (turned and not fresh) or (r.making and cplstre[b] and active[CPL]) else q("deltbaie")):
                w = {c: r.get(2, q("deltbae", b, delta[c], c == CPL)) for c in who if c != LFE}
                for c in w:
                    if w[c] == 3: raise Damaged("delta bit allocation")
                    if w[c] == 2: active[c] = False  # what was sent before stays, for a later "reuse"
                    if w[c] == 0: active[c] = delta[c] is not None
                    if w[c] == 1:
                        n = r.get(3, q("deltnseg")) + 1; seg = []; s.note("delta bit allocation"); room = 49 - (MASKTAB[cpls] if c == CPL else 0)
                        for _ in range(n):
                            o = r.get(5, r.making and range(min(room, 10) + 1)); room -= o
                            l = r.get(4, r.making and range(min(room, 10) + 1)); room -= l
                            seg.append((o, l, r.get(3)))
                        delta[c] = seg; active[c] = True
            if skipe and one("skiple"):
                for _ in range(r.get(9, range(12))): r.get(8)
            # mantissas
            m = Mantissas(r)
            got = False
            none = coarse == 0 and all(snr[c] == 0 for c in who)
            cplval = None
            order = []
            for c in chans_lfe:
                order.append(c)
                if c < nf and cplinu[b] and chincpl[c] and not got: order.append(CPL); got = True
            line = {}
            for c in order:
                lo, hi = (cpls, cple) if c == CPL else (0, endmant[c])
                second = aht.get(c, 0)
                if not second or fresh:
                    off = (((coarse - 15) << 4) + snr[c]) << 2
                    bap = [0] * 256 if none else allocate(exp[c], lo, hi, ba, fgain[c], off, fs, active[c] and delta[c], leaks if c == CPL else (0, 0), c == LFE,
                                                          T["hebaptab" if second else "baptab"])
                if second:
                    if fresh: ahtdata[c] = adaptive(r, bap, lo, hi); s.note("adaptive hybrid transform")
                    v = ahtdata[c][b].copy()
                else:
                    v = np.zeros(256)
                    for k in range(lo, hi):
                        if bap[k]: v[k] = m.get(bap[k])
                v[lo:hi] /= 2.0 ** np.array(exp[c][lo:hi])
                line[c] = v
            for c in chans_lfe:
                x = coef[b][c]
                x[:endmant[c]] = line[c][:endmant[c]]
                if c < nf and chincpl[c]:
                    k = cpls
                    for i, z in enumerate(cplsz):
                        g = cplco[c][i]
                        if not ecpl and ac == 2 and c == 1 and phase and phs[i]: g = -g
                        x[k:k + z] = line[CPL][k:k + z] * g; k += z
            if ac == 2:
                top = min(endmant[0], endmant[1])
                for i, (lo, hi) in enumerate(((13, 25), (25, 37), (37, 61), (61, 253))):
                    if remat[i] and lo < top:
                        hi = min(hi, top); l, rr = coef[b][0][lo:hi].copy(), coef[b][1][lo:hi].copy()
                        coef[b][0][lo:hi] = l + rr; coef[b][1][lo:hi] = l - rr
            if spxinu:
                for c in chans:
                    if chinspx[c]: s.extend(coef[b][c], spxstrt, spxbeg, spxsz, spxco[c], spxbl[c], spxatt[c])
            for c in chans_lfe:
                if s.drc: 
                    g = dyn[1] if ac == 0 and c == 1 else dyn[0]
                    coef[b][c] *= gain_word(g)
                if c < nf and sw[b][c]: s.note("short blocks")
        f["used"] = r.at
        if r.at > size * 8 - 18: raise Damaged("too many bits: %d of %d" % (r.at, size * 8 - 18))
        return f, coef, sw

    def mixing(s, r, f, ac, lfe, kind, nb, blocks):
        if ac > 2: f["dmixmod"] = r.get(2)
        if ac & 1 and ac > 2: f["cmixes"] = (r.get(3), r.get(3))
        if ac & 4: f["smixes"] = (r.get(3), r.get(3))
        if lfe and r.get(1): f["lfemix"] = r.get(5)
        if kind == 0:
            for _ in range(3 if ac == 0 else 2):
                if r.get(1): r.get(6)
            d = r.get(2)
            if d == 1: r.get(5)
            if d == 2: r.get(12)
            if d == 3:
                n = r.get(5, range(4)) + 2; at = r.at
                for _ in range(8 * n): r.get(1)
            if ac < 2:
                for _ in range(2 if ac == 0 else 1):
                    if r.get(1): r.get(14)
            if r.get(1):
                if nb == 0: r.get(5)
                else:
                    for _ in range(blocks):
                        if r.get(1): r.get(5)

    def extend(s, x, strt, beg, sizes, co, noise, att):
        a, e = spxtab(strt), spxtab(beg)
        src, dst = a, e
        wrap = []
        for z in sizes:
            w = src + z > e
            if w: src = a
            wrap.append(w)
            for _ in range(z):
                if src == e: src = a
                x[dst] = x[src]; dst += 1; src += 1
        if att is not None:
            t = [2.0 ** (-(att + 1) * k / 15) for k in (1, 2, 3, 2, 1)]
            at = e
            for i, z in enumerate(sizes):
                if i == 0 or wrap[i]: x[at - 2:at + 3] *= t
                at += z
            s.note("spectral extension with attenuation")
        at = e
        for z, g, n in zip(sizes, co, noise):
            x[at:at + z] *= g * 32 * math.sqrt(1 - n); at += z

    def sound(s, f, coef, sw, key=0):
        out = np.zeros((coef.shape[1], 256 * len(coef)))
        for c in range(coef.shape[1]):
            d = s.delay.setdefault((key, c), np.zeros(256))
            for b in range(len(coef)):
                x = inverse(coef[b][c], sw[b][c])
                out[c, 256 * b:256 * b + 256] = 2 * (x[:256] + d); d = x[256:]
            s.delay[(key, c)] = d
        return out


def frames(data):
    """Splits a stream of whole frames."""
    at = 0
    while at + 8 <= len(data):
        if data[at:at + 2] != b"\x0b\x77": raise Damaged("no sync word at %d" % at)
        if data[at + 5] >> 3 > 10: n = ((data[at + 2] & 7) << 8 | data[at + 3]) * 2 + 2
        else: n = T["frames"][data[at + 4] & 63][1 + (2, 1, 0)[data[at + 4] >> 6]] * 2
        yield data[at:at + n]; at += n


if __name__ == "__main__":
    d = Decoder(drc="--drc" in sys.argv); out = []
    for i, fr in enumerate(frames(open(sys.argv[2], "rb").read())):
        if "--most" in sys.argv and i >= int(sys.argv[sys.argv.index("--most") + 1]): break
        f, c, sw = d.frame(Bits(fr))
        if i == 0 or "-v" in sys.argv: print({k: v for k, v in f.items()}, file=sys.stderr)
        out.append(d.sound(f, c, sw))
    np.concatenate(out, 1).T.astype("<f4").tofile(sys.argv[3])
    print(json.dumps(d.seen))
