#!/usr/bin/env python3
"""Small files for the fuzzer: seeds.py DIR. All tools of the format, elementary streams and the same in MP4 and Matroska."""
import os, random, subprocess, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import make, sevenone
D = sys.argv[1]; os.makedirs(D, exist_ok=True)
for i in range(40):
    r = random.Random(i); ext = i % 4 != 0
    o = dict(ext=int(ext), calm=i % 3 == 0, acmod=i % 8, lfeon=i // 8 % 2, fscod=r.randrange(3), snr=r.randrange(4, 30), p_transproce=0.2, p_blkstrtinfoe=0.3)
    if ext:
        o.update(numblkscod=r.choice([0, 1, 2, 3, 3]), snroffststr=[0, 1, 2], frmsizecod=0)
        if o["acmod"] > 1 and i % 5 == 0: o.update(p_ecplinu=0.7, ecplbegf=range(5), ecplendf=range(4, 16))
    else: o.update(frmsizecod=r.randrange(14, 30))
    while True:
        try: d = make.stream("seed%d" % i, o, 4)[0]; break
        except make.Damaged: o["ecplbegf"] = 0
    k = "eac3" if ext else "ac3"; f = "%s/s%02d.%s" % (D, i, k); open(f, "wb").write(d)
    if i % 4 < 2:
        for e in ("mp4", "mkv") if i % 8 < 4 else ("mov", "mka"): subprocess.run(["ffmpeg", "-v", "fatal", "-y", "-f", k, "-i", f, "-c", "copy", "%s/s%02d.%s" % (D, i, e)])
for i, m in enumerate(sevenone.MAPS):
    f = "%s/m%d.eac3" % (D, i); sevenone.write(f, str(i), 3, m); os.remove(f + ".f32")
    subprocess.run(["ffmpeg", "-v", "fatal", "-y", "-f", "eac3", "-i", f, "-c", "copy", "%s/m%d.mp4" % (D, i)])
for f in os.listdir(D):
    if os.path.getsize(D + "/" + f) == 0: os.remove(D + "/" + f)
print(len(os.listdir(D)), "files")
