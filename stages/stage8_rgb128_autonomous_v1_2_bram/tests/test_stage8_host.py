"""Offline Stage8 Python/protocol regression, NOT an FPGA RTL/board test."""
from pathlib import Path
import hashlib,struct,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from stage5a_link_test import make_packet, unpack_packet
from rgb128_autonomous_run import (
    CHS,MEAS,PIXELS,read_mem,frozen_rgb,packets,run_session,decode_status,
    CAPS,CAPS_RESP,CAPS_BYTES,CLEAR,CLEAR_ACK,LOAD_RGB,LOAD_RGB_ACK,
    START_RGB,START_RGB_ACK,GET_RGB,GET_RGB_RESP,READ_RGB,READ_RGB_RESP,STATUS,STATUS_RESP)

class MockBoard:
    """Synthetic response engine: a protocol test, no FISTA execution."""
    port='MOCK_ONLY'
    def __init__(self,golden,badcap=False,wrong_pixel=False):
        self.golden=golden
        self.pending=bytearray();self.received={c:[] for c in CHS}
        self.loaded_packets={c:0 for c in CHS}
        self.read_packets={c:0 for c in CHS}
        self.clear_calls=0;self.start_calls=0;self.badcap=badcap;self.wrong_pixel=wrong_pixel
    def reset_input_buffer(self):self.pending.clear()
    def flush(self):pass
    def write(self,frame):
        typ,seq,payload=unpack_packet(frame)
        if typ==STATUS:reply=STATUS_RESP;body=struct.pack('<I',1_000_000)
        elif typ==CAPS:reply=CAPS_RESP;body=(b'SP7F' if self.badcap else CAPS_BYTES)
        elif typ==CLEAR:
            self.clear_calls+=1
            self.received={c:[] for c in CHS};self.loaded_packets={c:0 for c in CHS}
            reply=CLEAR_ACK;body=b'\x00'
        elif typ==LOAD_RGB:
            ch,idx=payload[:2]
            assert 0<=ch<=2
            c=CHS[ch]
            assert idx==self.loaded_packets[c],(c,idx,self.loaded_packets[c])
            assert len(payload)==(6 if idx==65 else 254)
            values=list(struct.unpack('<'+'I'*((len(payload)-2)//4),payload[2:]))
            self.received[c].extend(values);self.loaded_packets[c]+=1
            reply=LOAD_RGB_ACK;body=struct.pack('<BBH',ch,idx,len(self.received[c]))
        elif typ==START_RGB:
            assert all(len(self.received[c])==4096 for c in CHS)
            self.start_calls+=1
            reply=START_RGB_ACK;body=b'\x00'
        elif typ==GET_RGB:
            loaded=sum(len(self.received[c]) for c in CHS)
            done=self.start_calls>0
            flags=4|16 if done else 1|16
            reply=GET_RGB_RESP
            body=struct.pack('<BBHBBIIII',flags,2 if done else 0,loaded,7 if done else 0,39 if done else 0,
                             958691021*3 if done else 0,*([958691021]*3 if done else [0,0,0]))
        elif typ==READ_RGB:
            ch,idx=payload;assert self.start_calls==1
            c=CHS[ch];assert self.read_packets[c]==idx
            self.read_packets[c]+=1
            pixels=self.golden[c][idx*128:(idx+1)*128].copy()
            if self.wrong_pixel and c=='R' and idx==0:pixels[0]^=1
            reply=READ_RGB_RESP;body=struct.pack('<128H',*pixels)
        else:raise AssertionError(f'Unexpected command {typ:#x}')
        self.pending.extend(make_packet(reply,seq,body))
        return len(frame)
    def read(self,n):
        result=bytes(self.pending[:n]);del self.pending[:n];return result


def main():
    inputs,outputs=frozen_rgb()
    assert [len(inputs[c]) for c in CHS]==[4096]*3
    assert [len(outputs[c]) for c in CHS]==[16384]*3
    assert sum(1 for _ in packets(inputs))==198
    for c in CHS:
        parts=[part for name,idx,part,count in packets(inputs) if name==c]
        got=b''.join(x[2:] for x in parts)
        assert list(struct.unpack('<4096I',got))==inputs[c]
    print('PASS: 3x4096 measured words in 198 packets, strictly RGB channel-major')
    mock=MockBoard(outputs)
    result=run_session(mock,inputs,outputs,mock_for_test=True,progress=lambda *_:None)
    assert mock.start_calls==1 and mock.clear_calls==1
    assert all(mock.loaded_packets[c]==66 for c in CHS)
    assert all(mock.read_packets[c]==128 for c in CHS)
    assert all(mock.received[c]==inputs[c] for c in CHS)
    assert result['report']['matched_components']==49152
    assert result['report']['core_cycles_total']==958691021*3
    assert result['report']['source'].startswith('MOCK-ONLY')
    print('PASS: MOCK one CLEAR + 198 LOAD + one START + 384 READ; 49152 golden output bytes reproduced')
    try:run_session(MockBoard(outputs,badcap=True),inputs,outputs,mock_for_test=True,progress=lambda *_:None)
    except RuntimeError as e:
        assert 'Wrong FPGA firmware' in str(e)
    else:raise AssertionError('Firmware capability rejection did not trigger')
    print('PASS: MOCK wrong SP7F/RGBB firmware rejected before LOAD')
    try:run_session(MockBoard(outputs,wrong_pixel=True),inputs,outputs,mock_for_test=True,progress=lambda *_:None)
    except RuntimeError as e:
        assert 'pixel mismatch' in str(e)
    else:raise AssertionError('Corrupted pixel not detected')
    print('PASS: MOCK one-pixel corruption triggers hard failure')
    print('ALL TESTS PASSED: Stage-8 HOST/OFFLINE protocol, NOT RTL/AX7020 evidence')

if __name__=='__main__':main()
