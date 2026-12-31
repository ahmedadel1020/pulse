"""7.1 and other sets of speakers: sevenone.py OUT SEED FRAMES MAP. A 5.1 frame and one that belongs to it, whose channel map is MAP;
OUT.f32 gets the channels of both, one frame after the other in each sample."""
import random, sys, numpy as np
import model, make
LONG = len(sys.argv) > 5  # only long transforms: ffmpeg mixes up the overlap of frames that belong together otherwise
MAPS = {"rear": (2, 0, 0x0200), "sides+rear": (6, 0, 0x1a00), "back": (1, 0, 0x0100), "wide": (2, 0, 0x0400), "high": (2, 0, 0x0010), "all": (6, 0, 0x0600), "plain": (1, 1, None)}
def write(out, seed, n, which):
    rng = random.Random(seed); a, b = model.Decoder(), model.Decoder(); data = []; pcm = []
    ac, lfe, bits = MAPS[which]
    for i in range(n):
        first = {"blkswe": 0} if LONG else {"first": 1, "blkswe": 1} if i == 0 else {}
        base = dict(ext=1, calm=1, nofour=1, fscod=0, numblkscod=3, addbsie=0, snr=20, **first)
        x, f, c, s = make.one(rng, dict(base, acmod=7, lfeon=1), a)
        y, g, d, t = make.one(rng, dict(base, acmod=ac, lfeon=lfe, strmtyp=1, chanmape=int(bits is not None), chanmap=bits or 0), b)
        data += [x, y]; pcm.append(np.concatenate([a.sound(f, c, s), b.sound(g, d, t)]))
    open(out, "wb").write(b"".join(data)); np.concatenate(pcm, 1).T.astype("<f4").tofile(out + ".f32")
if __name__ == "__main__": write(sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4])
