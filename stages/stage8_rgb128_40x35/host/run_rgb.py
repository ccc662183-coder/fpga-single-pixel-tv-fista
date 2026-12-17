"""AX7020 RGB128 S8V6 host. FPGA executes the entire reconstruction after one START.
No TV or inverse transform is used by the upload/readout path. --verify-image
explicitly runs a separate offline oracle after the board result is captured.
"""
from __future__ import annotations
import argparse, json, struct, sys, time, binascii
from lossless import measurement_packets,decode_row
from pathlib import Path
from datetime import datetime
import numpy as np
from PIL import Image
from stage5a_link_test import make_packet, read_packet
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'experiments'))
from dataset import acquire, source, readmemh, metrics, frozen, digest
PROFILES=json.loads((ROOT/'experiments/selection.json').read_text())['profiles']
CAPS=b'RGB8\x01\x03\x00\x10\x00\x40'
def check(condition,message):
    if not condition:raise RuntimeError(message)
def native(data):
    check(len(data)==40 and data[:4]==b'S8V6','Expected an S8V6 streaming firmware response')
    fields=struct.unpack('<4B7I4B',data[4:])
    return dict(zip(('mode','lanes','flags','error','hz','baud','ticks','red','green','blue',
                     'crc_errors','channel','mask','index','link_faults'),fields))
def enc20(v):
    a=np.asarray(v,dtype=np.int64).ravel()
    if a.size%2 or a.size>100 or np.any(abs(a)>262144):raise ValueError('S20 upload bounds')
    packed=(a[0::2]&0xfffff)|((a[1::2]&0xfffff)<<20)
    return packed.astype('<u8').view('u1').reshape(-1,8)[:,:5].copy().tobytes()
def dec12(data):
    if len(data)!=192:raise ValueError('expected 192 packed bytes')
    a=np.frombuffer(data,np.uint8).astype(np.uint16).reshape(64,3)
    result=np.empty(128,np.uint16)
    result[::2]=a[:,0]+((a[:,1]&15)<<8)
    result[1::2]=(a[:,1]>>4)+(a[:,2]<<4)
    check(np.max(result)<=2048,'invalid Q11 component')
    return result
def upload_packets(packed,compact):
    step=100 if compact else 63
    if packed.shape!=(3,4096) or np.any(np.abs(packed.astype(np.int64))>262144):
        raise ValueError('need 3 x 4096 measurements within [-262144,262144]')
    for ch,words in enumerate(packed):
        for j in range(0,4096,step):
            part=words[j:j+step]
            block=enc20(part) if compact else part.astype('<i4').tobytes()
            yield ch,j//step,j+len(part),bytes((ch,j//step))+block
