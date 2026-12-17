from evaluation import *
from cases import outcome
from metrics import ABBR
from engine import load_rgb
from detector import WEIGHT_SHA
from functools import lru_cache
from datetime import datetime
MODES={'robust':'平滑空场复核'}
def caption(c):
    v=LEVELS[c]
    return f"{v['level']:02d}   "+'模拟雨雾'+f"   T {v['t']}%   雨丝 {v['streaks']}"
class Library:
    def __init__(self,base=ROOT/'本机数据'):
        self.data=load(base);self.base=base
        self.source={r['id']:r for r in sources()}
        self.has_images = all((base/(c+'.zip')).is_file() for c in LEVELS) and all(
            (ROOT/'原始照片'/(key+'.png')).is_file() for key in self.source)
        self.can_replay = self.has_images and all((ROOT/p).is_file() for p in (
            '标定照片/bank.npz', 'assets/yolox.onnx', 'assets/sweep.dll' if os.name=='nt' else 'assets/sweep.so'))
        self.zips={}
        self.views={m:{c:[gated(r,m) for r in rows] for c,rows in self.data.items()} for m in MODES}
        for c,rows in self.data.items():
            if [r['id'] for r in rows]!=list(self.source) or not all(r['condition']==c and r['truth']==self.source[r['id']]['truth'] and r['source_sha']==self.source[r['id']]['rgb_sha'] for r in rows):
                raise ValueError('原图或标签无法匹配 '+c)
    @lru_cache(maxsize=30)
    def images(self,co,key):
        if co not in self.zips:self.zips[co]=zipfile.ZipFile(self.base/(co+'.zip'))
        r=self.data[co][int(key[1:])-1]
        imgs={m:load_rgb(io.BytesIO(self.zips[co].read(key+'/'+m+'.png'))) for m in METHODS}
        assert all(sha(x)==r['m'][m]['rgb_sha'] for m,x in imgs.items())
        return imgs
    def verify(self,full):
        assert len(self.source)==100
        if full and not self.has_images:
            raise FileNotFoundError('完整图像校验需要本地 FBK 素材，请参照 README.md 恢复。')
        if (ROOT/'assets/yolox.onnx').is_file():
            assert filehash(ROOT/'assets/yolox.onnx')==WEIGHT_SHA
        seen=set()
        if full or (ROOT/'标定照片/bank.npz').exists():
            reference()
        for co,rows in self.data.items():
            if self.has_images:
                with zipfile.ZipFile(self.base/(co+'.zip')) as z:assert len(z.namelist())==400
            for r in rows:
                assert r['meas_sha'] not in seen
                seen.add(r['meas_sha'])
                if full:
                    imgs=self.images(co,r['id'])
                    assert sha(weather(read(self.source[r['id']]),r['id'],co))==sha(imgs['input'])==r['ref_sha']
                    assert sha(measure(imgs['input']))==r['meas_sha']
                    bg=bank(co,r['camera'])
                    for m,v in r['m'].items():
                        assert v['score']==max([0]+[b[0] for b in v['boxes']])
                        assert robust(imgs[m],bg[m],v['boxes'])==v['robust']
        assert len(seen)==1000
    def close(self):
        self.images.cache_clear()
        for z in self.zips.values():z.close()
        self.zips.clear()
def rerun(src,old):
    from scales import ScaleDetector
    h,ims,raw,y=pair(src,old['condition'],ScaleDetector(2));attach(h,ims)
    assert sha(y)==old['meas_sha']
    for m in METHODS:
        v=h['m'][m];ref=old['m'][m]
        assert all(v.get(k)==ref.get(k) for k in ['q_sha','rgb_sha','psnr','ssim'])
        for md in MODES:
            a,b=(v,ref) if md=='raw' else (v[md],ref[md])
            assert abs(a['score']-b['score'])<1e-5 and len(a['boxes'])==len(b['boxes']) and np.allclose(a['boxes'],b['boxes'],atol=.002)
    return h,ims,raw,y
def flatten(groups,mode,threshold):
    for co,rows in groups.items():
        for r in rows:
            row=dict(condition=co,**LEVELS[co],mode=mode,threshold=threshold,id=r['id'],time_s=r['time_s'],camera=r['camera'],truth=r['truth'],count=r['count'],source_sha=r['source_sha'],y_sha=r['meas_sha'])
            for m,v in r['m'].items():
                for k in ('score','psnr','ssim','q_sha','rgb_sha'):row[m+'_'+k]=v.get(k)
                row[m+'_alarm']=int(v['score']>=threshold)
                row[m+'_result']=outcome(r['truth'],v['score']>=threshold)
            yield row
def summary(groups,mode,threshold):
    for co,rows in groups.items():
        for m in METHODS:
            s=aggregate(rows,m,threshold)
            yield dict(condition=co,**LEVELS[co],mode=mode,threshold=threshold,method=m,name=ABBR[m],**{k:s[k] for k in 'pos neg tp fn fp tn recall fpr accuracy precision f1 psnr ssim'.split()})
def output_dir(label):
    d=ROOT/'我的导出'/(label+'_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    d.mkdir(parents=True,exist_ok=False);return d
def prove(old,new):
    other=Library(new)
    for co,rows in old.data.items():
        for a,b in zip(rows,other.data[co]):
            assert a['meas_sha']==b['meas_sha'] and a['id']==b['id']
            for m in METHODS:
                x,y=a['m'][m],b['m'][m]
                assert x['rgb_sha']==y['rgb_sha'] and x.get('q_sha')==y.get('q_sha')
                for md in MODES:
                    s,t=(x,y) if md=='raw' else (x[md],y[md])
                    assert abs(s['score']-t['score'])<.00001 and (s['score']>=TH)==(t['score']>=TH)
    other.close();print('PASS two runs match, 1000 pairs')
if __name__=='__main__':
    if not __debug__:raise SystemExit('Do not disable assertions')
    lib=Library()
    if '--compare' in sys.argv:prove(lib,Path(sys.argv[sys.argv.index('--compare')+1]))
    elif not lib.has_images:
        from check_results import audit
        lib.verify(False)
        audit()
        print('FBK images not installed. Verified public records only.')
    else:lib.verify(True);print('PASS 1000 measurements, 4000 images, all gate decisions')
    lib.close()
