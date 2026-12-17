"""Build a new set from the original local FBK archive, without reading predictions."""
import sys,io,json,csv,zipfile,tarfile,itertools,hashlib
from pathlib import Path
import numpy as np
from engine import ROOT,load_rgb,save_rgb,sha,filehash
ARCHIVE="5e7cb32ba0fd5686df7e018a053c43cb25796780d5cf8456e11ccb308b095af6"
def pick(index,previous):
    gt=[(float(l.split()[0]),(len(l.split())-1)//4) for l in (index/'ref.txt').read_text().splitlines() if l.strip()]
    old=np.array([float(r['time_s']) for r in previous if r['time_s'] and r['group'] in ('hold','lab','static')])
    used={r['original'] for r in previous}
    bins=[[],[],[]]
    for c,it in itertools.groupby(gt,lambda v:min(v[1],2)):
        g=list(it)
        for t,n in g:
            if t<g[0][0]+1.1 or t>g[-1][0]-1.1 or np.min(abs(old-t))<.21:continue
            if bins[c] and t-bins[c][-1][0]<(.42 if c==0 else .84):continue
            bins[c].append((t,n))
    print('pools',list(map(len,bins)),flush=True)
    chosen=[]
    for cat,size in enumerate([50,30,20]):
        seq=bins[cat]
        assert len(seq)>=size
        for j in range(size):
            t,n=seq[int((j+.5)*len(seq)/size)]
            cam=1+(j+(2 if cat==1 else 0))%4
            chosen.append((t,n,cam))
    cameras={}
    for cam in range(1,5):
        a=[line.split() for line in (index/f'cam{cam}.txt').read_text().splitlines() if line.strip()]
        cameras[cam]=(a,np.array([float(k[1])+float(k[2])*1e-6 for k in a]))
    entries={}
    for i,(t,n,c) in enumerate(sorted(chosen),1):
        a,times=cameras[c];ix=int(np.argmin(abs(times-t)));p=f'cam{c}/'+a[ix][0]
        assert p not in used and p not in entries and abs(times[ix]-t)<=.04
        entries[p]=dict(id=f'F{i:03d}',camera=c,time_s=t,frame_s=round(float(times[ix]),6),truth=int(n>0),count=n,original=p)
    assert len(entries)==100 and len(set(t for t,n,c in chosen))==100
    return entries
def main(base,old,out):
    with (old/'reports/sources.csv').open(encoding='utf-8-sig') as f:previous=list(csv.DictReader(f))
    rows=pick(base/'cache/fbk',previous)
    zpath=base/'archives/lab_complete.zip'
    assert filehash(zpath)==ARCHIVE
    out.mkdir(exist_ok=False,parents=True)
    with zipfile.ZipFile(zpath) as z,z.open('LAB/Visor.tar.gz') as f,tarfile.open(fileobj=f,mode='r|gz',bufsize=1<<20) as ta:
        assert z.read('LAB/LAB-GROUNDTRUTH.ref.txt')==(base/'cache/fbk/ref.txt').read_bytes()
        for it in ta:
            if it.name in [f'cam{c}/index.dmp' for c in range(1,5)]:assert ta.extractfile(it).read()==(base/'cache/fbk'/(it.name.split('/')[0]+'.txt')).read_bytes()
            if it.name not in rows:continue
            r=rows[it.name];buf=ta.extractfile(it).read()
            x=load_rgb(io.BytesIO(buf));r.update(file_sha=hashlib.sha256(buf).hexdigest(),rgb_sha=sha(x))
            save_rgb(out/(r['id']+'.png'),x)
        while f.read(1<<20):pass
    fresh={r['rgb_sha'] for r in rows.values()}
    assert len(fresh)==100 and not fresh.intersection({r['rgb_sha'] for r in previous})
    (out/'frames.json').write_text(json.dumps(list(rows.values()),indent=1),encoding='utf8')
    print('PASS 100 distinct new frames')
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
