#!/usr/bin/env bash
# Makes the generated test files with ffmpeg. Usage: make_samples.sh OUT_DIR
set -euo pipefail
out=$1
mkdir -p "$out"

ff() { ffmpeg -nostdin -hide_banner -loglevel error -y "$@"; }
pic() { echo "testsrc2=size=$1:rate=$2:duration=$3"; }
snd() { echo "sine=frequency=$1:sample_rate=$2:duration=$3"; }

V=(-f lavfi -i "$(pic 320x180 25 6)")
A=(-f lavfi -i "$(snd 440 48000 6)")
X264=(-c:v libx264 -preset veryfast -pix_fmt yuv420p -g 50)
X265=(-c:v libx265 -preset ultrafast -pix_fmt yuv420p -x265-params "log-level=error:keyint=50")
AAC=(-c:a aac -b:a 96k)

# The base files.
ff "${V[@]}" "${A[@]}" "${X264[@]}" "${AAC[@]}" "$out/h264_aac_back.mp4"
ff "${V[@]}" "${A[@]}" "${X264[@]}" "${AAC[@]}" -movflags +faststart "$out/h264_aac_front.mp4"
ff "${V[@]}" "${A[@]}" "${X265[@]}" "${AAC[@]}" "$out/hevc_aac_hev1.mp4"
ff "${V[@]}" "${A[@]}" "${X265[@]}" "${AAC[@]}" -tag:v hvc1 -movflags +faststart "$out/hevc_aac_hvc1.mp4"
B="$out/h264_aac_back.mp4"
H="$out/hevc_aac_hev1.mp4"

# Offsets, edit lists and time scales.
ff "${V[@]}" "${A[@]}" "${X264[@]}" -bf 0 "${AAC[@]}" "$out/h264_no_b.mp4"
ff -i "$B" -c copy -movflags +negative_cts_offsets "$out/h264_negative_ctts.mp4"
ff -i "$H" -c copy -movflags +negative_cts_offsets "$out/hevc_negative_ctts.mp4"
ff -i "$B" -c copy -use_editlist 0 "$out/no_edit_list.mp4"
ff -i "$B" -c copy -video_track_timescale 90000 "$out/timescale_90000.mp4"
ff -i "$B" -itsoffset 1.3 -i "$B" -map 0:v -map 1:a -c copy "$out/audio_late.mp4"
ff -itsoffset 0.7 -i "$B" -i "$B" -map 0:v -map 1:a -c copy "$out/video_late.mp4"
ff -ss 3.1 -i "$B" -c copy "$out/trim_edit_list.mp4"
ff -ss 3.1 -i "$H" -c copy "$out/trim_edit_list_hevc.mp4"

# Rates, sizes, channels and several tracks.
ff -f lavfi -i "$(pic 320x180 30000/1001 5)" -f lavfi -i "$(snd 330 44100 5)" "${X264[@]}" "${AAC[@]}" "$out/ntsc_44100.mp4"
ff -f lavfi -i "$(pic 320x180 60 4)" -vf "select='not(mod(n,3))+gt(n,120)'" -fps_mode vfr "${X264[@]}" "$out/variable_rate.mp4"
ff "${V[@]}" "${A[@]}" -f lavfi -i "$(snd 880 44100 6)" -map 0 -map 1 -map 2 "${X264[@]}" "${AAC[@]}" -metadata:s:a:0 language=eng -metadata:s:a:1 language=deu "$out/two_audio.mp4"
ff "${V[@]}" -f lavfi -i "$(pic 160x90 10 6)" "${A[@]}" -map 0 -map 1 -map 2 "${X264[@]}" "${AAC[@]}" "$out/two_video.mp4"
ff "${A[@]}" "${AAC[@]}" "$out/audio_only.m4a"
ff "${A[@]}" "${AAC[@]}" -ac 6 "$out/audio_5_1.m4a"
ff -f lavfi -i "$(snd 440 8000 6)" "${AAC[@]}" -b:a 16k "$out/audio_8000.m4a"
ff "${V[@]}" "${X264[@]}" "$out/video_only.mp4"
ff "${V[@]}" "${X264[@]}" -frames:v 1 "$out/one_frame.mp4"
ff "${V[@]}" "${X264[@]}" -g 1 "$out/all_key.mp4"
ff "${V[@]}" "${X264[@]}" -g 1000 -sc_threshold 0 "$out/one_key.mp4"

