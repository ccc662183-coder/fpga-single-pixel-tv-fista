"""Fixed camera verification v2. Account for legitimate empty states without changing reconstruction or score."""
import json,sys
from pathlib import Path
import numpy as np
from engine import filehash,load_rgb,check_img,METHODS
from cases import LIMIT,LOCK_SHA
from reconstruction import read_row
SET_SHA='0795dcbd0256f7457409396d45d345d2388391e648bdd81b322831016ad085dd'
PLAN=dict(id='empty-scene-bank-v2',rule='same post-detector foreground confirmation on all methods',
          scope='FBK, 4 fixed cameras; no camera-space masks, no modified detector or scores',
          calibration='15 independent empty-timepoint references per camera in five blocks, no evaluation frame used',
          gain='none',align='each reference separately, subtract global median color residual',
          change='minimum over templates of channel maximum absolute difference > 12 (8 bit)',
          keep='inside clipped proposal: at least 24 changed pixels and at least 20% of pixels',
          adjustment='supersedes single-background rule after failure diagnosis on LAB original timestamps and static development samples',
          t_primary='veil70',t_secondary='clean',confirmatory_data='FBK new times only: 96 x 4 views, no re-tuning or sample exclusions. Times are distinct but temporally correlated and specific to this camera setup. Calibration samples span the recording.',
          threshold=LIMIT,protocol_sha=LOCK_SHA,hold_manifest=SET_SHA)
def make_bank(frames):
    if not 1<=len(frames)<=32:raise ValueError('空场参考要求 1–32 张图像')
    for im in frames:check_img(im)
    return np.array(frames,dtype=np.int16)
def evaluate(img,bank,boxes):
    check_img(img)
    if not boxes:return {'boxes':[],'score':0.,'excluded':[],'changed':None}
    # Subtract frame-wise integer median residual. Use the same spatial support for each method.
    d=img.astype(np.int16)[None]-bank
    delta=np.median(d,axis=(1,2),keepdims=True).astype(np.float32)
    mx=np.max(np.abs(d-delta),axis=-1)
    change=np.min(mx,axis=0)>12
    keep=[];excluded=[]
    for b in boxes:
        x1,y1=np.floor(b[1:3]).astype(int);x2,y2=np.ceil(b[3:5]).astype(int)
        patch=change[max(0,y1):min(128,y2),max(0,x1):min(128,x2)]
        number=int(patch.sum())
        if number>=max(24,0.20*patch.size):keep.append(b)
        else:excluded.append([b,number,int(patch.size)])
    return {'boxes':keep,'score':float(keep[0][0]) if keep else 0.,'excluded':excluded,'changed':int(change.sum())}
def attach(r,ims,models):
    return dict(r,m={m:dict(x,gate=evaluate(ims[m],models[m],x['boxes'])) for m,x in r['m'].items()})
def banks(cache,co,index_override=None):
    src=cache/'hold'
    if filehash(src/'manifest.json')!=SET_SHA:raise ValueError('标定来源名单已更改')
    rows=json.loads((src/'manifest.json').read_text(encoding='utf8'))
    base=cache/'paired' if index_override is None else index_override
    out={}
    for cam in range(1,5):
        refs=[r for r in rows if r['role']=='background' and r['camera']==cam]
        assert len(refs)==15 and all(r['truth']==0 for r in refs)
        refs0=[read_row(base/co/r['id'],src,True)[1] for r in refs]
        out[cam]={m:make_bank([item[m] for item in refs0]) for m in METHODS}
    return out
if __name__=='__main__':
    out=Path(sys.argv[1])
    with out.open('x',encoding='utf8') as f:json.dump(dict(PLAN,script_sha=filehash(__file__)),f,indent=2);f.write('\n')
    print('FROZEN',filehash(out))
