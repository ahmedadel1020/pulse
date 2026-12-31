"""Damaged WAV headers: hostile.py BBLOUD MINUTES OUT.json

Bytes and whole numbers in the first part of small files are changed at random, or the file is cut. bbloud must answer
with exit code 0 or 1 within 5 s, use at most 256 MB, and leave no output file after an error."""
import json, os, random, struct, subprocess, sys, tempfile, time

BB, MINUTES, OUT = os.path.abspath(sys.argv[1]), float(sys.argv[2]), sys.argv[3]
T = tempfile.mkdtemp(dir="/dev/shm")
rnd = random.Random(7)
ODD = [0, 1, 2, 3, 7, 8, 0x7F, 0x80, 0xFF, 0xFFFE, 0xFFFF, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFE, 0xFFFFFFFF, 1 << 32, 1 << 63, (1 << 64) - 1]


def chunk(n, d):
    return n + struct.pack("<I", len(d)) + d + b"\0" * (len(d) % 2)


def base():
    ch, bits, tag = rnd.choice([1, 2, 6, 8]), rnd.choice([16, 24, 32]), 1
    if bits == 32 and rnd.random() < 0.5:
        tag = 3
    rate = rnd.choice([8000, 44100, 48000, 192000])
    f = struct.pack("<HHIIHH", tag, ch, rate, rate * ch * bits // 8, ch * bits // 8, bits)
    if rnd.random() < 0.5:
        f = struct.pack("<H", 0xFFFE) + f[2:] + struct.pack("<HHIH", 22, bits, 0x3F, tag) + bytes.fromhex("000000001000800000aa00389b71")
    n = rnd.choice([0, 1, 100, 4000, 9000])
    d = rnd.randbytes(n * ch * bits // 8)
    parts = [chunk(b"fmt ", f)]
    if rnd.random() < 0.5:
        parts.insert(rnd.randrange(2), chunk(rnd.choice([b"LIST", b"bext", b"cue ", b"junk"]), rnd.randbytes(rnd.choice([0, 3, 602, 700]))))
    if rnd.random() < 0.3:
        body = b"".join(parts) + b"data" + struct.pack("<I", 0xFFFFFFFF) + d
        ds = b"ds64" + struct.pack("<IQQQI", 28, len(body) + 40, len(d), n, 0)
        return rnd.choice([b"RF64", b"BW64"]) + b"\xff" * 4 + b"WAVE" + ds + body
    body = b"WAVE" + b"".join(parts) + chunk(b"data", d)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def spoil(b):
    b = bytearray(b)
    for _ in range(rnd.choice([0, 1, 1, 1, 2, 4])):
        if len(b) < 2:
            break
        at = rnd.randrange(min(len(b), 200))
        how = rnd.random()
        if how < 0.4:
            b[at] = rnd.randrange(256)
        elif how < 0.8:
            w = rnd.choice([2, 4, 8])
            b[at:at + w] = (rnd.choice(ODD) & ((1 << 8 * w) - 1)).to_bytes(w, "little")
        elif how < 0.9:
            del b[at:at + rnd.randrange(1, 9)]
        else:
            del b[rnd.randrange(len(b)):]
            if not b:
                return b"R"
    return bytes(b)


count, codes, bad, answers = 0, {}, [], {}
stop = time.time() + MINUTES * 60
while time.time() < stop:
    d = spoil(base())
    open(f"{T}/i.wav", "wb").write(d)
    out = f"{T}/o.wav"
    if os.path.exists(out):
        os.remove(out)
    for cmd in ([BB, "measure", f"{T}/i.wav"], [BB, "level", "--to", "-20", f"{T}/i.wav", "-o", out]):
        why = None
        t = time.time()
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            o, e = p.communicate(timeout=5)
            if p.returncode not in (0, 1):
                why = f"exit {p.returncode}"
            elif p.returncode == 0:
                json.loads(o)
            elif not e.startswith(b"bbloud: "):
                why = "no message"
            if cmd[-2] == "-o" and p.returncode == 1 and os.path.exists(out):
                why = "output left behind"
            k = "ok" if p.returncode == 0 else "".join(c for c in e.decode(errors="replace").strip() if not c.isdigit())[:60]
            answers[k] = answers.get(k, 0) + 1
        except subprocess.TimeoutExpired:
            p.kill()
            why = "over 5 s"
        except ValueError:
            why = "answer is not JSON: " + o.decode(errors="replace")[:200]
        count += 1
        if why:
            name = f"bad{len(bad)}.wav"
            if len(bad) < 20:
                open(os.path.join(os.path.dirname(os.path.abspath(OUT)), name), "wb").write(d)
            bad.append(dict(why=why, cmd=cmd[1], file=name, stderr=e.decode(errors="replace")[:300]))
import resource
peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024
order = sorted(answers.items(), key=lambda x: -x[1])
short = dict(order[:20])
short["all others"] = sum(n for _, n in order[20:])
json.dump(dict(runs=count, bad=bad, highest_memory_mb=peak, answers=short), open(OUT, "w"), indent=0)
print(count, "runs,", len(bad), "bad, highest memory", peak, "MB", bad[:5])
