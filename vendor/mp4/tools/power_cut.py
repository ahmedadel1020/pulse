"""Simulates a power cut after every single disk write of `bbmp4 pack --in-place`.

Usage (as root): power_cut.py BBMP4 WORK_DIR OUT.json FILE ext4|xfs [FRAGMENTS [EVERY]]
WORK_DIR must be on a file system that shares blocks, so that copies of a disk take no time. The disk of the
test is a file; dm-log-writes, a part of the Linux kernel, keeps a log of all its writes. FILE is stored on it
in FRAGMENTS pieces, so that the file system needs many steps to insert room, and meanwhile another thread
flushes the file system without a pause, so that such steps reach the disk one by one. For every write (or every
EVERYth) the disk is built up to that write and mounted, which repairs the file system itself. Then the same
command runs again, and the file must have every byte of the result of a run that nobody disturbed.
"""
import collections
import ctypes
import json
import os
import shutil
import struct
import subprocess
import sys
import threading

SIZE = 400 << 20


def sh(*args, check=True):
    r = subprocess.run(args, capture_output=True, text=True)
    if check and r.returncode:
        raise SystemExit(f"{args}: {r.stderr}")
    return r


def loop(path):
    return sh("losetup", "--find", "--show", path).stdout.strip()


def scatter(source, path, fragments):
    """Stores the file so that its pieces lie apart: room is given to it and to another file in turns."""
    data = open(source, "rb").read()
    piece = max(4096, len(data) // fragments // 4096 * 4096)
    with open(path, "wb") as a, open(path + ".other", "wb") as b:
        for at in range(0, len(data), piece):
            os.posix_fallocate(a.fileno(), at, min(piece, len(data) - at))
            os.posix_fallocate(b.fileno(), at, piece)
        a.write(data)
    os.sync()
    out = sh("filefrag", path).stdout
    return int(out.rsplit(": ", 1)[1].split()[0])


def flush(folder, over):
    libc = ctypes.CDLL(None)
    while not over.is_set():
        libc.syncfs(folder)


def entries(log):
    """The writes of the log: (first sector, data, mark)."""
    with open(log, "rb") as f:
        magic, version, count, sector = struct.unpack("<QQQI", f.read(28))
        assert magic == 0x6A736677736872 and version == 1
        at = sector
        for _ in range(count):
            f.seek(at)
            head = f.read(sector)
            start, sectors, flags, length = struct.unpack("<QQQQ", head[:32])
            at += sector
            if flags & 8:
                yield None, head[32:32 + length].rstrip(b"\0").decode()
            elif flags & 4:
                yield start * sector, sectors * sector
            else:
                yield start * sector, f.read(sectors * sector)
                at += sectors * sector


def main():
    tool, work, out, source, kind = sys.argv[1:6]
    fragments = int(sys.argv[6]) if len(sys.argv) > 6 else 1
    every = int(sys.argv[7]) if len(sys.argv) > 7 else 1
    name = f"bbcut_{kind}"
    base, log, now, mnt = (os.path.join(work, f"{kind}.{x}") for x in ("base", "log", "now", "mnt"))
    os.makedirs(mnt, exist_ok=True)
    for p, n in ((base, SIZE), (log, 3 * SIZE)):
        with open(p, "wb") as f:
            f.truncate(n)
    options = ["-J", "size=4"] if kind == "ext4" else []
    sh("mkfs." + kind, "-q", *options, base)
    d, l = loop(base), loop(log)
    try:
        # The file goes onto the disk before the log begins.
        sh("mount", d, mnt)
        pieces = scatter(source, mnt + "/a.mp4", fragments)
        old = open(mnt + "/a.mp4", "rb").read()
        sh("umount", mnt)
        shutil.copyfile(base, now)
        sh("cp", "--reflink=always", base, now)
        sh("dmsetup", "create", name, "--table", f"0 {SIZE // 512} log-writes {d} {l}")
        sh("mount", "/dev/mapper/" + name, mnt)
        sh("dmsetup", "message", name, "0", "mark", "begin")
        over = threading.Event()
        folder = os.open(mnt, os.O_RDONLY)
        flusher = threading.Thread(target=lambda: flush(folder, over))
        flusher.start()
        sh(tool, "pack", mnt + "/a.mp4", "--in-place")
        over.set()
        flusher.join()
        os.close(folder)
        sh("dmsetup", "message", name, "0", "mark", "end")
        new = open(mnt + "/a.mp4", "rb").read()
        sh("umount", mnt)
        sh("dmsetup", "remove", name)
    finally:
        sh("umount", mnt, check=False)
        sh("dmsetup", "remove", name, check=False)
        sh("losetup", "-d", d)
        sh("losetup", "-d", l)
    assert new != old
    states, bad, cuts, number, active = collections.Counter(), 0, 0, 0, False
    with open(now, "r+b") as disk:
        for start, data in entries(log):
            if start is None:
                active = data == "begin"
                if data == "end":
                    break
                continue
            if isinstance(data, int):
                data = bytes(data)
            disk.seek(start)
            disk.write(data)
            disk.flush()
            if not active:
                continue
            number += 1
            if number % every:
                continue
            cuts += 1
            test = now + ".test"
            sh("cp", "--reflink=always", now, test)
            t = loop(test)
            try:
                sh("mount", t, mnt)
                path = mnt + "/a.mp4"
                found = open(path, "rb").read()
                room = len(new) - len(old)
                note = os.path.exists(path + ".bbmp4-pack")
                marked = note and open(path + ".bbmp4-pack", "rb").read(16)[15] == 1
                state = "old" if found == old else "new" if found == new else "room partly inserted" if note and not marked and found[:4096] == old[:4096] else "needs repair"
                states[state] += 1
                r = sh(tool, "pack", path, "--in-place", check=False)
                left = os.path.exists(path + ".bbmp4-pack")
                if r.returncode or open(path, "rb").read() != new or left:
                    bad += 1
                    print("BAD after write", number, state, len(found), r.stderr.strip(), flush=True)
            finally:
                sh("umount", mnt, check=False)
                sh("losetup", "-d", t)
                os.remove(test)
    row = {"file_system": kind, "bytes": len(old), "fragments": pieces, "writes": number, "cuts": cuts, "states": dict(states), "bad": bad}
    json.dump(row, open(out, "w"), indent=1)
    print(row)
    for p in (base, log, now):
        os.remove(p)
    return bad > 0


sys.exit(main())
