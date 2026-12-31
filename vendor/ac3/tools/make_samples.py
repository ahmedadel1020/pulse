"""samples.blood, the test streams: small random frames from make.py and what the model makes of them.
make_samples.py > ../samples.blood"""
import random, sys, numpy as np
import model, make, frame

def stream(seed, o, n):
    data, pcm, seen, f = make.stream(seed, dict(dict(calm=1), **o), n)
    return data, pcm, seen
def more_channels(seed):
    """5.1 and a dependent frame with the rear pair: together 7.1."""
    rng = random.Random(seed); a, b = model.Decoder(), model.Decoder(); out = []; pcm = []
    for i in range(2):
        x, f, c, s = make.one(rng, dict(ext=1, calm=1, acmod=7, lfeon=1, fscod=0, numblkscod=0, snr=2, p_cpl=1, addbsie=0), a)
        y, g, d, t = make.one(rng, dict(ext=1, calm=1, acmod=2, lfeon=0, fscod=0, numblkscod=0, snr=4, strmtyp=1, chanmape=1, chanmap=0x0200, compre=0, p_spx=0, addbsie=0), b)
        out += [x, y]; pcm.append(np.concatenate([a.sound(f, c, s), b.sound(g, d, t)]))
    return b"".join(out), np.concatenate(pcm, 1).T, {}
S = {
    "T_SURROUND": stream(3, dict(ext=0, acmod=7, lfeon=1, fscod=0, frmsizecod=16, snr=10, addbsie=0, skiple=0, xbsi1e=0), 2),
    "T_STEREO": stream(5, dict(ext=0, acmod=2, lfeon=0, fscod=1, frmsizecod=11, snr=14, p_cpl=1, addbsie=0), 2),
    "T_HYBRID": stream(9, dict(ext=1, acmod=1, lfeon=1, fscod=2, numblkscod=3, snr=8, p_aht=1, p_spx=1, calm=1, p_static=1, mixmdate=0), 2),
    "T_EXTENDED": stream(12, dict(ext=1, acmod=2, lfeon=0, fscod=0, numblkscod=1, snr=8, p_spx=1, p_cpl=1, mixmdate=0), 3),
    "T_ENHANCED": stream(21, dict(ext=1, acmod=3, lfeon=0, fscod=0, numblkscod=1, snr=6, p_spx=0, spxinu=0, p_cpl=1, ecplinu=1, ecplbegf=3, ecplendf=5, addbsie=0), 2),
    "T_OFFSETS": stream(23, dict(ext=1, acmod=5, lfeon=1, fscod=0, numblkscod=2, snr=8, snroffststr=[1, 2], p_spx=0, addbsie=0), 2),
    "T_REAR": more_channels(31),
}
print("/// Random frames that use the tools of the format, made by `tools/make.py`, and the sound that `tools/model.py` makes of them.\nnamespace ac3\n")
for k, (data, pcm, seen) in S.items():
    print("/// %d bytes, %d channels in the order of the stream: %s." % (len(data), pcm.shape[1], ", ".join(sorted(seen)) or "a frame that stands alone and one that belongs to it, twice"))
    print("const %s: str = \"%s\"" % (k, data.hex()))
    # for each channel eight samples, and the mean square
    at = [int(len(pcm) * (2 * i + 1) / 16) + 3 for i in range(8)]
    v = [float(pcm[t, c]) for c in range(pcm.shape[1]) for t in at]
    print("const %s_AT: [u64; 8] = %s" % (k, at))
    print("const %s_SOUND: [f32; %d] = [%s]" % (k, len(v), ", ".join("%.7g" % x if "." in "%.7g" % x and "e" not in "%.7g" % x else "%.10f" % x for x in v)))
    print("const %s_POWER: [f32; %d] = [%s]\n" % (k, pcm.shape[1], ", ".join("%.10f" % float((pcm[:, c].astype("f8") ** 2).mean()) for c in range(pcm.shape[1]))))
print({k: (len(v[0]), v[2]) for k, v in S.items()}, file=sys.stderr)
