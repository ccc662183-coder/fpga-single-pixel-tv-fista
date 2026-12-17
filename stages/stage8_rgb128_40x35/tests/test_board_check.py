"""Offline unit tests of measurement loading, aggregation and rejection.
Reads archived hashes or Q11 outputs. Does not use serial, write real UART
metadata or create any board result.
"""
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from copy import deepcopy
import sys
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/f) for f in ('scripts','host','experiments')]
from board_check import aggregate,records,compare_capture,select_port
from test_host import Bytes
from run_rgb import Protocol

def reject(call,what):
    try:call()
    except (ValueError,RuntimeError) as e:
        assert what in str(e),(what,str(e))
    else:raise AssertionError('accepted '+what)
def main():
    # Deliberately use unitless placeholder durations for the pure aggregation
    # function. No timings from the fixture are ever reported as measurements.
    stimuli=records()
    assert len(stimuli)==9
    name,frame,y,expected=stimuli[0]
    obs,detail=Protocol(Bytes(y)).run(y,'quality')
    assert 'source' not in detail
    assert compare_capture(name,obs,detail,expected)==expected['rtl_chw_u16le_sha256']
    obs[-1,-1,-1]^=1
    reject(lambda:compare_capture(name,obs,detail,expected),'differs from RTL')
    obs[-1,-1,-1]^=1
    corrupted=deepcopy(detail)
    corrupted['output_sha256']['B']=''
    reject(lambda:compare_capture(name,obs,corrupted,expected),'channel hash mismatch')
    rows=[dict(image=n,split=r['split'],ticks=int(r['cycles']),clock_hz=140000000,matched=int(r['matched']),
               session_s=float(i+1),output_sha256=r['rtl_chw_u16le_sha256'],
               psnr_db=float(r['psnr_db']),ssim=float(r['ssim'])) for i,(n,_,_,r) in enumerate(stimuli)]
    summary=aggregate(rows)
    assert summary['components']==442368 and summary['test_images']==6 and summary['test_session_s']['median']==6.5
    import json
    expected=json.loads((ROOT/'reports/performance.json').read_text(encoding='utf8'))
    assert abs(summary['test_psnr_db']-expected['test_psnr_db'])<1e-9 and abs(summary['test_ssim']-expected['test_ssim'])<1e-9
    reject(lambda:aggregate(rows[:-1]),'missing')
    reject(lambda:aggregate(rows[::-1]),'reordered')
    for key,bad,msg in [('ticks',0,'cycles'),('session_s',-1,'session'),('output_sha256','wrong','readings differ')]:
        mod=deepcopy(rows);mod[1][key]=bad
        reject(lambda:aggregate(mod),msg)
    with patch('serial.tools.list_ports.comports',return_value=[
            SimpleNamespace(device='COM88',description='Bluetooth',hwid='BTHENUM',manufacturer='fixture')]):
        reject(lambda:select_port('COM89'),'not found')
        reject(lambda:select_port('COM88'),'Bluetooth')
    print('PASS offline board acceptance rules, 3 + 6 split, mismatch and Bluetooth rejection. NO FPGA.')
if __name__=='__main__':main()
