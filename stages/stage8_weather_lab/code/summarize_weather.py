"""Export all ten paired conditions. Verify totals from the exported scores."""
from library import *
def auc(rows,m):
    p,n=([r['m'][m]['score'] for r in rows if r['truth']==v] for v in [1,0])
    return sum((x>y)+.5*(x==y) for x in p for y in n)/(len(p)*len(n))
def calibration():
    with (ROOT/'reports/标定分数.csv').open(encoding='utf-8-sig') as f:dev=list(csv.DictReader(f))
    assert len(dev)==768 and len(set(r['rgb_sha'] for r in dev))==384
    assert not {r['rgb_sha'] for r in dev}&{r['rgb_sha'] for r in sources()+refs()}
    scores=[]
    for n in range(1,61):
        t=n/100; pairs=[]
        for co in ['clean','veil70']:
            for m in METHODS:
                a=[r for r in dev if r['condition']==co and float(r[m])>=t]
                pairs.append([sum(r['truth']==k for r in a)/192 for k in ['1','0']])
        tp,fp=np.array(pairs).T
        if max(fp)<=.02:scores.append(((1+tp.mean()-fp.mean())/2,-fp.mean(),t))
    assert max(scores)[2]==TH
def report(lib):
    calibration()
    d=ROOT/'reports'
    rows=list(summary(lib.views['robust'],'robust',TH))
    write_csv(d/'十组结果.csv',rows)
    write_csv(d/'千帧明细.csv',flatten(lib.views['robust'],'robust',TH))
    write_csv(d/'工况设置.csv',[dict(condition=c,**v) for c,v in LEVELS.items()])
    write_csv(d/'取样记录.csv',sources())
    with (d/'千帧明细.csv').open(encoding='utf-8-sig') as f:direct=list(csv.DictReader(f))
    assert len(direct)==1000 and len(set(r['y_sha'] for r in direct))==1000
    for item in rows:
        c,m=item['condition'],item['method']
        test=[r for r in direct if r['condition']==c]
        assert len(test)==100 and sum(int(r['truth']) for r in test)==50
        for k,y,a in [('tp',1,1),('fn',1,0),('fp',0,1),('tn',0,0)]:
            assert sum(int(r['truth'])==y and int(float(r[m+'_score'])>=TH)==a for r in test)==item[k]
    pairs=[];ids=[]
    from metrics import paired
    for c,rr in lib.views['robust'].items():
        for b in METHODS[1:3]:
            for v in [1,0]:
                z=paired(rr,TH,'fista',b,v)
                pairs.append(dict(condition=c,vs=b,truth=v,**{k:z[k] for k in ['wins','losses','both','neither','net']}))
        for r in rr:
            if r['truth'] and r['m']['fista']['score']>=TH>max(r['m'][m]['score'] for m in ('bp','ista')):
                ids.append((c,r['id']))
    write_csv(d/'同帧配对.csv',pairs)
    sums=[]
    for md,t in [('robust',TH)]:
        for m in METHODS:
            allr=sum(lib.views[md].values(),[])
            a=aggregate(allr,m,t)
            sums.append(dict(mode=md,threshold=t,method=m,**{k:a[k] for k in ['tp','fn','fp','tn','recall','fpr','accuracy','f1','psnr','ssim']},mean_within_level_auc=np.mean([auc(rr,m) for rr in lib.views[md].values()])))
            print(md,t,m,a['tp'],a['fp'],round(a['accuracy'],4))
    write_csv(d/'跨工况描述统计.csv',sums)
    print('PAIR',ids[:10])
    for co in LEVELS:print(co,[(r['tp'],r['fp']) for r in rows if r['condition']==co])
    print('PASS calibration, all exported totals and scores')
if __name__=='__main__':
    if not __debug__:raise SystemExit('No -O')
    lib=Library();report(lib);lib.close()
