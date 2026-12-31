#!/usr/bin/env bash
# Makes the small files from which the fuzz program starts. Usage: make_seeds.sh OUT_DIR
# For the hour, small files of the FATE set were put beside them.
set -euo pipefail
out=$1
mkdir -p "$out"
t=$(mktemp -d)
trap 'rm -r "$t"' EXIT
here=$(cd "$(dirname "$0")" && pwd)
ff() { ffmpeg -nostdin -hide_banner -loglevel error -y "$@"; }
re() { python3 -I "$here/remake.py" "$out/$1" "$out/$2" "${@:3}" > /dev/null; }
V=(-f lavfi -i testsrc2=size=64x64:rate=25:duration=1)
A=(-f lavfi -i sine=frequency=440:sample_rate=48000:duration=1)
X=(-c:v libx264 -preset veryfast -pix_fmt yuv420p -crf 45 -g 10)
ff "${V[@]}" "${A[@]}" "${X[@]}" -c:a aac -b:a 24k "$out/h264_aac.mkv"
ff "${V[@]}" "${A[@]}" -c:v libx265 -preset ultrafast -pix_fmt yuv420p -crf 45 -x265-params log-level=error -c:a ac3 -b:a 64k "$out/hevc_ac3.mkv"
ff "${V[@]}" "${A[@]}" -c:v libvpx-vp9 -deadline realtime -cpu-used 8 -b:v 20k -c:a libopus -b:a 16k "$out/vp9_opus.webm"
ff "${V[@]}" -c:v libsvtav1 -preset 12 -crf 60 "$out/av1.mkv" 2> /dev/null
ff "${A[@]}" -c:a eac3 -b:a 64k -ac 6 "$out/eac3.mka"
ff "${A[@]}" -c:a libmp3lame -b:a 32k "$out/mp3.mka"
ff "${A[@]}" -c:a flac "$out/flac.mka"
printf '1\n00:00:00,100 --> 00:00:00,500\nfirst\n' > "$t/text.srt"
ff -i "$out/h264_aac.mkv" -i "$t/text.srt" -map 0 -map 1 -c copy -c:s srt -metadata title=Title -attach "$t/text.srt" -metadata:s:t mimetype=text/plain "$out/everything.mkv"
ff -display_rotation 90 -i "$out/h264_aac.mkv" -c copy -live 1 "$out/live.mkv"
mkvmerge -q -o "$out/mm.mkv" "$out/h264_aac.mkv"
mkvmerge -q -o "$out/mm_groups.mkv" --engage no_simpleblocks --cropping 0:4,2,4,2 "$out/h264_aac.mkv"
mkvmerge -q -o "$out/mm_ac3.mkv" "$out/hevc_ac3.mkv"
re mp3.mka stripped_ebml.mka strip lace=ebml
re vp9_opus.webm xiph.webm lace=xiph fill
re hevc_ac3.mkv fixed.mkv lace=fixed strip
re h264_aac.mkv groups_filled.mkv groups fill
re h264_aac.mkv open.mkv open scale=100000
re h264_aac.mkv last.mkv tracks-last
ls "$out" | wc -l
