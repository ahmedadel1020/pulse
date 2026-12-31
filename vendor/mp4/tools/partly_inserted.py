"""Checks the repair of a file in which room was inserted at the wrong place.

Usage: partly_inserted.py BBMP4 WORK_DIR OUT.json FILE [COUNT]
File systems insert room by moving the pieces of a file back one after the other, the last one first. If the
power fails in between, the pieces from some place on have moved and those before it have not. This script
makes that state on purpose at COUNT places, with the note that `bbmp4 pack --in-place` had written by then.
"""
import json
import os
import subprocess
import sys

BLOCK = 4096


def main():
    tool, work, out, source = sys.argv[1:5]
    count = int(sys.argv[5]) if len(sys.argv) > 5 else 40
    os.makedirs(work, exist_ok=True)
    path, note = work + "/a.mp4", work + "/a.mp4.bbmp4-pack"
    old = open(source, "rb").read()

    def fresh():
        with open(path, "wb") as f:
            f.write(old)
            os.fsync(f.fileno())

    if os.path.exists(note):
        os.remove(note)
    fresh()
    # The note as it is when the room is about to be inserted: the run is killed there.
    subprocess.run(["strace", "-f", "-o", "/dev/null", "-e", "inject=fallocate:signal=SIGKILL", tool, "pack", path, "--in-place"], capture_output=True)
    plan = open(note, "rb").read()
    room = int.from_bytes(plan[56:64], "big")
    assert open(path, "rb").read() == old and plan[15] == 0
    r = subprocess.run([tool, "pack", path, "--in-place"], capture_output=True, text=True)
    new = open(path, "rb").read()
    assert r.returncode == 0 and new != old
    last = (len(old) - 1) // BLOCK
    places = sorted({last * i // (count - 1) for i in range(count)})
    bad = 0
    for place in places:
        fresh()
        subprocess.run(["fallocate", "--insert-range", "--offset", str(place * BLOCK), "--length", str(room), path], check=True)
        # The number of the file on the disk stays the same, so the note still fits.
        open(note, "wb").write(plan)
        r = subprocess.run([tool, "pack", path, "--in-place"], capture_output=True, text=True)
        if r.returncode or open(path, "rb").read() != new or os.path.exists(note):
            bad += 1
            print("BAD", place, r.stderr.strip())
    # Room at the very end: the size is larger and nothing has moved.
    fresh()
    os.truncate(path, len(old) + room)
    open(note, "wb").write(plan)
    r = subprocess.run([tool, "pack", path, "--in-place"], capture_output=True, text=True)
    if r.returncode or open(path, "rb").read() != new:
        bad += 1
        print("BAD end", r.stderr.strip())
    row = {"file": os.path.basename(source), "places": len(places) + 1, "bad": bad}
    json.dump(row, open(out, "w"), indent=1)
    print(row)
    return bad > 0


sys.exit(main())
