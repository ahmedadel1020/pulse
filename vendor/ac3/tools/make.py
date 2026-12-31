"""Random streams from the model: make.py OUT SEED KIND [name=value ...]; prints what the stream has in it."""
import json, random, sys
import numpy as np
import model, frame
from model import Maker, Decoder, Damaged

class Dice(Maker):
    def __init__(s, rng, o): super().__init__(rng); s.o = o; s.last = {}; s.base = rng.uniform(6, 11); s.slope = rng.uniform(0.01, 0.06); s.frozen = False
    def p(s, x): return 1 if s.rng.random() < x else 0
    def step(s, e, k):
        t = min(22, s.base + s.slope * k)
        w = [(d, 2.0 ** (-abs(e + d - t) / 2)) for d in range(-2, 3) if 0 <= e + d <= 24]
        return s.rng.choices([d for d, _ in w], [x for _, x in w])[0]
    def pair(s, n):
        while True:
            v = [s.rng.randrange(2) for _ in range(n)]
            if n == 2: v = [1, 1]
            if sum(v) > 1: break
        for x in v: s.get(1, x)
        return v
    def touched(s, c, inn, at):
        if c is None: s.last = {i: (x, x and at) for i, x in enumerate(inn)}; return False
        return s.last.get(c) != (inn[c], inn[c] and at)
    def choose(s, name, *a):
        o, r = s.o, s.rng
        # new parameters after block 0 mean nothing to a coupling channel with the hybrid transform, but ffmpeg mutes lines by them
        if o.get("nofour") and s.frozen and name in ("cplleake", "snroffste", "baie", "fgaincode", "deltbaie"): return 0
        if name in o and not callable(o[name]):
            v = o[name]; return r.choice(v) if isinstance(v, (list, tuple, range)) else v
        calm = o.get("calm", 1)
        if name == "ext": return o["ext"]
        if name == "bsid": return 16 if o["ext"] else 8
        if name == "frmsiz": return 2047
        if name == "strmtyp" or name == "substreamid": return 0
        if name == "dithflage": return 1 if calm else None
        if name == "dithflag": return 0 if calm else None
        if name in ("transproce", "ecplinu", "spxe", "chanmape", "blkstrtinfoe"): return s.p(o.get("p_" + name, 0))
        if name == "expstr":
            b, need, c = a
            if o["static"].get(c) and not need: return 0
            return r.choice([1, 1, 2, 3]) if need or s.p(0.35) else 0
        if name in ("frmcplexpstr", "frmchexpstr"): return 0 if s.p(0.5) else None
        if name == "lfeexpstr": return 0 if o["static"].get("lfe") else s.p(0.4)
        if name == "cplstre": return 0 if o.get("steady") or not a[0] else s.p(0.3)
        # in E-AC-3 ffmpeg forgets the usual fast gain of a coupling channel that is not there in block 0
        if name == "cplinu": return 0 if o["acmod"] < 2 or a[0] else s.p(o.get("p_cpl", 0.7))
        if name == "spxstre": return s.p(0.4) if a[0] else 0
        if name == "spxinu": return s.p(o.get("p_spx", 0.6))
        if name == "chinspx": return s.p(0.8)
        if name == "spxbegf": return range(max(0, a[0] - 1), 6 if o.get("calm", 1) else 8)
        if name == "spxendf":
            beg = a[0] + 2 if a[0] < 6 else a[0] * 2 - 3
            return [e for e in range(8) if (e + 5 if e < 3 else e * 2 + 3) >= beg + 2]
        if name == "spxbndstrce": return 1 if calm or a[0] else None  # ffmpeg takes the default only in block 0
        if name == "cplbndstrce": return 1 if a[0] else None
        if name == "spxbndstrc": return 1 if calm and a[0] == a[1] - 1 else None
        if name == "spxblnd": return 31 if calm else None
        if name == "spxcoe": return 1 if a[0] else None
        if name in ("spxcoexp",): return range(5, 11)
        if name in ("mstrcplco", "mstrspxco"): return [0, 0, 0, 1]
        if name == "cplcoexp": return range(1, 7)
        if name == "cplbegf":
            if a[0] is not None:
                e = a[0] - 2 if a[0] < 6 else a[0] * 2 - 7
                return range(0, max(0, e + 2) + 1)
            return range(0, 16)
        if name == "cplendf": return range(max(0, a[0] - 2), 16)
        if name == "chbwcod": return range(61)
        if name == "cplabsexp": return range(8, 12)  # louder ones leave the 24 bits that ffmpeg counts in
        if name == "absexp": return range(int(s.base), int(s.base) + 6)
        if name == "baie": return s.p(0.3)
        if name == "snroffste": return s.p(0.3)
        if name == "csnroffst": return max(int(bool(o.get("nofour"))), min(63, r.randint(o["snr"] - 3, o["snr"] + 3)))  # with 0 here and for one channel, ffmpeg gives that channel no bits; the standard asks for 0 in all
        if name == "deltbaie": return s.p(0.2)
        if name == "deltbae": return [1, 2] if a[1] is None or a[2] else [0, 1, 2]
        if name == "deltnseg": return range(4)
        if name == "skiple": return s.p(0.1)
        if name == "addbsie" or name == "mixmdate" or name == "infomdate": return s.p(0.3)
        if name == "gaqmod": return range(4)
        if name == "aht": return s.p(0.8)
        if name == "ahte": return s.p(o.get("p_aht", 0.6))
        if name == "chintransproc": return s.p(0.5)
        if name == "snroffststr": return 0  # ffmpeg reads the others in another way than the standard
        if name == "blksw": return int(a[1] == 0) if o.get("first") and a[0] == 0 else s.p(0.25)
        return None

