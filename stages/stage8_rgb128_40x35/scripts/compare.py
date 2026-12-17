"""Paired hard checks of the previous Stage8_RGB128 release and S8V6.
Standard library only. Natural, constructed and stress images stay separate.
"""
from pathlib import Path
import json,csv,hashlib,statistics,argparse,io,math
root=Path(__file__).resolve().parents[1]
P=root/'reports'
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def parse(f):return json.loads(f.read_text(encoding='utf8'))
def rows(f):return list(csv.DictReader(f.read_text(encoding='utf8').splitlines()))
def form(image,group,source,a,b,h):
    u,v=float(a['psnr_db']),float(a['ssim'])
    s,t=float(b['psnr_db']),float(b['ssim'])
    assert all(math.isfinite(x) for x in (u,v,s,t)) and -1<=v<=1 and -1<=t<=1
    return dict(image=image,group=group,source=source,input_sha256=h,
        old_psnr_db=u,new_psnr_db=s,delta_psnr_db=s-u,old_ssim=v,new_ssim=t,delta_ssim=t-v)
def stats(items):
    rec=dict(n=len(items))
    for m in ('psnr_db','ssim'):
        for tag in ('old_','new_','delta_'):
            rec[tag+m]=statistics.fmean(x[tag+m] for x in items)
        l=sorted(items,key=lambda a:a['delta_'+m])
        d=[x['delta_'+m] for x in l]
        rec[m+'_distribution']=dict(worst_image=l[0]['image'],worst=d[0],best_image=l[-1]['image'],best=d[-1],
            median=statistics.median(d),decreased=sum(x<0 for x in d),increased=sum(x>0 for x in d),unchanged=sum(x==0 for x in d))
    return rec
def audit(write=False):
    earlier=parse(P/'parent/selection.json')['profiles']['quality']
    current=parse(root/'experiments/selection.json')['profiles']['quality']
    assert current['inner']==35 and earlier['inner']==6 and earlier['outer']==40
    for k,v in current.items():
        if k!='inner':assert earlier[k]==v
    assert all((current[k]==v) for k,v in dict(outer=40,inner=35,lam=8,end=5,cut=10,box=2,debias=1,code=3,warm=0).items())
    old={v['image']:v for v in rows(P/'parent/quality.csv')}
    new={v['image']:v for v in rows(P/'rtl/quality.csv')}
    pairs=[]
    assert len(old)==19 and len(new)==25
    for n,a in old.items():
        b=new[n]
        assert a['meas_sha256']==b['meas_sha256'] and a['matched']==b['matched']=='49152'
        assert int(a['cycles'])==1006875 and int(b['cycles'])==4570395 and a['split']==b['split']
        if a['split'] in ('dev','test'):
            pairs.append(form(n,a['split'],'RTL_vs_RTL',a,b,a['meas_sha256']))
    for a,b in zip(rows(P/'algorithm/parent.csv'),rows(P/'algorithm/direct.csv'),strict=True):
        assert (int(a['inner']),int(b['inner']))==(6,35)
        for k in ['name','image_hash','measurement_hash','outer','lam','end','cut','warm','rounding','extra','debias','box','restart','mix']:assert a[k]==b[k],k
        n=a['name']
        if n.startswith('div'):
            pairs.append(form(n,'selection80','C++_vs_C++',a,b,a['measurement_hash']))
        else:
            for r,x in ((old[n],a),(new[n],b)):
                assert x['result_hash']==r['rtl_chw_u16le_sha256'] and x['measurement_hash']==r['meas_sha256']
    for b in rows(P/'div100/quality.csv'):
        a=dict(psnr_db=b['parent_psnr_db'],ssim=b['parent_ssim'])
        pairs.append(form(b['image'],'holdout100','C++_vs_RTL',a,b,b['meas_sha256']))
    sets={}
    for n,l in [('test',6),('dev',7),('selection80',80),('holdout100',100)]:
        a=[x for x in pairs if x['group']==n]
        assert len(a)==l and len({k['image'] for k in a})==l
        sets[n]=stats(a)
    assert len(pairs)==len({i['image'] for i in pairs})==193
    meta=dict(parent='Stage8_RGB128 quality 40x6',release='S8V6 quality 40x35',
         selection_hash=sha(root/'experiments/selection.json'),sets=sets,board_tested=False)
    f=io.StringIO(newline='')
    wr=csv.DictWriter(f,fieldnames=list(pairs[0]),lineterminator='\n')
    wr.writeheader();wr.writerows(pairs)
    raw=json.dumps(meta,indent=2,allow_nan=False)+'\n'
    for name,data in [('paired.csv',f.getvalue()),('comparison.json',raw)]:
        target=P/'algorithm'/name
        if write:
            out=root/'build/comparison'/name
            out.parent.mkdir(parents=True,exist_ok=True)
            out.write_text(data,encoding='utf8',newline='\n')
        else:assert target.read_text(encoding='utf8')==data,name
    for k,s in sets.items():
        print(k,s['n'],'PSNR',s['new_psnr_db'],'delta',s['delta_psnr_db'],'SSIM',s['new_ssim'],'delta',s['delta_ssim'])
    print('PASS same measurement hashes, fixed parameter check, separate arithmetic means')
    return meta
if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions required')
    ap=argparse.ArgumentParser()
    ap.add_argument('--write',action='store_true',help='emit a fresh summary into build/comparison')
    audit(ap.parse_args().write)
