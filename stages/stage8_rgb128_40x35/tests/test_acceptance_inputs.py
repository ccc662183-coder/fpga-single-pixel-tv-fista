"""Offline check of GUI inputs, decoded Q11, and all nine acceptance cases.

The byte fixture replays RTL captures or hashes verified NumPy output.
No serial/JTAG access. No board record. No host timings from this test
are device measurements. No file in board_runs is created.
"""
from pathlib import Path
import argparse,sys,hashlib,tempfile
import numpy as np
from PIL import Image
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/d) for d in ('host','experiments','scripts')]
from board_check import compare_capture,records
from rgb_core import make_prepared,signed32
from oracle import reference
from evaluate import selected
from run_rgb import Protocol,save
from readback import inspect_capture,verify
from test_host import Bytes
from test_readback import reject

class Offline(Bytes):
    def process(self,op,seq,d):
        super().process(op,seq,d)
        if op==0x52:
            assert self.name=='quality'
            # Override the built-in demo vector only in the offline fixture.
            self.mem=self.frame.copy()
            self.start_count+=1

def main(capture):
    if not __debug__:raise RuntimeError('requires assertions')
    examples=records()
    fixture=Offline(examples[0][2])
    fixture.start_count=0
    dev=Protocol(fixture)
    dev.identify()
    dev.train()
    preset=selected()['quality']
    with tempfile.TemporaryDirectory(prefix='offline_s8_accept_') as temp:
        scratch=Path(temp)
        for trial,(name,rgb,y,expected) in enumerate(examples,1):
            png=scratch/f'input_{trial}.png'
            Image.fromarray(rgb).save(png)
            prepared=make_prepared(png,'rgb128','image')
            words=np.stack([signed32(prepared.measurements[c]) for c in 'RGB'])
            assert np.array_equal(words,y)
            if capture:
                buf=(capture/(name+'_quality.bin')).read_bytes()
                kind='RTL replay'
            else:
                buf=reference(y,preset).transpose(2,0,1).astype('<u2').tobytes()
                kind='NumPy replay'
            assert hashlib.sha256(buf).hexdigest()==expected['rtl_chw_u16le_sha256']
            fixture.y=y
            fixture.frame=np.frombuffer(buf,dtype='<u2').reshape(3,128,128)
            got,tx=dev.run(y,'quality','lossless',window=1)
            assert 'source' not in tx and fixture.start_count==trial and not fixture.queue
            tx.update(source='OFFLINE FILE FORMAT TEST',sample=name,trial=trial)
            compare_capture(name,got,tx,expected)
            d=scratch/f'offline_{trial}'
            save(d,rgb,y,got,tx)
            reject(lambda:verify(d),'only actual UART records')
            inspect_capture(d,tx,False)
            assert all(abs(tx['metrics'][k]-float(expected[k]))<1e-8 for k in ('psnr_db','ssim'))
            print('PASS offline',kind,trial,name,'GUI measurements, file format, 49152 values',flush=True)
    assert fixture.start_count==9 and fixture.wrap
    print('PASS offline rehearsal, 9 frames, 442368 decoded components. NOT A HARDWARE TEST.')
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--capture',type=Path,help='optional raw output directory of scripts/capture.sh')
    main(p.parse_args().capture)
