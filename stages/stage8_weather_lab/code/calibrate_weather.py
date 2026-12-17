"""Separate old images for development. Grid expanded to the detector floor after initial checks."""
from weather import *
from engine import filehash,save_rgb,measure,iterative,backproject,packed,show8
from cases import records
import csv,sys
from concurrent.futures import ThreadPoolExecutor
def train(old):
    data=[r for r in records(old/'本机数据/hold.jsonl.gz') if r['cohort']=='hold']
    assert len(data)==768 and not {r['rgb_sha'] for r in data}&{s['rgb_sha'] for s in sources()}
    with (ROOT/'reports/标定分数.csv').open('w',encoding='utf-8-sig',newline='') as out:
        w=csv.writer(out)
        w.writerow(['id','condition','truth','rgb_sha',*METHODS])
        for row in data:w.writerow([row['id'],row['condition'],row['truth'],row['rgb_sha'],*[row['m'][m]['gate']['score'] for m in METHODS]])
    candidates=[]
    for n in range(1,61):
        t=n/100
        recalls=[];fprs=[]
        for co in ['veil70','clean']:
            for m in METHODS:
                rec=[(r['truth'],r['m'][m]['gate']['score']>=t) for r in data if r['condition']==co]
                recalls.append(sum(int(v) for label,v in rec if label==1)/192)
                fprs.append(sum(int(v) for label,v in rec if label==0)/192)
        candidates.append(dict(th=t,mean_recall=np.mean(recalls),worst_fpr=max(fprs),mean_fpr=np.mean(fprs),mean_balanced=(1+np.mean(recalls)-np.mean(fprs))/2))
    best=max((r for r in candidates if r['worst_fpr']<=.02),key=lambda r:(r['mean_balanced'],-r['mean_fpr'],r['th']))
    with (ROOT/'reports/独立时刻阈值标定.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(best));w.writeheader();w.writerows(candidates)
    print(best,flush=True)
    (ROOT/'reports/config.json').write_text(json.dumps(dict(threshold=best['th'],calibration_input_sha=filehash(old/'本机数据/hold.jsonl.gz'),baseline=.24,levels=LEVELS),indent=1),encoding='utf8')
def make_refs(r):
    x=read(r);y=measure(x);imgs={'input':x}
    for m in METHODS[1:]:
        q=backproject(y) if m=='bp' else iterative(y,m)
        imgs[m]=show8(q)
    return imgs
def rebuild():
    with ThreadPoolExecutor(4) as pool:
        arr=list(pool.map(make_refs,refs()))
    np.savez_compressed(ROOT/'标定照片/bank.npz',**{m:np.stack([z[m] for z in arr]) for m in METHODS})
    print('PASS background references',len(arr))
if __name__=='__main__':
    if len(sys.argv)>1:train(Path(sys.argv[1]))
    rebuild()
