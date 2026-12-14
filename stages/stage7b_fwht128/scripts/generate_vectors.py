#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate 5 Stage-7B deterministic 16384-point vector triplets.

References Stage-7A cat64_128_gray golden Q11 INPUT (not final FISTA pixels).
For other vectors uses independent 1-D Sylvester FWHT with exact signed int64
intermediates and 32-bit overflow checks on EVERY butterfly stage.
Check first 2 vectors against Stage-7A's independent row/column FWHT.
No Verilog/FPGA claim is made by this script.
"""
import argparse,hashlib,json,sys
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--stage7a',type=Path,default=ROOT.parent/'stage7a_128_reference',
                    help='Unzipped Stage-7A sibling folder')
STAGE7A=parser.parse_args().stage7a.resolve()
N=16384
DATA=ROOT/'data'
DATA.mkdir(parents=True,exist_ok=True)

def fwht_16384(v):
    a=np.asarray(v,dtype=np.int64).reshape(N).copy()
    for k in range(14):
        b=a.reshape(-1,2,1<<k)
        lo=b[:,0,:].copy();hi=b[:,1,:].copy()
        b[:,0,:]=lo+hi
        b[:,1,:]=lo-hi
        assert a.min()>=-(1<<31) and a.max()<(1<<31),f'S32 overflow at stage={k}'
    return a

def emit(path, a):
    a=np.asarray(a,dtype=np.int64).reshape(-1)
    assert len(a)==N and a.min()>=-(1<<31) and a.max()<(1<<31)
    path.write_text(''.join(f'{int(x)&0xFFFFFFFF:08x}\n' for x in a),encoding='ascii')
    return {'name':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
            'count':N,'minimum':int(a.min()),'maximum':int(a.max()),
            'sum':int(a.sum())}

source=STAGE7A/'results/cat64_128_gray/gray_input_s16_q11.mem'
if not source.exists():
    raise SystemExit('Missing Stage-7A file: '+str(source))
cat=np.array([int(x,16) for x in source.read_text().split()],dtype=np.int64)
assert cat.size==N
cat=np.where(cat>=32768,cat-65536,cat)
rng=np.random.default_rng(20261201)
random=rng.integers(-2048,2049,size=N,dtype=np.int64)
impulse=np.zeros(N,dtype=np.int64);impulse[17]=-4096;impulse[8192]=1024
constant=np.full(N,-7,dtype=np.int64)
checker=(np.indices((128,128)).sum(axis=0)%2*4096-2048).reshape(N).astype(np.int64)
cases={
    'cat128_q11':cat,
    'signed_random':random,
    'negative_impulses':impulse,
    'constant_neg7':constant,
    'checker_pm2048':checker
}
entries={}
for name,inp in cases.items():
    raw=fwht_16384(inp)
    norm=raw>>7
    files=[]
    for suffix,vec in [('input',inp),('raw',raw),('norm',norm)]:
        files.append(emit(DATA/f'{name}_{suffix}.mem',vec))
    if name in ('cat128_q11','signed_random'):
        sys.path.insert(0,str(STAGE7A))
        import stage7a_fixedpoint as a
        ref=a.fwht_2d(inp.reshape(128,128),a.Config(128),'Stage7B independent check').reshape(N)
        assert np.array_equal(raw,ref),f'{name}: reference FWHT mismatch'
    entries[name]={'files':files,'normalization':'arithmetic >>> 7',
                   'reference':'row-column Stage-7A crosscheck' if name in ('cat128_q11','signed_random') else 'independent 1D butterfly'}
manifest={'description':'Stage-7B 16384 point signed S32.F11 FWHT bit-exact vectors, PC generated',
          'frequency':'50MHz design clock','log2_points':14,'points':N,
          'cases':entries,'no_hardware_pass_claim':True}
(DATA/'vectors_manifest.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
print('PASS: generated 5 independent 16384-point input/raw/norm vector sets')
print('PASS: cat128 and signed_random match Stage-7A independent row/column FWHT')
for name,item in entries.items():
    print(name,'raw_range',item['files'][1]['minimum'],item['files'][1]['maximum'],
          'norm_range',item['files'][2]['minimum'],item['files'][2]['maximum'])
