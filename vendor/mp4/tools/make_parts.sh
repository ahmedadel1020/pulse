#!/usr/bin/env bash
# Makes the files for the join test. Usage: make_parts.sh OUT_DIR
#
# 100 parts of H.264 and 100 of HEVC, both with AAC and B-frames, every one with its own picture, tone
# and length, so that sound and picture end at different moments. The same again in fragments. Then
# parts cut out by ffmpeg between keyframes, and files that do not fit together.
set -euo pipefail
out=$1
mkdir -p "$out"/{h264,hevc,h264_frag,hevc_frag,trimmed,ntsc,other}

ff() { ffmpeg -nostdin -hide_banner -loglevel error -y "$@"; }

part() { # number, codec
    local n=$1 codec=$2 name length
    name=$(printf %03d "$n")
    length=$(awk -v n="$n" 'BEGIN { printf "%.3f", 0.9 + (n * 37 % 100) / 50 }')
    local video=(-c:v libx264 -preset veryfast -pix_fmt yuv420p -g 25)
    [ "$codec" = hevc ] && video=(-c:v libx265 -preset ultrafast -pix_fmt yuv420p -tag:v hvc1 -x265-params "log-level=error:keyint=25:bframes=3:pools=1")
    ff -f lavfi -i "testsrc2=size=320x180:rate=25,hue=h=$((n * 13 % 360))" -f lavfi -i "sine=frequency=$((300 + n * 7)):sample_rate=48000" \
        -t "$length" "${video[@]}" -c:a aac -b:a 96k "$out/$codec/$name.mp4"
    ff -i "$out/$codec/$name.mp4" -c copy -movflags +frag_keyframe+empty_moov+default_base_moof "$out/${codec}_frag/$name.mp4"
}
export -f ff part
export out
for codec in h264 hevc; do seq 0 99 | xargs -P "$(nproc)" -I{} bash -c "part {} $codec"; done

ff -f lavfi -i "testsrc2=size=320x180:rate=25" -f lavfi -i "sine=frequency=440:sample_rate=48000" -t 20 \
    -c:v libx264 -preset veryfast -pix_fmt yuv420p -g 100 -c:a aac -b:a 96k "$out/other/long.mp4"
for i in 0 1 2 3 4; do ff -ss "$((i * 3 + 1)).3" -t 2.5 -i "$out/other/long.mp4" -c copy "$out/trimmed/$i.mp4"; done
for i in 0 1 2; do
    ff -f lavfi -i "testsrc2=size=320x180:rate=30000/1001,hue=h=$((i * 90))" -f lavfi -i "sine=frequency=$((400 + i * 50)):sample_rate=44100" -t "2.$((i * 3 + 1))" \
        -c:v libx264 -preset veryfast -pix_fmt yuv420p -c:a aac -b:a 96k "$out/ntsc/$i.mp4"
done

# Each of these differs from h264/000.mp4 in one thing.
base=(-f lavfi -i "testsrc2=size=320x180:rate=25" -f lavfi -i "sine=frequency=440:sample_rate=48000" -t 1)
x264=(-c:v libx264 -preset veryfast -pix_fmt yuv420p -g 25)
aac=(-c:a aac -b:a 96k)
ff -f lavfi -i "testsrc2=size=640x360:rate=25" -f lavfi -i "sine=sample_rate=48000" -t 1 "${x264[@]}" "${aac[@]}" "$out/other/size.mp4"
ff "${base[@]}" "${x264[@]}" "${aac[@]}" -ar 44100 "$out/other/rate.mp4"
ff "${base[@]}" "${x264[@]}" "${aac[@]}" -ac 2 "$out/other/channels.mp4"
ff "${base[@]}" "${x264[@]}" -profile:v baseline "${aac[@]}" "$out/other/profile.mp4"
ff "${base[@]}" "${x264[@]}" -an "$out/other/silent.mp4"
ff "${base[@]}" -map 0 -map 1 -map 1 "${x264[@]}" "${aac[@]}" "$out/other/two_sounds.mp4"
ff "${base[@]}" "${x264[@]}" -c:a libmp3lame "$out/other/mp3.mp4"
ff -display_rotation 90 -i "$out/h264/000.mp4" -c copy "$out/other/turned.mp4"
ff -i "$out/h264/000.mp4" -c copy -video_track_timescale 90000 "$out/other/timescale.mp4"
ls "$out"/* | wc -l
