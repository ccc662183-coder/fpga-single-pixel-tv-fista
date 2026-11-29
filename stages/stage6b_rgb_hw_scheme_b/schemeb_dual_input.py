#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""User inputs for frozen Scheme-B RGBB bitstream.

A) RGB/local grayscale photographs -> exact Stage-0.2 image golden (PC preparation).
B) Existing golden directory -> read with original rgb_hw_run.load_golden.
C) External ordered S32.F11 Hadamard measurements -> exact Stage-0.2 golden.

All hardware computation is performed by Scheme-B's already-verified operate().
Gray mode intentionally sends the same measurement vector to all 3 channels,
because the RGBB v1 FPGA firmware has no 1-channel-start command.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import csv
import hashlib
import json
import re
import sys

import numpy as np
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent
SIBLING = ROOT.parent / 'stage6b_rgb_project'
if not (SIBLING / 'rgb_core.py').exists():
    raise FileNotFoundError(f'缺少 Stage-6B 彩色参考工程，请确认与本工程同级：{SIBLING / "rgb_core.py"}')
sys.path.insert(0, str(SIBLING))
import rgb_core as core
ref = core.golden_ref

MODE_RGB = 'rgb'
MODE_GRAY = 'gray'
SUPPORTED_IMAGES = '*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp'
HEX_LINE = re.compile(r'^(?:0[xX])?([0-9a-fA-F]{8})$')


def _new_out(label):
    return ROOT / 'results' / (label + datetime.now().strftime('%Y%m%d_%H%M%S_%f'))


def read_numeric_csv(file: Path, channels: int):
    """Strict decimal CSV; RGB=1024 rows R,G,B, grey=1024 single values."""
    with file.open('r', encoding='utf-8-sig', newline='') as stream:
        rows = [row for row in csv.reader(stream) if row and any(cell.strip() for cell in row)]
    if rows and [v.strip().lower() for v in rows[0]] in (['r','g','b'],['value'],['y']):
        rows = rows[1:]
    if len(rows) != 1024 or any(len(row) != channels for row in rows):
        raise ValueError(f'{file.name} 必须为 1024 行、每行 {channels} 列十进制整数')
    values = [[] for _ in range(channels)]
    for r, line in enumerate(rows):
        for c, text in enumerate(line):
            t=text.strip()
            if not re.fullmatch(r'[+-]?\d+',t):
                raise ValueError(f'{file.name} 第 {r+1} 行存在非十进制整数：{t!r}')
            v=int(t)
            if not -(1<<31) <= v < (1<<31):
                raise ValueError(f'{file.name} 第 {r+1} 行不在 signed int32 范围')
            values[c].append(v)
    return values


def read_mem(file: Path):
    """Exactly 1024 signed 32-bit words encoded as 8-digit hex two's complement."""
    lines = [line.strip() for line in file.read_text(encoding='ascii').splitlines() if line.strip()]
    if len(lines) != 1024:
        raise ValueError(f'{file.name} 需要 1024 行 8 位十六进制编码；实际 {len(lines)} 行')
    out=[]
    for j,t in enumerate(lines):
        m=HEX_LINE.fullmatch(t)
        if not m:raise ValueError(f'{file.name} 第 {j+1} 行无效：必须为 8 位十六进制补码')
        x=int(m.group(1),16)
        out.append(x-(1<<32) if x & (1<<31) else x)
    return out


def read_measurement_source(path:Path, mode:str):
    """Return 3 signed channels, possibly duplicated for grayscale mode."""
    path=Path(path)
    if mode==MODE_GRAY:
        if path.is_dir():
            candidates=[path/name for name in ('gray_measurements_q11_s32.mem','gray.mem','y.mem','gray.csv','y.csv')]
            path=next((p for p in candidates if p.is_file()),path)
        if not path.is_file():raise ValueError('灰度测量应选择单个 1024 行 .mem/.csv 文件')
        v=read_numeric_csv(path,1)[0] if path.suffix.lower()=='.csv' else read_mem(path)
        return [v[:],v[:],v[:]]
    if path.is_file() and path.suffix.lower()=='.csv':
        return read_numeric_csv(path,3)
    if not path.is_dir():raise ValueError('RGB 测量请选择包含 R/G/B 三份 .mem 的目录，或一个 1024×3 .csv 文件')
    arrays=[]
    for c in 'rgb':
        names=[f'{c}_measurements_q11_s32.mem',f'{c}.mem']
        f=next((path/n for n in names if (path/n).is_file()),None)
        if f is None: raise FileNotFoundError(f'RGB 目录缺少 {c}_measurements_q11_s32.mem')
        arrays.append(read_mem(f))
    return arrays


def fista_from_measurements(measured):
    """Exact frozen integer update, starting from externally supplied y (ordered)."""
    mask,idx=core.validate_reference()
    source=np.asarray(measured,dtype=np.int64)
    if source.shape!=(1024,):raise ValueError('每通道必须恰好 1024 个测量值')
    if np.any((source<-(1<<31)) | (source >= (1<<31))):raise ValueError('测量值超出 signed int32')
    y=np.zeros((64,64),dtype=np.int64)
    y.reshape(-1)[idx]=source
    r=ref.fwht2_int(y)
    if np.max(np.abs(r)) >= 1<<31: raise OverflowError('直接反投影 FWHT 超出 signed int32')
    direct=r>>6
    if np.any((direct< -32768) | (direct>32767)):raise OverflowError('直接反投影超出 signed int16')
    x=direct.copy();z=x.copy();beta=ref.make_beta_q15(40)
    for k in range(40):
        fw=ref.fwht2_int(z)
        if np.max(np.abs(fw)) >= 1<<31: raise OverflowError(f'第 {k+1} 轮正向 FWHT 越界')
        residual=np.where(mask,(fw>>6)-y,0)
        if np.max(np.abs(residual)) >= 1<<31: raise OverflowError(f'第 {k+1} 轮残差越界')
        adj=ref.fwht2_int(residual)
        if np.max(np.abs(adj))>=1<<31:raise OverflowError(f'第 {k+1} 轮伴随 FWHT 越界')
        projected=z-(adj>>6)
        if np.any((projected<-32768)|(projected>32767)):raise OverflowError(f'第 {k+1} 轮梯度更新越界')
        nx,_,_,_=ref.tv_prox_q11(projected,35)
        nz=nx+(((nx-x)*int(beta[k]))>>15)
        if np.any((nz<-32768)|(nz>32767)):raise OverflowError(f'第 {k+1} 轮动量更新越界')
        x,z=nx,nz
    return np.clip(x,0,2048).astype(np.int64), np.clip(direct,0,2048).astype(np.int64)


