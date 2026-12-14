from pathlib import Path
import json,hashlib,sys
ROOT=Path(__file__).resolve().parents[1]
j=json.loads((ROOT/'data/vector_manifest.json').read_text('utf8'))
mask=(ROOT/'data/mask_16384_rowmajor.mem').read_text('ascii').split()
assert len(mask)==16384 and mask.count('1')==4096
for _,lst in j['cases'].items():
 for item in lst:
  f=ROOT/'data'/item['file']
  assert len(f.read_text('ascii').split())==item['n']
  assert hashlib.sha256(f.read_bytes()).hexdigest()==item['sha256']
assert 'module data_consistency_fista_q11_stage7c' in (ROOT/'rtl/data_consistency_fista_q11_stage7c.v').read_text('utf8')
print('PASS: Stage-7C offline file count, mask, hashes and RTL declaration')
print('NOTE: actual RTL cycle-accurate match still requires Vivado XSim')
