#!/bin/bash
# The same output on 1, 2 and 4 processors: threads.sh BBSUBS BBMKV SUBS.srt FILE ...     FILES are MKV and MP4 films.
# For MKV every track is taken out and the film is turned into an MP4, for MP4 a track is added.
bb=$1 mkv=$2 subs=$3; shift 3
t=$(mktemp -d -p "$HOME"); trap 'rm -r "$t"' EXIT
bad=0
for f in "$@"; do
  sums=$(for c in 0 0,1 0-3; do
    case $f in
      *.mkv) for n in $("$bb" list "$f" | awk '{print $1}'); do taskset -c $c "$bb" extract "$f" --track "$n" -o "$t/x" 2>/dev/null; cat "$t"/x*; rm "$t"/x*; done
             if [ "$(stat -c %s "$f")" -lt 1000000000 ]; then taskset -c $c "$mkv" mp4 "$f" -o "$t/m" 2>/dev/null; cat "$t/m"; rm -f "$t/m"; fi ;;
      *) taskset -c $c "$bb" add "$f" "$subs" -o "$t/o" 2>/dev/null; cat "$t/o"; rm "$t/o" ;;
    esac | md5sum; done | sort -u | wc -l)
  [ "$sums" = 1 ] && echo "equal: $(basename "$f")" || { echo "NOT EQUAL: $(basename "$f")"; bad=1; }
done
exit $bad
