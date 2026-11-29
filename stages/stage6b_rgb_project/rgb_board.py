#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage-6B3: Run three REAL, sequential, 40-iteration TV-FISTA transactions.

All wire framing, CRC, memory loading, polling and reading are imported from the
user's already-verified Stage-5D scripts/board_session.py. No protocol rewrite.

This module NEVER claims a physical result in --prepare-only mode and it refuses
mock data in hardware mode. Real board evidence is written only after three
complete byte-exact transactions with the supplied fixed-point golden vectors.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
from pathlib import Path
import sys
import time
import types
from typing import Callable

import numpy as np
from PIL import Image, ImageDraw

from rgb_core import (
    CHANNELS, SIDE, ONE, MEASUREMENTS, ROOT, q11_to_rgb,
    read_signed_hex, psnr_rgb, color_ssim, _manifest,
)


def locate_stage5d(explicit: str | Path | None = None) -> Path:
    """Locate original 5D without copying or modifying it."""
    possible = []
    if explicit:
        possible.append(Path(explicit).expanduser())
    from_env = os.environ.get('STAGE5D_DIR')
    if from_env:
        possible.append(Path(from_env).expanduser())
    possible += [
        ROOT.parent / 'stage5d_single_pixel_gui',
        ROOT.parent / 'stage5d_single_pixel_gui_v1_0_2',
        ROOT / 'stage5d_single_pixel_gui',
    ]
    for path in possible:
        path = path.resolve()
        if (path / 'scripts' / 'board_session.py').is_file() and (path / 'scripts' / 'stage5b_reconstruct.py').is_file():
            return path
    details = '\n'.join(' - ' + str(x.resolve()) for x in possible)
    raise FileNotFoundError(
        '未找到原 Stage-5D 工程的 scripts/board_session.py。\n'
        '请解压原 stage5d_single_pixel_gui 文件夹，并通过 --stage5d 指定路径。\n'
        f'已检查路径：\n{details}'
    )


def import_stage5d_modules(directory: str | Path):
    """Load Stage-5D modules into their own package namespace to avoid collisions.

    Supports existing Stage-5D v1.0.1/1.0.2 relative imports. The original
    files remain unchanged.
    """
    directory = Path(directory).resolve()
    init = directory / 'scripts' / '__init__.py'
    if not init.exists():
        raise FileNotFoundError(f'Stage-5D 缺少 scripts/__init__.py: {init}')
    pkgname = '_stage5d_rgb_bridge_' + hashlib.sha256(str(directory).encode('utf8')).hexdigest()[:12]
    if pkgname not in sys.modules:
        pkg = types.ModuleType(pkgname)
        pkg.__path__ = [str(directory)]
        pkg.__package__ = pkgname
        sys.modules[pkgname] = pkg
    model = importlib.import_module(f'{pkgname}.scripts.image_pipeline')
    board = importlib.import_module(f'{pkgname}.scripts.board_session')
    return model, board


def load_golden_rgb(directory: str | Path):
    directory = Path(directory).resolve()
    summary_file = directory / 'summary.json'
    if not summary_file.is_file():
        raise FileNotFoundError(f'未找到软件黄金结果 summary.json：{directory}')
    summary = json.loads(summary_file.read_text(encoding='utf-8'))
    if summary.get('status') != 'PC_GOLDEN_VERIFIED_NO_BOARD_EXECUTION':
        raise RuntimeError('无效的软件黄金状态；只接受 Stage-6B2 完整生成的数据')
    settings = summary['settings']
    if (settings['side'], settings['measures_per_channel'],settings['outer_iters'],
        settings['tv_inner_iters'],settings['tv_lambda_q11']) != (64,1024,40,35,20):
        raise RuntimeError('软件黄金配置与冻结 Stage-5D 算法不一致')
    if not (directory / 'original_rgb.png').exists():
        raise FileNotFoundError(directory / 'original_rgb.png')
    original = np.asarray(Image.open(directory / 'original_rgb.png').convert('RGB'))
    if original.shape != (SIDE,SIDE,3):
        raise RuntimeError('原始 RGB 必须为 64x64x3')
    golden = []
    words = []
    for c in CHANNELS:
        prefix = c.lower()
        m = read_signed_hex(directory/'data'/f'{prefix}_measurements_q11_s32.mem',32)
        e = read_signed_hex(directory/'data'/f'{prefix}_expected_final_q11_s16.mem',16)
        if m.shape != (MEASUREMENTS,) or e.shape != (SIDE*SIDE,):
            raise RuntimeError(f'{c} 数据长度错误')
        if np.any((e < 0) | (e > ONE)):
            raise RuntimeError(f'{c} 黄金结果不在 [0,{ONE}] 范围')
        if int(e.sum()) != summary['per_channel'][c]['final_sum_q11']:
            raise RuntimeError(f'{c} 黄金输出总和与 summary 不符')
        words.append([int(v)&0xffffffff for v in m])
        golden.append([int(v)&0xffff for v in e])
    mask_file = directory/'data'/'mask_4096_rowmajor.mem'
    mask = np.array([int(x) for x in mask_file.read_text(encoding='ascii').split()])
    if mask.shape != (4096,) or mask.sum() != 1024:
        raise RuntimeError('软件黄金 1024 点测量掩码不合法')
    return directory, summary, original, words, golden


