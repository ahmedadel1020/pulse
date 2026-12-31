# many.sh KIND FROM TO [name=value ...]: only what is wrong, one short line each
k=$1; a=$2; b=$3; shift 3
seq $a $b | xargs -P4 -I{} bash -c 'x=$(bash check.sh "$@" 2>&1 | tr -d "\n"); echo "$x"' _ $k {} "$@" | python3 -c "
import re,sys
v=[];bad=[]
for l in sys.stdin:
    m=re.search(r'max \[(.*?)\]',l)
    if not m: bad.append(l[:20]+' '+l[-90:].strip()); continue
    x=max(map(float,m.group(1).split()))
    if x>1 or 'error' in l: bad.append(re.sub(r' max.*?rms \[.*?\]','',l)[:32]+' %.1f '%x+'; '.join(sorted(set(re.findall(r'\] (.*?)(?=  |\||$)',l[l.index('rms'):]))))[:160]+' '+l[l.index('|'):].strip()[:200])
    else: v.append(x)
print(len(v),'right, highest %.2f'%max(v or [0]),len(bad),'not'); print('\n'.join(bad[:int('${SHOW:-6}')]))"
