"""Only reconstructed outputs and separately captured empty frames enter confirmation."""
from weather import *
from engine import filehash,measure,show8,quality,save_rgb,backproject,packed
from cases import LIMIT,MODE,write_csv

from metrics import aggregate
import io,zipfile,sys,csv,collections,functools,time
from concurrent.futures import ThreadPoolExecutor
CFG=json.loads((ROOT/'reports/config.json').read_text(encoding='utf8'))
TH=CFG['threshold']
if TH != .02: raise ValueError('此版本固定使用推荐阈值 0.02。')
assert CFG['levels']==LEVELS
@functools.lru_cache(maxsize=1)
def reference():
    rr=refs()
    assert len(rr)==60 and all(not r['truth'] for r in rr)
    assert len({r['rgb_sha'] for r in rr+sources()})==160
    with np.load(ROOT/'标定照片/bank.npz',allow_pickle=False) as a:
        images={m:a[m] for m in METHODS}
    assert all(sha(x)==r['rgb_sha'] for x,r in zip(images['input'],rr))
    return rr,images
@functools.lru_cache(maxsize=40)
def bank(co,cam):
    rr,images=reference();ii=[i for i,r in enumerate(rr) if r['camera']==cam]
    assert len(ii)==15
    t=LEVELS[co]['t']/100
    return {m:np.rint(images[m][ii]*t+240*(1-t)).astype('int16') for m in METHODS}
def robust(im,ref,boxes):
    if not boxes:return dict(boxes=[],score=0.,excluded=[],changed=None)
    # Apply the same light smoothing and local support criterion to each branch.
    a=cv2.GaussianBlur(im,(5,5),.85).astype(np.int16)
    b=np.array([cv2.GaussianBlur(x,(5,5),.85) for x in ref])
    delta=a[None]-b
    offset=np.rint(np.median(delta[:,::3,::3],axis=(1,2),keepdims=True)).astype(np.int16)
    diff=np.min(np.max(abs(delta-offset),axis=-1),axis=0)
    mask=(diff>12).astype('uint8')
    change=(mask>0)&(cv2.boxFilter(mask,cv2.CV_16U,(3,3),normalize=False)>=5)
    kept=[];rejected=[]
    for v in boxes:
        x,y=np.floor(v[1:3]).astype(int);u,w=np.ceil(v[3:]).astype(int)
        clip=change[y:w,x:u];cnt=int(clip.sum())
        if cnt>=max(24,.20*clip.size):kept.append(v)
        else:rejected.append([v,cnt,int(clip.size)])
    return dict(boxes=kept,score=kept[0][0] if kept else 0.,excluded=rejected,changed=int(change.sum()))
def attach(h,imgs):
    bg=bank(h['condition'],h['camera'])
    for m,v in h['m'].items():
        v['robust']=robust(imgs[m],bg[m],v['boxes'])
    return h
def gated(row,mode):
    if mode!='robust':raise ValueError('仅使用平滑空场复核')
    return dict(row,m={m:dict(v,raw_score=v['score'],**v[mode]) for m,v in row['m'].items()})
def load_one(root,r,co):
    d=path(root,r,co)
    h=json.loads((d/'result.json').read_text(encoding='utf8'))
    assert h['file_sha']==filehash(d/'arrays.npz') and h['source_sha']==r['rgb_sha']
    assert all(h[f]==r[f] for f in ('id','truth','count','camera','time_s')) and h['condition']==co
    with np.load(d/'arrays.npz',allow_pickle=False) as a:
        imgs={m:a[m] for m in METHODS}
        x=weather(read(r),r['id'],co)
        assert np.array_equal(x,imgs['input']) and sha(a['y'])==sha(measure(x))==h['meas_sha']
        for m in METHODS:
            v=h['m'][m]
            assert sha(imgs[m])==v['rgb_sha'] and v['score']==max([b[0] for b in v['boxes']]+[0])
            if m=='input':continue
            q=a['q_'+m]
            assert sha(q)==v['q_sha'] and np.array_equal(show8(q.transpose(1,2,0)),imgs[m])
            if m=='bp':assert sha(packed(backproject(a['y'])))==v['q_sha']
            assert all(v[k]==z for k,z in quality(x,q.transpose(1,2,0)).items())
    return attach(h,imgs),imgs
def compute_level(root,dest,co,pool,wait):
    rows=sources()
    while any(not (path(root,r,co)/'result.json').exists() for r in rows):
        if not wait:raise ValueError('missing '+co)
        time.sleep(4)
    dest.mkdir(exist_ok=True,parents=True)
    zp=dest/(co+'.zip');js=dest/(co+'.json')
    if js.exists() or zp.exists():raise FileExistsError(co)
    items=[]
    with zipfile.ZipFile(zp,'x') as z:
        for h,imgs in pool.map(lambda r:load_one(root,r,co),rows):
            for m,x in imgs.items():
                ok,buf=cv2.imencode('.png',cv2.cvtColor(x,cv2.COLOR_RGB2BGR),[cv2.IMWRITE_PNG_COMPRESSION,3])
                assert ok
                z.writestr(h['id']+'/'+m+'.png',buf.tobytes())
            items.append(h)
    js.write_text(json.dumps(items,ensure_ascii=False,allow_nan=False,separators=(',',':')),encoding='utf8')
    for mode,t in [('robust',TH)]:
        sums=[aggregate([gated(r,mode) for r in items],m,t) for m in METHODS]
        print(co,mode,t,' '.join(str(a['tp'])+'/'+str(a['fp']) for a in sums),flush=True)
def load(dest=ROOT/'本机数据'):
    return {co:json.loads((dest/(co+'.json')).read_text(encoding='utf8')) for co in LEVELS}
if __name__=='__main__':
    if not __debug__:raise SystemExit('No -O')
    with ThreadPoolExecutor(3) as pool:
        for co in LEVELS:compute_level(Path(sys.argv[1]),Path(sys.argv[2]),co,pool,'--wait' in sys.argv)
    print('PASS all inputs/outputs and PSNR/SSIM verified',flush=True)
