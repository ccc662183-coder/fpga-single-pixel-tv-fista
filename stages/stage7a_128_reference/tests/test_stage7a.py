#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline Stage-7A tests. NO RTL, NO FPGA claim."""
from pathlib import Path
import sys,hashlib
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import stage7a_fixedpoint as a


def check() -> None:
    c128=a.Config(128)
    assert c128.npix==16384 and c128.nmeas==4096 and c128.log2norm==7
    c64=a.Config(64)
    assert c64.npix==4096 and c64.nmeas==1024 and c64.log2norm==6
    mask=a.low_mask(c128)
    assert mask.shape==(128,128) and int(mask.sum())==4096
    assert mask[0,0]
    print('PASS: 128 mask shape=128x128, 4096 selected, DC included, shift=7')
    # An independently checkable FWHT identity for a matrix of signed inputs.
    rng=np.random.default_rng(20261201)
    sample=rng.integers(-200,201,size=(128,128),dtype=np.int64)
    forward=a.fwht_2d(sample,c128,'Property forward')
    inverse=a.fwht_2d(forward,c128,'Property inverse')
    assert np.array_equal(inverse,16384*sample)
    print('PASS: H_16384 * H_16384 = 16384 I on signed integer samples')
    # Values in the old mask & full frozen model must not change.
    frozen_mask=a.frozen.mask_low_sequency()
    assert np.array_equal(a.low_mask(c64),frozen_mask)
    for name in ('cat64','moon','rocket','text'):
        im=a.image_u8(ROOT/'data/input'/f'{name}.png',64)
        out=a.int_reference(im,c64,False)['reconstruction']
        expected=a.frozen.parse_signed_hex(ROOT.parent/'stage0_2_fixedpoint_package/stage0_2_fixedpoint/vectors'/name/'tv_fista_reconstruction_q11_s16.hex',16).reshape(64,64)
        assert np.array_equal(out,expected),name
        print('PASS: frozen 64 gray',name,'4096/4096 exact')
    frozen_rgb=a.image_u8(ROOT/'data/input/synthetic_rgb64.png',64,rgb=True)
    for i,ch in enumerate('rgb'):
        rec=a.int_reference(frozen_rgb[:,:,i],c64,False)['reconstruction']
        exp=a.frozen.parse_signed_hex(ROOT.parents[1]/'results/stage6b/synthetic_golden/data'/f'{ch}_expected_final_q11_s16.mem',16).reshape(64,64)
        assert np.array_equal(rec,exp),f'RGB {ch}'
    print('PASS: frozen Stage-6B RGB R/G/B 12288/12288 bit-exact')
    # Constant 128x128 image should reconstruct losslessly, providing a
    # simple known analytical solution independent of any original golden files.
    constant=np.full((128,128),128,dtype=np.uint8)
    res=a.int_reference(constant,c128,False)
    q=(128*2048+127)//255
    assert np.all(res['reconstruction']==q)
    assert res['measurements'].shape==(4096,)
    print('PASS: 128 constant-image 40x35 reconstruction exact (known analytical case)')
    for name in ('cat64','moon','rocket','text'):
        p=ROOT/'results'/f'{name}_128_gray'
        if not p.is_dir():continue
        expected=a.frozen.parse_signed_hex(p/'gray_expected_final_s16_q11.mem',16)
        assert len(expected)==16384
        im=a.image_u8(ROOT/'data/input'/f'{name}.png',128)
        pred=a.int_reference(im,c128,False)
        assert np.array_equal(pred['reconstruction'].reshape(-1),expected)
        assert np.array_equal(pred['measurements'],a.frozen.parse_signed_hex(p/'gray_measurements_s32_q11.mem',32))
        assert len((p/'measurement_indices_4096.txt').read_text().split())==4096
        print('PASS: 128 gray',name,'16384/16384 self-consistent golden')
    rgbpath=ROOT/'results/synthetic_rgb128'
    if rgbpath.is_dir():
        im=a.image_u8(ROOT/'data/input/synthetic_rgb64.png',128,rgb=True)
        for i,ch in enumerate('RGB'):
            rec=a.int_reference(im[:,:,i],c128,False)['reconstruction']
            expected=a.frozen.parse_signed_hex(rgbpath/f'{ch}_expected_final_s16_q11.mem',16).reshape(128,128)
            assert np.array_equal(rec,expected)
        print('PASS: 128 RGB R/G/B 49152/49152 software self-consistency')
    print('ALL TESTS PASSED: Stage-7A PC golden model only (no 128 FPGA/RTL verification)')

if __name__=='__main__':check()
