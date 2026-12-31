# check.sh KIND SEED [name=value ...]: a made stream through ffmpeg against the model
k=$1; s=$2; shift 2; d=/dev/shm/g; mkdir -p $d; f=$d/$k.$s
r=$(python3 make.py $f $s $k "$@" 2>&1) || { echo "$k $s MAKE $(echo "$r" | tail -2)"; exit; }
c=$(echo "$r" | sed -E 's/.*"channels": ([0-9]+).*/\1/'); a=$(echo "$r" | sed -E 's/.*"acmod": ([0-9]+).*/\1/'); l=$(echo "$r" | sed -E 's/.*"lfeon": ([0-9]+).*/\1/')
case $a$l in 70) o=02134;; 71) o=021534;; 30) o=021;; 31) o=0213;; 50) o=0213;; 51) o=02143;; 41) o=0132;; 61) o=01423;; *) o=012345; o=${o:0:$c};; esac
e=$(ffmpeg -v error -y -drc_scale 0 -f $k -i $f -f f32le $f.ff 2>&1 | sort | uniq -c | head -3 | cut -c1-150)
echo "$k $s a$a l$l $(python3 cmp.py $f.f32 $f.ff $c $o | sed 's/level.*//') $e | $(echo "$r" | sed 's/.*seen": //')"
rm -f $f $f.ff $f.f32
