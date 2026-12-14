#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OFFLINE regression tests only; never claimed as FPGA board evidence."""
from __future__ import annotations
from pathlib import Path
import sys
import tempfile
import struct
import unittest
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from four_mode_core import (MODES,prepare_image,from_image_array,backproject,read_external,
                            make_prepared,write_measurement_files,q11_to_u8)
from fpga_board import (run_session, identify, CAPS_GRAY128,CAPS_RGB64,CAPS_RGB128,
                        STATUS, STATUS_RESP, CAPS,CAPS_RESP, RESET,RESET_ACK,LOAD,LOAD_ACK,
                        CLEAR,CLEAR_ACK,LOAD_RGB,LOAD_RGB_ACK, START,START_ACK,
                        START_RGB, START_RGB_ACK,GET_STATE,STATE,GET_RGB,GET_RGB_RESP,
                        READ,READ_RESP,READ_RGB,READ_RGB_RESP, ProtocolError)
from packet_codec import make_packet,unpack_packet

FIX=Path(__file__).resolve().parent


class MockBoard:
    """In-memory frame-level mock; does NOT execute TV-FISTA or model FPGA cycle behavior."""
    def __init__(self,mode):
        self.mode=mode;self.cfg=MODES[mode];self.incoming=bytearray();self.requests=[]
        self.port='MOCK-ONLY'
        self.loaded=0;self.started=False;self.start_count=0
    def reset_input_buffer(self):self.incoming.clear()
    def flush(self):pass
    def write(self,data):
        typ,seq,payload=unpack_packet(data)
        self.requests.append((typ,payload));m=self.cfg['measurements']
        if typ==STATUS:r_typ=STATUS_RESP;body=struct.pack('<I',1_000_000)
        elif typ==CAPS:
            r_typ=CAPS_RESP;body={'gray128':CAPS_GRAY128,'rgb64':CAPS_RGB64,'rgb128':CAPS_RGB128}.get(self.mode,b'')
        elif typ==RESET:r_typ=RESET_ACK;body=b'\x00';self.loaded=0;self.started=False
        elif typ==CLEAR:r_typ=CLEAR_ACK;body=b'\x00';self.loaded=0;self.started=False
        elif typ==LOAD:
            idx=payload[0];count=(len(payload)-1)//4
            self.loaded+=count;r_typ=LOAD_ACK;body=struct.pack('<BHB',idx,self.loaded,0)
        elif typ==LOAD_RGB:
            ch,idx=payload[:2];count=(len(payload)-2)//4
            self.loaded+=count;r_typ=LOAD_RGB_ACK;body=struct.pack('<BBH',ch,idx,min((idx+1)*63,m))
        elif typ==START:r_typ=START_ACK;body=b'\x00';self.started=True;self.start_count+=1
        elif typ==START_RGB:r_typ=START_RGB_ACK;body=b'\x00';self.started=True;self.start_count+=1
        elif typ==GET_STATE:
            r_typ=STATE;body=struct.pack('<BBHIHH',5 if self.started else 1,39 if self.started else 0,
                                          self.loaded,123456,0,0)
        elif typ==GET_RGB:
            r_typ=GET_RGB_RESP;body=struct.pack('<BBHBBIIII',0x15 if self.started else 0x11,
                            2 if self.started else 0,self.loaded,7 if self.started else 0,
                            39 if self.started else 0,3000 if self.started else 0,
                            1000 if self.started else 0,1000 if self.started else 0,1000 if self.started else 0)
        elif typ==READ:
            r_typ=READ_RESP;body=struct.pack('<128H',*([1024]*128))
        elif typ==READ_RGB:
            r_typ=READ_RGB_RESP;body=struct.pack('<128H',*([512+payload[0]*100]*128))
        else:raise AssertionError(f'Unexpected command {typ:02x}')
        self.incoming.extend(make_packet(r_typ,seq,body))
        return len(data)
    def read(self,n):
        if not self.incoming:return b''
        chunk=bytes(self.incoming[:n]);del self.incoming[:n]
        return chunk


