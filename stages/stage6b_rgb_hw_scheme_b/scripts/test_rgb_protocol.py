#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pure host protocol tests. Synthetic packet peer, NOT FPGA proof."""
import struct
from stage5a_link_test import make_packet,unpack_packet
import rgb_hw_run as drv


class MockRgbFirmware:
    port='MOCK-UNIT-TEST-NOT-REAL-FPGA'
    def __init__(self,words,gold):
        self.words=words;self.gold=gold
        self.pending=bytearray()
        self.loaded=[[],[],[]]
        self.packet_index=[0,0,0]
        self.started=False
        self.nstatus=0
        self.load_events=0
        self.read_events=0
        self.clear_events=0
        self.capabilities=b'RGBB\x01\x03\x00\x04\x00\x10'
        self.cycles=[166000000,175000000,189000000]
    def reset_input_buffer(self):self.pending.clear()
    def flush(self):pass
    def write(self,msg):
        typ,seq,body=unpack_packet(msg)
        if typ==drv.STATUS:
            rtyp=drv.STATUS_RESP;reply=struct.pack('<I',1000000)
        elif typ==drv.CAPS:
            rtyp=drv.CAPS_RESP;reply=self.capabilities
        elif typ==drv.CLEAR:
            self.loaded=[[],[],[]];self.packet_index=[0]*3
            self.clear_events+=1;self.started=False
            rtyp=drv.CLEAR_ACK;reply=b'\x00'
        elif typ==drv.LOAD_RGB:
            c,chunk=body[:2]
            assert c in (0,1,2) and chunk==self.packet_index[c]
            assert (c==0 or len(self.loaded[c-1])==1024)
            n=(len(body)-2)//4
            arr=list(struct.unpack('<'+'I'*n,body[2:]))
            self.loaded[c].extend(arr)
            assert self.loaded[c]==self.words[c][:len(self.loaded[c])]
            self.packet_index[c]+=1
            self.load_events+=1
            rtyp=drv.LOAD_RGB_ACK;reply=struct.pack('<BBH',c,chunk,len(self.loaded[c]))
        elif typ==drv.GET_RGB:
            self.nstatus+=1
            assert self.nstatus < 300
            if not self.started:
                flags=0b10001;mask=0;channel=0;total=0;cyc=[0,0,0]
            else:
                if self.nstatus < 5:
                    flags=0b10010;mask=0;channel=0;total=10;cyc=[0,0,0]
                elif self.nstatus<7:
                    flags=0b10010;mask=1;channel=1;total=100;cyc=[self.cycles[0],0,0]
                elif self.nstatus<9:
                    flags=0b10010;mask=3;channel=2;total=200;cyc=[self.cycles[0],self.cycles[1],0]
                else:
                    flags=0b10100;mask=7;channel=2;cyc=self.cycles[:];total=sum(cyc)
            rtyp=drv.GET_RGB_RESP
            reply=struct.pack('<BBHBBIIII',flags,channel,3072 if self.started else sum(len(w) for w in self.loaded),mask,39,total,*cyc)
        elif typ==drv.START_RGB:
            assert [len(a) for a in self.loaded]==[1024]*3
            self.started=True
            rtyp=drv.START_RGB_ACK;reply=b'\x00'
        elif typ==drv.READ_RGB:
            assert self.started
            ch,chunk=body
            reply=struct.pack('<128H',*self.gold[ch][chunk*128:(chunk+1)*128])
            rtyp=drv.READ_RGB_RESP
            self.read_events+=1
        else:raise AssertionError(f'Unknown command {typ:02x}')
        self.pending+=make_packet(rtyp,seq,reply)
        return len(msg)
    def read(self,n):
        ans=bytes(self.pending[:n]);del self.pending[:n]
        return ans


def self_test():
    words=[[((i+ch*777) - 1100)&0xffffffff for i in range(1024)] for ch in range(3)]
    gold=[[(i+ch*89)&0x7ff for i in range(4096)] for ch in range(3)]
    chunks=list(drv.iter_packets(words))
    assert len(chunks)==51
    assert [(x[0],x[1]) for x in chunks]==[(c,i) for c in range(3) for i in range(17)]
    assert [len(x[2]) for x in chunks]==[254]*16+[66]+[254]*16+[66]+[254]*16+[66]
    print('PASS: 51 RGB channel-order payloads, lengths 254/66 and 3072 32-bit words')
    state=drv.unpack_status(struct.pack('<BBHBBIIII',0x14,2,3072,7,39,520664347,180000000,181000000,159664347))
    assert state['done'] and state['completed_mask']==7 and state['loaded']==3072
    print('PASS: state flags/complete channels/total cycles wire decoding')
    peer=MockRgbFirmware(words,gold)
    res,pixels=drv.operate(peer,words,gold,progress=lambda x:None,mock_for_test=True)
    assert res['all_pass'] and res['matched_pixels']==12288
    assert pixels==gold and peer.clear_events==1 and peer.load_events==51 and peer.read_events==96
    assert res['total_cycles']==sum(peer.cycles)
    print('PASS: MOCK ONLY 51 packet loads, one FPGA RGB START, 96 result reads, 12288/12288 exact')
    peer2=MockRgbFirmware(words,gold)
    peer2.capabilities=b'UNKN\x01\x03\x00\x04\x00\x10'
    try:drv.operate(peer2,words,gold,progress=lambda x:None,mock_for_test=True)
    except RuntimeError as e:assert 'Wrong firmware' in str(e)
    else:raise AssertionError('Missing version detection')
    print('PASS: wrong/old firmware rejected before any compute')
    peer3=MockRgbFirmware(words,gold)
    bad=[a[:] for a in gold];bad[1][52]^=1
    try:drv.operate(peer3,words,bad,progress=lambda x:None,mock_for_test=True)
    except RuntimeError as e:assert 'mismatch' in str(e)
    else:raise AssertionError('Single pixel corruption not detected')
    print('PASS: independent golden mismatch detected and no success evidence')
    print('ALL TESTS PASSED: Scheme-B host protocol offline mock, NOT real AX7020')
    return 0

if __name__=='__main__':self_test()
