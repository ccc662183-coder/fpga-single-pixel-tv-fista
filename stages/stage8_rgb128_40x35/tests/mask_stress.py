"""Independent edge cases for the deployed RGB configuration.
The six mask cases are separate from the six quality frames in the 25-frame
regression.  Evaluate a Sylvester-matrix row and row differences exactly.
"""
from pathlib import Path
import argparse, hashlib, json, sys
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'experiments'),str(ROOT/'host')]
from dataset import setup, acquire, digest
from evaluate import selected
from oracle import reference, transform, vm, dc
from rgb_core import fwht

def patterns(m):
    k=fwht(m.astype(np.int64))
    u=np.arange(k.size)
    # Sylvester rows: (H P H)[a,b] == k[a XOR b].
    assert len(k)==16384 and m.sum()==k[0]==4096 and k.sum()==16384
    assert (int(k[k>0].sum()),int(k[k<0].sum()))==(88432,-72048)
    assert np.array_equal(fwht(k),m.ravel().astype(np.int64)*16384)
    print('mask kernel: positive sum 88432, negative sum -72048, abs sum 160480')
    print('unrounded initial backprojection: [-9006, 11054], rounded safe envelope [-9039, 11087]')
    # Signed differences at image edges and on either side of RAM/lane boundaries.
    cases={
        'row_max':((0,0),(127,127),(16383,16383)),
        'horizontal':((0,1),(15,16),(63,64)),
        'vertical':((0,128),(63*128,64*128),(16255,16383)),
        'diagonal':((0,129),(1935,2064),(8127,8256)),
        'plane_edges':((0,16383),(127,16256),(64,8192)),
        'microtiles':((0,2),(127,383),(8191,8192))}
    for name,addresses in cases.items():
        rgb=[]
        for ch,(a,b) in enumerate(addresses):
            coeff=k[u^a] if a==b else k[u^a]-k[u^b]
            if ch==1:coeff=-coeff
            pixels=np.where(coeff==0,((u*97+13)&255),np.where(coeff>0,255,0)).astype('u1')
            q=(pixels.astype(np.int64)*2048+127)//255
            assert int(coeff@q)==2048*int(coeff[coeff>0].sum())
            rgb.append(pixels.reshape(128,128))
        yield name,np.stack(rgb,axis=2)

def run(dst,recorded):
    if not __debug__:raise RuntimeError('requires assertions')
    m,beta=setup()
    c=selected()['quality']
    assert c.box==2 and c.debias==1 and beta[0]==0
    if dst:dst.mkdir(exist_ok=False,parents=True)
    jobs=[]
    for name,frame in patterns(m):
        y=acquire(frame)
        assert int(np.abs(y).max())<=262144
        bounds={}
        def check(key,v,lo,hi):
            l,h=int(v.min()),int(v.max())
            assert lo<=l<=h<=hi,(key,l,h)
            prev=bounds.get(key,(l,h))
            bounds[key]=[min(prev[0],l),max(prev[1],h)]
        expanded=[]
        for ch in range(3):
            yf=np.zeros((128,128),dtype='i8');yf[m]=y[ch]
            expanded.append(yf)
            seed=transform(yf)
            q=(frame[:,:,ch].astype(np.int64)*2048+127)//255
            ideal=fwht(fwht(q)*m.ravel())/16384
            assert np.abs(ideal-seed.ravel()).max()<=33
            check('seed',seed,-9039,11087)
        steps=[]
        def trace(ch,k,f,x,z):
            check('f',f,-32768,32767)
            check('x',x,0,2048)
            if k<39:check('z',z,-2048,4096)
            else:check('final',dc(x,expanded[ch],m),-32768,32767)
            steps.append((ch,k))
        res=reference(y,c,record=trace)
        assert steps==[(ch,k) for ch in range(3) for k in range(40)]
        check('out',res,0,2048)
        if name=='row_max':
            assert bounds['seed'][0]<=-8973 and bounds['seed'][1]>=11021
        chw=res.transpose(2,0,1).astype('<u2')
        h=digest(chw)
        print('CHECK',name,'input',digest(y.astype('<i4')),'result',h,json.dumps(bounds,separators=(',',':')),flush=True)
        if dst:
            d=dst/name
            d.mkdir()
            vm(d/'packed_rgb128_meas_12288.mem',y,32)
            vm(d/'quality.mem',chw,16)
        if recorded:
            data=(recorded/(name+'_quality.bin')).read_bytes()
            assert len(data)==98304 and data==chw.tobytes()
            print('PASS actual RTL read port',name,hashlib.sha256(data).hexdigest(),flush=True)
        jobs.append(f'inputs/{name} quality 3 4570395 40')
    assert len(jobs)==6
    if dst:(dst/'jobs.txt').write_text('\n'.join(jobs)+'\n',encoding='ascii',newline='\n')
    if recorded: print('PASS additional mask stress: 6 frames, 294912 actual RTL components match NumPy')
    else:print('PASS integer reference for 6 mask stress cases, no RTL claim in this step')
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--emit',type=Path)
    ap.add_argument('--check',type=Path)
    a=ap.parse_args()
    run(a.emit,a.check)
