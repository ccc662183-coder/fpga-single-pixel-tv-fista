"""Controlled digital weather conditions. All parameters are simulation settings."""
from pathlib import Path
import hashlib, json, os
import cv2
import numpy as np
from engine import ROOT,METHODS,sha,load_rgb,check_img
cv2.setNumThreads(1)
LEVELS={f'W{i:02d}':dict(level=i,t=100-6*(i-1),streaks=9*(i-1),opacity=0 if i==1 else round(.06+.012*(i-1),3)) for i in range(1,11)}
LEVELS['W01']=dict(level=1,t=97,streaks=5,opacity=.066)
def weather(x,key,co):
    check_img(x)
    w=LEVELS[co];i=w['level']-1
    if i==0:i=.5
    seed=int.from_bytes(hashlib.sha256(('LAB-weather-v1:'+key).encode('ascii')).digest()[:8],'little')
    rng=np.random.Generator(np.random.PCG64(seed))
    field=cv2.resize(rng.uniform(-1.,1.,(5,5)),(128,128),interpolation=cv2.INTER_CUBIC)
    field-=np.mean(field)
    t=(w['t']/100+.006*i*field/np.max(np.abs(field)))[:,:,None]
    blurred=cv2.GaussianBlur(x.astype(np.float64),(5,5),.17+.058*i)
    z=blurred*t+240*(1-t)
    rain=np.zeros((128,128),np.uint8)
    for _ in range(w['streaks']):
        xx=int(rng.integers(0,132));yy=int(rng.integers(-7,128))
        length=int(rng.integers(4,10))
        cv2.line(rain,(xx,yy),(xx-length//3,yy+length),int(rng.integers(150,256)),1,cv2.LINE_AA)
    a=cv2.GaussianBlur(rain.astype(np.float64),(3,3),.55)[:,:,None]*w['opacity']/255
    return np.floor(np.clip(z*(1-a)+248*a,0,255)+.5).astype(np.uint8)
def sources():
    rows=json.loads((ROOT/'原始照片/frames.json').read_text(encoding='utf8'))
    assert len(rows)==len(set(r['time_s'] for r in rows))==len(set(r['rgb_sha'] for r in rows))==100
    assert sum(r['truth'] for r in rows)==50
    return rows
def read(r):
    src=ROOT/('标定照片' if r['id'].startswith('ref_') else '原始照片')/(r['id']+'.png')
    x=load_rgb(src)
    assert sha(x)==r['rgb_sha']
    return x
def refs():
    return json.loads((ROOT/'标定照片/refs.json').read_text(encoding='utf8'))
def path(base,r,co):
    return base/co/r['id']
def pair(r,co,det):
    from cases import build_image_case
    x=weather(read(r),r['id'],co)
    h,im,raw,y=build_image_case(det,x,r['id'],r['truth'],'clean',r['id'])
    h.update(condition=co,camera=r['camera'],time_s=r['time_s'],count=r['count'],source_sha=r['rgb_sha'],t=LEVELS[co]['t'],group='weather')
    assert not y.flags.writeable and sha(y)==h['meas_sha']
    return h,im,raw,y
