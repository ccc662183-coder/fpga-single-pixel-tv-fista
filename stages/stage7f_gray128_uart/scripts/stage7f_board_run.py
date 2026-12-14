#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage-7F AX7020 real-board 128x128 grayscale 40x35 TV-FISTA test.

Firmware identifier SP7F v1 is REQUIRED before any compute commands.
Host provides measurement vector only; FPGA performs full reconstruction.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import struct
import time
from datetime import datetime
from pathlib import Path
from stage5a_link_test import make_packet, read_packet, unpack_packet, self_test as link_self_test

PROJECT = Path(__file__).resolve().parent.parent
DATA = PROJECT / 'data'
SCALE=2048
CLK_HZ=50_000_000
N_MEAS=4096
N_PIXELS=16384
WORDS_PER_CHUNK=63
LOAD_CHUNKS=66
PIXELS_PER_CHUNK=128
READ_CHUNKS=128

STATUS=0x10; STATUS_RESP=0x11
CAPS=0x5A; CAPS_RESP=0x5B
RESET=0x48; RESET_ACK=0x49
LOAD=0x40; LOAD_ACK=0x41
START=0x42; START_ACK=0x43
GET_STATE=0x44; STATE=0x45
READ=0x46; READ_RESP=0x47
ERROR=0x7F

CAPS_PREFIX=b'SP7F'+bytes((1,128,128))+struct.pack('<HH',4096,16384)

def read_hex(path:Path,expected:int,bits:int)->list[int]:
    vals=[int(s,16) for s in path.read_text(encoding='ascii').split() if not s.startswith('//')]
    if len(vals)!=expected:raise ValueError(f'{path} contains {len(vals)} words, require {expected}')
    if not all(0 <= v < (1<<bits) for v in vals):raise ValueError(f'{path}: outside {bits}-bit range')
    return vals

def load_vectors(dataset:str,outer:int=40):
    if dataset not in ('cat','rocket','rgb_r'):
        raise ValueError('dataset must be cat / rocket / rgb_r')
    input_words=read_hex(DATA/f'{dataset}_meas.mem', N_MEAS,32)
    suffix = 'final' if outer==40 else 'iter1'
    golden=read_hex(DATA/f'{dataset}_expected_{suffix}.mem',N_PIXELS,16)
    return input_words,golden

def chunks(words):
    if len(words)!=N_MEAS:raise ValueError('Expected exactly 4096 measurements')
    for idx in range(LOAD_CHUNKS):
        sl=words[idx*WORDS_PER_CHUNK:(idx+1)*WORDS_PER_CHUNK]
        if len(sl)!=(1 if idx==65 else 63):
            raise AssertionError(f'Incorrect chunk {idx} size {len(sl)}')
        payload=bytes([idx])+struct.pack('<'+'I'*len(sl),*sl)
        if len(payload)>256:raise AssertionError('Packet > 256 bytes')
        yield idx,payload,sl

def decode_state(payload:bytes):
    if len(payload)!=12:raise ValueError(f'State reply {len(payload)} instead of 12')
    flags,outer,loaded,cycles,crc_errors,_=struct.unpack('<BBHIHH',payload)
    done=bool(flags&4)
    return {'ready':bool(flags&1),'busy':bool(flags&2),'done':done,
            'range_error':bool(flags&8),'protocol_error':bool(flags&16),
            'outer_index':outer,
            'completed_outer_iterations':outer+1 if done else None,
            'loaded':loaded,'compute_cycles':cycles,'uart_crc_errors':crc_errors}

def request(ser,typ,seq,body,replytype,timeout:float=5.0):
    packet=make_packet(typ,seq,body)
    if ser.write(packet)!=len(packet):raise IOError('Short UART write')
    ser.flush()
    answer=read_packet(ser,timeout=timeout)
    rtyp,rseq,payload=unpack_packet(answer)
    if rseq!=seq:raise RuntimeError(f'SEQ mismatch sent {seq:04x} received {rseq:04x}')
    if rtyp==ERROR:
        if len(payload)!=2:raise RuntimeError('Malformed FPGA ERROR response')
        raise RuntimeError(f'FPGA rejected command type=0x{payload[0]:02x}, reason={payload[1]}')
    if rtyp!=replytype:raise RuntimeError(f'Response type mismatch expected {replytype:02x} got {rtyp:02x}')
    return payload

