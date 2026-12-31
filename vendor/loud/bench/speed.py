"""Times bbloud against ffmpeg, interleaved: speed.py BBLOUD MEDIA_DIR OUT.json JOB=RUNS ...

measure   a WAV file to integrated loudness, range and true peak, all processors
one       the same on a single processor (taskset -c 0)
onelevel  the same as level, on a single processor
level     WAV to WAV, to -16 LUFS and at most -1.5 dBTP
loudnorm  level by the usual two passes of ffmpeg's loudnorm
aac       AAC file to AAC file at another level; ffmpeg decodes and encodes on both sides
memory    peak memory of bbloud (once per file, no time)
A round runs every command once on every clip; the first round only warms up. Each clip is read into the page cache before
its turn and everything written is flushed, both outside the measured time. Every run is kept in OUT.json."""
import json, os, re, resource, subprocess, sys, tempfile, time

BB, M, OUT = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]), sys.argv[3]
JOBS = [(a.split("=")[0], int(a.split("=")[1])) for a in sys.argv[4:]]
T = tempfile.mkdtemp(dir=M)
FF = "ffmpeg -hide_banner -nostats -nostdin -y"
Q = "ffmpeg -v error -nostdin -y"
CLIPS = {"speech": "pcm_s16le", "music": "pcm_s24le", "peaks": "pcm_s16le", "sparse": "pcm_f32le", "film": "pcm_s24le"}
TO, LIMIT = -16, -1.5
USUAL = "-af ebur128=peak=true:framelog=quiet -f null -"
# The two halves of that filter at the same time, each in its own ffmpeg: quicker than one run.
def halves(src, pre=""):
    return (f"{{ {pre}{FF} -i {src} -af ebur128=framelog=quiet -f null - 2>{T}/i.txt & "
            f"{pre}{FF} -i {src} -af aresample=192000,volumedetect -f null - 2>{T}/p.txt & wait; }}")


def sh(cmd):
    return subprocess.run(["bash", "-o", "pipefail", "-c", cmd], check=True, capture_output=True, text=True)


def loudness(p):
    e = sh(f"{FF} -i {p} {USUAL}").stderr
    e = e[e.rindex("Summary:"):]
    return float(re.search(r"I:\s+(\S+)", e).group(1)), float(re.search(r"Peak:\s+(\S+)", e).group(1))


def tune(clip, chain):
    """Finds gain and ceiling with which ffmpeg's limiter gives the wanted result; this search is not timed."""
    src, gain, ceil = f"{M}/{clip}.wav", None, LIMIT
    i, tp = loudness(src)
    gain = TO - i
    if tp + gain <= LIMIT:
        return f"volume={gain:.2f}dB", None
    last = None
    for _ in range(12):
        f = chain.format(g=f"{gain:.2f}", l=10 ** (ceil / 20))
        sh(f"{Q} -i {src} -af {f} -c:a {CLIPS[clip]} {T}/t.wav")
        i, tp = loudness(f"{T}/t.wav")
        if abs(i - TO) <= 0.15 and tp <= LIMIT + 0.05:
            break
        slope = 1.0 if last is None or abs(gain - last[0]) < 0.01 else min(1.0, max(0.2, (i - last[1]) / (gain - last[0])))
        last = (gain, i)
        gain += (TO - i) / slope
        ceil -= max(0, tp - LIMIT)
    return f, dict(loudness=i, true_peak=tp)


LOW = "volume={g}dB,alimiter=limit={l:.5f}:level=0:latency=1"
HIGH = "volume={g}dB,aresample=192000,alimiter=limit={l:.5f}:level=0:latency=1,aresample=48000"
notes, tuned = {}, {}


