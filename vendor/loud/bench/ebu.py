"""Runs bbloud on the test signals of EBU Tech 3341 (loudness, true peak) and Tech 3342 (range), made from the tables there.

ebu.py BBLOUD [OUT.json]

Signals 7 and 8 of Tech 3341 and 5 and 6 of Tech 3342 are recordings of real programmes and cannot be made here."""
import json, os, subprocess, sys, tempfile
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from media import write_wav

BB = os.path.abspath(sys.argv[1])
R = 48000
T = tempfile.mkdtemp()


def tone(parts, f=1000.0, ch=2, rate=R):
    """Sine whose peak level changes: parts are (dBFS, seconds), the phase runs on."""
    level = np.concatenate([np.full(int(round(s * rate)), 0.0 if d is None else 10 ** (d / 20)) for d, s in parts])
    x = level * np.sin(2 * np.pi * f * np.arange(len(level)) / rate)
    return np.repeat(x[:, None], ch, 1)


def run(x, kind="s24", mask=None, rate=R):
    p = f"{T}/x.wav"
    write_wav(p, x, kind, rate, mask)
    return json.loads(subprocess.run([BB, "measure", p], check=True, capture_output=True, text=True).stdout)


rows = []


def check(doc, case, what, got, want, low, high):
    ok = got is not None and want - low - 1e-9 <= got <= want + high + 1e-9
    rows.append(dict(document=doc, case=case, what=what, got=got, want=want, minus=low, plus=high, ok=ok))
    print(f"{doc} {case:>4} {what:<13} got {got!s:>7} want {want:>6} -{low} +{high} {'ok' if ok else 'OUTSIDE'}", flush=True)


def loud(case, x, want, kind="s24", mask=None, keys=("integrated",)):
    r = run(x, kind, mask)
    for k in keys:
        check("3341", case, k, r[k], want, 0.1, 0.1)


ALL = ("momentary_max", "short_term_max", "integrated")
loud("1", tone([(-23, 20)]), -23.0, keys=ALL)
loud("2", tone([(-33, 20)]), -33.0, keys=ALL)
loud("3", tone([(-36, 10), (-23, 60), (-36, 10)]), -23.0)
loud("4", tone([(-72, 10), (-36, 10), (-23, 60), (-36, 10), (-72, 10)]), -23.0)
loud("5", tone([(-26, 20), (-20, 20.1), (-26, 20)]), -23.0)
# Case 6: 5.0 sound, -28 dBFS left and right, -24 in the centre, -30 in the surrounds.
x = tone([(0, 20)], ch=5) * 10 ** (np.array([-28, -28, -24, -30, -30]) / 20)
loud("6", x, -23.0, mask=0x37)
# Cases 9 and 12: the level repeats in a rhythm that a window of the right length does not see.
loud("9", tone([(-20, 1.34), (-30, 1.66)] * 5), -23.0, keys=("short_term_max",))
loud("12", tone([(-20, 0.18), (-30, 0.22)] * 25), -23.0, keys=("momentary_max",))
# Cases 10 and 13: one burst as long as the window, starting a little later in each of twenty files.
for i in range(20):
    loud("10", tone([(None, i * 0.15), (-23, 3), (None, 1)]), -23.0, keys=("short_term_max",))
    loud("13", tone([(None, i * 0.02), (-23, 0.4), (None, 1)]), -23.0, keys=("momentary_max",))
# Cases 11 and 14: the same bursts after each other, each 1 dB louder; the highest one counts.
loud("11", tone(sum([[(None, i * 0.15), (-38 + i, 3), (None, 3 - i * 0.15)] for i in range(20)], [])), -19.0, keys=("short_term_max",))
loud("14", tone(sum([[(None, i * 0.02), (-38 + i, 0.4), (None, 0.4 - i * 0.02)] for i in range(20)], [])), -19.0, keys=("momentary_max",))


def peak(case, x, want, low=0.4, high=0.2):
    check("3341", case, "true_peak", run(x)["true_peak"], want, low, high)


def quarter(div, phase, amp, seconds=2.0):
    """A sine at a fraction of the sampling rate, starting at a phase in degrees, with soft ends."""
    n = int(R * seconds)
    fade = np.minimum(1, np.minimum(np.arange(n), n - 1 - np.arange(n)) / 480.0)
    return np.repeat((amp * fade * np.sin(2 * np.pi * np.arange(n) / div + np.radians(phase)))[:, None], 2, 1)


peak("15", quarter(4, 0, 0.5), -6.0)
peak("16", quarter(4, 45, 0.5), -6.0)
peak("17", quarter(6, 60, 0.5), -6.0)
peak("18", quarter(8, 67.5, 0.5), -6.0)
peak("19", quarter(4, 45, 1.41), 3.0)


def cycle(offset):
    """Tech 3341 cases 20 to 23: one period of fs/4 at 0 dBTP inside a sine of fs/4 at -6, made at 4 fs and thinned out."""
    n = 4 * R
    a = np.full(n, 0.5)
    mid = n // 2 - n // 2 % 16
    a[mid:mid + 16] = 1.0
    x = a * np.sin(2 * np.pi * np.arange(n) / 16)
    return np.repeat(x[offset::4][:, None], 2, 1)


for k in range(4):
    peak(str(20 + k), cycle(k), 0.0)


def lra(case, x, want):
    check("3342", case, "range", run(x)["range"], want, 1.0, 1.0)


lra("1", tone([(-20, 20), (-30, 20)]), 10.0)
lra("2", tone([(-20, 20), (-15, 20)]), 5.0)
lra("3", tone([(-40, 20), (-20, 20)]), 20.0)
lra("4", tone([(-50, 20), (-35, 20), (-20, 20), (-35, 20), (-50, 20)]), 15.0)

bad = [r for r in rows if not r["ok"]]
print(len(rows), "checks,", len(bad), "outside")
if len(sys.argv) > 2:
    json.dump(rows, open(sys.argv[2], "w"), indent=0)
sys.exit(1 if bad else 0)
