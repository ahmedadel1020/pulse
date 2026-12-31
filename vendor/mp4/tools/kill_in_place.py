"""Kills `bbmp4 pack --in-place` at every system call and checks that the next run puts the file in order.

Usage: kill_in_place.py BBMP4 WORK_DIR OUT.json FILE...
WORK_DIR must be on a file system that can insert room, such as ext4 or XFS. The kill comes when a call is
entered, so it does not happen any more. After each kill the file is looked at: is it the old one, the new
one, or one that needs repair? Then the same command runs again, and the file must have every byte of the
result of a run that nobody disturbed. In a second round the repair is killed at every call too, and in a third
one the way back that is taken when the disk is full.
"""
import collections
import json
import os
import re
import shutil
import subprocess
import sys


def fresh(source, path):
    for x in (path, path + ".bbmp4-pack", path + ".bbmp4-pack.part"):
        if os.path.exists(x):
            os.remove(x)
    shutil.copyfile(source, path)
    os.sync()


# The second fallocate reserves the space. Here it fails, as on a full disk, and the file gets its old form back.
FULL = ("-e", "inject=fallocate:error=ENOSPC:when=2")


def calls(tool, path, log, full=()):
    """Every call of a whole run after the start of the program, as (name, how many of that name)."""
    subprocess.run(["strace", "-f", "-o", log, *full, tool, "pack", path, "--in-place"], check=not full, stderr=subprocess.DEVNULL)
    seen, out = collections.Counter(), []
    for line in open(log):
        m = re.match(r"\d+\s+(\w+)\(", line)
        if m:
            seen[m[1]] += 1
            out.append((m[1], seen[m[1]], line.strip()))
    first = next(i for i, x in enumerate(out) if x[0] == "openat" and os.path.basename(path) in x[2])
    return [(a, b) for a, b, _ in out[first:] if a not in ("exit_group", "exit")]


def killed(tool, path, call, full=()):
    r = subprocess.run(["strace", "-f", "-o", "/dev/null", *full, "-e", f"inject={call[0]}:signal=SIGKILL:when={call[1]}", tool, "pack", path, "--in-place"], capture_output=True)
    return r.returncode != 0


def main():
    tool, work, out, files = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
    os.makedirs(work, exist_ok=True)
    rows, bad = [], 0
    for source in files:
        path = os.path.join(work, os.path.basename(source))
        log = path + ".log"
        old = open(source, "rb").read()
        fresh(source, path)
        steps = calls(tool, path, log)
        new = open(path, "rb").read()
        assert new != old, "nothing to do for " + source
        states = collections.Counter()
        repairs = {}
        for call in steps:
            fresh(source, path)
            if not killed(tool, path, call):
                continue
            now = open(path, "rb").read()
            state = "old" if now == old else "new" if now == new else "needs repair"
            states[state] += 1
            if state == "needs repair":
                repairs.setdefault((len(now), hash(now)), call)
            r = subprocess.run([tool, "pack", path, "--in-place"], capture_output=True, text=True)
            left = [x for x in (path + ".bbmp4-pack", path + ".bbmp4-pack.part") if os.path.exists(x)]
            if r.returncode or open(path, "rb").read() != new or left:
                bad += 1
                print("BAD", source, call, state, r.stderr, left, flush=True)
        # The repair itself, from each different state.
        second = 0
        for call in repairs.values():
            fresh(source, path)
            killed(tool, path, call)
            steps2 = calls(tool, path, log)
            for again in steps2:
                fresh(source, path)
                killed(tool, path, call)
                if not killed(tool, path, again):
                    continue
                second += 1
                r = subprocess.run([tool, "pack", path, "--in-place"], capture_output=True, text=True)
                if r.returncode or open(path, "rb").read() != new:
                    bad += 1
                    print("BAD twice", source, call, again, r.stderr, flush=True)
        # The way back when there is no space, killed at every call except those that carry the injected fault.
        fresh(source, path)
        back = calls(tool, path, log, FULL)
        assert open(path, "rb").read() == old
        undone = 0
        for call in back:
            fresh(source, path)
            if call[0] == "fallocate" or not killed(tool, path, call, FULL):
                continue
            undone += 1
            open(path, "rb").read()
            r = subprocess.run([tool, "pack", path, "--in-place"], capture_output=True, text=True)
            if r.returncode or open(path, "rb").read() != new or os.path.exists(path + ".bbmp4-pack"):
                bad += 1
                print("BAD on the way back", source, call, r.stderr, flush=True)
        rows.append({"file": os.path.basename(source), "kills": sum(states.values()), "states": dict(states), "kills_of_the_repair": second, "kills_on_the_way_back": undone})
        print(rows[-1], flush=True)
    json.dump({"files": rows, "bad": bad}, open(out, "w"), indent=1)
    print("bad", bad)
    return bad > 0


sys.exit(main())
