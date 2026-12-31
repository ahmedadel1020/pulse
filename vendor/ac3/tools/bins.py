"""bins.py STREAM: ffmpeg's spectral lines, taken back out of its sound, against the model, by the kind of quantizer that made them.
Only for streams of long blocks: there the windowed transform is orthogonal, and the lines come back exactly."""
import subprocess, sys, numpy as np, model
f = sys.argv[1]; most = int(sys.argv[2]) if len(sys.argv) > 2 else 1 << 60
S = np.array([2 * model.inverse(np.eye(256)[k], 0) for k in range(256)]); S /= (S ** 2).sum(1)[:, None]
kinds = []; oad = model.adaptive; heb = {}
def ad(r, h, a, e): heb[sys._getframe(1).f_locals['c']] = (a, e, list(h)); return oad(r, h, a, e)
model.adaptive = ad
d = model.Decoder(); lines = []; hebs = []; info = []
for i, fr in enumerate(model.frames(open(f, "rb").read())):
    if i >= most: break
    heb.clear(); fi, c, sw = d.frame(model.Bits(fr)); assert not np.any(sw); lines.append(c); hebs.append(dict(heb)); info.append(fi)
c = np.concatenate(lines); n = c.shape[1]
subprocess.run(["ffmpeg", "-v", "error", "-y", "-drc_scale", "0", "-i", f, "-f", "f32le", "/dev/shm/g/bins"])
x = np.fromfile("/dev/shm/g/bins", "<f4").reshape(-1, n).astype("f8")[:, [0, 2, 1, 4, 5, 3] if n == 6 else list(range(n))]
got = np.zeros_like(c[:-1])
for b in range(len(got)): got[b] = (S @ x[256 * b:256 * b + 512]).T
e = abs(got - c[:-1]) * 32768
print("lines of all channels: within a thousandth of a step", round(float((e < 1e-3).mean()), 4), "within a tenth", round(float((e < .1).mean()), 4))
# the LFE channel and, below the coupling, the others: by quantizer
tot = {}
for fr, h in enumerate(hebs):
    if (fr + 1) * 6 > len(got): break
    for c0, (a, en, q) in h.items():
        if a > 0: continue  # the coupling channel is in several others
        for k in range(a, en):
            # below 13 there is no sum and difference; the dip of the extension reaches two lines below its start
            if n == 2 and k >= 13 or k >= en - 2 and c0 < n - 1: continue
            tot.setdefault(("LFE" if c0 == n - 1 and n == 6 else "full", q[k]), []).append(e[6 * fr:6 * fr + 6, c0, k].max())
for k in sorted(tot): print(k, len(tot[k]), "highest difference in steps: %.4f" % max(tot[k]))
