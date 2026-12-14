#!/usr/bin/env python3
"""Rebuild Stage-7C vectors from neighboring Stage-7A independent reference."""
from pathlib import Path
import argparse,sys,hashlib,json
import numpy as np
root=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser()
parser.add_argument('--stage7a',type=Path,default=root.parent/'stage7a_128_reference')
a=parser.parse_args().stage7a.resolve()
sys.path.insert(0,str(a));import stage7a_fixedpoint as f
C=f.Config(128); N=C.npix;K=C.nmeas
DATA=root/'data';DATA.mkdir(exist_ok=True)
CASES=[('cat','cat64_128_gray','gray'),('rocket','rocket_128_gray','gray'),('rgb_r','synthetic_rgb128','R')]
mask=f.low_mask(C).reshape(-1)
assert mask.size==N and sum(mask)==K
(DATA/'mask_16384_rowmajor.mem').write_text(''.join('1\n' if v else '0\n' for v in mask),encoding='ascii')

def read_hex(name,bits):
 a=np.array([int(v,16) for v in name.read_text(encoding='ascii').split()],dtype=np.int64)
 return np.where(a>=(1<<(bits-1)),a-(1<<bits),a)
def emit(name,vec,bits):
 vec=np.asarray(vec,dtype=np.int64).reshape(-1)
 f.guard(vec,bits,name)
 (DATA/name).write_text(''.join(f'{int(x)&((1<<bits)-1):0{bits//4}x}\n' for x in vec),encoding='ascii')
 return {'file':name,'n':int(vec.size),'min':int(vec.min()),'max':int(vec.max()),'sha256':hashlib.sha256((DATA/name).read_bytes()).hexdigest()}
manifest={}
for short,dirname,ch in CASES:
 d=a/'results'/dirname
 y=read_hex(d/f'{ch}_measurements_s32_q11.mem',32)
 z=read_hex(d/f'{ch}_input_s16_q11.mem',16)
 assert len(y)==K and len(z)==N
 measured=np.zeros(N,dtype=np.int64);measured[mask]=y
 direct=f.fwht_2d(measured.reshape(128,128),C,short+' adjoint')>>7
 fw=f.fwht_2d(z.reshape(128,128),C,short+' forward')>>7
 residual=np.where(mask.reshape(128,128),fw-measured.reshape(128,128),0)
 f.guard(residual,32,short+' residual')
 back=f.fwht_2d(residual,C,short+' adjoint second')>>7
 projected=z.reshape(128,128)-back
 f.guard(direct,16,short+' raw direct')
 f.guard(projected,16,short+' projected')
 manifest[short]=[emit(f'{short}_meas.mem',y,32),emit(f'{short}_z.mem',z,16),
                  emit(f'{short}_init_expected.mem',direct,16),
                  emit(f'{short}_project_expected.mem',projected,16)]
 print('PASS: Stage-7C',short,'init_range',direct.min(),direct.max(),
       'projected_range',projected.min(),projected.max(),flush=True)
summary={'source':'Stage-7A software golden; signed Q5.11, no postclip for INIT/PROJECT',
         'points':N,'measurements':K,'mask_count':int(sum(mask)), 'cases':manifest,
         'NO_RTL_VERIFICATION_CLAIM':True}
(DATA/'vector_manifest.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
print('PASS: Stage-7C offline reference vector generation completed')
