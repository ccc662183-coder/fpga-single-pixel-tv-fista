#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verify Stage-7B vector integrity and address schedule without Vivado.

Not a Verilog simulator. Actual RTL must pass XSim after import in Vivado.
"""
from pathlib import Path
import hashlib,json
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
N=16384
LOG2=14
D=ROOT/'data'
manifest=json.loads((D/'vectors_manifest.json').read_text(encoding='utf-8'))
assert manifest['points']==N and manifest['log2_points']==LOG2
assert (ROOT/'rtl/fwht_inplace.v').read_bytes()==(ROOT/'reference/fwht_inplace_stage4c_frozen.v').read_bytes()
print('PASS: Stage-4C original fwht_inplace.v byte-for-byte unchanged')

def fwht(x):
  a=np.asarray(x,dtype=np.int64).reshape(N).copy()
  for stage in range(LOG2):
    half=1<<stage
    view=a.reshape(-1,2,half)
    u=view[:,0,:].copy();v=view[:,1,:].copy()
    view[:,0,:]=u+v;view[:,1,:]=u-v
    assert a.min()>=-(1<<31) and a.max()<(1<<31)
  return a

for stage in range(LOG2):
  half=1<<stage
  lowmask=half-1
  index_a=np.arange(N//2,dtype=np.int64)
  index_a=((index_a >> stage) << (stage+1)) | (index_a & lowmask)
  index_b=index_a | half
  assert np.min(index_a)==0
  assert np.max(index_b)==N-1
  assert len(np.unique(np.concatenate([index_a,index_b])))==N
  assert (index_a & half==0).all() and (index_b & half==half).all()
print('PASS: FWHT index_a/index_b visit every 16384 address exactly once at each of 14 stages')

for name,info in manifest['cases'].items():
  words=[]
  for fileinfo in info['files']:
    p=D/fileinfo['name']
    assert hashlib.sha256(p.read_bytes()).hexdigest()==fileinfo['sha256'],p.name
    a=np.array([int(v,16) for v in p.read_text().split()],dtype=np.int64)
    assert len(a)==N
    a=np.where(a>=1<<31,a-(1<<32),a)
    assert (int(a.min()),int(a.max()),int(a.sum()))==(
      fileinfo['minimum'],fileinfo['maximum'],fileinfo['sum'])
    words.append(a)
  inp,raw,norm=words
  assert np.array_equal(raw,fwht(inp)),name
  assert np.array_equal(norm,raw>>7),name
  # Reconstruct integer vector with second transform. N*input may overflow
  # signed 32bit only for large inputs, so use int64 property here.
  print(f'PASS: {name:19s} 16384/16384 raw + 16384/16384 >>>7 exact')
print('ALL OFFLINE CHECKS PASSED: Stage-7B source, schedule, vectors (not XSim/FPGA)')
