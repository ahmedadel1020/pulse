"""Every entry of every vector table through ffmpeg: which ones come out otherwise."""
import numpy as np, model, random, subprocess, math, frame, make, sys
orig = model.adaptive; want = {}
c = np.cos(np.arange(6)[None, :] * (2 * np.arange(6)[:, None] + 1) * math.pi / 12) * math.sqrt(2); c[:, 0] = 1
rec = []
def ad(r, heb, a, e):
    r.get(2, 0); out = np.zeros((6, 256)); got = []
    for k in range(a, e):
        h = heb[k]
        if h == 0: continue
        if h < 8: i = r.get(model.VQ_BITS[h - 1]); out[:, k] = model.VQ[h - 1][i]; got.append((k, h, i)); continue
        for j in range(6): r.get(model.HBITS[h], 0)
    rec.append(got); return c @ out
model.adaptive = ad
seen = {}; theirs = {}
for seed in range(int(sys.argv[1]), int(sys.argv[2])):
    rng = random.Random(seed); rec.clear()
    o = dict(ext=1, acmod=1, lfeon=0, fscod=0, numblkscod=3, snr=rng.randrange(14, 22), calm=1, ahte=1, aht=1, p_static=1, p_spx=0, spxinu=0, blkswe=0, deltbaie=0, expstre=1, transproce=0)
    model_o = dict(o); dec = model.Decoder()
    model_o["calm"] = 1
    b, f, co, sw = make.one(rng, model_o, dec)
    if not rec: continue
    n = "/dev/shm/g/vq%d" % seed; open(n, "wb").write(b)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-drc_scale", "0", "-f", "eac3", "-i", n, "-f", "f32le", n + ".ff"])
    ff = np.fromfile(n + ".ff", "<f4").astype("f8")
    ks = rec[-1]; d = model.Decoder().sound(f, co, sw)[0] - ff
    B = []
    # the exponent of a bin, from what the model made of it
    for k, h, i in ks:
        v = c @ model.VQ[h - 1][i]; sc = np.median(co[:, 0, k] / v)
        for j in range(6):
            w = np.zeros(256 * 7)
            for bl in range(6):
                X = np.zeros(256); X[k] = c[bl, j] * sc; w[256 * bl:256 * bl + 512] += 2 * model.inverse(X, 0)
            B.append(w[:1536])
    if not B: continue
    s, *_ = np.linalg.lstsq(np.array(B).T, d, rcond=1e-9); s = s.reshape(-1, 6) * 32768
    for (k, h, i), z in zip(ks, s):
        theirs.setdefault((h, i), []).append(model.VQ[h - 1][i] * 32768 - z)
    for (k, h, i), z in zip(ks, s): seen.setdefault((h, i), []).append(float(abs(z).max()))
for h in range(1, 8):
    e = [i for hh, i in seen if hh == h]; print("hebap", h, "entries tried", len(e), "of", len(model.VQ[h - 1]), "different", sorted(i for i in e if min(seen[(h, i)]) > 1000)[:40], "median", round(float(np.median([min(v) for (hh, _), v in seen.items() if hh == h])), 1))
print("what comes out for hebap 4:")

A = np.array(model.VQ[3]) * 32768
for i in range(32):
    m = np.median(np.array(theirs[(4, i)]), 0); q = abs(A - m).max(1); j = int(np.argmin(q)); print(i, "->", j, int(q[j]), end="; ")
print()
B5 = np.array(model.VQ[4]) * 32768; m = np.median(np.array(theirs[(4, 31)]), 0); print(m.round(), int(np.argmin(abs(B5 - m).max(1))))
