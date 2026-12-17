"""Independent verification from scores + two binary decisions from original scene labels."""
from pathlib import Path
import json,csv,sys,hashlib,collections,zipfile
from statistics import mean
ROOT=Path(__file__).resolve().parents[1]
def rows(f):
    with (ROOT/'reports'/f).open(encoding='utf-8-sig') as s:return list(csv.DictReader(s))
def audit():
    originals={r['id']:r for r in rows('取样记录.csv')}
    assert len(originals)==len(set(r['time_s'] for r in originals.values()))==100
    for c in ('1','2','3','4'):assert sum(r['camera']==c for r in originals.values())==25
    assert (sum(r['count']=='0' for r in originals.values()),sum(r['count']=='1' for r in originals.values()))==(50,30)
    assert len(rows('跨工况描述统计.csv'))==4
    for th,src,sm in [(.02,'千帧明细.csv','十组结果.csv')]:
        detail=rows(src);summary=rows(sm)
        assert all(row['mode']=='robust' and float(row['threshold'])==.02 for row in detail+summary+rows('跨工况描述统计.csv'))
        assert len(detail)==1000 and len(summary)==40
        assert len({r['y_sha'] for r in detail})==1000
        for ci in range(1,11):
            co='W%02d'%ci
            test={r['id']:r for r in detail if r['condition']==co}
            assert set(test)==set(originals)
            records=json.loads((ROOT/'本机数据'/(co+'.json')).read_text(encoding='utf8'))
            for r in records:
                x=test[r['id']];orig=originals[r['id']]
                assert x['source_sha']==orig['rgb_sha'] and r['meas_sha']==x['y_sha']
                assert r['truth']==int(orig['truth'])==int(x['truth'])==int(int(x['count'])>0)
                for m in ('input','bp','ista','fista'):
                    v=r['m'][m];score=max([b[0] for b in v['robust']['boxes']]+[0])
                    assert score==float(x[m+'_score']) and int(score>=th)==int(x[m+'_alarm'])
                    assert x[m+'_rgb_sha']==v['rgb_sha']
            for res in (a for a in summary if a['condition']==co):
                m=res['method'];p,n=[sum(int(r[m+'_alarm']) for r in test.values() if int(r['truth'])==k) for k in (1,0)]
                assert [int(res[k]) for k in ('tp','fp','tn','fn')]==[p,n,50-n,50-p]
                assert [float(res[k]) for k in ('recall','fpr','accuracy')]==[p/50,n/50,(50+p-n)/100]
        for res in rows('跨工况描述统计.csv'):
            if res['mode']!='robust' or float(res['threshold'])!=th:continue
            m=res['method']; p,n=[sum(int(r[m+'_alarm']) for r in detail if int(r['truth'])==k) for k in (1,0)]
            assert [int(res[k]) for k in ('tp','fp','tn','fn')]==[p,n,500-n,500-p]
            print('PASS',th,m,p,n)
    print('PASS 100 sources, 10 conditions, robust 0.02, 40 summary rows')
if __name__=='__main__':
    if not __debug__:raise SystemExit('Do not disable assertions')
    audit()
