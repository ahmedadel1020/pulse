#!/usr/bin/env bash
# Makes the generated test files with ffmpeg and mkvmerge. Usage: make_samples.sh OUT_DIR
set -euo pipefail
out=$1
mkdir -p "$out"
t=$(mktemp -d)
trap 'rm -r "$t"' EXIT

ff() { ffmpeg -nostdin -hide_banner -loglevel error -y "$@"; }
mm() { mkvmerge -q "$@" > "$t/log" || [ $? = 1 ] || { cat "$t/log"; exit 1; }; }
pic() { echo "testsrc2=size=$1:rate=$2:duration=$3"; }
snd() { echo "sine=frequency=$1:sample_rate=$2:duration=$3"; }

V=(-f lavfi -i "$(pic 320x180 25 6)")
F=(-f lavfi -i "$(pic 320x180 24000/1001 6)")
A=(-f lavfi -i "$(snd 440 48000 6)")
X264=(-c:v libx264 -preset veryfast -pix_fmt yuv420p -g 50)
X265=(-c:v libx265 -preset ultrafast -pix_fmt yuv420p)
H="log-level=error:keyint=50"
AAC=(-c:a aac -b:a 96k)
VP9=(-c:v libvpx-vp9 -deadline realtime -cpu-used 8 -b:v 300k)
OPUS=(-c:a libopus -b:a 64k)

# Pictures, by ffmpeg.
ff "${V[@]}" "${A[@]}" "${X264[@]}" "${AAC[@]}" "$out/ff_h264_aac.mkv"
ff "${V[@]}" "${A[@]}" "${X264[@]}" -bf 0 "${AAC[@]}" "$out/ff_h264_no_b.mkv"
ff -f lavfi -i "$(pic 320x180 30000/1001 6)" -f lavfi -i "$(snd 330 44100 6)" "${X264[@]}" "${AAC[@]}" "$out/ff_ntsc_44100.mkv"
ff "${F[@]}" "${A[@]}" "${X264[@]}" -bf 5 -x264-params b-pyramid=normal "${AAC[@]}" "$out/ff_film_pyramid.mkv"
ff -f lavfi -i "$(pic 320x180 60 4)" "${X264[@]}" "$out/ff_60.mkv"
ff -f lavfi -i "$(pic 320x180 60 4)" -vf "select='not(mod(n,3))+gt(n,120)'" -fps_mode vfr "${X264[@]}" "$out/ff_variable_rate.mkv"
ff "${V[@]}" "${X264[@]}" -flags +ildct+ilme -x264-params tff=1 "$out/ff_interlaced.mkv"
ff "${V[@]}" "${A[@]}" "${X265[@]}" -x265-params "$H" "${AAC[@]}" "$out/ff_hevc_aac.mkv"
ff "${V[@]}" "${X265[@]}" -x265-params "$H:repeat-headers=1" "$out/ff_hevc_repeated_headers.mkv"
ff "${V[@]}" -c:v libx265 -preset ultrafast -pix_fmt yuv420p10le -color_primaries bt2020 -color_trc smpte2084 -colorspace bt2020nc -x265-params "$H:hdr10=1:colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc:master-display=G(13250,34500)B(7500,3000)R(34000,16000)WP(15635,16450)L(10000000,50):max-cll=1000,400" "$out/ff_hevc_hdr.mkv"
ff "${V[@]}" "${A[@]}" "${VP9[@]}" "${OPUS[@]}" "$out/ff_vp9_opus.webm"
ff "${V[@]}" -pix_fmt yuv420p10le -c:v libvpx-vp9 -profile:v 2 -cpu-used 8 -b:v 300k -color_primaries bt2020 -color_trc smpte2084 -colorspace bt2020nc "$out/ff_vp9_10_bit.webm"
ff "${V[@]}" -pix_fmt yuv444p "${VP9[@]}" -profile:v 1 "$out/ff_vp9_444.webm"
ff "${V[@]}" "${A[@]}" -c:v libsvtav1 -preset 12 "${OPUS[@]}" "$out/ff_av1_opus.webm" 2>/dev/null
ff "${V[@]}" "${X264[@]}" -frames:v 1 "$out/ff_one_frame.mkv"
ff "${V[@]}" "${X264[@]}" -vf setsar=64/45 "$out/ff_wide_pixels.mkv"
ff "${V[@]}" "${X264[@]}" -color_range pc -color_primaries bt709 -color_trc bt709 -colorspace bt709 "$out/ff_full_range.mkv"
ff "${V[@]}" "${X264[@]}" "$t/plain.mp4"
for turn in 90 180 270; do ff -display_rotation $turn -i "$t/plain.mp4" -c copy "$out/ff_turned_$turn.mkv"; done

