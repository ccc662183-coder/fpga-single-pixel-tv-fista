#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Real AX7020 UART controller for four frozen firmware protocols.

No fake hardware in production; exact 1 Mbps UART CRC packet frames.
64x64 gray Stage-5B has no unique CAPS ID, so it needs explicit firmware trust.
"""
from __future__ import annotations
import hashlib
import struct
import time
from typing import Callable
from packet_codec import make_packet,read_packet,unpack_packet
from four_mode_core import MODES

BAUD=1_000_000
HZ=50_000_000
STATUS=0x10;STATUS_RESP=0x11
ERROR=0x7f
CAPS=0x5a;CAPS_RESP=0x5b
RESET=0x48;RESET_ACK=0x49
LOAD=0x40;LOAD_ACK=0x41
START=0x42;START_ACK=0x43
GET_STATE=0x44;STATE=0x45
READ=0x46;READ_RESP=0x47
CLEAR=0x58;CLEAR_ACK=0x59
LOAD_RGB=0x50;LOAD_RGB_ACK=0x51
START_RGB=0x52;START_RGB_ACK=0x53
GET_RGB=0x54;GET_RGB_RESP=0x55
READ_RGB=0x56;READ_RGB_RESP=0x57
CAPS_RGB64=b'RGBB\x01\x03\x00\x04\x00\x10'
CAPS_RGB128=b'RGB8\x01\x03\x00\x10\x00\x40'
CAPS_GRAY128=b'SP7F'+bytes((1,128,128))+struct.pack('<HH',4096,16384)+bytes((40,))


class ProtocolError(RuntimeError):pass


class Link:
    def __init__(self,ser):self.ser=ser;self.seq=0x4300
    def query(self,typ:int,data:bytes,expected:int,timeout:float=8.0)->bytes:
        seq=self.seq;self.seq=(seq+1)&0xffff
        data_out=make_packet(typ,seq,data)
        sent=self.ser.write(data_out)
        if sent!=len(data_out):raise IOError(f'UART write incomplete {sent}/{len(data_out)}')
        self.ser.flush()
        packet=read_packet(self.ser,timeout=timeout)
        rtype,rseq,body=unpack_packet(packet)
        if rseq!=seq:raise ProtocolError(f'UART sequence error: got {rseq:04x}, expected {seq:04x}')
        if rtype==ERROR:raise ProtocolError(f'FPGA rejected command 0x{typ:02x}: {body.hex()}')
        if rtype!=expected:raise ProtocolError(f'UART command response type error: got {rtype:02x}, expected {expected:02x}')
        return body


def decode_gray_state(p:bytes):
    if len(p)!=12:raise ProtocolError(f'GRAY_STATE size {len(p)} !=12')
    flags,outer,loaded,cycles,crc_errors,_=struct.unpack('<BBHIHH',p)
    return {'ready':bool(flags&1),'busy':bool(flags&2),'done':bool(flags&4),
            'range_error':bool(flags&8),'protocol_error':bool(flags&16),
            'outer_index':outer,'loaded':loaded,'core_cycles':cycles,'crc_errors':crc_errors}


def decode_rgb_state(p:bytes):
    if len(p)!=22:raise ProtocolError(f'RGB_STATE size {len(p)} !=22')
    flags,ch,loaded,mask,outer,total,r,g,b=struct.unpack('<BBHBBIIII',p)
    return {'ready':bool(flags&1),'busy':bool(flags&2),'done':bool(flags&4),
            'failed':bool(flags&8),'data_ready':bool(flags&16),'active_channel':ch,
            'loaded':loaded,'completed_mask':mask,'outer_index':outer,
            'core_cycles':total,'channel_cycles':{'R':r,'G':g,'B':b}}


def identify(ser,mode:str,*,stage5b_trusted:bool=False)->str:
    """Check identity before LOAD. Stage-5B lacks CAPS; requires explicit trust."""
    if mode not in MODES:raise ValueError(mode)
    s=Link(ser)
    if mode!='gray64':
        actual=s.query(CAPS,b'',CAPS_RESP)
        expected={'gray128':CAPS_GRAY128,'rgb64':CAPS_RGB64,'rgb128':CAPS_RGB128}[mode]
        if actual!=expected:
            raise ProtocolError(f'FPGA 固件不匹配：{mode} 需要 {expected.hex(" ")}, 收到 {actual.hex(" ")}')
    elif not stage5b_trusted:
        raise ProtocolError('Stage-5B 不提供唯一 CAPS 识别；请先由 GUI 下载灰度 64 的 .bit，或明确确认已手动下载。')
    rate=s.query(STATUS,b'',STATUS_RESP)
    if len(rate)!=4 or struct.unpack('<I',rate)[0]!=BAUD:
        raise ProtocolError('FPGA UART 状态响应错误（预期 1,000,000 bps）')
    return MODES[mode]['firmware']


def run_session(ser,prepared, *,timeout_s:float=300,
                stage5b_trusted:bool=False, progress:Callable[[str,int],None]|None=None,
                mock_for_test:bool=False):
    port=str(getattr(ser,'port','')).upper()
    if port.startswith('MOCK') and not mock_for_test:
        raise RuntimeError('拒绝以模拟串口生成真实 FPGA 板级记录；仅离线测试可设置 mock_for_test=True')
    mode=prepared.mode
    d=MODES[mode];side=d['side'];m=d['measurements'];pixels=side*side
    is_rgb=d['channels']==3
    def say(msg,pct):
        if progress:progress(msg,max(0,min(100,int(pct))))
    t0=time.monotonic()
    if hasattr(ser,'reset_input_buffer'):ser.reset_input_buffer()
    say('核验 FPGA 固件与 UART 参数',3)
    actual_firmware=identify(ser,mode,stage5b_trusted=stage5b_trusted)
    say(f'固件确认：{actual_firmware}',5)
    link=Link(ser)
    if not is_rgb:
        result=_gray_session(link,prepared,m,pixels,timeout_s,say)
    else:
        result=_rgb_session(link,prepared,m,pixels,timeout_s,say)
    raw=b''.join(struct.pack('<'+'H'*len(result['channels'][c]),*result['channels'][c]) for c in result['channels'])
    rec={'mode':mode,'mode_name':d['name'],'firmware':actual_firmware,
         'origin':('MOCK-ONLY OFFLINE UART PROTOCOL TEST; NO FPGA' if mock_for_test
                   else 'AX7020 real UART PL TV-FISTA, not PC golden simulation'),
         'side':side,'channels':d['channels'],'measurement_count_total':m*d['channels'],
         'output_pixel_count_total':pixels*d['channels'],'outer_iterations_per_channel':40,
         'tv_prox_inner_iterations':35,'uart_bps':BAUD,'clock_hz':HZ,
         'compute_cycles':result['cycles'], 'core_s':result['cycles']/HZ,
         'wall_s':time.monotonic()-t0,'status':result['state'],
         'sha256_fpga_q11':hashlib.sha256(raw).hexdigest(),
         'fpga_performs_tv_fista':not mock_for_test,'pc_performs_direct_backprojection':True,
         'real_optical_measurements_verified':False}
    say('FPGA 结果全部回读完成',100)
    return {'channels':result['channels'],'report':rec}


def _gray_session(link,prepared,m,pixels,timeout_s,say):
    if link.query(RESET,b'',RESET_ACK)!=b'\x00':raise ProtocolError('FPGA RESET ACK 错误')
    values=prepared.measurements['Y']
    for idx in range((m+62)//63):
        part=values[idx*63:(idx+1)*63]
        data=bytes((idx,))+struct.pack('<'+'I'*len(part),*part)
        ack=link.query(LOAD,data,LOAD_ACK)
        if len(ack)!=4:raise ProtocolError(f'GRAY LOAD[{idx}] wrong ACK length')
        packet_idx,loaded,err=struct.unpack('<BHB',ack)
        want=min((idx+1)*63,m)
        if (packet_idx,loaded,err)!=(idx,want,0):raise ProtocolError(f'GRAY LOAD[{idx}] invalid ACK {packet_idx,loaded,err}')
        if idx%8==0 or idx==(m+62)//63-1:say(f'装载灰度测量值 {loaded}/{m}',6+int(19*want/m))
    state=decode_gray_state(link.query(GET_STATE,b'',STATE))
    if not state['ready'] or state['loaded']!=m or state['range_error'] or state['protocol_error']:
        raise ProtocolError(f'GRAY data not ready: {state}')
    if link.query(START,b'',START_ACK)!=b'\x00':raise ProtocolError('GRAY START ACK 错误')
    say('FPGA TV-FISTA 已启动（40×35）',27)
    start=time.monotonic();prev=-1
    while True:
        state=decode_gray_state(link.query(GET_STATE,b'',STATE))
        if state['range_error'] or state['protocol_error'] or state['crc_errors']:
            raise ProtocolError(f'FPGA gray error: {state}')
        if state['done']:break
        if time.monotonic()-start>timeout_s:raise TimeoutError(f'FPGA gray timed out: {state}')
        if state['outer_index']!=prev and (state['outer_index']%5==0):
            prev=state['outer_index'];say(f'灰度外迭代 {prev+1}/40',27+int(54*(prev+1)/40))
        time.sleep(.15)
    if state['outer_index']!=39:raise ProtocolError(f'FPGA gray ended with incorrect iteration {state}')
    say('FPGA 已完成灰度计算，正在回读',82)
    raw=bytearray()
    for idx in range(pixels//128):
        blob=link.query(READ,bytes((idx,)),READ_RESP)
        if len(blob)!=256:raise ProtocolError(f'GRAY READ[{idx}] size {len(blob)} !=256')
        raw.extend(blob)
        if idx%16==0:say(f'回读灰度像素 {(idx+1)*128}/{pixels}',82+int(17*(idx+1)*128/pixels))
    values=list(struct.unpack('<'+'H'*pixels,raw))
    if any(v>2048 for v in values):raise ProtocolError('GRAY result outside valid clipped Q11 [0,2048]')
    return {'channels':{'Y':values},'cycles':state['core_cycles'],'state':state}


def _rgb_session(link,prepared,m,pixels,timeout_s,say):
    if link.query(CLEAR,b'',CLEAR_ACK)!=b'\x00':raise ProtocolError('RGB CLEAR ACK 错误')
    nblocks=(m+62)//63
    for ci,c in enumerate('RGB'):
        words=prepared.measurements[c]
        for idx in range(nblocks):
            part=words[idx*63:(idx+1)*63]
            blob=bytes((ci,idx))+struct.pack('<'+'I'*len(part),*part)
            ack=link.query(LOAD_RGB,blob,LOAD_RGB_ACK)
            if len(ack)!=4 or struct.unpack('<BBH',ack)!=(ci,idx,min((idx+1)*63,m)):
                raise ProtocolError(f'RGB {c} LOAD[{idx}] ACK mismatch: {ack.hex()}')
        say(f'{c}：{m}/{m} 测量值已加载（{nblocks} 包）',6+int(19*(ci+1)/3))
    state=decode_rgb_state(link.query(GET_RGB,b'',GET_RGB_RESP))
    if not state['ready'] or not state['data_ready'] or state['loaded']!=m*3:
        raise ProtocolError(f'RGB all channels not ready: {state}')
    if link.query(START_RGB,b'',START_RGB_ACK)!=b'\x00':raise ProtocolError('RGB START ACK 错误')
    say('只发送一次 START，FPGA 自主调度 R → G → B',27)
    start=time.monotonic();mask_last=-1
    while True:
        state=decode_rgb_state(link.query(GET_RGB,b'',GET_RGB_RESP))
        if state['failed']:raise ProtocolError(f'FPGA RGB error: {state}')
        mask=state['completed_mask']
        if mask!=mask_last:
            mask_last=mask
            say(f'通道完成掩码 {mask:03b}，活动通道 {state["active_channel"]}',27+int(52*mask.bit_count()/3))
        if state['done']:break
        if time.monotonic()-start>timeout_s:raise TimeoutError(f'FPGA RGB timed out: {state}')
        time.sleep(.2)
    if state['completed_mask']!=7 or not state['data_ready'] or state['core_cycles']!=sum(state['channel_cycles'].values()):
        raise ProtocolError(f'FPGA RGB incomplete/cycle mismatch: {state}')
    say('FPGA 三通道计算完毕，正在回读',83)
    output={}
    for ci,c in enumerate('RGB'):
        blob=bytearray()
        for idx in range(pixels//128):
            data=link.query(READ_RGB,bytes((ci,idx)),READ_RGB_RESP)
            if len(data)!=256:raise ProtocolError(f'RGB {c} READ[{idx}] size {len(data)} !=256')
            blob.extend(data)
        values=list(struct.unpack('<'+'H'*pixels,blob))
        if any(x>2048 for x in values):raise ProtocolError(f'RGB {c} result outside clipped Q11 [0,2048]')
        output[c]=values
        say(f'{c} 通道 {pixels}/{pixels} 像素已回读',83+int(16*(ci+1)/3))
    return {'channels':output,'cycles':state['core_cycles'],'state':state}
