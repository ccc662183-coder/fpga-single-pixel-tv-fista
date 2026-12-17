"""Compare simulated output displays at the exact integer GUI conversion.
No generated test images. Only per-frame statistics leave the local cache.
"""
from pathlib import Path
import argparse, csv, json, hashlib
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
def rgb(p,expected):
    data=p.read_bytes()
    assert hashlib.sha256(data).hexdigest()==expected
    q=np.frombuffer(data,dtype='<u2').astype(np.int32)
    assert len(q)==49152 and q.min()>=0 and q.max()<=2048
    return ((q*255+1024)//2048).reshape(3,128,128)
def analyze(a,b,out):
    base=ROOT/'reports/div100/quality.csv'
    with base.open(encoding='utf8') as f:rows=list(csv.DictReader(f))
    assert len(rows)==100
    result=[];hist=np.zeros(256,np.int64)
    pix=np.zeros(256,np.int64)
    for index,r in enumerate(rows,801):
        n=r['image']
        assert n==f'div{index:04d}'
        name=n+'_quality.bin'
        prev=rgb(a/name,r['parent_sha'])
        new=rgb(b/name,r['rtl_chw_u16le_sha256'])
        diff=np.abs(new-prev)
        biggest=diff.max(axis=0)
        hist+=np.bincount(diff.ravel(),minlength=256)
        pix+=np.bincount(biggest.ravel(),minlength=256)
        result.append(dict(image=n,same_components=int((diff==0).sum()),same_pixels=int((biggest==0).sum()),
            max_level_delta=int(diff.max()),mae_levels=float(diff.mean()),components_over_one=int((diff>1).sum()),
            components_over_two=int((diff>2).sum()),pixels_over_two=int((biggest>2).sum())))
    def brief(s):
        total=int(s.sum())
        return dict(total=total,unchanged=int(s[0]),le_one=int(s[:2].sum()),le_two=int(s[:3].sum()),
               max_delta=int(np.flatnonzero(s)[-1]),mean_abs_levels=float(s@np.arange(256)/total),
               histogram=s[:np.flatnonzero(s)[-1]+1].tolist())
    report=dict(method='Absolute difference of displayed uint8 RGB levels on 100 pairs of RTL readbacks. Conversion (255*Q11+1024)//2048, 0..255. No resizing.',
                components=brief(hist),pixels_using_maximum_channel_delta=brief(pix),
                worst_mean_abs_frame=max(result,key=lambda r:r['mae_levels'])['image'])
    assert hist.sum()==4915200 and pix.sum()==1638400
    out.mkdir(exist_ok=True,parents=True)
    with (out/'display_delta.csv').open('w',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(result[0]),lineterminator='\n')
        w.writeheader();w.writerows(result)
    (out/'display_delta.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8',newline='\n')
    print(json.dumps(report),flush=True)
    print('PASS comparison of 100 paired RTL outputs after 8-bit display conversion')
if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions required')
    p=argparse.ArgumentParser()
    a=ROOT/'build/prior100/run'
    p.add_argument('--before',type=Path,default=a/'capture')
    p.add_argument('--after',type=Path,default=ROOT/'build/vl_div100/capture')
    p.add_argument('--out',type=Path,default=a)
    opt=p.parse_args()
    analyze(opt.before,opt.after,opt.out)
