#!/usr/bin/env bash
# Downloads the public FATE samples used for the comparison. Usage: fetch_fate.sh OUT_DIR
# The samples belong to their owners and are not kept in this repository.
set -euo pipefail
out=$1
mkdir -p "$out"
site=https://fate-suite.ffmpeg.org
for dir in mov isom gapless h264 hevc aac lossless-audio cover_art mpeg4 av1 opus eac3 vp9-test-vectors iamf; do
    for name in $(curl -s "$site/$dir/" | grep -oE 'href="[^"?/][^"]*\.(mp4|mov|m4a|m4v|3gp|MP4|MOV)"' | sed 's/^href="//; s/"$//'); do
        [ -s "$out/$dir-$name" ] || curl -sf --max-filesize 60000000 -o "$out/$dir-$name" "$site/$dir/$name" || echo "not fetched: $dir/$name"
    done
done
ls "$out" | wc -l
