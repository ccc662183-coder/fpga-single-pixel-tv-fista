"""40x35 frame vectors. Build in a new directory. No DUT or board is used here."""
from pathlib import Path
import argparse, sys, json, csv, time
from concurrent.futures import ThreadPoolExecutor
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/i) for i in ('experiments','host','tests')]
from evaluate import selected,reference,vm,reconstruct
from dataset import DEV,TEST,source,setup,acquire,digest,readmemh,metrics
from search import model
from run_rgb import expected_ticks,PROFILES
from mask_stress import patterns as edge_patterns

def patterns():
    y,x=np.indices((128,128))
    yield 'zero',np.zeros((128,128,3),np.uint8)
    yield 'white',np.full((128,128,3),255,np.uint8)
    yield 'extremes',np.uint8(np.stack([x>=64,(x^y)&1,(y%16)<8],-1)*255)
    a=np.zeros((128,128,3),np.uint8)
    a[0,0,0]=a[127,127,1]=a[63,64,2]=255
    yield 'impulses',a
    yield 'uniform_rng',np.random.default_rng(729).integers(0,256,(128,128,3),dtype='u1')
    yield 'bright_text',np.uint8(np.stack([(x%7)<4,(y%5)<3,(x+3*y)%11<5],-1)*255)

def frames(group):
    if group=='regress':
        return [(n,'dev' if n in DEV else 'test',source(n)) for n in DEV+TEST]+[
            (n,'stress',a) for n,a in patterns()]+[(n,'mask',a) for n,a in edge_patterns(setup()[0])]
    if group=='div100':
        import div2k
        check=ROOT/'experiments/frozen.json'
        spec=json.loads(check.read_text(encoding='utf8'))
        import hashlib
        for f,v in spec['sha256'].items():
            assert hashlib.sha256((ROOT/f).read_bytes()).hexdigest()==v,f
        div2k.get('valid',False)
        a=div2k.load('valid')
        assert a.shape==(100,128,128,3) and a.dtype==np.uint8
        return [(f'div{i+801:04d}','valid',array) for i,array in enumerate(a)]
    raise ValueError(group)

def generate(group,workers):
    dest=ROOT/'build'/group
    samples=frames(group)
    dest.mkdir(parents=True,exist_ok=False)
    model()
    t=time.monotonic()
    m,_=setup()
    c=selected()['quality']
    prior=None
    if group=='div100':
        from fixed35 import PARENT
        prior=PARENT
    clock=expected_ticks(16,'quality')
    assert clock==4570395
    def solve(item):
        name,split,frame=item
        y=acquire(frame,m)
        assert np.max(np.abs(y))<=262144
        if name=='white':assert np.all(y[:,0]==262144) and not y[:,1:].any()
        pixels,stats=reconstruct(y,c)
        assert stats[:,0].max()<=106905 and stats[:,3].max()<=2048
        assert stats[:,1].max()<32768 and stats[:,2].min()>=-32768
        double=group=='regress'
        if double:assert np.array_equal(pixels,reference(y,c)),name
        chw=pixels.transpose(2,0,1).astype('<u2')
        if name=='synthetic':
            assert np.array_equal(chw.ravel(),readmemh(ROOT/'data/quality.mem',16))
            assert np.array_equal(y.ravel(),readmemh(ROOT/'data/packed_rgb128_meas_12288.mem',32))
        if name=='bright_text':assert stats[:,0].max()==106905
        where=dest/name
        where.mkdir()
        vm(where/'packed_rgb128_meas_12288.mem',y,32)
        vm(where/'quality.mem',chw,16)
        job=dict(image=name,profile='quality',code=3,outer=40,inner=35,
                 subset=split,candidate_abs=int(stats[:,0].max()),p_norm_over_one=int(stats[:,4].sum()),
                 rgb_sha=digest(frame),meas_sha=digest(y.astype('<i4')),
                 out_sha=digest(chw),cpp_numpy_checked=double,expected='full_output')
        if split in ('dev','test','valid'):
            job.update(metrics(frame,pixels))
            if prior is not None:
                base,_=reconstruct(y,prior)
                job['parent']=dict(**metrics(frame,base),out_sha=digest(base.transpose(2,0,1).astype('<u2')))
        return job
    jobs=[]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for j in pool.map(solve,samples):
            jobs.append(j)
            print(len(jobs),round(time.monotonic()-t,2),j['image'],j['candidate_abs'],j['out_sha'],flush=True)
    assert len(jobs)==(25 if group=='regress' else 100)
    (dest/'jobs.json').write_text(json.dumps(jobs,indent=2,allow_nan=False)+'\n',encoding='utf8',newline='\n')
    (dest/'list16.txt').write_text(''.join(f"inputs/{j['image']} quality 3 {clock} 40\n" for j in jobs),encoding='ascii',newline='\n')
    print('PASS golden vectors',group,len(jobs),'frames',len(jobs)*49152,'components')
if __name__=='__main__':
    if not __debug__:raise RuntimeError('Do not disable assertions')
    p=argparse.ArgumentParser()
    p.add_argument('--group',choices=['regress','div100'],default='regress')
    p.add_argument('--workers',type=int,choices=[1,2,3,4],default=2)
    a=p.parse_args()
    generate(a.group,a.workers)