def software_self_test():
    link_self_test()
    for name in ('cat','rocket','rgb_r'):
        words,golden=load_vectors(name)
        reconstructed=[]
        for idx,payload,chunk in chunks(words):
            typ,seq,data=unpack_packet(make_packet(LOAD,idx,payload))
            assert (typ,seq,data)==(LOAD,idx,payload)
            reconstructed.extend(struct.unpack('<'+'I'*len(chunk), data[1:]))
        assert reconstructed==words and len(golden)==16384
        assert len(list(chunks(words)))==66
        print(f'PASS: {name} 4096 measurements packed in 66 CRC packets, 16384-pixel golden validated')
    status=struct.pack('<BBHIHH',5,39,4096,958_691_021,0,0)
    parsed=decode_state(status)
    assert parsed['done'] and parsed['completed_outer_iterations']==40
    assert parsed['loaded']==4096 and parsed['compute_cycles']==958_691_021
    assert len(CAPS_PREFIX)==11
    print('PASS: status is 12 bytes, capability magic SP7F, 40 outer rounds is last index=39')
    print('ALL TESTS PASSED: Stage-7F PC-side framing and vectors (NO FPGA contacted)')

def write_results(out:Path, dataset:str, raw:bytes, state:dict, elapsed:dict):
    out.mkdir(parents=True,exist_ok=True)
    pix=list(struct.unpack('<16384H',raw))
    (out/f'{dataset}_fpga_q11_le.bin').write_bytes(raw)
    (out/f'{dataset}_fpga_q11_s16.mem').write_text(''.join(f'{v:04x}\n' for v in pix),encoding='ascii')
    u8=bytes(min(255,max(0,(v*255+1024)//SCALE)) for v in pix)
    (out/f'{dataset}_fpga128.pgm').write_bytes(b'P5\n128 128\n255\n'+u8)
    try:
        from PIL import Image
        Image.frombytes('L',(128,128),u8).save(out/f'{dataset}_fpga128.png')
    except ImportError:pass
    report={
       'stage':'7F','validation':'real FPGA output compared against Stage-7A Q11 goldens',
       'dataset':dataset,'pixel_size':[128,128], 'measurement_count':4096,
       'pixel_count':16384,'outer_iterations':40,'tv_inner_steps':35,
       'FPGA_clock_hz':CLK_HZ,'final_state':state,
       'compute_time_50mhz_s':state['compute_cycles']/CLK_HZ,
       'timing':elapsed,'output_sha256':hashlib.sha256(raw).hexdigest(),
       'timestamp_local':datetime.now().isoformat(timespec='seconds'),
       'physical_optical_measurements':False,
       'note':'PC-generated Hadamard measurements supplied to independent PL TV-FISTA RTL'}
    return report

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--self-test',action='store_true',help='Offline protocol tests, no board')
    ap.add_argument('--port',default=None,help='COM13, etc')
    ap.add_argument('--baud',type=int,default=1000000)
    ap.add_argument('--dataset',choices=['cat','rocket','rgb_r'],default='cat')
    ap.add_argument('--timeout',type=float,default=90,help='Overall compute wait deadline in seconds')
    ap.add_argument('--out',type=Path,default=None)
    args=ap.parse_args()
    if args.self_test:
        software_self_test()
        return 0
    if not args.port:ap.error('Real FPGA mode REQUIRES --port COM13')
    if args.baud!=1000000:ap.error('Stage-7F board firmware is fixed at 1000000 baud')
    try:import serial
    except ImportError as e:raise SystemExit('Missing pyserial: python -m pip install pyserial') from e
    words,golden=load_vectors(args.dataset)
    started=time.monotonic()
    timings={}
    seq=0x7000
    def q(ser,typ,payload,rtyp,timeout=5):
        nonlocal seq
        reply=request(ser,typ,seq,payload,rtyp,timeout=timeout)
        seq=(seq+1)&0xffff
        return reply
    with serial.Serial(args.port,args.baud,bytesize=8,parity='N',stopbits=1,
                       timeout=.05,write_timeout=5) as ser:
        time.sleep(.2);ser.reset_input_buffer()
        ver=q(ser,CAPS,b'',CAPS_RESP)
        if len(ver)!=12 or ver[:11]!=CAPS_PREFIX or ver[11]!=40:
            raise RuntimeError(f'Wrong bitstream or invalid Stage7F firmware capability: {ver.hex()}')
        print('PASS: SP7F v1 128x128 capability and 40-outer-iteration firmware confirmed')
        rate,=struct.unpack('<I',q(ser,STATUS,b'',STATUS_RESP))
        if rate!=args.baud:raise RuntimeError(f'UART baud mismatch: {rate}')
        if q(ser,RESET,b'',RESET_ACK)!=b'\x00':raise RuntimeError('RESET not acknowledged')
        t_load=time.monotonic()
        for idx,payload,sl in chunks(words):
            ack=q(ser,LOAD,payload,LOAD_ACK)
            if len(ack)!=4:raise RuntimeError(f'LOAD {idx} ACK bad length')
            ack_idx,loaded,ecode=struct.unpack('<BHB',ack)
            expected=min((idx+1)*63,N_MEAS)
            if (ack_idx,loaded,ecode)!=(idx,expected,0):
                raise RuntimeError(f'LOAD ACK idx {idx}: received {ack_idx,loaded,ecode}, expected {(idx,expected,0)}')
            if idx in (0,16,32,48,64,65):print(f'LOAD: {loaded}/{N_MEAS} words acknowledged')
        timings['upload_s']=time.monotonic()-t_load
        state=decode_state(q(ser,GET_STATE,b'',STATE))
        if not state['ready'] or state['loaded']!=4096 or state['range_error'] or state['protocol_error']:
            raise RuntimeError(f'Core not ready after upload: {state}')
        if q(ser,START,b'',START_ACK)!=b'\x00':raise RuntimeError('START ACK invalid')
        t_comp=time.monotonic()
        last_print=-1
        while True:
            state=decode_state(q(ser,GET_STATE,b'',STATE))
            if state['range_error'] or state['protocol_error']:
                raise RuntimeError(f'FPGA reported numerical or protocol error: {state}')
            if state['done']:break
            if time.monotonic()-t_comp>args.timeout:
                raise TimeoutError(f'FPGA did not finish before timeout: {state}')
            it=state['outer_index']
            if it!=last_print and it%5==0:
                print(f'FPGA computing, zero-based outer index {it}, cycles={state["compute_cycles"]:,}')
                last_print=it
            time.sleep(.2)
        timings['compute_wall_s']=time.monotonic()-t_comp
        if state['completed_outer_iterations']!=40:raise RuntimeError(f'Incomplete FPGA FISTA: {state}')
        print(f'PASS: FPGA 40 rounds done, {state["compute_cycles"]:,} cycles')
        readstart=time.monotonic()
        raw=bytearray()
        for idx in range(READ_CHUNKS):
            data=q(ser,READ,bytes([idx]),READ_RESP)
            if len(data)!=256:raise RuntimeError(f'READ {idx} length {len(data)} !=256')
            raw.extend(data)
        timings['download_s']=time.monotonic()-readstart
    timings['wall_total_s']=time.monotonic()-started
    if len(raw)!=N_PIXELS*2:raise RuntimeError('Incorrect readback length')
    pixels=struct.unpack('<16384H',raw)
    bad=[i for i,(p,g) in enumerate(zip(pixels,golden)) if p!=g]
    if bad:
        i=bad[0]
        raise RuntimeError(f'FPGA results NOT bit exact: first bad pixel {i}, fpga={pixels[i]}, golden={golden[i]}, total mismatch={len(bad)}')
    dest=args.out or (PROJECT/'results'/(args.dataset+'_'+datetime.now().strftime('%Y%m%d_%H%M%S')))
    report=write_results(dest,args.dataset,bytes(raw),state,timings)
    report['match_count']=N_PIXELS;report['mismatch_count']=0;report['all_pass']=True
    (dest/'board_report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    hashes=[hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.name for p in sorted(dest.glob('*')) if p.is_file()]
    (dest/'SHA256SUMS.txt').write_text('\n'.join(hashes)+'\n',encoding='utf-8')
    print(f'ALL TESTS PASSED: Stage-7F real AX7020 128x128 16384/16384 exact, {state["compute_cycles"]:,} cycles')
    print('Evidence:',dest)
    return 0

if __name__=='__main__':raise SystemExit(main())
