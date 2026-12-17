"""Replay the 100 archived validation cases in NumPy, from original LR files.
This is a consistency check, never a search or parameter-selection step.
Requires the existing private DIV2K valid archive and current capture files.
No network, board or new .mem output. Does not alter the frozen algorithm.
"""
from pathlib import Path
import sys,csv,hashlib,json,zipfile,argparse,time
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'experiments')]
from dataset import acquire,metrics,digest
from oracle import reference
from fixed35 import FIXED,PARENT
import div2k
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def verify(capture,old_capture):
    h=json.loads((ROOT/'experiments/frozen.json').read_text(encoding='utf8'))
    assert sha(ROOT/'experiments/PROTOCOL.md')==h['hash_original_protocol']
    for p,v in h['sha256'].items():assert sha(ROOT/p)==v,p
    v=ROOT/'reports/verification'
    jobs=json.loads((v/'div100_jobs.json').read_text(encoding='utf8'))
    with (ROOT/'reports/div100/quality.csv').open(encoding='utf8') as f:rows=list(csv.DictReader(f))
    assert len(rows)==len(jobs)==100
    print('Fixed configuration. Directly decoding official archive again. No .npy cache.')
    print('Models compared to S8V6 RTL bytes and prior C++ hashes. Prior RTL bytes supplied:',bool(old_capture),flush=True)
    start=time.monotonic()
    with zipfile.ZipFile(div2k.get('valid',False)) as z:
        for i,(j,r) in enumerate(zip(jobs,rows,strict=True),801):
            name=f'div{i:04d}'
            assert j['image']==r['image']==name and r['split']=='valid'
            raw=div2k.read_frame(z,i)
            assert digest(raw)==j['rgb_sha']
            y=acquire(raw)
            assert digest(y.astype('<i4'))==j['meas_sha']==r['meas_sha256']
            for c,previous,folder in ((PARENT,True,old_capture),(FIXED,False,capture)):
                rec=j['parent'] if previous else j
                field='parent_sha' if previous else 'rtl_chw_u16le_sha256'
                word=reference(y,c,strict=True)
                assert word.shape==(128,128,3) and 0<=word.min()<=word.max()<=2048
                chw=word.transpose(2,0,1).astype('<u2')
                assert digest(chw)==rec['out_sha']==r[field],(name,c.inner)
                if folder:
                    assert (folder/(name+'_quality.bin')).read_bytes()==chw.tobytes(),(name,c.inner)
                m=metrics(raw,word)
                for k in ('psnr_db','ssim'):
                    assert abs(m[k]-rec[k])<1.e-9 and abs(m[k]-float(r[('parent_' if previous else '')+k]))<1.e-9
            print('MATCH',name,r['parent_sha'],r['rtl_chw_u16le_sha256'],round(time.monotonic()-start,2),flush=True)
    print('PASS independent NumPy verification 100 archived pairs, both presets, 4915200 components each.')
    print('PASS S8V6 RTL capture, original archive pixels, original measurement hashes and both C++ hashes.')
    if old_capture:print('PASS Stage8_RGB128 quality 40x6 RTL capture for the same 100 images.')
if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions required')
    p=argparse.ArgumentParser()
    p.add_argument('--capture',type=Path,default=ROOT/'build/vl_div100/capture')
    p.add_argument('--prior-capture',type=Path,help='optional Stage8_RGB128 original quality RTL capture folder')
    a=p.parse_args()
    verify(a.capture,a.prior_capture)
