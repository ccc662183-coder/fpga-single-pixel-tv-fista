#!/usr/bin/env python3
"""Static engineering package checks. NOT a substitute for Vivado/XSim."""
from pathlib import Path
import sys,hashlib,re
sys.path.insert(0,str(Path(__file__).parent))
from stage7f_board_run import software_self_test,load_vectors,LOAD_CHUNKS
P=Path(__file__).resolve().parent.parent
assert LOAD_CHUNKS==66
software_self_test()
mods={}
for x in sorted((P/'rtl').glob('*.v')):
 s=x.read_text(encoding='utf8')
 for m in re.findall(r'^module\s+([a-zA-Z_][a-zA-Z0-9_]*)',s,re.M):
  assert m not in mods,(m,x,mods[m])
  mods[m]=x
 assert s.count('module')>=1
assert len(mods)==15,mods.keys()
for mandatory in ('stage7f_uart_fista128_top','tv_fista_top_stage7e','data_consistency_fista_q11_stage7c',
'fwht_q11_stage7b','tv_prox128_bram_q11','uart_fifo','uart_rx','uart_tx','uart_packet_rx','uart_packet_tx'):
 assert mandatory in mods,mandatory
s=(P/'rtl/stage7f_uart_fista128_top.v').read_text()
for tok in ['loaded_count == 13\'d4096','next_chunk == 7\'d66',
'next_chunk == 7\'d65','pkt_payload_data < 8\'d128',
'wire [13:0] core_read_addr = {read_chunk,read_pixel_index};',
'core_meas_ready','tv_fista_top_stage7e']:
 assert tok in s,tok
assert "loaded_count == 11'd1024" not in s
assert "read_chunk <= 5'd0" not in s
for n in ('cat','rocket','rgb_r'):
 words,gold=load_vectors(n)
 assert len(words)==4096 and len(gold)==16384
 # Verify the stage-7E source data and new Stage7F copy are identical.
 old=(P.parent/'stage7e_fista128/data')/f'{n}_meas.mem'
 assert old.is_file() and hashlib.sha256(old.read_bytes()).digest()==hashlib.sha256((P/'data'/old.name).read_bytes()).digest()
print(f'PASS: {len(mods)} Verilog modules, fixed-width address/packet checks and Stage-7A/7E vector copy')
print('STATIC PACKAGE QA PASSED: still requires Vivado XSim, implementation, physical board')
