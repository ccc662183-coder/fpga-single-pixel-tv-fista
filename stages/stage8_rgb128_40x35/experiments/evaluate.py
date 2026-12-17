"""Golden vectors for Stage8_RGB128 S8V6. Reference evaluation only."""
from pathlib import Path
import numpy as np, json, argparse
from dataclasses import asdict
from dataset import ROOT,source,acquire,metrics,readmemh,digest
from search import Config, reconstruct
from oracle import reference,vm
def selected():
    spec=json.loads((ROOT/'experiments/selection.json').read_text(encoding='utf8'))['profiles']
    assert list(spec)==['quality'] and spec['quality']['code']==3
    c=Config(**{k:v for k,v in spec['quality'].items() if k in asdict(Config())})
    assert c==Config(outer=40,inner=35,lam=8,end=5,cut=10,box=2,debias=1)
    return {'quality':c}
def generate(name,trace=True,check=True):
    img=source(name); y=acquire(img)
    d=ROOT/'build'/('vectors_'+name);d.mkdir(parents=True,exist_ok=True)
    vm(d/'packed_rgb128_meas_12288.mem',y,32)
    c=selected()['quality']
    if name=='synthetic':
        assert np.array_equal(y.ravel(),readmemh(ROOT/'data/packed_rgb128_meas_12288.mem',32))
    steps=[]
    def save(ch,k,f,x,z):
        assert len(steps)==40*ch+k
        # On the last iteration the RTL bypasses extrapolation and forwards x to the final DC.
        steps.append(np.stack([f,x,x if k==39 else z]).astype('<i2'))
    res=reference(y,c,record=save if trace else None)
    if check:
        out,st=reconstruct(y,c)
        assert np.array_equal(res,out)
        print('PASS independent C++ vs NumPy: 49152 components, peak candidate',st[:,0].max(),flush=True)
    plane=res.transpose(2,0,1).astype('<u2')
    vm(d/'quality.mem',plane,16)
    if name=='synthetic' and (ROOT/'data/quality.mem').is_file():
        assert np.array_equal(plane.ravel(),readmemh(ROOT/'data/quality.mem',16))
    if trace:
        assert len(steps)==120
        for i,k in enumerate(('f','x','z')):
            vm(d/('quality_'+k+'.mem'),[s[i] for s in steps],16)
    print('PASS',name,metrics(img,res),'input',digest(y.astype('<i4')),'output',digest(plane),'steps',len(steps),flush=True)
    return d
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--vectors',default='synthetic')
    p.add_argument('--trace',action='store_true')
    p.add_argument('--check',action='store_true')
    a=p.parse_args()
    generate(a.vectors,a.trace,a.check)
