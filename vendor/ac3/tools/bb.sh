# bb.sh KIND SEED [name=value ...]: a made stream, bbac3 against the model
k=$1; s=$2; shift 2; d=/dev/shm/g; f=$d/b$k.$s
r=$(python3 make.py $f $s $k "$@" 2>&1) || { echo "$k $s MAKE $(echo "$r" | tail -1)"; exit; }
c=$(echo "$r" | sed -E 's/.*"channels": ([0-9]+).*/\1/'); a=$(echo "$r" | sed -E 's/.*"acmod": ([0-9]+).*/\1/'); l=$(echo "$r" | sed -E 's/.*"lfeon": ([0-9]+).*/\1/')
case $a$l in 70) o=02134;; 71) o=021534;; 30) o=021;; 31) o=0213;; 50) o=0213;; 51) o=02143;; 41) o=0132;; 61) o=01423;; *) o=012345; o=${o:0:$c};; esac
e=$(${BB:-/tmp/bbac3} decode $f -o $f.wav --drc off --format f32 2>&1 >/dev/null| head -c 160)
ffmpeg -v error -y -i $f.wav -f f32le $f.bb
echo "$k $s a$a l$l $(python3 cmp.py $f.f32 $f.bb $c $o | sed 's/level.*//') ${e:+error $e} | $(echo "$r" | sed 's/.*seen": //')"
rm -f $f $f.bb $f.f32 $f.wav
