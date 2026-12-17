"""Read the actual Q11 port samples and cross-check the jobs and simulator trace."""
from pathlib import Path
import sys,hashlib,csv,json,re,argparse
import numpy as np
from PIL import Image
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/p) for p in ('experiments','scripts','host')]
from dataset import digest,readmemh,metrics,acquire,frozen
from regression import frames
from run_rgb import expected_ticks

def write_table(f,rows):
    with f.open('w',encoding='utf8',newline='') as fp:
        w=csv.DictWriter(fp,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
def audit(group,out):
    base=ROOT/'build'/group
    folder=ROOT/'build'/('vl_'+group)
    examples=frames(group)
    jobs=json.loads((base/'jobs.json').read_text())
    assert len(jobs)==len(examples) and len(jobs)==(25 if group=='regress' else 100)
    assert (base/'list16.txt').read_text()==(folder/'jobs.txt').read_text()
    log=(folder/'rtl.log').read_text(encoding='utf8')
    assert 'PASS vl negative startup/order/range/profile-lock/duplicate/abort' in log
    assert f'PASS vl batch frames={len(jobs)} components={49152*len(jobs)} guards=0 result=OK' in log
    assert not re.search(r'(^FAIL|^ERROR|^%Error|^Fatal)',log,re.M)
    observed=[x.split() for x in log.splitlines() if x.startswith('PASS vl inputs/')]
    assert len(observed)==len(jobs)
    msg=(folder/'compile.log').read_text(encoding='utf8',errors='replace')
    compiled={k:v for v,k in re.findall(r'^([0-9a-f]{64})\s+(\S+)',msg,re.M)}
    dut=[*sorted((ROOT/'rtl').glob('s8*.sv')),ROOT/'sim/engine_vl.cpp']
    assert 'PASS vl compile' in msg
    for f in dut:assert hashlib.sha256(f.read_bytes()).hexdigest()==compiled[f.relative_to(ROOT).as_posix()],f
    assert len(list((folder/'capture').glob('*.bin')))==len(jobs)
    clock=expected_ticks(16,'quality')
    out.mkdir(parents=True,exist_ok=True)
    rows=[];checks=[];chosen=[];deltas=[]
    for (n,split,ref),job,line in zip(examples,jobs,observed,strict=True):
        head,prefix,dirname,prof,ticks,count,_,unit=line
        assert dirname=='inputs/'+n and prof=='quality' and int(ticks)==clock and int(count)==49152 and unit=='s_simulator'
        assert (n,split,digest(ref))==(job['image'],job['subset'],job['rgb_sha'])
        assert (job['outer'],job['inner'],job['code'])==(40,35,3)
        y=acquire(ref)
        assert digest(y.astype('<i4'))==job['meas_sha']
        assert np.array_equal(y.ravel(),readmemh(base/n/'packed_rgb128_meas_12288.mem',32))
        target=readmemh(base/n/'quality.mem',16)
        data=np.fromfile(folder/'capture'/(n+'_quality.bin'),dtype='<u2')
        assert data.size==49152 and int(data.max())<=2048
        assert np.array_equal(data,target) and digest(data)==job['out_sha']
        if n=='synthetic':assert np.array_equal(data,readmemh(ROOT/'data/quality.mem',16))
        checks.append(dict(image=n,profile=prof,stage='complete',matched=data.size,output_sha=digest(data)))
        r=dict(image=n,split=split,cycles=int(ticks),channels=3,matched=data.size,psnr_db='',ssim='',
              peak_candidate_oracle=job['candidate_abs'],meas_sha256=job['meas_sha'],rtl_chw_u16le_sha256=digest(data))
        if split in ('dev','test','valid'):
            frame=data.reshape(3,128,128).transpose(1,2,0)
            m=metrics(ref,frame)
            for k in ('psnr_db','ssim'):assert abs(m[k]-job[k])<1.e-9,(n,k)
            r.update(**m)
            if split in ('test','valid'):chosen.append([m['psnr_db'],m['ssim']])
            if n in ('synthetic','shapes','waves','tiles'):
                (out/(n+'_rtl_q11_le.bin')).write_bytes(data.tobytes())
                Image.fromarray(frozen.rgba_to_rgb(frame)).save(out/(n+'_rtl.png'))
                Image.fromarray(ref).save(out/(n+'_input.png'))
            if split=='valid':
                a=job['parent']
                r.update(parent_psnr_db=a['psnr_db'],parent_ssim=a['ssim'],parent_sha=a['out_sha'],
                    dpsnr=m['psnr_db']-a['psnr_db'],dssim=m['ssim']-a['ssim'])
                deltas.append([r['dpsnr'],r['dssim']])
        rows.append(r)
    assert len(chosen)==(6 if group=='regress' else 100)
    for f,r in [('quality.csv',rows),('verification.csv',checks)]:write_table(out/f,r)
    psnr,ssim=np.mean(chosen,axis=0)
    summary=dict(clock_hz=140000000,profile='quality',lanes=16,frame_cycles=clock,plane_cycles=clock//3,
                 rtl_test_count=len(chosen),rtl_frames=len(rows),rtl_components=sum(r['matched'] for r in rows),
                 test_psnr_db=psnr,test_ssim=ssim,stimulus='simulated noiseless Hadamard',
                 source='Verilator, Q11 values sampled at the RTL host read port',board_tested=False)
    if deltas:
        diff=np.array(deltas)
        summary['parent_reference']='Stage8_RGB128 40x6 fixed-point C++ model'
        summary['delta_psnr_db']=float(diff[:,0].mean())
        summary['delta_ssim']=float(diff[:,1].mean())
        for j,key in enumerate(('psnr','ssim')):
            summary[key+'_declines']=int(np.sum(diff[:,j]<0))
            summary[key+'_delta_quantiles']={str(q):float(np.percentile(diff[:,j],q)) for q in [0,5,25,50,75,95,100]}
            summary[key+'_worst']=rows[int(np.argmin(diff[:,j]))]['image']
    (out/'summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n',encoding='utf8',newline='\n')
    print('PASS port samples',group,json.dumps(summary))
    return summary
if __name__=='__main__':
    if not __debug__:raise RuntimeError('Do not disable assertions')
    p=argparse.ArgumentParser()
    p.add_argument('--group',choices=['regress','div100'],default='regress')
    p.add_argument('--out',type=Path)
    a=p.parse_args()
    audit(a.group,a.out or ROOT/'build'/('vl_'+a.group)/'results')
