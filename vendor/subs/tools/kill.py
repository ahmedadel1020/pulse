"""Stops "bbsubs add --in-place" at random moments and looks at the film: kill.py BBSUBS FILM.mp4 SUBS.srt [TIMES]
FILM should have its headers in front, so that all steps take place. After every stop the film must be the old one, the
new one, or become the new one when the command is run again; picture and sound never change."""
import collections, os, random, shutil, subprocess, sys, tempfile, time
BB, FILM, SUBS = [os.path.abspath(x) for x in sys.argv[1:4]]
os.chdir(tempfile.mkdtemp(dir=os.path.expanduser("~")))
r, seen = random.Random(1), collections.Counter()


def look(p):
    h = subprocess.run(["ffmpeg", "-v", "error", "-i", p, "-map", "0:v", "-map", "0:a", "-c", "copy", "-f", "streamhash", "-"], capture_output=True)
    n = subprocess.run([BB, "list", p], capture_output=True).stdout.count(b"\n")
    return h.stdout, n


good = look(FILM)[0]
tracks = len(good.split(b"\n")) - 1
OTHER = os.getcwd() + ".srt"
want = b"1\n00:00:01,000 --> 00:00:02,000\nanother text\n\n"
open(OTHER, "wb").write(want)
t = time.time(); shutil.copy(FILM, "x.mp4"); t = time.time(); subprocess.run([BB, "add", "x.mp4", SUBS, "--in-place"], capture_output=True); whole = time.time() - t
for i in range(int(sys.argv[4]) if len(sys.argv) > 4 else 250):
    for f in os.listdir("."): os.remove(f)
    shutil.copy(FILM, "x.mp4")
    p = subprocess.Popen([BB, "add", "x.mp4", SUBS, "--in-place"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(r.random() * whole)
    p.kill(); p.wait()
    h, n = look("x.mp4")
    if [f for f in os.listdir(".") if f.endswith("-pack")]:
        subprocess.run([BB, "add", "x.mp4", SUBS, "--in-place"], capture_output=True)
        h, n = look("x.mp4")
        assert n == 1, "the repaired film has not the new track"
        seen["repaired by a second run"] += 1
    else:
        seen["old film" if n == 0 else "new film"] += 1
        # Once more with other subtitles: what the stopped run has left must not come up.
        subprocess.run([BB, "add", "x.mp4", OTHER, "--in-place"], check=True, capture_output=True)
        h2, n2 = look("x.mp4")
        got = subprocess.run([BB, "extract", "x.mp4", "--track", str(tracks + n), "-o", "-"], capture_output=True).stdout
        assert n2 == n + 1 and h2 == good and got == want, f"the second run at {i} gives another film"
    assert h == good, f"picture or sound differ at {i}"
print(dict(seen))
for f in os.listdir("."): os.remove(f)
os.remove(OTHER)
os.rmdir(os.getcwd())
