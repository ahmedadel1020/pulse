#!/usr/bin/env bash
# Downloads the public samples used for the comparison: those of FFmpeg's test suite (FATE) and the
# test files of the Matroska project. Usage: fetch_fate.sh OUT_DIR
# The samples belong to their owners and are not kept in this repository.
set -euo pipefail
out=$1
mkdir -p "$out"
site=https://fate-suite.ffmpeg.org
for dir in mkv matroska webm vp9-test-vectors av1 opus flac aac ac3 eac3 h264 hevc hevc-conformance dovi truehd wavpack sub cover_art vp8 vorbis; do
    for name in $(curl -s "$site/$dir/" | grep -oE 'href="[^"?/][^"]*\.(mkv|webm|mka|mk3d|MKV)"' | sed 's/^href="//; s/"$//'); do
        [ -s "$out/$dir-$name" ] || curl -sf --max-filesize 60000000 -o "$out/$dir-$name" "$site/$dir/$name" || echo "not fetched: $dir/$name"
    done
done
site=https://raw.githubusercontent.com/ietf-wg-cellar/matroska-test-files/master/test_files
for i in 1 2 3 4 5 6 7 8; do
    [ -s "$out/matroska-test$i.mkv" ] || curl -sfL -o "$out/matroska-test$i.mkv" "$site/test$i.mkv" || echo "not fetched: test$i.mkv"
done
ls "$out" | wc -l
