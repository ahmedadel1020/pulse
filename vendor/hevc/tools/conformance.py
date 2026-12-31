#!/usr/bin/env python3
"""Runs bbhevc over the JCT-VC conformance suite.

    python3 -I conformance.py BBHEVC DIRECTORY > results.tsv

DIRECTORY holds the archives of
https://www.itu.int/wftp3/av-arch/jctvc-site/bitstream_exchange/draft_conformance/ in one folder for each part: HEVC_v1, RExt, MV-HEVC,
SHVC, SCC and 3D-HEVC. The streams of HEVC_v1 are those of Main, Main 10 and Main Still Picture. Each comes with the MD5 of all its
pictures; bbhevc has to give exactly those bytes with one thread and with eight. All other streams have to be refused with a message and
without any picture. The MD5 of the stream itself, where the archive has it, is checked too.
"""
import concurrent.futures
import hashlib
import io
import os
import re
import subprocess
import sys
import tempfile
import zipfile

STREAMS = ("bit", "bits", "bin", "hevc", "265", "h265", "shvc", "mvc")


def inside(archive, label):
    """All streams in an archive and in archives within it, and all MD5 sums it names."""
    names = [n for n in archive.namelist() if not n.endswith("/") and "__MACOSX" not in n and not os.path.basename(n).startswith(".")]
    sums = set()
    for n in names:
        if "md5" in n.lower() and n.rsplit(".", 1)[-1].lower() not in STREAMS:
            sums |= {m.lower() for m in re.findall(r"\b[0-9a-fA-F]{32}\b", archive.read(n).decode("latin1"))}
    for n in names:
        kind = n.rsplit(".", 1)[-1].lower()
        if kind == "zip":
            yield from inside(zipfile.ZipFile(io.BytesIO(archive.read(n))), label + "/" + os.path.basename(n))
        elif kind in STREAMS:
            yield label, os.path.basename(n), archive.read(n), sums


def run(path, threads):
    p = subprocess.Popen([tool, "decode", path, "--threads", str(threads), "-o", "-"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    h, n = hashlib.md5(), 0
    while b := p.stdout.read(1 << 20):
        h.update(b)
        n += len(b)
    said = " ".join(p.stderr.read().decode(errors="replace").split())
    return h.hexdigest(), n, p.wait(), said


def check(job):
    part, (label, name, data, sums) = job
    with tempfile.TemporaryDirectory(dir="/dev/shm") as t:
        path = os.path.join(t, "stream.bit")
        with open(path, "wb") as f:
            f.write(data)
        one = run(path, 1)
        own = hashlib.md5(data).hexdigest()
        whole = "stream sum right" if own in sums else ""
        if part == "HEVC_v1":
            many = run(path, 8)
            right = one[2] == 0 and one[0] in sums - {own} and many == one
            return part, label, name, "equal" if right else "DIFFERENT", "%d bytes %s" % (one[1], one[3] if one[2] else ""), whole
        refused = one[2] == 1 and one[1] == 0 and one[3]
        return part, label, name, "refused" if refused else "NOT REFUSED", one[3], whole


def jobs():
    for part in sorted(os.listdir(top)):
        folder = os.path.join(top, part)
        if os.path.isdir(folder):
            for z in sorted(os.listdir(folder)):
                if z.endswith(".zip"):
                    for s in inside(zipfile.ZipFile(os.path.join(folder, z)), z):
                        yield part, s


tool, top = sys.argv[1], sys.argv[2]
only = sys.argv[3] if len(sys.argv) > 3 else ""
tally = {}
print("part\tarchive\tstream\tresult\tdetail\tarchive's own sum")
with concurrent.futures.ThreadPoolExecutor(3) as pool:
    for r in pool.map(check, (j for j in jobs() if only in j[0])):
        tally[r[0], r[3]] = tally.get((r[0], r[3]), 0) + 1
        print(*r, sep="\t", flush=True)
for (part, result), n in sorted(tally.items()):
    print("%s: %d %s" % (part, n, result), file=sys.stderr)
