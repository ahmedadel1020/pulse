"""cmp.py A.f32 B.f32 CHANNELS: difference in steps of 16 bit, per channel, with the best fitting shift looked for in B."""
import sys, numpy as np
n = int(sys.argv[3]); a, b = (np.fromfile(x, "<f4").reshape(-1, n) for x in sys.argv[1:3])
if len(sys.argv) > 4:  # the order of A in terms of B
    a = a[:, [int(x) for x in sys.argv[4]]]
m = min(len(a), len(b)); d = (a[:m].astype("f8") - b[:m]) * 32768
print(len(a), len(b), "max", np.round(abs(d).max(0), 4), "rms", np.round(np.sqrt((d ** 2).mean(0)), 4), "level", np.round(np.sqrt((b[:m] ** 2).mean(0)) * 32768, 1))