def commands(job, clip):
    src, out, enc = f"{M}/{clip}.wav", f"{T}/o.wav", CLIPS[clip]
    if job in ("measure", "one"):
        c = {"bbloud": f"{BB} measure {src}", "ffmpeg ebur128": f"{FF} -i {src} {USUAL}"}
        if job == "measure":
            c["ffmpeg in two halves"] = halves(src)
        else:
            c = {k: "taskset -c 0 " + v for k, v in c.items()}
        return c
    if job in ("level", "onelevel") and clip not in tuned:
        tuned[clip] = {}
        for name, chain in (("limiter at 48 kHz", LOW), ("limiter at 192 kHz", HIGH)):
            f, got = tune(clip, chain)
            if got is None:
                tuned[clip] = {"gain": f}
                break
            tuned[clip][name] = f
            notes[f"{clip}, {name}"] = dict(filter=f, **got)
            print(clip, name, f, got, flush=True)
    if job == "level":
        c = {"bbloud": f"{BB} level --to {TO} --peak {LIMIT} {src} -o {out}"}
        for name, f in tuned[clip].items():
            c["ffmpeg " + name] = f"{halves(src)}; {Q} -i {src} -af {f} -c:a {enc} {out}"
        return c
    if job == "onelevel":
        c = {"bbloud": f"taskset -c 0 {BB} level --to {TO} --peak {LIMIT} {src} -o {out}"}
        for name, f in tuned[clip].items():
            if "192" not in name:
                c["ffmpeg"] = f"taskset -c 0 {FF} -i {src} {USUAL}; taskset -c 0 {Q} -i {src} -af {f} -c:a {enc} {out}"
        return c
    if job == "loudnorm":
        one = f"loudnorm=I={TO}:TP={LIMIT}:LRA=20"
        m = json.loads((lambda e: e[e.rindex("{"):])(sh(f"{FF} -i {src} -af {one}:print_format=json -f null -").stderr))
        two = (f"{one}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}"
               f":offset={m['target_offset']}:linear=true,aresample=48000")
        return {"bbloud": f"{BB} level --to {TO} --peak {LIMIT} {src} -o {out}",
                "ffmpeg loudnorm": f"{FF} -i {src} -af {one}:print_format=json -f null - 2>/dev/null; {Q} -i {src} -af {two} -c:a {enc} {out}"}
    if job == "aac":
        m4a = f"{M}/{clip}.m4a"
        if not os.path.exists(m4a):
            sh(f"{Q} -i {src} -c:a aac -b:a 160k {m4a}")
        encode = f"{Q} -i {m4a} -af volume=-7dB -c:a aac -b:a 160k {T}/o.m4a"
        raw = f"{Q} -i {m4a} -f f32le - | {BB} measure --rate 48000 --channels 2 --format f32 -"
        return {"bbloud": f"{raw}; {encode}", "ffmpeg": f"{halves(m4a)}; {encode}", "bbloud, measuring only": raw,
                "ffmpeg, measuring only": halves(m4a), "ffmpeg ebur128, measuring only": f"{FF} -i {m4a} {USUAL}", "decoding only": f"{Q} -i {m4a} -f f32le /dev/null"}


rows = []
for job, runs in JOBS:
    if job == "memory":
        for p in sorted(os.listdir(M)):
            if not p.endswith(".wav"):
                continue
            for name, cmd in (("measure", f"{BB} measure {M}/{p}"), ("level", f"{BB} level --to {TO} {M}/{p} -o {T}/o.wav")):
                e = sh(f"/usr/bin/time -f '%M %e' {cmd} 2>&1 >/dev/null").stdout.split()
                rows.append(dict(job=job, clip=p, name=name, megabytes=round(int(e[-2]) / 1024, 1), wall=float(e[-1])))
                print(rows[-1], flush=True)
        json.dump(dict(runs=rows, notes=notes), open(OUT, "w"), indent=0)
        continue
    clips = ["speech", "music"] if job == "aac" else list(CLIPS)
    made = {c: commands(job, c) for c in clips}
    for run in range(runs + 1):
        for clip in clips:
            subprocess.run(["cat", f"{M}/{clip}.{'m4a' if job == 'aac' else 'wav'}"], stdout=subprocess.DEVNULL)
            for name, cmd in made[clip].items():
                os.sync()
                a = resource.getrusage(resource.RUSAGE_CHILDREN)
                t = time.monotonic()
                r = subprocess.run(["bash", "-o", "pipefail", "-c", cmd], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                t = time.monotonic() - t
                b = resource.getrusage(resource.RUSAGE_CHILDREN)
                if r.returncode:
                    raise SystemExit(cmd + "\n" + r.stderr.decode())
                if run:
                    rows.append(dict(job=job, clip=clip, name=name, run=run, wall=round(t, 3), cpu=round(b.ru_utime + b.ru_stime - a.ru_utime - a.ru_stime, 2)))
                else:
                    print(job, "|", clip, "|", name, "|", cmd, flush=True)
        json.dump(dict(runs=rows, notes=notes), open(OUT, "w"), indent=0)
        print(time.strftime("%H:%M:%S"), job, "round", run, flush=True)
subprocess.run(["rm", "-rf", T])
