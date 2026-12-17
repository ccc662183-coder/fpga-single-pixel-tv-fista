from weather import *
import sys,time,concurrent.futures as cf
from scales import ScaleDetector
from engine import sanity,filehash
from cases import CFG,MODE,LIMIT
from detector import WEIGHT_SHA
def run(base,n):
    assert MODE=='stretch_small' and LIMIT==.24
    print('PASS S8V6',sanity(),WEIGHT_SHA,flush=True)
    rows=sources()
    detector=ScaleDetector(1)
    def work(z):
        r,co=z;dest=path(base,r,co)
        jf=dest/'result.json';nf=dest/'arrays.npz'
        if jf.is_file():
            h=json.loads(jf.read_text(encoding='utf8'))
            assert h['file_sha']==filehash(nf) and h['source_sha']==r['rgb_sha'] and h['rgb_sha']==sha(weather(read(r),r['id'],co))
            return
        h,imgs,raw,y=pair(r,co,detector)
        dest.mkdir(exist_ok=True,parents=True)
        np.savez(nf,**imgs,y=y,**{'q_'+k:a for k,a in raw.items()})
        h['file_sha']=filehash(nf)
        tmp=jf.with_suffix('.tmp')
        tmp.write_text(json.dumps(h,allow_nan=False,ensure_ascii=False),encoding='utf8')
        tmp.replace(jf)
    todo=[(r,co) for co in LEVELS for r in rows]
    start=time.perf_counter()
    with cf.ThreadPoolExecutor(n) as pool:
        for i,_ in enumerate(pool.map(work,todo),1):
            if i%20==0: print(i,'/',len(todo),round(time.perf_counter()-start,2),'sec',flush=True)
    print('DONE',flush=True)
if __name__=='__main__':
    if not __debug__:raise SystemExit('Use Python without -O')
    run(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'计算缓存',int(sys.argv[2]) if len(sys.argv)>2 else 7)
