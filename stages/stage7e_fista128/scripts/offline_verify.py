from pathlib import Path
import numpy as np,json,hashlib
p=Path(__file__).resolve().parents[1]
rtl=(p/'rtl/tv_fista_top_stage7e.v').read_text()
for t in ('14\'d16383','13\'d4096','[0:16383]','reg [13:0] scan_addr',
          'data_consistency_fista_q11_stage7c','tv_prox128_bram_q11'):
    assert t in rtl,t
for t in ('12\'d4095','11\'d1024','[0:4095]','tv_prox64_bram_q11'):
    assert t not in rtl,t
assert len((p/'data/mask_16384_rowmajor.mem').read_text().split())==16384
assert sum(int(x,16) for x in (p/'data/mask_16384_rowmajor.mem').read_text().split())==4096
assert len((p/'data/fista_beta_q15.hex').read_text().split())==40
for key in ('cat','rocket','rgb_r'):
    for fn,nn in ((f'{key}_meas.mem',4096),(f'{key}_expected_iter1.mem',16384),
                  (f'{key}_expected_final.mem',16384)):
        arr=(p/'data'/fn).read_text('ascii').split()
        assert len(arr)==nn,(fn,len(arr),nn)
    d=np.array([int(x,16) for x in (p/'data'/f'{key}_expected_iter1.mem').read_text().split()])
    assert d.max()<=2048,key
    print('PASS: offline vectors',key,'iter1 Q11 sum',int(d.sum()))
assert 'ALL TESTS PASSED' in (p/'sim/tb_stage7e_fista128.v').read_text()
print('PASS: Stage7E structure and vector lengths (NOT an RTL or timing pass)')
