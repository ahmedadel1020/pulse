"""What mpv shows from a track that bbsubs added: mpv.py BBSUBS FILM.mp4 FILE ...     FILM without sound, a few minutes long.
mpv plays the film without a window, 20 times as fast; a script inside it reports each title with its begin and end. They
must be the titles of the file, by bbsubs convert. Titles of less than 200 ms can be missed at that speed."""
import json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
bb, film, files = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]), [os.path.abspath(x) for x in sys.argv[3:]]
sys.argv = ["", bb, "x", "x", film]
import compare
os.chdir(tempfile.mkdtemp())
open("report.lua", "w").write("""
local u = require 'mp.utils'
mp.observe_property('sub-text', 'string', function(_, v)
  if v and v ~= '' then local f = io.open('seen', 'a'); f:write(u.format_json({mp.get_property_number('sub-start'), mp.get_property_number('sub-end'), v}), '\\n'); f:close() end
end)""")
length = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", film], capture_output=True, text=True).stdout) * 1000
clean = lambda s: "\n".join(l.strip() for l in s.replace("\u00a0", " ").split("\n") if l.strip())
bad = titles = 0
for f in files:
    subprocess.run([bb, "convert", f, "--to", "srt", "-o", "o.srt"], check=True, capture_output=True)
    subprocess.run([bb, "add", film, f, "--default", "-o", "a.mp4"], check=True, capture_output=True)
    rows = [(a, b, clean(t)) for a, b, t in compare.plain(compare.join(compare.rows_srt(open("o.srt", encoding="utf8").read()))) if b < length]
    if os.path.exists("seen"): os.remove("seen")
    subprocess.run(["mpv", "--no-config", "--vo=null", "--ao=null", "--speed=20", "--sid=1", "--script=report.lua", "a.mp4"], capture_output=True)
    seen = {(round(a * 1000), round(b * 1000), clean(t)) for a, b, t in map(json.loads, open("seen", encoding="utf8")) if b * 1000 < length} if os.path.exists("seen") else set()
    wrong = [x for x in seen if x not in rows]
    missed = [x for x in rows if x not in seen and x[1] - x[0] >= 200]
    titles += len(seen)
    print(os.path.basename(f), len(rows), "titles,", len(seen), "seen,", len(wrong), "wrong", wrong[:2], len(missed), "missed", missed[:2])
    bad += bool(wrong or missed or (rows and not seen))
print(len(files), "files,", titles, "titles seen,", bad, "files wrong")
