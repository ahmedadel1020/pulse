"""Runs the commands of bbmp4 as processes and measures time and memory.

Usage: measure.py BBMP4 OUT.json files FILE...
       measure.py BBMP4 OUT.json damaged FUZZ SEEDS_DIR FIRST SECONDS
The first form runs the given files. The second one makes damaged files with the fuzz program for
the given time. Exit status 0 and 1 are fine; anything else is a crash. The limits are 5 seconds
and 256,000,000 bytes.
"""
import json
import os
import subprocess
import sys
import time

LIMIT_S, LIMIT_BYTES = 5, 256_000_000


def run(args):
    """Exit status, seconds, bytes of memory and the message."""
    start = time.monotonic()
    p = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    message = p.stderr.read().decode(errors="replace")
    _, status, usage = os.wait4(p.pid, 0)
    p.returncode = os.waitstatus_to_exitcode(status)
    return p.returncode, time.monotonic() - start, usage.ru_maxrss * 1024, message.strip()


def commands(tool, path):
    return [["probe", [tool, "probe", path, "--packets"]],
            ["cut", [tool, "cut", path, "--from", "0", "--to", "1000000", "-o", path + ".cut"]],
            ["cut inside", [tool, "cut", path, "--from", "1.2", "--to", "2.9", "-o", path + ".cut"]],
            ["audio", [tool, "audio", path, "-o", path + ".m4a"]],
            ["pack", [tool, "pack", path, "-o", path + ".cut"]],
            ["join", [tool, "join", path, path, "-o", path + ".cut"]],
            ["pack in place", [tool, "pack", path + ".same", "--in-place"]]]


def main():
    tool, out, mode = sys.argv[1:4]
    rows, bad, runs, accepted, slowest, largest = [], [], 0, 0, 0, 0

    def one(path, label):
        nonlocal runs, accepted, slowest, largest
        for name, args in commands(tool, path):
            if name == "pack in place":
                subprocess.run(["cp", "--sparse=always", path, path + ".same"], check=True)
            code, seconds, memory, message = run(args)
            runs += 1
            accepted += code == 0
            slowest, largest = max(slowest, seconds), max(largest, memory)
            row = {"input": label, "command": name, "exit": code, "seconds": round(seconds, 3), "bytes": memory, "message": message[:200]}
            if mode == "files":
                rows.append(row)
            if code not in (0, 1) or seconds > LIMIT_S or memory > LIMIT_BYTES:
                bad.append(row)
                print("BAD", row, flush=True)

    begin = time.monotonic()
    inputs = 0
    if mode == "files":
        for path in sys.argv[4:]:
            one(path, os.path.basename(path))
            inputs += 1
    else:
        fuzz, seeds, first, seconds = sys.argv[4], sys.argv[5], int(sys.argv[6]), float(sys.argv[7])
        while time.monotonic() - begin < seconds:
            subprocess.run([fuzz, seeds, str(first + inputs), "1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            one("fuzz-input.mp4", first + inputs)
            inputs += 1
    summary = {"inputs": inputs, "runs": runs, "accepted": accepted, "bad": bad, "seconds": round(time.monotonic() - begin, 1),
               "slowest_s": round(slowest, 3), "most_bytes": largest, "rows": rows}
    json.dump(summary, open(out, "w"), indent=1)
    print({k: v for k, v in summary.items() if k != "rows"})


main()
