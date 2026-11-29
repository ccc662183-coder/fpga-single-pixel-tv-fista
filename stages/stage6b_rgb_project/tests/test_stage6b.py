#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline regression. It does NOT simulate a real FPGA or pass an AX7020 test."""
from __future__ import annotations
import sys
import tempfile
import json
from pathlib import Path
import numpy as np
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from rgb_core import ROOT as ROOT_REAL, run_rgb, read_signed_hex, validate_reference, RGBRangeError, psnr_rgb
from rgb_board import load_golden_rgb, assemble_rgb_result, import_stage5d_modules, locate_stage5d
from rgb_core import golden_ref


def run():
    assert ROOT==ROOT_REAL
    mask,idx=validate_reference()
    assert len(idx)==1024 and mask.shape==(64,64)
    print('PASS: frozen Stage-0.2 exact low-sequency Hadamard mask, 1024 indices')

    # Validate the model against all four original Stage-0.2 frozen vectors.
    vectors = ROOT.parent / 'stage0_2_fixedpoint_package/stage0_2_fixedpoint/vectors'
    for name in ('cat64','moon','rocket','text'):
        src=golden_ref.load_u8(golden_ref.DATA/f'{name}.png')
        res=golden_ref.fista_q11(src,mask)
        orig=vectors/name
        for key,file,bits in (
            ('reconstruction_q11','tv_fista_reconstruction_q11_s16.hex',16),
            ('direct_q11','direct_reconstruction_q11_s16.hex',16),
        ):
            frozen=read_signed_hex(orig/file,bits).reshape(64,64)
            assert np.array_equal(frozen,res[key]), (name,key)
        measured=read_signed_hex(orig/'measurements_q11_s32.hex',32)
        assert np.array_equal(measured,res['measurements_q11_full'].reshape(-1)[idx]),name
        print(f'PASS: original grayscale {name}: measurements 1024/1024 and golden output 4096/4096')

    with tempfile.TemporaryDirectory(prefix='stage6b_offline_') as td:
        tmp=Path(td)
        synthetic=ROOT/'examples'/'synthetic_rgb64.png'
        summary=run_rgb(synthetic,tmp/'golden')
        gold=tmp/'golden'
        assert summary['status']=='PC_GOLDEN_VERIFIED_NO_BOARD_EXECUTION'
        base,metadata,orig,words,expected=load_golden_rgb(gold)
        assert all(len(a)==1024 for a in words)
        assert all(len(a)==4096 for a in expected)
        assert metadata['board_validation'].startswith('NOT RUN')
        for c in 'RGB':
            d=gold/'data'/f'{c.lower()}_measurements_q11_s32.mem'
            assert len(d.read_text(encoding='ascii').splitlines())==1024
            assert len((gold/'data'/f'{c.lower()}_expected_final_q11_s16.mem').read_text(encoding='ascii').splitlines())==4096
        assembled={c:expected[i] for i,c in enumerate('RGB')}
        arr,psnr,ssim=assemble_rgb_result(orig,assembled)
        assert np.isclose(psnr,summary['rgb_psnr_db'],rtol=0,atol=1e-10)
        assert np.isclose(ssim,summary['rgb_ssim'],rtol=0,atol=1e-10)
        assert arr.shape==(64,64,3)
        assert (gold/'SHA256SUMS.txt').is_file()
        print(f'PASS: RGB software golden 3x1024 measurements -> 3x4096 pixels, joint PSNR={psnr:.4f}, SSIM={ssim:.5f}')

        bad=dict(assembled)
        del bad['G']
        try:assemble_rgb_result(orig,bad)
        except ValueError:pass
        else:raise AssertionError('Incomplete RGB data silently accepted')
        print('PASS: missing FPGA channel is rejected before any RGB result is assembled')
        # Explicitly try an unverified port/Stage-5D root: should fail, not emit hardware proof.
        assert locate_stage5d() == ROOT.parent/'stage5d_single_pixel_gui'
        try:import_stage5d_modules(tmp/'nonexistent_stage5d')
        except FileNotFoundError:pass
        else:raise AssertionError('Missing Stage-5D was silently accepted')
        print('PASS: no Stage-5D original UART code -> no actual hardware run claimed')
    print('ALL TESTS PASSED: Stage-6B offline RGB model regression (PC ONLY, NO REAL BOARD)')

if __name__=='__main__':run()
