#!/bin/bash
# Makes the small files from which the fuzz program starts. Usage: make_seeds.sh OUT_DIR SET     (SET from material.py)
set -euo pipefail
out=$1 set=$2
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$out"
t=$(mktemp -d)
trap 'rm -r "$t"' EXIT
ff() { ffmpeg -nostdin -hide_banner -loglevel error -y "$@"; }
ff -f lavfi -i testsrc2=size=64x64:rate=10:duration=2 -f lavfi -i sine=frequency=440:duration=2 -c:v libx264 -preset veryfast -crf 50 -g 5 -c:a aac -b:a 16k "$out/base.mp4"
printf '1\n00:00:00,100 --> 00:00:00,500\nfirst <i>line</i>\nsecond\n\n2\n00:00:00,400 --> 00:00:01,000\n<font color="red">two</font>\n\n3\n00:00:01,500 --> 00:00:01,900\n{\\an8}three\n' > "$t/a.srt"
printf 'WEBVTT\n\nSTYLE\n::cue{}\n\nid\n00:00.100 --> 00:00.500 line:0\nHi <b>you</b> <00:00.200>x &amp;\n\nNOTE n\n\n00:00.400 --> 00:01.000\ntwo\n' > "$t/b.vtt"
{ cat "$here/styles.ass"; printf 'Dialogue: 0,0:00:00.10,0:00:00.50,Sign,Bob,0,0,0,,{\\i1}one{\\r}, two\\Nx\nDialogue: 1,0:00:00.40,0:00:01.00,Quote,,0,0,0,,{\\pos(1,2)\\c&H00FF00&}three\n'; } > "$t/c.ass"
python3 "$here/make_pictures.py" "$t/p.sup" 64 200
head -c 900 "$t/p.sup" > "$t/q.sup"
ff -i "$out/base.mp4" -i "$t/a.srt" -map 0 -map 1 -c copy -c:s mov_text -metadata:s:s:0 title=Name -disposition:s:0 forced "$out/tx3g.mp4"
ff -i "$out/base.mp4" -i "$t/a.srt" -map 0 -map 1 -c copy -c:s mov_text -movflags +faststart "$out/front.mp4"
ff -i "$out/tx3g.mp4" -map 0 -c copy -movflags frag_keyframe+empty_moov "$out/frag.mp4"
cp "$out/base.mp4" "$out/wvtt.mp4"
MP4Box -quiet -add "$t/b.vtt" "$out/wvtt.mp4" 2> /dev/null
ff -i "$out/base.mp4" -i "$t/a.srt" -i "$t/c.ass" -map 0 -map 1 -map 2 -c copy "$out/ffmpeg.mkv"
mkvmerge -q -o "$out/merge.mkv" "$out/base.mp4" "$t/a.srt" "$t/b.vtt" "$t/c.ass"
mkvmerge -q --cluster-length 5 -o "$out/pictures.mkv" "$out/base.mp4" --compression 0:zlib "$t/q.sup" --compression 0:zlib "$t/a.srt"
mkvmerge -q --cluster-length 3 -o "$out/clusters.mkv" "$out/base.mp4" "$t/a.srt" "$t/b.vtt"
ff -i "$out/merge.mkv" -map 0:v -map 0:2 -c copy -live 1 "$out/live.mkv"
cp "$t/a.srt" "$t/b.vtt" "$t/c.ass" "$out/"
for x in odd_tags.srt odd_text.ass odd_plain.vtt odd_ssa.ssa odd_utf16.srt odd_gaps.srt wpt_settings-region.vtt wpt_nulls.vtt r0_over.srt r0_over.vtt r0_over.ass; do cp "$set/$x" "$out/"; done
ls "$out" | wc -l
