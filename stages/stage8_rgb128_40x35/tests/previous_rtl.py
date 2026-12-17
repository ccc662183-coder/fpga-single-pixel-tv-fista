"""Optional validation against the user's previous Stage8_RGB128 delivery.
This is a read-only consumer of the older release. No prior RTL or bitstream
is needed for the new build, its XSim tests, or any S8V6 host operation.
"""
from pathlib import Path
import json, hashlib, shutil, csv, re, argparse, sys, time
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'experiments')]
from dataset import readmemh,digest,acquire,metrics
from fixed35 import PARENT
from search import reconstruct
from oracle import vm
import div2k
PREV=ROOT/'reports/parent'
OUT=ROOT/'build/prior100'
OLD_BENCH='829df5e4bc83c72787fd589148eb550df7ed9b321bead71e6e7112b30724d377'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return p.read_text(encoding='utf8',errors='replace')
def jobs():return json.loads(read(ROOT/'reports/verification/div100_jobs.json'))
def versions():
    refs=json.loads(read(PREV/'manifest.json'))['sources']
    d={k:v for k,v in refs.items() if k.startswith('rtl/s8') and k.endswith('.sv')}
    d.update({k:v for k,v in refs.items() if k.startswith('data/')})
    d.update({'sim/engine_vl.cpp':OLD_BENCH,'data/quality.mem':sha(ROOT/'data/prior_40x6.mem'),
              'data/packed_rgb128_meas_12288.mem':sha(ROOT/'data/packed_rgb128_meas_12288.mem')})
    return d
def prepare(origin):
    cfg=json.loads(read(PREV/'selection.json'))['profiles']['quality']
    assert cfg['code']==3 and cfg['inner']==6 and cfg['outer']==40
    p=origin.resolve()
    assert p!=ROOT and not OUT.is_relative_to(p)
    assert sha(p/'reports/implementation/manifest.json')==sha(PREV/'manifest.json')
    for name,v in versions().items():assert sha(p/name)==v,name
    images=div2k.load('valid')
    div2k.get('valid',False)
    assert len(images)==len(jobs())==100
    OUT.mkdir(parents=True,exist_ok=False)
    for name,v in versions().items():
        to=OUT/name
        to.parent.mkdir(exist_ok=True,parents=True)
        shutil.copyfile(p/name,to)
        assert sha(to)==v,name
    (OUT/'scripts').mkdir()
    shutil.copyfile(ROOT/'scripts/vl_build.sh',OUT/'scripts/vl_build.sh')
    lines=[]
    for i,(item,rgb) in enumerate(zip(jobs(),images,strict=True),801):
        name=item['image']
        assert name==f'div{i:04d}' and digest(rgb)==item['rgb_sha']
        y=acquire(rgb)
        assert digest(y.astype('<i4'))==item['meas_sha']
        a,_=reconstruct(y,PARENT)
        val=a.transpose(2,0,1).astype('<u2')
        assert digest(val)==item['parent']['out_sha'],name
        d=OUT/'inputs'/name
        d.mkdir(parents=True)
        vm(d/'packed_rgb128_meas_12288.mem',y,32)
        vm(d/'quality.mem',val,16)
        lines.append(f'inputs/{name} quality 3 1006875 40\n')
        if i%10==0:print('Prepared',name,flush=True)
    (OUT/'jobs.txt').write_text(''.join(lines),encoding='ascii',newline='\n')
    print('PASS prepared a read-only copy of prior sources and 100 identical RGB measurement sets')
def audit():
    d=OUT/'run'
    ls=read(d/'rtl.log')
    cl=read(d/'compile.log')
    assert 'PASS vl compile' in cl
    assert 'PASS vl negative startup/order/range/duplicate/abort' in ls
    assert 'PASS vl batch frames=100 components=4915200 guards=0 result=OK' in ls
    assert not re.search(r'^(FAIL|%?ERROR|%Error|FATAL|Fatal)',cl+'\n'+ls,re.M)
    src=dict((k,v) for v,k in re.findall(r'^([0-9a-f]{64})\s+(\S+)',cl,re.M))
    for name,v in versions().items():
        assert sha(OUT/name)==v
        if name.startswith(('rtl/','sim/')):assert src[name]==v,name
    assert read(OUT/'jobs.txt')==read(d/'jobs.txt')
    assert len(list((d/'capture').glob('*.bin')))==100
    result=list(csv.DictReader(read(ROOT/'reports/div100/quality.csv').splitlines()))
    div2k.get('valid',False)
    images=div2k.load('valid')
    entries=[]
    for j,img,b in zip(jobs(),images,result,strict=True):
        n=j['image']
        assert n==b['image'] and digest(img)==j['rgb_sha']
        assert ls.count('PASS vl inputs/'+n+' quality 1006875 49152 ')==1
        y=readmemh(OUT/'inputs'/n/'packed_rgb128_meas_12288.mem',32)
        assert digest(y.astype('<i4'))==j['meas_sha']==b['meas_sha256']
        assert np.array_equal(y,acquire(img).ravel())
        prior=np.fromfile(d/'capture'/(n+'_quality.bin'),dtype='<u2')
        assert len(prior)==49152 and int(prior.max())<=2048
        assert digest(prior)==b['parent_sha']==j['parent']['out_sha']
        assert np.array_equal(prior,readmemh(OUT/'inputs'/n/'quality.mem',16))
        newer=np.fromfile(ROOT/'build/vl_div100/capture'/(n+'_quality.bin'),dtype='<u2')
        assert digest(newer)==b['rtl_chw_u16le_sha256']==j['out_sha']
        metrics0,metrics1=[metrics(img,q.reshape(3,128,128).transpose(1,2,0)) for q in (prior,newer)]
        for k in ('psnr_db','ssim'):
            assert abs(metrics0[k]-float(b['parent_'+k]))<1.e-9 and abs(metrics1[k]-float(b[k]))<1.e-9
        entries.append(dict(image=n,measurement_sha256=j['meas_sha'],old_cycles=1006875,new_cycles=4570395,
            old_rtl_sha256=digest(prior),new_rtl_sha256=digest(newer),old_gold_matches=49152,new_gold_matches=49152,
            old_psnr_db=metrics0['psnr_db'],new_psnr_db=metrics1['psnr_db'],old_ssim=metrics0['ssim'],new_ssim=metrics1['ssim']))
    assert len(entries)==100
    with (d/'paired_rtl.csv').open('w',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(entries[0]),lineterminator='\n')
        w.writeheader();w.writerows(entries)
    print('PASS 100 paired Verilator readbacks, each result matched its own fixed-point model 4915200/4915200.')
    for k in ('psnr_db','ssim'):
        print(k,'prior, delivered, delta:',*[float(x) for x in np.mean(
            [[r['old_'+k],r['new_'+k],r['new_'+k]-r['old_'+k]] for r in entries],axis=0)])
if __name__=='__main__':
    if not __debug__:raise ValueError('assertions required')
    p=argparse.ArgumentParser()
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--prepare',type=Path,help='previous unmodified Stage8_RGB128 root')
    g.add_argument('--audit',action='store_true')
    a=p.parse_args()
    if a.prepare:prepare(a.prepare)
    if a.audit:audit()
