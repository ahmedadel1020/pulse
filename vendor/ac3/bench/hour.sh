#!/bin/bash
# Damaged files for one hour (or SECONDS_TO_RUN): three programs in memory and one that starts the real tool.
# hour.sh BBAC3 FUZZ SEEDS_DIR OUT_DIR
set -u
tool=$1 fuzz=$2 seeds=$3 out=$4 seconds=${SECONDS_TO_RUN:-3600}
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$out"
{ date -u +"start %FT%TZ"; sha256sum "$tool" "$fuzz" | sed 's/ .*\// /'; } > "$out/times.txt"
for i in 1 2 3; do
  (
    /usr/bin/time -f "seconds %e, most memory %M KB" -o "$out/memory$i.txt" timeout "$seconds" "$fuzz" "$seeds" "$((i * 1000000000000))" 900000000000 2> "$out/errors$i.txt" |
      awk '{ last = $0 } NR % 1000 == 0 { print; fflush() } END { print last }' > "$out/progress$i.txt"
    echo "exit ${PIPESTATUS[0]} (124 is the end of the time)" >> "$out/progress$i.txt"
  ) &
done
python3 "$here/processes.py" "$tool" "$fuzz" "$seeds" 7000000000000 "$seconds" "$out/processes.json" > "$out/processes.txt" 2>&1 &
wait
date -u +"end %FT%TZ" >> "$out/times.txt"
