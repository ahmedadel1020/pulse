#!/usr/bin/env bash
# Downloads raw streams and MP4 files of FFmpeg's test suite and puts them into Matroska with mkvmerge,
# for codecs of which the suite has no Matroska file. Usage: mux_fate.sh OUT_DIR
# The samples belong to their owners and are not kept in this repository.
set -uo pipefail
out=$1
mkdir -p "$out"
t=$(mktemp -d)
trap 'rm -r "$t"' EXIT
site=https://fate-suite.ffmpeg.org
# Directory, pattern of names, and how many.
while read -r dir pattern most; do
    n=0
    for name in $(curl -s "$site/$dir/" | grep -oE 'href="[^"?/][^"]*"' | sed 's/^href="//; s/"$//' | grep -E "$pattern"); do
        [ $n -lt "$most" ] || break
        n=$((n + 1))
        new="$out/$(basename "$dir")-${name%.*}.mkv"
        [ -s "$new" ] && continue
        curl -sf --max-filesize 30000000 -o "$t/$name" "$site/$dir/$name" || { echo "not fetched: $dir/$name"; continue; }
        mkvmerge -q -o "$new" "$t/$name" > "$t/log" || [ $? = 1 ] || { echo "mkvmerge refuses $dir/$name"; rm -f "$new"; }
        rm "$t/$name"
    done
done <<'LIST'
eac3 \.(eac3|ec3|mkv)$ 20
ac3 \.ac3$ 8
aac (al_sbr|al06|al17|ap05|sbr|am0).*\.mp4$ 14
hevc-conformance \.(bit|bin)$ 24
h264-conformance \.(264|jsv|avc|26l|h264|jvt|bit|bits)$ 24
opus \.mp4$ 4
LIST
ls "$out" | wc -l
