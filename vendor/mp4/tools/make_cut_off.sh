#!/bin/bash
# Makes copies that end too early: the first 30 and 70 percent of each file.
#
# Usage: make_cut_off.sh OUT_DIR FILE...
set -eu
out=$1
shift
mkdir -p "$out"
for f in "$@"; do
  size=$(stat -c %s "$f")
  name=$(basename "$f")
  for part in 30 70; do
    head -c $((size * part / 100)) "$f" > "$out/${name%.*}_$part.${name##*.}"
  done
done
