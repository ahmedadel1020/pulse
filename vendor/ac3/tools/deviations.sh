# deviations.sh WORK: streams that hit cases where ffmpeg parts ways with the standard; largest difference to the model in steps, ffmpeg from PATH
cd "$(dirname "$0")"; d=$1; mkdir -p $d; one(){ n=$1; k=$2; shift 2; hi=0; for s in 1 2 3 4 5 6; do timeout 20 python3 make.py $d/x $s $k n=4 "$@" > $d/j 2>/dev/null || continue; c=$(sed -E 's/.*"channels": ([0-9]+).*/\1/' $d/j); ffmpeg -nostdin -v fatal -y -drc_scale 0 -f $k -i $d/x -f f32le $d/y; python3 - $d $c <<'P'
import sys,numpy as np
d,c=sys.argv[1],int(sys.argv[2]); a=np.fromfile(d+"/x.f32","<f4").reshape(-1,c); b=np.fromfile(d+"/y","<f4")
b=b.reshape(-1,c) if len(b)%c==0 else b[:0].reshape(-1,c); m=min(len(a),len(b)); print(float(abs(a[:m]-b[:m]).max()*32768) if m else -1)
P
done | sort -g | tail -1 | xargs printf "%-60s %s\n" "$n"; }
one "control AC-3" ac3 acmod=2 lfeon=0
one "control E-AC-3" eac3 acmod=2 lfeon=0 nofour=1
one "offsets for a block" eac3 acmod=2 lfeon=0 nofour=1 snroffststr=1
one "one channel with offsets 0" ac3 acmod=2 lfeon=0 csnroffst=0 snr=0 p_cpl=0 floorcod=7