# QuickTime.
ff "${V[@]}" "${A[@]}" "${X264[@]}" "${AAC[@]}" "$out/h264_aac.mov"
ff "${V[@]}" "${A[@]}" "${X265[@]}" "${AAC[@]}" -tag:v hvc1 -timecode 01:00:00:00 "$out/hevc_timecode.mov"
ff "${V[@]}" "${A[@]}" -c:v prores_ks -c:a pcm_s16le "$out/prores_pcm.mov"
ff "${V[@]}" "${A[@]}" -c:v mjpeg -pix_fmt yuvj420p -c:a pcm_s16be "$out/mjpeg_pcm.mov"

# Fragments.
ff -i "$B" -c copy -movflags +frag_keyframe+empty_moov "$out/frag_empty_moov.mp4"
ff -i "$B" -c copy -movflags +frag_keyframe "$out/frag_hybrid.mp4"
ff -i "$B" -c copy -movflags +frag_keyframe+empty_moov+default_base_moof "$out/frag_base_moof.mp4"
ff -i "$B" -c copy -movflags +frag_keyframe+empty_moov+separate_moof "$out/frag_separate.mp4"
ff -i "$B" -c copy -movflags +frag_keyframe+empty_moov+omit_tfhd_offset "$out/frag_no_offset.mp4"
ff -i "$B" -c copy -movflags +cmaf "$out/frag_cmaf.mp4"
ff -i "$B" -c copy -movflags +dash+delay_moov -frag_duration 500000 "$out/frag_dash_short.mp4"
ff -i "$B" -c copy -movflags +frag_every_frame+empty_moov "$out/frag_every_frame.mp4"
ff -i "$B" -c copy -movflags +frag_keyframe+empty_moov+negative_cts_offsets "$out/frag_negative.mp4"
ff -i "$H" -c copy -movflags +frag_keyframe+empty_moov+default_base_moof "$out/frag_hevc.mp4"
ff -i "$out/two_audio.mp4" -map 0 -c copy -movflags +frag_keyframe+empty_moov+default_base_moof "$out/frag_two_audio.mp4"
ff -i "$B" -c copy -f ismv "$out/smooth.ismv"

# Outside the support list.
ff "${A[@]}" -c:a alac "$out/alac.m4a"
ff "${V[@]}" "${A[@]}" "${X264[@]}" -c:a libmp3lame "$out/h264_mp3.mp4"
ff "${V[@]}" "${A[@]}" "${X264[@]}" -c:a ac3 "$out/h264_ac3.mp4"
ff "${V[@]}" "${A[@]}" "${X264[@]}" -c:a libopus -strict -2 "$out/h264_opus.mp4"
ff -f lavfi -i "$(pic 160x90 10 2)" -c:v libsvtav1 -preset 12 "$out/av1.mp4" 2>/dev/null
printf '1\n00:00:01,000 --> 00:00:02,500\nfirst\n\n2\n00:00:03,000 --> 00:00:04,000\nsecond\n' > "$out/text.srt"
ff -i "$B" -i "$out/text.srt" -map 0 -map 1 -c copy -c:s mov_text "$out/subtitle.mp4"
rm "$out/text.srt"

# Files with 64 bit offsets and box sizes, made from the ones above.
here=$(cd "$(dirname "$0")" && pwd)
python3 -I "$here/widen.py" "$out/h264_aac_back.mp4" "$out/wide_back.mp4"
python3 -I "$here/widen.py" "$out/h264_aac_front.mp4" "$out/wide_front.mp4"
ls "$out" | wc -l
