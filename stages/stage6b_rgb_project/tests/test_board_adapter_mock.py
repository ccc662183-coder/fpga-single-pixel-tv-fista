#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Transport API integration test with an explicitly fake Stage-5D and serial.

NOT a real-board test. Test outputs live in TemporaryDirectory and are removed.
"""
from __future__ import annotations
import json
from pathlib import Path
import sys
import tempfile
import types

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from rgb_board import run_board

DEMO = ROOT.parents[1] / 'results' / 'stage6b' / 'synthetic_golden'


def write_stub_stage5d(root:Path):
    scripts=root/'scripts';scripts.mkdir(parents=True)
    (scripts/'__init__.py').write_text('')
    (scripts/'stage5b_reconstruct.py').write_text('# Test stub, no UART protocol\n')
    (scripts/'image_pipeline.py').write_text('''class Dataset:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
''')
    (scripts/'board_session.py').write_text('''from .image_pipeline import Dataset
class UserCancelled(Exception):pass
calls=[]
def run_board_session(ser,dataset,baud,compute_timeout,progress,cancelled):
    if cancelled and cancelled():raise UserCancelled()
    assert ser.port == 'COM_TEST'
    assert baud == 1000000
    assert len(dataset.words)==1024 and len(dataset.golden)==4096
    calls.append(dataset.provenance['rgb_channel'])
    progress('MOCK controlled readback (not actual UART)',100)
    if getattr(ser,'break_channel',None) == dataset.provenance['rgb_channel']:
        return dict(pixels=dataset.golden,report={'all_pass':False,'golden_matched_pixels':4095,'completed_outer_iterations':40,'compute_cycles':100,'core_time_50mhz_s':.000002})
    return dict(pixels=dataset.golden,report={'all_pass':True,'golden_matched_pixels':4096,'completed_outer_iterations':40,'compute_cycles':100,'core_time_50mhz_s':.000002})
''')


def run():
    print('BEGIN: MOCK Stage-5D UART API adapter test, no AX7020 physical device')
    fake_serial=types.ModuleType('serial')
    class TestSerial:
        break_channel=None
        def __init__(self,port,baud,**kwargs): self.port=port;self.baud=baud
        def __enter__(self):return self
        def __exit__(self,*args):return False
    fake_serial.Serial=TestSerial
    old=sys.modules.get('serial')
    sys.modules['serial']=fake_serial
    try:
        with tempfile.TemporaryDirectory(prefix='rgb_mock_only_') as d:
            p=Path(d)
            stage5d=p/'mock_original_stage5d'
            write_stub_stage5d(stage5d)
            results=run_board(DEMO,p/'mock_pass',port='COM_TEST',stage5d=stage5d,progress=lambda msg:None)
            assert results['total_pixel_matches']==12288
            assert results['all_channels_bit_exact']
            assert (p/'mock_pass'/'fpga_rgb.png').exists()
            assert (p/'mock_pass'/'SHA256SUMS.txt').exists()
            print('PASS: MOCK 3 sequential channels, R/G/B, each 4096 golden pixel compare, export generated')
            TestSerial.break_channel='G'
            try:
                run_board(DEMO,p/'mock_fail',port='COM_TEST',stage5d=stage5d,progress=lambda msg:None)
            except RuntimeError as exc:
                assert 'G' in str(exc)
            else:raise AssertionError('G-channel mismatch not rejected')
            assert not (p/'mock_fail'/'board_summary.json').exists()
            print('PASS: MOCK G channel mismatch prevents 3-channel hardware success report')
    finally:
        if old is None:del sys.modules['serial']
        else:sys.modules['serial']=old
    print('ALL TESTS PASSED: Stage-6B transport API mock regression (NOT PHYSICAL FPGA)')

if __name__=='__main__':run()