def one(rng, o, dec):
    """One frame; the offset falls until everything fits."""
    o = dict(o); most = o.get("most", 4000); empty = 0
    while True:
        st = {}
        if rng.random() < o.get("p_static", 0.6): st = {c: rng.random() < 0.8 for c in range(8)}; st["lfe"] = rng.random() < 0.8
        o["static"] = st; o["steady"] = rng.random() < 0.6
        d = Dice(rng, o)
        keep = {k: v.copy() for k, v in dec.delay.items()}
        try: f, c, sw = dec.frame(d)
        except Damaged as e:
            dec.delay = keep
            if "empty bin" in str(e): 
                empty += 1
                if empty > 6: o["ahte"] = 0
                elif o["snr"] < 50: o["snr"] += 4
                continue
            if "too many bits" not in str(e): raise
            o["snr"] -= 4 if o["snr"] > 4 else 0
            if o["snr"] <= 4: o["snr"] = rng.randrange(1, 5); o["acmod_"] = 0
            continue
        size = f["size"]
        if o["ext"]:
            size = (f["used"] + 18 + 15) // 16 * 2 + rng.choice([0, 0, 2, 40])
            if size > most:
                o["snr"] = max(1, o["snr"] - 3); continue
            i = next(i for i, (n, v) in enumerate(d.v) if n == 11); d.v[i] = (11, size // 2 - 1); f["size"] = size
        b = frame.seal(d.bytes(size))
        return b, f, c, sw

def stream(seed, o, n):
    rng = random.Random(seed); dec = Decoder(drc=o.get("drc", False)); out = []; pcm = []
    for i in range(n):
        # ffmpeg spoils one block where long and short transforms first stand side by side; in the silent block 0 nobody hears it
        b, f, c, sw = one(rng, dict(o, first=1, blkswe=1) if i == 0 else o, dec)
        out.append(b); pcm.append(dec.sound(f, c, sw))
    return b"".join(out), np.concatenate(pcm, 1).T.astype("<f4"), dec.seen, f

if __name__ == "__main__":
    o = dict(x.split("=") for x in sys.argv[4:]); o = {k: float(v) if k.startswith("p_") else int(v) for k, v in o.items()}
    rng = random.Random(sys.argv[2])
    n = o.pop("n", 12)
    o.setdefault("ext", int(sys.argv[3] == "eac3")); o.setdefault("acmod", rng.randrange(8)); o.setdefault("lfeon", rng.randrange(2)); o.setdefault("fscod", rng.randrange(3))
    if o["ext"]: o.setdefault("numblkscod", rng.choice([0, 1, 2, 3, 3, 3])); o.setdefault("snr", rng.randrange(10, 40))
    else: o.setdefault("frmsizecod", rng.randrange(20, 38)); o.setdefault("snr", rng.randrange(20, 45))
    data, pcm, seen, f = stream(sys.argv[2] + "x", o, n)
    open(sys.argv[1], "wb").write(data); pcm.tofile(sys.argv[1] + ".f32")
    print(json.dumps(dict(o, bytes=len(data), channels=pcm.shape[1], seen=seen)))
