#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Static source/package/fixture checks. Does NOT replace Vivado RTL simulation."""
from pathlib import Path
import hashlib
import re
import struct
from rgb_hw_run import iter_packets,load_golden

ROOT=Path(__file__).resolve().parent.parent
FILES=(
 'tv_fista_top_q11.v','tv_prox64_bram_q11.v','data_consistency_fista_q11.v',
 'fwht_inplace.v','tv_dual_project_q11.v','fwht_q11_stage2.v',
 'uart_packet_rx.v','uart_packet_tx.v',
)
REF=ROOT/'reference'/'frozen_stage5b_rtl_hashes.txt'

def test():
    rows=REF.read_text(encoding='ascii').splitlines()
    recorded={name:sha for sha,name in (line.split('  ',1) for line in rows if line.strip())}
    for name in FILES:
        source=ROOT/'rtl'/name
        sha=hashlib.sha256(source.read_bytes()).hexdigest()
        if sha!=recorded[name]:raise AssertionError(f'Frozen source changed unexpectedly: {name}')
    print(f'PASS: {len(FILES)} verified Stage-5B RTL components are SHA256-identical to frozen upload')
    for filename,expected in [('demo_rgb_packed_meas_3072.mem',3072),('demo_rgb_expected_oneiter_12288.mem',12288)]:
        lines=(ROOT/'data'/filename).read_text(encoding='ascii').split()
        if len(lines)!=expected:raise AssertionError(f'{filename} count mismatch')
    print('PASS: 3072 input measurements and 12288 one-iter software-golden pixels present')
    top=(ROOT/'rtl'/'stage6b_rgb_autonomous_top.v').read_text()
    scheduler=(ROOT/'rtl'/'rgb_fista_scheduler.v').read_text()
    for name in ['rgb_fista_scheduler','stage6b_rgb_autonomous_top']:
        if not ('module '+name) in (top+scheduler):raise AssertionError(name)
    for command in ("8'h50","8'h51","8'h52","8'h53","8'h54","8'h55","8'h56","8'h57","8'h58","8'h59","8'h5A","8'h5B"):
        if command not in top:raise AssertionError('RTL RGB protocol command '+command+' not present')
    assert 'uart_packet_rx' in top and 'tv_fista_top_q11' in scheduler
    assert '(* ram_style="block" *)' in scheduler
    print('PASS: RGB controller, protocol command IDs and BRAM array declarations present')
    print('NOTICE: Static checks cannot confirm RTL syntax, timing, inferred BRAM, or real FPGA operation')

if __name__=='__main__':test()
