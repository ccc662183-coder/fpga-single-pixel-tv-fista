#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage-6B Scheme B: genuine AX7020 autonomous three-channel RGB hardware.

This script does not reconstruct TV-FISTA in Python. It only loads the frozen
Stage-6B software golden measurements, runs the *new* RGB scheduler bitstream,
reads three hardware outputs, and verifies each of 12288 pixels.
"""
from __future__ import annotations
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import struct
import time

from stage5b_reconstruct import query, STATUS, STATUS_RESP

CAPS=0x5A; CAPS_RESP=0x5B
CLEAR=0x58; CLEAR_ACK=0x59
LOAD_RGB=0x50; LOAD_RGB_ACK=0x51
START_RGB=0x52; START_RGB_ACK=0x53
GET_RGB=0x54; GET_RGB_RESP=0x55
READ_RGB=0x56; READ_RGB_RESP=0x57
CORE_HZ=50_000_000
CHS=('R','G','B')


def read_mem(path:Path,count:int,bits:int)->list[int]:
    vals=[int(x,16) for x in path.read_text(encoding='ascii').split()]
    if len(vals)!=count or any(v<0 or v>=(1<<bits) for v in vals):
        raise ValueError(f'{path} expected {count} {bits}-bit hex words')
    return vals


def load_golden(golden:Path):
    summary=json.loads((golden/'summary.json').read_text(encoding='utf-8'))
    if summary.get('status') != 'PC_GOLDEN_VERIFIED_NO_BOARD_EXECUTION':
        raise ValueError('Must use frozen Stage-6B software golden from run_rgb')
    s=summary['settings']
    if (s.get('side'),s.get('measures_per_channel'),s.get('outer_iters'),s.get('tv_inner_iters'),s.get('tv_lambda_q11')) != (64,1024,40,35,20):
        raise ValueError('Stage-6B golden is not compatible with fixed RGB FPGA core')
    words=[];gold=[]
    for c in CHS:
        words.append(read_mem(golden/'data'/f'{c.lower()}_measurements_q11_s32.mem',1024,32))
        gold.append(read_mem(golden/'data'/f'{c.lower()}_expected_final_q11_s16.mem',4096,16))
    return summary,words,gold


def unpack_status(b:bytes)->dict:
    if len(b)!=22:raise ValueError('RGB_STATE must be exactly 22 bytes')
    flags,ch,loaded,mask,outer,total,r,g,blue=struct.unpack('<BBHBBIIII',b)
    return dict(ready=bool(flags&1),busy=bool(flags&2),done=bool(flags&4),
                failed=bool(flags&8),data_ready=bool(flags&16),
                error_reason=(flags>>5)&3,channel=ch,loaded=loaded,
                completed_mask=mask,current_outer_index=outer,
                total_cycles=total,channel_cycles={'R':r,'G':g,'B':blue})


def iter_packets(words):
    for channel,values in enumerate(words):
        if len(values)!=1024:raise ValueError('each channel must contain 1024 words')
        for chunk in range(17):
            part=values[chunk*63:min((chunk+1)*63,1024)]
            assert len(part)==(16 if chunk==16 else 63)
            data=bytes([channel,chunk])+struct.pack('<'+'I'*len(part),*part)
            assert len(data)==(66 if chunk==16 else 254)
            yield channel,chunk,data,min((chunk+1)*63,1024)


def operate(ser, words:list[list[int]],gold:list[list[int]], timeout_s:float=65,
            progress=print, mock_for_test:bool=False):
    if not mock_for_test and (str(getattr(ser,'port','')).upper().startswith('MOCK')):
        raise ValueError('Refusing synthetic/mock transport in real hardware mode')
    t0=time.monotonic(); seq=0x2100
    def request(typ:int,data:bytes,expect:int,timeout:float=5):
        nonlocal seq
        val=query(ser,typ,seq,data,expect,timeout=timeout)
        seq=(seq+1)&0xffff
        return val

    if hasattr(ser,'reset_input_buffer'):ser.reset_input_buffer()
    actual,=struct.unpack('<I',request(STATUS,b'',STATUS_RESP))
    if actual!=1_000_000:raise RuntimeError(f'UART reports {actual}, expected 1000000 bps')
    caps=request(CAPS,b'',CAPS_RESP)
    if caps!=b'RGBB\x01\x03\x00\x04\x00\x10':
        raise RuntimeError(f'Wrong firmware capabilities {caps!r}. Load Scheme-B RGB bitstream (not Stage-5B).')
    progress('PASS: RGB Scheme-B firmware capability version 1 confirmed')
    if request(CLEAR,b'',CLEAR_ACK)!=b'\x00':raise RuntimeError('RGB CLEAR ACK invalid')
    for ch,idx,payload,wanted in iter_packets(words):
        ack=request(LOAD_RGB,payload,LOAD_RGB_ACK)
        if len(ack)!=4:raise RuntimeError('LOAD_RGB_ACK length invalid')
        ach,aid,count=struct.unpack('<BBH',ack)
        if (ach,aid,count)!=(ch,idx,wanted):
            raise RuntimeError(f'RGB channel={ch} packet={idx} ACK {ach,aid,count}, wanted {ch,idx,wanted}')
        if idx==16:progress(f'PASS: {CHS[ch]} 1024/1024 measurements loaded in 17 CRC-protected packets')
    status=unpack_status(request(GET_RGB,b'',GET_RGB_RESP))
    if not status['ready'] or not status['data_ready'] or status['loaded']!=3072:
        raise RuntimeError(f'RGB not ready: {status}')
    if request(START_RGB,b'',START_RGB_ACK)!=b'\x00':raise RuntimeError('RGB START ACK invalid')
    progress('FPGA autonomous scheduler running R -> G -> B; PC does not issue per-channel START')
    deadline=time.monotonic()+timeout_s
    prev_mask=-1
    while True:
        status=unpack_status(request(GET_RGB,b'',GET_RGB_RESP))
        if status['failed']:
            raise RuntimeError(f'RGB hardware computation error: {status}')
        if status['completed_mask']!=prev_mask:
            progress(f'PL completed channels mask={status["completed_mask"]:03b}; active={status["channel"]}')
            prev_mask=status['completed_mask']
        if status['done']:break
        if time.monotonic()>=deadline:raise TimeoutError(f'RGB hardware timeout: last state={status}')
        time.sleep(.15)
    if status['completed_mask']!=7 or not status['data_ready']:
        raise RuntimeError(f'RGB scheduler finished state invalid: {status}')
    if status['total_cycles'] != sum(status['channel_cycles'].values()):
        raise RuntimeError(f'RGB cycle accounting inconsistent: {status}')
    pixels=[];per_channel=[]
    for channel in range(3):
        raw=bytearray()
        for chunk in range(32):
            data=request(READ_RGB,bytes([channel,chunk]),READ_RGB_RESP,timeout=5)
            if len(data)!=256:raise RuntimeError(f'RGB READ ch={channel} chunk={chunk} incorrect length')
            raw.extend(data)
        recovered=list(struct.unpack('<4096H',raw))
        mismatches=[i for i,(a,b) in enumerate(zip(recovered,gold[channel])) if a!=b]
        if mismatches:
            idx=mismatches[0]
            raise RuntimeError(f'FPGA {CHS[channel]} pixel {idx} mismatch: got {recovered[idx]}, golden {gold[channel][idx]}, total errors {len(mismatches)}')
        pixels.append(recovered)
        digest=hashlib.sha256(raw).hexdigest()
        per_channel.append({'channel':CHS[channel], 'pixel_count':4096,
                            'matched':4096,'errors':0,
                            'cycles':status['channel_cycles'][CHS[channel]],
                            'core_time_s':status['channel_cycles'][CHS[channel]]/CORE_HZ,
                            'output_sha256':digest})
        progress(f'PASS: hardware RGB {CHS[channel]} 4096/4096 pixel bit-exact, {per_channel[-1]["cycles"]:,} cycles')
    result={'stage':'6B_scheme_B','origin':'real FPGA UART result' if not mock_for_test else 'MOCK PROTOCOL TEST ONLY',
            'firmware':'RGBB protocol v1','algorithm':'40x35 TV-FISTA Q5.11 single core, FPGA channel scheduler',
            'total_pixels':12288,'matched_pixels':12288,'all_pass':True,
            'total_cycles':status['total_cycles'], 'core_time_50mhz_s':status['total_cycles']/CORE_HZ,
            'host_wall_elapsed_s':time.monotonic()-t0,'per_channel':per_channel,
            'rgb_status':status,
            'note':'Input measurements generated on PC; not physical single-pixel optical acquisition'}
    return result,pixels


def save_results(out:Path,report:dict,pixels:list[list[int]],golden_dir:Path):
    if out.exists() and any(out.iterdir()):raise FileExistsError(out)
    out.mkdir(parents=True,exist_ok=True)
    report=dict(report);report['golden_source']=str(golden_dir)
    report['timestamp_local']=datetime.now().isoformat(timespec='seconds')
    (out/'board_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    for c,vec in zip(CHS,pixels):
        raw=struct.pack('<4096H',*vec)
        (out/f'{c.lower()}_actual_q11_le.bin').write_bytes(raw)
        (out/f'{c.lower()}_actual_q11_s16.mem').write_text(''.join(f'{v:04x}\n' for v in vec),encoding='ascii')
    try:
        import numpy as np
        from PIL import Image
        arr=np.stack([np.asarray(p,dtype=np.int64).reshape(64,64) for p in pixels],axis=-1)
        u8=np.clip((arr*255+1024)//2048,0,255).astype('uint8')
        Image.fromarray(u8,'RGB').save(out/'fpga_rgb.png')
    except ImportError:
        print('Pillow/numpy not installed; raw Q11 result preserved, PNG omitted')
    manifest=[]
    for file in sorted(out.iterdir()):
        if file.is_file():manifest.append(hashlib.sha256(file.read_bytes()).hexdigest()+'  '+file.name)
    (out/'SHA256SUMS.txt').write_text('\n'.join(manifest)+'\n',encoding='utf-8')


def main():
    ap=argparse.ArgumentParser(description='Scheme-B real FPGA autonomous RGB 40x35 TV-FISTA')
    ap.add_argument('--self-test',action='store_true',help='host packet and simulated state tests; no board')
    ap.add_argument('--golden',type=Path,help='Stage-6B2 software golden directory (summary.json and data/*.mem)')
    ap.add_argument('--port',default='COM13',help='UART COM port')
    ap.add_argument('--out',type=Path,default=None)
    ap.add_argument('--timeout',type=float,default=65)
    args=ap.parse_args()
    if args.self_test:
        from test_rgb_protocol import self_test
        return self_test()
    if args.golden is None:ap.error('--golden REQUIRED for real board test')
    golden,words,refs=load_golden(args.golden.resolve())
    import serial
    with serial.Serial(args.port,1000000,bytesize=8,parity='N',stopbits=1,
                       timeout=.05,write_timeout=4.0) as ser:
        time.sleep(.2)
        report,actual=operate(ser,words,refs,timeout_s=args.timeout)
    dest=args.out or (Path('results')/('schemeB_'+datetime.now().strftime('%Y%m%d_%H%M%S')))
    save_results(dest,report,actual,args.golden.resolve())
    print(f'ALL TESTS PASSED: FPGA Scheme B RGB 12288/12288, {report["total_cycles"]:,} core cycles')
    print('Evidence:',dest.resolve())
    return 0

if __name__=='__main__':raise SystemExit(main())