def assemble_rgb_result(original: np.ndarray, pixels_by_channel: dict[str, list[int]]):
    """Perform independent numerical comparisons; no board assertion here."""
    if set(pixels_by_channel) != set(CHANNELS):
        raise ValueError('必须同时提供 R、G、B 三个通道')
    for name in CHANNELS:
        v = np.asarray(pixels_by_channel[name],dtype=np.int64)
        if v.shape != (4096,) or np.any((v<0)|(v>ONE)):
            raise ValueError(f'{name} 硬件输出缺失或超过 [0,2048]')
    recon=np.stack([np.asarray(pixels_by_channel[name],dtype=np.int64).reshape(64,64) for name in CHANNELS],axis=-1)
    return recon, psnr_rgb(original,recon), color_ssim(original,recon)


def save_board_evidence(output: Path, source: Path, summary: dict,
                        original: np.ndarray, pixels_by_channel: dict[str,list[int]],
                        reports: dict[str,dict],port: str):
    """Write completed real-board results only, after all comparisons succeed."""
    for c in CHANNELS:
        if c not in reports or not reports[c]['all_pass'] or reports[c]['golden_matched_pixels'] != 4096:
            raise RuntimeError(f'{c} 缺少 4096/4096 的真实板级匹配证明，拒绝标记成功')
    rgb,psnr,ssim=assemble_rgb_result(original,pixels_by_channel)
    output.mkdir(parents=True,exist_ok=True)
    Image.fromarray(q11_to_rgb(rgb),'RGB').save(output/'fpga_rgb.png')
    panel = Image.new('RGB',(3*270+16,300),'white')
    draw=ImageDraw.Draw(panel)
    paths=['original_rgb.png','direct_rgb.png','golden_rgb.png']
    imgs=[Image.open(source/filename).convert('RGB') for filename in paths]
    labels=['Original RGB','Direct reconstruction','Software golden']
    # Additional board image saved independently; do not pass off golden as hardware.
    for i,im in enumerate(imgs):
        im=im.resize((256,256),Image.Resampling.NEAREST)
        panel.paste(im,(i*270+8,35));draw.text((i*270+8,10),labels[i],fill='black')
    panel.save(output/'software_comparison.png')
    Image.fromarray(q11_to_rgb(rgb),'RGB').resize((512,512),Image.Resampling.NEAREST).save(output/'fpga_rgb_large.png')
    for c in CHANNELS:
        (output/f'{c.lower()}_fpga_pixels_q11_s16.mem').write_text(''.join(f'{v:04x}\n' for v in pixels_by_channel[c]),encoding='ascii')
    record={
        'stage':'Stage-6B3',
        'status':'THREE_SEQUENTIAL_UART_TRANSACTIONS_GOLDEN_EXACT',
        'evidence_origin':'Real AX7020 UART transactions via original Stage-5D code',
        'source_goldens':str(source),
        'source_summary_sha256':hashlib.sha256((source/'summary.json').read_bytes()).hexdigest(),
        'mode':'RGB three independent measurements; FPGA calculates each grayscale channel',
        'port':port,
        'joint_rgb_psnr_db':psnr,
        'joint_rgb_ssim':ssim,
        'all_channels_bit_exact':True,
        'total_pixel_matches':12288,
        'sum_core_cycles':sum(reports[c]['compute_cycles'] for c in CHANNELS),
        'sum_core_time_50mhz_s':sum(reports[c]['core_time_50mhz_s'] for c in CHANNELS),
        'channels':reports,
        'not_an_optical_acquisition':'Measurements originate from PC images; no physical optical measurement equipment used',
    }
    (output/'board_summary.json').write_text(json.dumps(record,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    _manifest(output)
    return record


def run_board(golden_directory: str | Path,output_directory: str | Path,
              port: str='COM13',baud:int=1000000,stage5d:Path|str|None=None,
              progress:Callable[[str],None]|None=None,
              cancelled:Callable[[],bool]|None=None):
    """One real serial connection, three consecutive compute-core resets and runs.

    No mock transport accepted by this public function. Tests exercise pure
    numerical assembling separately. Only the serial port at --port is used.
    """
    from datetime import datetime
    base,summary,orig,words,golden=load_golden_rgb(golden_directory)
    output=Path(output_directory)
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(f'已存在结果文件，拒绝覆盖：{output}')
    path=locate_stage5d(stage5d)
    model,board=import_stage5d_modules(path)
    import serial
    if not port or port.startswith('MOCK'):
        raise ValueError('必须指定真实 UART COM 端口')
    logger=progress or print
    actual={}; records={}
    logger('开始真实 AX7020 三通道顺序重建；任何通道失败都不会产生完整成功证据')
    try:
        with serial.Serial(port,baud,bytesize=8,parity='N',stopbits=1,timeout=.05,write_timeout=4) as ser:
            time.sleep(.2)
            for i,c in enumerate(CHANNELS,1):
                if cancelled and cancelled():
                    raise board.UserCancelled('用户主动取消')
                logger(f'[{i}/3] {c}：重置计算核心、装载1024个测量值、40轮 FISTA、读回4096个结果')
                ds=model.Dataset(
                    label=f'{summary["source_file_name"]}_{c}',
                    kind='rgb_sequential_channel',
                    words=words[i-1],
                    image_u8=orig[:,:,i-1],
                    golden=golden[i-1],
                    source_path=str(base/'original_rgb.png'),
                    provenance={
                        'measurement':'PC Hadamard simulated',
                        'rgb_channel':c,
                        'source_summary_sha256':hashlib.sha256((base/'summary.json').read_bytes()).hexdigest(),
                    },
                )
                result=board.run_board_session(
                    ser,ds,baud=baud,compute_timeout=45,
                    progress=lambda msg,p,c=c:logger(f'    {c} {p}% {msg}'),
                    cancelled=cancelled,
                )
                rec=result['report']
                if not rec['all_pass'] or rec['golden_matched_pixels'] != 4096 or rec['completed_outer_iterations'] != 40:
                    raise RuntimeError(f'{c} 黄金结果匹配/迭代数量校验失败：{rec}')
                actual[c]=result['pixels']
                records[c]=rec
                logger(f'PASS: {c} 4096/4096 bit-exact, {rec["compute_cycles"]:,} core cycles')
    except Exception:
        logger('FAILED: 至少一个 RGB 通道验证失败；没有生成全通过结果文件')
        raise
    record=save_board_evidence(output,base,summary,orig,actual,records,port)
    logger(f'PASS: RGB FPGA 三通道 12288/12288；联合 PSNR {record["joint_rgb_psnr_db"]:.3f} dB')
    logger(f'SAVE: {output}')
    return record


def main():
    parser=argparse.ArgumentParser(description='Stage-6B FPGA RGB 3x40 TV-FISTA using existing Stage-5D UART scripts')
    parser.add_argument('--golden',type=Path,default=ROOT/'results'/'rgb_demo')
    parser.add_argument('--out',type=Path,default=None)
    parser.add_argument('--stage5d',type=Path,default=None)
    parser.add_argument('--port',default='COM13')
    parser.add_argument('--baud',type=int,default=1000000)
    args=parser.parse_args()
    from datetime import datetime
    target=args.out or (ROOT/'results'/('rgb_board_'+datetime.now().strftime('%Y%m%d_%H%M%S')))
    try:
        run_board(args.golden,target,port=args.port,baud=args.baud,stage5d=args.stage5d)
    except Exception as exc:
        print(f'FAILED: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
    print('ALL TESTS PASSED: Stage-6B RGB AX7020 three-channel hardware verification')
    return 0

if __name__=='__main__':
    raise SystemExit(main())
