"""Quality control of the 40 x 35 specialization of Stage8_RGB128.
No changes to the mask or measurement data. Valid split is never opened here.
"""
from dataclasses import asdict, replace
import time, csv
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from search import Config,model,reconstruct
from dataset import ROOT,setup,DEV,source,acquire,digest,metrics
from dataset import readmemh
import div2k
PARENT=Config(outer=40,inner=6,lam=8,end=5,cut=10,box=2,debias=1)
FIXED=replace(PARENT,inner=35)
def compare(workers=4):
    dst=ROOT/'build/recheck35'
    dst.mkdir(parents=True,exist_ok=True)
    div2k.get('train',False)
    dataset=div2k.load('train')
    names=[f'div{i:04d}' for i in range(721,801)]+list(DEV)
    photos=[dataset[i] for i in range(720,800)]+[source(n) for n in DEV]
    m,_=setup()
    pairs=[(n,a,acquire(a,m)) for n,a in zip(names,photos)]
    model()
    configs={'parent':PARENT,'direct':FIXED}
    t=time.monotonic()
    prev=None
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for label,c in configs.items():
            def f(tup):
                n,img,y=tup
                out,st=reconstruct(y,c)
                if label=='parent' and n=='synthetic':
                    assert np.array_equal(out.transpose(2,0,1).ravel(),readmemh(ROOT/'data/prior_40x6.mem',16))
                return dict(name=n,**asdict(c),**metrics(img,out),max_v=st[:,0].max(),
                   outside=int(st[:,4].sum()),peak_grad=st[:,3].max(),image_hash=digest(img),measurement_hash=digest(y.astype('<i4')),
                   result_hash=digest(out.transpose(2,0,1).astype('<u2')))
            filename=dst/f'{label}.csv'
            rows=list(pool.map(f,pairs))
            with filename.open('w',newline='') as fp:
                csvout=csv.DictWriter(fp,fieldnames=list(rows[0]))
                csvout.writeheader();csvout.writerows(rows)
            if (ROOT/'reports/algorithm'/filename.name).is_file():
                old=list(csv.DictReader((ROOT/'reports/algorithm'/filename.name).open(encoding='utf8')))
                assert len(old)==len(rows)
                for v,b in zip(rows,old,strict=True):
                    for k in ('name','image_hash','measurement_hash','result_hash'):assert v[k]==b[k]
                    for k in ('psnr_db','ssim'):assert abs(v[k]-float(b[k]))<1.e-8
            mat=np.array([[float(r[k]) for k in ('psnr_db','ssim')] for r in rows])
            if prev is None:prev=mat
            d=mat-prev
            print(label,round(time.monotonic()-t,1),'80',*np.round(mat[:80].mean(0),6),
                'change',*np.round(d[:80].mean(0),6),'worst',*np.round(d[:80].min(0),5),
                '7dev',*np.round(d[80:,0],4),'strength',c.lam,c.end,'max_v',max(int(r['max_v']) for r in rows),flush=True)
if __name__=='__main__':compare()