class FourModeTests(unittest.TestCase):
    def test_frozen_gray64_operator(self):
        img=prepare_image(FIX/'fixture_gray64.png','gray64')
        expected=[int(s,16) for s in (FIX/'gray64_expected.mem').read_text().split()]
        self.assertEqual(from_image_array(img,'gray64')['Y'],expected)

    def test_frozen_gray128_operator(self):
        img=prepare_image(FIX/'fixture_gray128.png','gray128')
        expected=[int(s,16) for s in (FIX/'gray128_expected.mem').read_text().split()]
        self.assertEqual(from_image_array(img,'gray128')['Y'],expected)

    def test_frozen_rgb128_operator_all_3(self):
        img=prepare_image(FIX/'fixture_rgb128.png','rgb128')
        got=from_image_array(img,'rgb128')
        for c in 'RGB':
            expected=[int(s,16) for s in (FIX/f'rgb128_{c}_expected.mem').read_text().split()]
            self.assertEqual(got[c],expected,f'{c} channel')

    def test_rgb64_independent_planes(self):
        img=prepare_image(FIX/'fixture_rgb128.png','rgb64')
        rgb=from_image_array(img,'rgb64')
        self.assertEqual(tuple(rgb),('R','G','B'))
        for i,c in enumerate('RGB'):
            self.assertEqual(rgb[c],from_image_array(img[:,:,i],'gray64')['Y'])

    def test_external_roundtrip_all_modes(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            for mode in MODES:
                source=FIX/('fixture_rgb128.png' if 'rgb' in mode else ('fixture_gray128.png' if '128' in mode else 'fixture_gray64.png'))
                prep=make_prepared(source,mode,'image')
                dest=root/mode
                write_measurement_files(dest,prep)
                self.assertEqual(read_external(dest,mode),prep.measurements)
                self.assertEqual(read_external(dest/'measurements_decimal.csv',mode),prep.measurements)
                self.assertEqual(backproject(prep.measurements,mode).shape,prep.direct.shape)

    def test_session_export_outputs(self):
        from four_mode_gui import save_evidence
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for mode in ('gray64','rgb128'):
                path=FIX/('fixture_gray64.png' if mode=='gray64' else 'fixture_rgb128.png')
                prepared=make_prepared(path,mode,'image')
                result=run_session(MockBoard(mode),prepared,stage5b_trusted=True,mock_for_test=True)
                dest=root/mode
                files=save_evidence(dest,prepared,result,'')
                with Image.open(files['image']) as im:
                    self.assertEqual(im.size,(MODES[mode]['side'],MODES[mode]['side']))
                    self.assertEqual(im.mode,'L' if 'gray' in mode else 'RGB')
                self.assertTrue((dest/'board_report.json').is_file())
                self.assertTrue((dest/'direct_backprojection.png').is_file())
                self.assertTrue((dest/'SHA256SUMS.txt').is_file())
                import json
                report=json.loads((dest/'board_report.json').read_text())
                self.assertFalse(report['golden_reference_used'])
                self.assertFalse(report['fpga_performs_tv_fista'])
                self.assertIn('MOCK-ONLY',report['origin'])
                # This test uses a fake UART device, and MUST NOT be interpreted
                # as actual board execution; it's just export-format coverage.

    def test_bad_measurements_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            file=Path(temp)/'bad.mem';file.write_text('0\n' * 17)
            with self.assertRaises(ValueError):read_external(file,'gray64')
            file.write_text('0\n'*1024)
            with self.assertRaises(ValueError):read_external(file,'rgb64')

    def test_gray64_identity_requires_explicit_trust(self):
        with self.assertRaises(ProtocolError):identify(MockBoard('gray64'),'gray64')
        self.assertEqual(identify(MockBoard('gray64'),'gray64',stage5b_trusted=True),'Stage-5B')

    def test_mock_cannot_claim_physical_board(self):
        prep=make_prepared(FIX/'fixture_gray64.png','gray64','image')
        with self.assertRaises(RuntimeError):
            run_session(MockBoard('gray64'),prep,stage5b_trusted=True)

    def test_caps_mismatch_refused(self):
        with self.assertRaises(ProtocolError):identify(MockBoard('rgb64'),'rgb128')
        with self.assertRaises(ProtocolError):identify(MockBoard('rgb128'),'gray128')

    def test_protocol_four_modes_offline(self):
        for mode,d in MODES.items():
            with self.subTest(mode=mode):
                pic=FIX/('fixture_rgb128.png' if 'rgb' in mode else ('fixture_gray128.png' if '128' in mode else 'fixture_gray64.png'))
                prep=make_prepared(pic,mode,'image')
                board=MockBoard(mode)
                result=run_session(board,prep,stage5b_trusted=True,timeout_s=1,mock_for_test=True)
                keys=('Y',) if d['channels']==1 else ('R','G','B')
                self.assertEqual(tuple(result['channels']),keys)
                self.assertEqual(board.start_count,1)
                for c in keys:self.assertEqual(len(result['channels'][c]),d['side']**2)
                self.assertEqual(sum(1 for t,p in board.requests if t in (LOAD,LOAD_RGB)),
                                 ((d['measurements']+62)//63)*d['channels'])
                self.assertEqual(sum(1 for t,p in board.requests if t in (READ,READ_RGB)),
                                 (d['side']**2//128)*d['channels'])
                self.assertEqual(result['report']['output_pixel_count_total'],d['side']**2*d['channels'])


if __name__=='__main__':unittest.main(verbosity=2)