class Protocol:
    def __init__(self,port):
        self.port=port
        self.seq=0xffc0
        self.tx=0;self.rx=0
    def send(self,op,payload=b''):
        frame=make_packet(op,self.seq,payload)
        check(self.port.write(frame)==len(frame),'partial write')
        self.tx+=len(frame)
    def receive(self,op):
        data=read_packet(self.port,timeout=3)
        self.rx+=len(data)
        typ,seq,length=struct.unpack_from('<BHH',data,3)
        check(data[:3]==b'\xa5\x5a\1' and length==len(data)-10 and length<=256,'malformed response')
        check(binascii.crc_hqx(data[2:-2],0xffff)==int.from_bytes(data[-2:],'little'),'CRC mismatch')
        payload=data[8:-2]
        check(seq==self.seq,f'sequence mismatch {seq} vs {self.seq}')
        if typ==0x7f:raise RuntimeError(f'command rejected {payload.hex()}')
        check(typ==op+1,f'wrong reply type {typ:#x} for {op:#x}')
        self.seq=(self.seq+1)&0xffff
        return payload
    def ask(self,op,p=b''):
        self.send(op,p)
        return self.receive(op)
    def identify(self):
        check(self.ask(0x5a)==CAPS,'RGB8 v1 capability mismatch')
        state=native(self.ask(0x5c))
        check(state['hz']==140000000 and state['lanes']==16 and state['mode']==3,'unexpected hardware profile')
        check(struct.unpack('<I',self.ask(0x10))[0]==self.port.baudrate==state['baud'],'baud mismatch')
        return state
    def load(self,packets,op,window):
        # Each load command has an ACK. Outstanding replies are checked in
        # order, including their CRC and count, before a new window is sent.
        for off in range(0,len(packets),window):
            part=packets[off:off+window]
            burst=b''.join(make_packet(op,(self.seq+i)&65535,packet)
                             for i,(_,_,_,packet) in enumerate(part))
            check(self.port.write(burst)==len(burst),'partial write during upload')
            self.tx+=len(burst)
            for ch,no,count,_ in part:
                ack=self.receive(op)
                check(ack==struct.pack('<BBH',ch,no,count),f'bad ACK ch={ch} chunk={no}')
    def train(self):
        pattern=bytes(v^0xa5 for v in range(256))
        for test in [pattern,pattern[::-1],b'\0'*256,b'\xff'*256]:
            check(self.ask(0x20,test)==test,'UART echo error')
    def run(self,y,profile,transport='lossless',timeout=12,window=1):
        check(transport in ('lossless','compact','legacy') and 1<=window<=32,'invalid transport')
        check(self.port.baudrate==1000000,'fixed 1 Mbps only')
        compressed=transport=='lossless'
        compact=transport=='compact'
        cfg=PROFILES[profile];code=cfg['code']
        t0=time.perf_counter()
        before=(self.tx,self.rx)
        check(self.ask(0x58)==b'\0','clear failed')
        check(self.ask(0x5e,bytes([code]))==bytes([code]),'profile selection failed')
        start=native(self.ask(0x5c))
        check(start['mode']==code and start['flags']==1 and start['ticks']==0,'profile readback')
        check(not start['link_faults'] and not start['crc_errors'],'UART/CRC error latched, check the connection and reset the board')
        packets=list(measurement_packets(y) if compressed else upload_packets(y,compact))
        load_start=time.perf_counter()
        load_before=self.tx,self.rx
        self.load(packets,0x66 if compressed else 0x60 if compact else 0x50,window if compressed else 1)
        load_bytes=self.tx-load_before[0]+self.rx-load_before[1]
        state=struct.unpack('<BBHBBIIII',self.ask(0x54))
        check(state[0]==17 and state[2]==12288,'incomplete upload')
        run_start=time.perf_counter()
        check(self.ask(0x52)==b'\0','START failed')
        while True:
            s=native(self.ask(0x5c))
            check(not (s['flags']&8),f"engine error {s['error']} (1 range, 2 protocol, 3 watchdog)")
            if s['flags']&4:break
            if time.perf_counter()-run_start>timeout: raise TimeoutError('FPGA did not finish')
            time.sleep(.002)
        check(s['mode']==code and s['flags']==20 and s['index']==cfg['outer']-1 and
              s['mask']==7 and s['channel']==2 and s['error']==0,'inconsistent final state')
        check(0<s['ticks']==s['red']+s['green']+s['blue'] and s['red']==s['green']==s['blue'],'cycle sum')
        expected=expected_ticks(s['lanes'],profile)
        check(s['ticks']==expected,f'cycle regression {s["ticks"]} vs {expected}')
        legacy=struct.unpack('<BBHBBIIII',self.ask(0x54))
        check(legacy[0]==20 and legacy[3]==7 and sum(legacy[6:])==legacy[5] and
              legacy[5]==s['ticks']*50000000//s['hz'],'legacy timer mismatch')
        read_start=time.perf_counter()
        samples=np.empty((3,16384),dtype=np.uint16)
        read_before=self.tx,self.rx
        if compressed:self.send(0x68)
        elif compact:self.send(0x62,b'\0\0')
        for ch in range(3):
            above=[0]*128
            for chunk in range(128):
                tag=bytes([ch,chunk])
                if compressed:
                    payload=self.receive(0x68)
                    check(payload[:2]==tag,f'coded stream tag error {ch}:{chunk}')
                    above=decode_row(payload[2:],above)
                    arr=above
                elif compact:
                    payload=self.receive(0x62)
                    check(payload[:2]==tag,f'stream tag error {ch}:{chunk}')
                    arr=dec12(payload[2:])
                else:
                    payload=self.ask(0x56,tag)
                    check(len(payload)==256,'read length')
                    arr=np.frombuffer(payload,dtype='<u2')
                    check(np.max(arr)<=2048,'invalid output')
                samples[ch,chunk*128:chunk*128+128]=arr
        end=time.perf_counter()
        read_bytes=self.tx-read_before[0]+self.rx-read_before[1]
        diag=native(self.ask(0x5c))
        check(diag==s and diag['crc_errors']==start['crc_errors'] and
              diag['link_faults']==start['link_faults'],'diagnostics changed during session')
        report=dict(profile=profile,parameters=cfg,transport=transport,load_packets=len(packets),
            window=window if compressed else 1,load_bytes=load_bytes,read_bytes=read_bytes,
            read_replies=384,rgb_starts=1,state=diag,legacy_50mhz_ticks=legacy[5],
            load_s=run_start-load_start,start_to_observed_done_s=read_start-run_start,
            fpga_s=s['ticks']/s['hz'],read_s=end-read_start,session_s=end-t0,
            tx_including_diagnostics=self.tx-before[0],rx_including_diagnostics=self.rx-before[1],
            measured_input_sha256=digest(y.astype('<i4')),
            output_sha256={ch:digest(samples[i].astype('<u2')) for i,ch in enumerate('RGB')})
        return samples.reshape(3,128,128).transpose(1,2,0).copy(),report
def expected_ticks(lanes,profile):
    c=PROFILES[profile];n=16384//lanes
    lg=lanes.bit_length()-1
    latency=n-1+lg+3*(14-lg)
    return 3*(17+latency+n+c['outer']*(2*latency+c['inner']*n+27)+
              1+c['debias']*(2*latency+12))
def save(folder,rgb,y,recon,report,expected=None):
    folder.mkdir(exist_ok=False,parents=True)
    (folder/'measurements_s32_q11_le.bin').write_bytes(y.astype('<i4').tobytes())
    for i,ch in enumerate('RGB'):
        (folder/(ch+'_fpga_q11_le.bin')).write_bytes(recon[:,:,i].astype('<u2').tobytes())
    Image.fromarray(rgb).save(folder/'source.png')
    Image.fromarray(frozen.rgba_to_rgb(recon)).save(folder/'fpga.png')
    report['metrics']=metrics(rgb,recon)
    if not np.isfinite(report['metrics']['psnr_db']):
        report['metrics']['psnr_db']=None
        report['metrics']['zero_mse']=True
    report['golden_checked']=expected is not None
    if expected is not None:
        mismatch=np.flatnonzero((recon!=expected).transpose(2,0,1))
        report['matched']=49152-len(mismatch)
        report['first_mismatch_ch_major']=int(mismatch[0]) if len(mismatch) else None
    (folder/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf8')
    if expected is not None:check(report['matched']==49152,f'golden mismatch, see {folder}')
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--port',required=True,help='AX7020 UART COM port')
    p.add_argument('--profile',choices=['quality'],default='quality',help='40 x 35 TV-FISTA, fixed release preset')
    p.add_argument('--transport',choices=['lossless','compact','legacy'],default='lossless')
    p.add_argument('--window',type=int,choices=range(1,33),default=1,metavar='1..32')
    p.add_argument('--probe',action='store_true')
    p.add_argument('--image',type=Path)
    p.add_argument('--verify-image',action='store_true')
    p.add_argument('--repeat',type=int,default=1)
    p.add_argument('--out',type=Path,default=ROOT/'board_runs')
    args=p.parse_args()
    if args.repeat<1:p.error('--repeat must be positive')
    import serial
    if not args.port.upper().startswith('COM') and not args.port.startswith('/dev/'):
        p.error('Provide an actual serial device path')
    img=frozen.image_u8(args.image,128,True) if args.image else source('synthetic')
    y=acquire(img)
    profiles=[args.profile]
    root=args.out/datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    with serial.Serial(args.port,1000000,timeout=.10,write_timeout=2) as ser:
        time.sleep(.10)
        ser.reset_input_buffer()
        dev=Protocol(ser);s=dev.identify()
        print(s)
        check(not s['flags']&2,'FPGA is busy, do not interrupt it')
        check(s['lanes']==16 and s['hz']==140000000,'Expected the 16-lane 140 MHz delivery bitstream')
        if s['baud']!=1000000 or s['link_faults'] or s['crc_errors']:
            raise RuntimeError('Unexpected link state. Check cable and reset the board.')
        dev.train()
        print('PASS link identification and 4 echo frames')
        if args.probe:return
        for r in range(args.repeat):
            for name in profiles:
                recon,report=dev.run(y,name,args.transport,window=args.window)
                report.update(source='REAL UART',simulated_measurements=True,
                              physical_optics=False,port=ser.port,trial=r+1)
                folder=root/f'{r+1:03d}_{name}'
                expected=None
                if not args.image:
                    expected=readmemh(ROOT/'data'/(name+'.mem'),16).reshape(3,128,128).transpose(1,2,0)
                elif args.verify_image:
                    from oracle import reference
                    from evaluate import selected
                    expected=reference(y,selected()[name])
                save(folder,img,y,recon,report,expected)
                print(name,report['state']['ticks'],'ticks',report['fpga_s'],'s',
                      report.get('matched','no independent golden'),folder,flush=True)

if __name__=='__main__':main()