def _to_rgb_8bit(arr):
    return np.asarray(np.clip((np.asarray(arr,dtype=np.int64)*255+1024)//2048,0,255),dtype=np.uint8)


def _write_mem(path, vals, bits):
    core.write_twos_complement(path,np.asarray(vals,dtype=np.int64),bits)


def _manifest(out):
    lines=[]
    for p in sorted(out.rglob('*')):
        if p.is_file() and p.name!='SHA256SUMS.txt':
            lines.append(f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out).as_posix()}')
    (out/'SHA256SUMS.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8')


def prepare_image(image_path:Path,mode:str,output:Path|None=None):
    """No hardware run; save software reference and board-ready inputs."""
    image_path=Path(image_path).expanduser().resolve()
    if mode not in (MODE_RGB,MODE_GRAY):raise ValueError('未知模式')
    out=output or _new_out('gold_image_')
    if mode==MODE_RGB:
        summary=core.run_rgb(image_path,out)
    else:
        # Image is converted exactly once to grayscale before RGB triplication.
        with Image.open(image_path) as im:
            src=np.asarray(ImageOps.exif_transpose(im).convert('L').resize((64,64),Image.Resampling.LANCZOS),dtype=np.uint8)
        temp=ROOT/'results'/'source_gray'
        temp.mkdir(parents=True,exist_ok=True)
        prepared=temp/(out.name+'.png')
        Image.fromarray(src,'L').convert('RGB').save(prepared)
        summary=core.run_rgb(prepared,out)
    summary['ui_mode']='GRAYSCALE_TRIPLICATE' if mode==MODE_GRAY else 'RGB'
    summary['user_original_file']=str(image_path)
    summary['input_note']='PC generated mathematical Hadamard measurements, not optical detector measurements.'
    if mode==MODE_GRAY:
        summary['gray_psnr_db']=summary['rgb_psnr_db']
        summary['gray_ssim']=summary['rgb_ssim']
        summary['gray_hardware_note']='Scheme-B RGBB firmware computes same gray input 3 times; first result is displayed.'
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    _manifest(out)
    return out,summary


def prepare_measurements(data_path:Path,mode:str,output:Path|None=None):
    """Create software golden directly from ordered measured vectors.

    Golden proves FPGA matches the fixed-point mathematical reference, NOT that
    the external measurement operator / optics matches the intended system.
    """
    out=output or _new_out('gold_external_')
    out=Path(out)
    if out.exists() and any(out.iterdir()):raise FileExistsError(out)
    words=read_measurement_source(Path(data_path),mode)
    outputs=[];directs=[]
    for i,ch in enumerate(words):
        try: result,direct=fista_from_measurements(ch)
        except (OverflowError,ValueError) as exc:
            raise ValueError(f'{"RGB"[i]} 通道输入无法通过固定点范围检查：{exc}') from exc
        outputs.append(result)
        directs.append(direct)
    out.mkdir(parents=True,exist_ok=True)
    (out/'data').mkdir()
    for c,w,x,d in zip('rgb',words,outputs,directs):
        _write_mem(out/'data'/f'{c}_measurements_q11_s32.mem',w,32)
        _write_mem(out/'data'/f'{c}_expected_final_q11_s16.mem',x,16)
        _write_mem(out/'data'/f'{c}_direct_q11_s16.mem',d,16)
    np_direct=np.stack(directs,axis=-1)
    np_result=np.stack(outputs,axis=-1)
    Image.fromarray(_to_rgb_8bit(np_direct),'RGB').save(out/'direct_rgb.png')
    Image.fromarray(_to_rgb_8bit(np_result),'RGB').save(out/'golden_rgb.png')
    summary={
        'stage':'Stage-6B2',
        'status':'PC_GOLDEN_VERIFIED_NO_BOARD_EXECUTION',
        'settings':dict(core.FROZEN_SETTINGS),
        'ui_mode':'GRAYSCALE_TRIPLICATE' if mode==MODE_GRAY else 'RGB',
        'input_type':'EXTERNAL_MEASUREMENT_VECTOR',
        'measurement_source':str(Path(data_path).resolve()),
        'source_sha256':hashlib.sha256(Path(data_path).read_bytes()).hexdigest() if Path(data_path).is_file() else None,
        'measurement_order':'ascending row-major indices of Sylvester-order FWHT mask',
        'rgb_psnr_db':None,'rgb_ssim':None,
        'board_validation':'NOT RUN',
        'input_note':'External measurement values; optical source and reference image not independently verified',
    }
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    _manifest(out)
    return out,summary


def read_mode(golden:Path):
    summary=json.loads((Path(golden)/'summary.json').read_text(encoding='utf-8'))
    return MODE_GRAY if summary.get('ui_mode')=='GRAYSCALE_TRIPLICATE' else MODE_RGB
