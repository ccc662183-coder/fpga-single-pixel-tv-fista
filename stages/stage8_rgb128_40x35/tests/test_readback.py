"""In-memory checks of the acceptance logic. No serial access, no board files."""
from copy import deepcopy
from pathlib import Path
import sys
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'host'),str(ROOT/'scripts'),str(ROOT/'experiments')]
from test_host import Bytes
from run_rgb import Protocol
from dataset import source,acquire
from readback import status,check_outputs,series
from unittest.mock import patch
from tempfile import TemporaryDirectory

def reject(run,what):
    try:run()
    except (RuntimeError,ValueError) as e:
        assert what in str(e),(what,str(e))
        return
    raise AssertionError('accepted invalid '+what)

def main():
    y=acquire(source('synthetic'))
    fixture=Bytes(y)
    out,t=Protocol(fixture).run(y,'quality')
    assert 'source' not in t and fixture.port=='TEST_FIXTURE'
    state=status(t)
    assert state['ticks']==4570395
    check_outputs(y,out)
    bad=out.copy()
    bad[127,127,2]^=1
    reject(lambda:check_outputs(y,bad),'mismatch 1')
    bad[127,127,2]=2049
    reject(lambda:check_outputs(y,bad),'output range')
    for field,msg in [('mode','identification'),('ticks','timing'),('mask','status'),
                      ('crc_errors','error counters'),('link_faults','error counters')]:
        corrupted=deepcopy(t)
        corrupted['state'][field]+=1
        reject(lambda:status(corrupted),msg)
    for field,msg in [('read_replies','transaction'),('load_packets','upload'),('rgb_starts','transaction'),
                      ('legacy_50mhz_ticks','timer'),('fpga_s','timer')]:
        corrupted=deepcopy(t);corrupted[field]+=1
        reject(lambda:status(corrupted),msg)
    with TemporaryDirectory() as name:
        # Empty folders only. No artificial UART report or result is written.
        d=Path(name)
        for i in [1,3]:(d/f'{i:03d}_quality').mkdir()
        reject(lambda:series(d,3),'missing')
        (d/'002_quality').mkdir()
        reject(lambda:series(d,4),'trial count')
        with patch('readback.verify',side_effect=[('in','out',.5),('in','other',.5),('in','out',.5)]):
            reject(lambda:series(d,3),'different')
    print('PASS offline readback rules, corrupt output, CRC/status/timing/count and repeat mismatch. NO FPGA.')
if __name__=='__main__':main()
