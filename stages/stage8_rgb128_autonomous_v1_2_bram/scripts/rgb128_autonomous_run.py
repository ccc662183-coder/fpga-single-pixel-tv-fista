#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage-8 RGB8 autonomous AX7020 driver. No PC TV-FISTA computation.

One CLEAR, 198 LOADs, ONE START, 384 READs. All R/G/B iterations run in PL.
The mock/test mode is explicitly offline and cannot be reported as board evidence.
"""
from __future__ import annotations
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import struct
import time
import sys

from stage5b_reconstruct import query, STATUS, STATUS_RESP

ROOT=Path(__file__).resolve().parent.parent
DATA=ROOT/'data/rgb128_reference'
CHS=('R','G','B')
CORE_HZ=50_000_000
CAPS=0x5A; CAPS_RESP=0x5B
CLEAR=0x58; CLEAR_ACK=0x59
LOAD_RGB=0x50; LOAD_RGB_ACK=0x51
START_RGB=0x52; START_RGB_ACK=0x53
GET_RGB=0x54; GET_RGB_RESP=0x55
READ_RGB=0x56; READ_RGB_RESP=0x57
CAPS_BYTES=b'RGB8\x01\x03\x00\x10\x00\x40'
PIXELS=16384
MEAS=4096


def read_mem(file:Path,count:int,bits:int):
    data=[int(v,16) for v in file.read_text(encoding='ascii').split()]
    if len(data)!=count or any(v<0 or v>=1<<bits for v in data):
        raise ValueError(f'Invalid {file} (expected {count} words, width={bits})')
    return data


def frozen_rgb():
    meas={c:read_mem(DATA/f'{c}_measurements_s32_q11.mem',MEAS,32) for c in CHS}
    gold={c:read_mem(DATA/f'{c}_expected_final_s16_q11.mem',PIXELS,16) for c in CHS}
    mask=ROOT/'data/mask_16384_rowmajor.mem'
    refmask=DATA/'mask_16384_rowmajor.mem'
    if hashlib.sha256(mask.read_bytes()).digest()!=hashlib.sha256(refmask.read_bytes()).digest():
        raise ValueError('Stage-7F operator mask differs from RGB128 independent reference')
    return meas,gold


def packets(measurements):
    for channel,c in enumerate(CHS):
        words=measurements[c]
        if len(words)!=4096:raise ValueError(f'{c} input requires exactly 4096 words')
        for idx in range(66):
            part=words[idx*63:min((idx+1)*63,MEAS)]
            assert len(part)==(1 if idx==65 else 63)
            payload=bytes((channel,idx))+struct.pack('<'+'I'*len(part),*part)
            assert len(payload)==(6 if idx==65 else 254)
            yield c,idx,payload,min((idx+1)*63,MEAS)


def decode_status(payload):
    if len(payload)!=22:raise ValueError(f'STATUS len {len(payload)} !=22')
    flags,ch,loaded,mask,iterindex,total,r,g,b=struct.unpack('<BBHBBIIII',payload)
    return {'ready':bool(flags&1),'busy':bool(flags&2),'done':bool(flags&4),
            'failed':bool(flags&8),'data_ready':bool(flags&16),
            'active_channel':ch,'loaded':loaded,'completed_mask':mask,
            'outer_index':iterindex,'core_cycles_total':total,
            'channel_cycles':{'R':r,'G':g,'B':b}}


def run_session(ser,meas,gold,*,timeout_s=300, progress=print,mock_for_test=False):
    if not mock_for_test and str(getattr(ser,'port','')).upper().startswith('MOCK'):
        raise ValueError('Mock transport refused for real board')
    ts=time.monotonic();seq=0x5100
    def q(t,p,want,timeout=8.0):
        nonlocal seq
        body=query(ser,t,seq,p,want,timeout=timeout)
        seq=(seq+1)&0xffff
        return body
    if hasattr(ser,'reset_input_buffer'):ser.reset_input_buffer()
    speed,=struct.unpack('<I',q(STATUS,b'',STATUS_RESP))
    if speed!=1_000_000:raise RuntimeError(f'UART reports {speed}, expected 1Mbps')
    got=q(CAPS,b'',CAPS_RESP)
    if got!=CAPS_BYTES:
        raise RuntimeError(f'Wrong FPGA firmware {got!r}; require RGB8 autonomous 128x128, not SP7F or RGBB')
    progress('PASS: RGB8 autonomous firmware (3x128x128) identified')
    if q(CLEAR,b'',CLEAR_ACK)!=b'\x00':raise RuntimeError('RGB_CLEAR failed')
    tload=time.monotonic()
    for c,idx,payload,count in packets(meas):
        ack=q(LOAD_RGB,payload,LOAD_RGB_ACK)
        if len(ack)!=4 or struct.unpack('<BBH',ack)!=(CHS.index(c),idx,count):
            raise RuntimeError(f'LOAD ACK mismatch: {c} chunk {idx} got {ack.hex()}')
        if idx==65: progress(f'PASS: {c} 4096/4096 measurements in 66 CRC-checked packets')
    load_s=time.monotonic()-tload
    state=decode_status(q(GET_RGB,b'',GET_RGB_RESP))
    if not state['ready'] or not state['data_ready'] or state['loaded']!=12288:
        raise RuntimeError(f'FPGA not ready: {state}')
    if q(START_RGB,b'',START_RGB_ACK)!=b'\x00':raise RuntimeError('RGB_START refused')
    progress('FPGA autonomous scheduler START once; no PC per-channel reset/start')
    tcomp=time.monotonic();last_mask=-1
    while True:
        state=decode_status(q(GET_RGB,b'',GET_RGB_RESP))
        if state['failed']:raise RuntimeError(f'FPGA RGB processing error: {state}')
        if state['completed_mask']!=last_mask:
            progress(f'FPGA completed_mask={state["completed_mask"]:03b}, active_channel={state["active_channel"]}')
            last_mask=state['completed_mask']
        if state['done']:break
        if time.monotonic()-tcomp>timeout_s:raise TimeoutError(f'FPGA timeout after {timeout_s}s: {state}')
        time.sleep(.2)
    if state['completed_mask']!=7 or sum(state['channel_cycles'].values())!=state['core_cycles_total']:
        raise RuntimeError(f'RGB finished flag/cycle accounting invalid: {state}')
    progress(f'PASS: R/G/B all done; {state["core_cycles_total"]:,} core busy cycles (50 MHz)')
    tdownload=time.monotonic()
    pixels={};hashes={};exact={}
    for ch,c in enumerate(CHS):
        blob=bytearray()
        for idx in range(128):
            data=q(READ_RGB,bytes([ch,idx]),READ_RGB_RESP,timeout=8.0)
            if len(data)!=256:raise RuntimeError(f'{c} read chunk {idx} len {len(data)} !=256')
            blob.extend(data)
        output=list(struct.unpack('<16384H',blob))
        pixels[c]=output
        hashes[c]=hashlib.sha256(blob).hexdigest()
        if gold.get(c) is None:
            exact[c]=None
        else:
            errors=[i for i,(x,y) in enumerate(zip(output,gold[c])) if x!=y]
            if errors:
                j=errors[0];raise RuntimeError(f'FPGA {c} pixel mismatch first index {j}: got {output[j]}, golden {gold[c][j]}; total {len(errors)}')
            exact[c]=16384
        progress(f'PASS: {c} 16384/16384 FPGA pixels read; golden-match={exact[c]}')
    wall=time.monotonic()-ts
    report={'stage':'Stage-8 RGB128 FPGA autonomous scheduler',
            'source':'REAL UART' if not mock_for_test else 'MOCK-ONLY (NOT BOARD EVIDENCE)',
            'firmware':'RGB8 v1','pixel_dimensions':[128,128,3],'measurement_words':12288,
            'load_packets':198,'read_packets':384,'uart_bps':1000000,'clock_hz':CORE_HZ,
            'one_rgb_start':True,'fpga_internal_channel_sequence':['R','G','B'],
            'outer_each':40,'tv_inner_each':35,'lambda_q11':20,
            'fpga_final_status':state,'core_cycles_total':state['core_cycles_total'],
            'core_s_total':state['core_cycles_total']/CORE_HZ,
            'load_s':load_s,'read_s':time.monotonic()-tdownload,'session_s':wall,
            'sha256_output':hashes,'matched_components':sum(v or 0 for v in exact.values()) if all(v is not None for v in exact.values()) else None,
            'all_golden_exact':all(v==16384 for v in exact.values()) if all(v is not None for v in exact.values()) else None,
            'note':'PC generates synthetic Hadamard measurements; PL does all TV-FISTA reconstruction; no physical optical acquisition.'}
    return {'report':report,'pixels':pixels}


def save_results(out:Path,result:dict):
    if out.exists() and any(out.iterdir()):raise FileExistsError(f'Will not overwrite: {out}')
    out.mkdir(parents=True,exist_ok=True)
    (out/'board_report.json').write_text(json.dumps(result['report'],ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    for c in CHS:
        vec=result['pixels'][c]
        (out/f'{c}_fpga_q11.mem').write_text(''.join(f'{x:04x}\n' for x in vec),encoding='ascii')
        (out/f'{c}_fpga_q11_le.bin').write_bytes(struct.pack('<16384H',*vec))
    try:
        import numpy as np
        from PIL import Image
        arr=np.stack([np.asarray(result['pixels'][c],dtype=np.int64).reshape(128,128) for c in CHS],axis=-1)
        img=np.uint8(np.clip((arr*255+1024)//2048,0,255))
        Image.fromarray(img).save(out/'fpga_rgb128.png')
    except ImportError:
        print('Pillow/numpy unavailable; raw hardware vectors still saved')
    digest=''.join(hashlib.sha256(f.read_bytes()).hexdigest()+'  '+f.name+'\n' for f in sorted(out.iterdir()) if f.is_file())
    (out/'SHA256SUMS.txt').write_text(digest,encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--self-test',action='store_true',help='offline tests only; NO FPGA')
    parser.add_argument('--port',default=None,help='real AX7020 UART, e.g. COM13')
    parser.add_argument('--timeout',type=float,default=300.0)
    parser.add_argument('--out',type=Path,default=None)
    args=parser.parse_args()
    if args.self_test:
        sys.path.insert(0,str(ROOT/'tests'))
        import test_stage8_host
        test_stage8_host.main();return
    if not args.port:parser.error('--port COM13 required for real hardware')
    try:import serial
    except ImportError:raise SystemExit('Please pip install pyserial')
    meas,gold=frozen_rgb()
    with serial.Serial(args.port,1_000_000,bytesize=8,parity='N',stopbits=1,timeout=.05,write_timeout=5) as ser:
        time.sleep(.2)
        result=run_session(ser,meas,gold,timeout_s=args.timeout)
    out=args.out or (ROOT/'results'/('rgb8_'+datetime.now().strftime('%Y%m%d_%H%M%S')))
    save_results(out,result)
    print(f'ALL TESTS PASSED: RGB8 real FPGA autonomous 49152/49152 exact; evidence={out}')

if __name__=='__main__':main()
