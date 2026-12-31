"""Checks that two versions of bbmp4 do the same: exit status, messages and every byte of the output.

Usage: same.py OLD NEW WORK_DIR FILE...
Every file is listed, cut twice, packed, joined to itself, and its sound is taken out.
"""
import concurrent.futures
import filecmp
import os
import subprocess
import sys


def one(args):
    old, new, work, number, path = args
    out = [os.path.join(work, f"{number}.{k}") for k in ("old", "new")]
    wrong, written = [], 0
    for job in (["probe", path, "--packets"], ["cut", path, "--from", "0", "--to", "100000"], ["cut", path, "--from", "1.2", "--to", "2.9"],
                ["audio", path], ["pack", path], ["join", path, path]):
        got = []
        for tool, o in zip((old, new), out):
            if os.path.exists(o):
                os.remove(o)
            r = subprocess.run([tool, *job] + ([] if job[0] == "probe" else ["-o", o]), capture_output=True)
            got.append((r.returncode, r.stdout, r.stderr.replace(o.encode(), b"OUT"), os.path.exists(o), os.path.exists(o + ".part")))
        same = got[0] == got[1] and got[1][4] is False
        if same and got[0][3]:
            written += 1
            same = filecmp.cmp(*out, shallow=False)
        if not same:
            wrong.append(" ".join(job))
    for o in out:
        if os.path.exists(o):
            os.remove(o)
    return wrong, written


def main():
    old, new, work, files = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
    os.makedirs(work, exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(os.cpu_count()) as pool:
        rows = list(pool.map(one, [(old, new, work, i, f) for i, f in enumerate(files)]))
    for wrong, _ in rows:
        for w in wrong:
            print("DIFFERENT", w)
    print(f"{len(files)} files, {len(files) * 6} jobs, {sum(w for _, w in rows)} files written, {sum(len(w) for w, _ in rows)} different")


main()
