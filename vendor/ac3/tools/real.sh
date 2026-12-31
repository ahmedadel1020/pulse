# real.sh NAME KIND FRAMES: the noise-free form of a real stream, bbac3 against ffmpeg
n=$1; k=$2; d=/dev/shm/g; python3 frame.py ../media/$n.$k $d/$n.calm.$k ${3:-300} | cut -c1-200
for z in off on; do [ $z = on ] && s=1 || s=0
/tmp/bbac3 decode $d/$n.calm.$k -o $d/$n.wav --drc $z --format f32 2>&1 | cut -c1-30 | head -1; ffmpeg -v fatal -y -i $d/$n.wav -f f32le $d/$n.a; ffmpeg -v fatal -y -drc_scale $s -f $k -i $d/$n.calm.$k -f f32le $d/$n.b
echo "$n drc $z $(python3 cmp.py $d/$n.a $d/$n.b 6 2>&1 | tail -2)"; done
