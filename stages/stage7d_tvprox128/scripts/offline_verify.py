from pathlib import Path
import json,hashlib
root=Path(__file__).resolve().parents[1]
j=json.loads((root/'data/manifest.json').read_text(encoding='utf8'))
for tag,entry in j['cases'].items():
 for n in [f'{tag}_f.mem',f'{tag}_expected_1.mem',f'{tag}_expected_35.mem']:
  p=root/'data'/n
  assert len(p.read_text('ascii').split())==16384,(n,'wrong count')
  assert hashlib.sha256(p.read_bytes()).hexdigest()==j['files'][n],n
v=(root/'rtl/tv_prox128_bram_q11.v').read_text(encoding='utf8')
for x in ['index[13:7]', 'index[6:0]', "14'd16383", "14'd128", 'module tv_prox128_bram_q11']:
 assert x in v,x
for bad in ['index[11:6]', "12'd4095",'sp_bram_4096x16']:
 assert bad not in v,bad
print('PASS: Stage7D 128x128 vector length/hash and RTL address checks')
print('NOTE: Vivado XSim and implementation are NOT executed by offline check')