# Sound, by ffmpeg.
ff "${A[@]}" "${AAC[@]}" -ac 6 "$out/ff_aac_5_1.mka"
ff -f lavfi -i "$(snd 440 8000 6)" "${AAC[@]}" -b:a 16k "$out/ff_aac_8000.mka"
ff "${A[@]}" "${OPUS[@]}" -ac 6 "$out/ff_opus_5_1.mka"
ff "${A[@]}" "${OPUS[@]}" -frame_duration 60 "$out/ff_opus_60_ms.webm"
ff "${A[@]}" "${OPUS[@]}" -frame_duration 2.5 "$out/ff_opus_2_5_ms.webm"
ff "${A[@]}" -c:a flac "$out/ff_flac.mka"
ff -f lavfi -i "$(snd 440 96000 6)" -c:a flac -sample_fmt s32 "$out/ff_flac_96000_24_bit.mka"
ff "${A[@]}" -c:a libmp3lame "$out/ff_mp3.mka"
ff -f lavfi -i "$(snd 440 22050 6)" -c:a libmp3lame "$out/ff_mp3_22050.mka"
ff "${V[@]}" "${A[@]}" "${X264[@]}" -c:a ac3 -ac 6 "$out/ff_h264_ac3.mkv"
ff "${V[@]}" "${A[@]}" "${X264[@]}" -c:a eac3 -ac 6 "$out/ff_h264_eac3.mkv"

# Clusters, times and several tracks, by ffmpeg.
B="$out/ff_h264_aac.mkv"
ff -i "$B" -c copy -f matroska -live 1 "$out/ff_live.mkv"
ff -i "$B" -c copy -f matroska - > "$out/ff_pipe.mkv" < /dev/null
ff -i "$out/ff_vp9_opus.webm" -c copy -f webm -live 1 -cluster_time_limit 200 - > "$out/ff_live_short_clusters.webm" < /dev/null
ff -i "$B" -itsoffset 1.3 -i "$B" -map 0:v -map 1:a -c copy "$out/ff_audio_late.mkv"
ff -itsoffset 0.7 -i "$B" -i "$B" -map 0:v -map 1:a -c copy "$out/ff_video_late.mkv"
ff -i "$B" -c copy -output_ts_offset 5000 "$out/ff_starts_late.mkv"
ff -i "$B" -c copy -reserve_index_space 4096 "$out/ff_index_front.mkv"
printf '1\n00:00:01,000 --> 00:00:02,500\nfirst\n\n2\n00:00:03,000 --> 00:00:04,000\nsecond\n' > "$t/text.srt"
printf ';FFMETADATA1\ntitle=A title\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=3000\ntitle=One\n' > "$t/chapters.txt"
ff "${V[@]}" "${A[@]}" -f lavfi -i "$(snd 880 44100 6)" -i "$t/text.srt" -i "$t/chapters.txt" -map 0 -map 1 -map 2 -map 3 -map_metadata 4 "${X264[@]}" "${AAC[@]}" -c:s srt \
    -metadata:s:a:0 language=ger -metadata:s:a:1 language=fre -metadata:s:a:1 title=Second -attach "$t/text.srt" -metadata:s:t mimetype=text/plain "$out/ff_everything.mkv"

# The same material through mkvmerge, with its options.
ff "${V[@]}" "${A[@]}" "${X264[@]}" "${AAC[@]}" "$t/base.mp4"
ff "${F[@]}" "${A[@]}" "${X264[@]}" -c:a ac3 "$t/film_ac3.mp4"
ff "${A[@]}" -c:a libmp3lame "$t/sound.mp3"
ff "${A[@]}" -c:a ac3 -ac 6 "$t/sound.ac3"
ff "${A[@]}" -c:a eac3 -ac 6 "$t/sound.eac3"
ff "${A[@]}" -c:a flac "$t/sound.flac"
ff "${A[@]}" "${OPUS[@]}" "$t/sound.opus"
ff "${V[@]}" "${X265[@]}" -x265-params "$H" "$t/picture.hevc"
mm -o "$out/mm_base.mkv" "$t/base.mp4"
mm -o "$out/mm_film_ac3.mkv" "$t/film_ac3.mp4"
mm -o "$out/mm_mp3_ebml_laces.mka" --engage lacing_ebml "$t/sound.mp3"
mm -o "$out/mm_mp3_xiph_laces.mka" --engage lacing_xiph "$t/sound.mp3"
mm -o "$out/mm_ac3_laces.mka" "$t/sound.ac3"
mm -o "$out/mm_eac3.mka" "$t/sound.eac3"
mm -o "$out/mm_flac.mka" "$t/sound.flac"
mm -o "$out/mm_opus.mka" "$t/sound.opus"
mm -o "$out/mm_hevc.mkv" "$t/picture.hevc"
mm -o "$out/mm_stripped_ac3.mkv" --compression 1:analyze_header_removal "$t/film_ac3.mp4"
mm -o "$out/mm_stripped_mp3.mka" --compression 0:analyze_header_removal "$t/sound.mp3"
mm -o "$out/mm_stripped_all.mkv" --compression 0:analyze_header_removal --compression 1:analyze_header_removal "$t/film_ac3.mp4"
mm -o "$out/mm_groups.mkv" --engage no_simpleblocks --enable-durations "$t/base.mp4"
mm -o "$out/mm_no_index.mkv" --no-cues --cluster-length 300ms "$t/base.mp4"
mm -o "$out/mm_fine_ticks.mkv" --timestamp-scale 10000 "$t/base.mp4"
mm -o "$out/mm_coarse_ticks.mkv" --timestamp-scale 5000000 "$t/base.mp4"
mm -o "$out/mm_sound_moved.mkv" --sync 1:700 "$t/base.mp4"
mm -o "$out/mm_cut.mkv" --split parts:2s-5s "$t/base.mp4"
mm -o "$out/mm_cropped.mkv" --cropping 0:20,10,20,10 --title "Cropped" "$t/base.mp4"
mm -o "$out/mm_zlib_text.mkv" "$t/base.mp4" "$t/text.srt"
mm -w -o "$out/mm_vp9.webm" "$out/ff_vp9_opus.webm"

# mkvmerge 82 finds nothing to take off and leaves an empty entry for a compression. ffmpeg 6.1 takes
# that for zlib and reads no packet, so compare.py uses the same packets from another file.
echo mm_film_ac3.mkv > "$out/mm_stripped_ac3.mkv.same"
echo mm_film_ac3.mkv > "$out/mm_stripped_all.mkv.same"
echo mm_mp3_ebml_laces.mka > "$out/mm_stripped_mp3.mka.same"

# Forms that neither program makes, by remake.py.
re() { python3 -I "$(dirname "$0")/remake.py" "$out/$1" "$out/$2" "${@:3}" > "$t/log" || { cat "$t/log"; exit 1; }; }
re ff_h264_ac3.mkv re_stripped.mkv strip
re ff_mp3.mka re_stripped_laces.mka strip lace=ebml
re ff_opus_5_1.mka re_opus_xiph.mka lace=xiph
re ff_h264_ac3.mkv re_fixed_laces.mkv lace=fixed
re ff_h264_aac.mkv re_groups_filled.mkv groups fill
re ff_h264_aac.mkv re_open_filled.mkv open fill
re ff_h264_aac.mkv re_tracks_last.mkv tracks-last
re ff_film_pyramid.mkv re_ticks_100_us.mkv scale=100000
re ff_film_pyramid.mkv re_ticks_10_ms.mkv scale=10000000
ls "$out" | wc -l
