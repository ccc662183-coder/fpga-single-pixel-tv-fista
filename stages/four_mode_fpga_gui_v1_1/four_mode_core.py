#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Four-mode host-side measurement preparation and display.

No TV-FISTA algorithm runs here. Only the forward Hadamard measurement operator
and the optional direct (zero-filled) inverse Hadamard backprojection run on PC.
"""
from __future__ import annotations

from dataclasses import dataclass
import csv
import hashlib
from pathlib import Path
import re
from typing import Any
import numpy as np
from PIL import Image, ImageOps

ROOT=Path(__file__).resolve().parent
Q11=2048
MODES={
    'gray64':  {'name':'64×64 灰度', 'side':64,'channels':1,'measurements':1024,'firmware':'Stage-5B', 'bit':'stage5b_gray64.bit'},
    'rgb64':   {'name':'64×64 彩色', 'side':64,'channels':3,'measurements':1024,'firmware':'RGBB v1', 'bit':'stage6b_rgb64.bit'},
    'gray128': {'name':'128×128 灰度','side':128,'channels':1,'measurements':4096,'firmware':'SP7F v1', 'bit':'stage7f_gray128.bit'},
    'rgb128':  {'name':'128×128 彩色','side':128,'channels':3,'measurements':4096,'firmware':'RGB8 v1', 'bit':'stage8_rgb128_autonomous_top.bit'},
}


def mode_info(mode: str) -> dict:
    if mode not in MODES: raise ValueError(f'未知模式: {mode}')
    return MODES[mode]


def read_mask(side: int)->np.ndarray:
    if side not in (64,128): raise ValueError('only 64 and 128 supported')
    p=ROOT/'assets'/f'mask_{side*side}_rowmajor.mem'
    vals=np.fromiter((int(x) for x in p.read_text(encoding='ascii').split()),dtype=np.int8)
    if vals.size!=side*side or np.any((vals!=0)&(vals!=1)) or int(vals.sum())!=side*side//4:
        raise RuntimeError(f'测量掩码损坏: {p}')
    return vals.astype(bool)

MASKS={64:read_mask(64),128:read_mask(128)}


def fwht(values:np.ndarray)->np.ndarray:
    """Natural Sylvester-order FWHT, integer exact, not FWHT in sequency order."""
    a=np.asarray(values,dtype=np.int64).reshape(-1).copy()
    n=a.size
    if n not in (4096,16384): raise ValueError('FWHT supports only 4096/16384 points')
    stride=1
    while stride<n:
        pairs=a.reshape(-1,2,stride)
        lo=pairs[:,0,:].copy();hi=pairs[:,1,:].copy()
        pairs[:,0,:]=lo+hi;pairs[:,1,:]=lo-hi
        stride*=2
    return a


def prepare_image(path:Path|str,mode:str)->np.ndarray:
    d=mode_info(mode);side=d['side']
    with Image.open(path) as base:
        img=ImageOps.exif_transpose(base)
        if d['channels']==1:
            img=img.convert('L')
        else:
            if img.mode in ('RGBA','LA') or 'transparency' in img.info:
                layer=img.convert('RGBA')
                bg=Image.new('RGBA',layer.size,(255,255,255,255))
                img=Image.alpha_composite(bg,layer).convert('RGB')
            else:img=img.convert('RGB')
        img=img.resize((side,side),Image.Resampling.LANCZOS)
        return np.asarray(img,dtype=np.uint8).copy()


def from_image_array(image:np.ndarray,mode:str)->dict[str,list[int]]:
    d=mode_info(mode);side=d['side'];ch=d['channels']
    data=np.asarray(image)
    shape=(side,side) if ch==1 else (side,side,3)
    if data.shape!=shape or not np.issubdtype(data.dtype,np.integer) or np.any(data<0) or np.any(data>255):
        raise ValueError(f'图像应是 {shape} 的 uint8 范围整数')
    source=(data.astype(np.int64)*Q11+127)//255
    planes={'Y':source} if ch==1 else {c:source[:,:,i] for i,c in enumerate('RGB')}
    result={}
    for name,pix in planes.items():
        coeff=fwht(pix.ravel()) >> (6 if side==64 else 7)
        selected=coeff[MASKS[side]]
        if selected.size!=d['measurements'] or np.any((selected<-(1<<31))|(selected>=(1<<31))):
            raise OverflowError(f'{name} 测量数据超出 int32 范围')
        result[name]=[int(x)&0xffffffff for x in selected]
    return result


def signed32(words:list[int]|np.ndarray)->np.ndarray:
    a=np.asarray(words,dtype=np.int64).reshape(-1)
    if np.any(a<0) or np.any(a>0xffffffff):raise ValueError('measurement word outside uint32')
    return np.where(a>0x7fffffff,a-0x100000000,a)


def backproject(measurements:dict[str,list[int]],mode:str)->np.ndarray:
    d=mode_info(mode);side=d['side'];out=[]
    for c in ('Y',) if d['channels']==1 else ('R','G','B'):
        words=measurements[c]
        if len(words)!=d['measurements']:raise ValueError(f'{c} needs exactly {d["measurements"]} measurements')
        a=np.zeros(side*side,dtype=np.int64)
        a[MASKS[side]]=signed32(words)
        out.append((fwht(a)>>(6 if side==64 else 7)).reshape(side,side))
    return out[0] if d['channels']==1 else np.stack(out,axis=-1)


def q11_to_u8(a)->np.ndarray:
    pix=np.asarray(a,dtype=np.int64)
    return np.clip((np.clip(pix,0,Q11)*255+1024)//Q11,0,255).astype('uint8')


def read_external(path:Path|str,mode:str)->dict[str,list[int]]:
    """External vectors must be ordered by ascending selected mask indices.

    - single file gray: 1024 or 4096 values
    - RGB single CSV: M rows x 3 columns; or 3M one-column values grouped R,G,B
    - RGB directory: R/G/B.mem|.hex|.csv|.npy (and descriptive filenames)
    - mem/hex: 8-digit unsigned two's-complement hex, not decimal
    - CSV/TXT/NPY/NPZ: signed decimal or uint32 bit patterns
    """
    d=mode_info(mode); m=d['measurements'];ch=d['channels'];path=Path(path)
    if not path.exists():raise FileNotFoundError(path)
    keys=('Y',) if ch==1 else ('R','G','B')
    if path.is_dir():
        names={}
        for c in keys:
            candidates=[]
            stems=[c,c.lower(), f'{c}_measurements_q11_s32', 'gray_measurements_q11_s32' if c=='Y' else f'{c.lower()}_measurements_q11_s32', 'y' if c=='Y' else f'{c}_measurements_s32_q11']
            for stem in stems:
                for ext in ('.mem','.hex','.csv','.txt','.npy','.npz'):
                    candidates.extend((path/(stem+ext),))
            choice=next((p for p in candidates if p.is_file()),None)
            if choice is None:raise FileNotFoundError(f'{path} 缺少 {c} 通道测量文件 (R/G/B 或 gray)')
            arr=_read_numeric(choice)
            if arr.shape!=(m,):raise ValueError(f'{choice.name}: 需要 {m} 个测量值，实际 {arr.shape}')
            names[c]=_to_words(arr)
        return names
    arr=_read_numeric(path)
    if ch==1:
        if arr.size!=m:raise ValueError(f'需要 {m} 个测量值，得到 {arr.size}')
        return {'Y':_to_words(arr.reshape(-1))}
    if arr.shape==(m,3):
        return {c:_to_words(arr[:,i]) for i,c in enumerate(keys)}
    if arr.size==m*3:
        flat=arr.reshape(-1)
        return {c:_to_words(flat[i*m:(i+1)*m]) for i,c in enumerate(keys)}
    raise ValueError(f'彩色模式需要 {m}×3 的 CSV/NPY 或按 R/G/B 顺序拼接的 {3*m} 个数据；也可选三通道文件夹')


def _read_numeric(path:Path)->np.ndarray:
    ext=path.suffix.lower()
    if ext in ('.mem','.hex'):
        tokens=[]
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            text=line.split('//')[0].split('#')[0].strip()
            if text:tokens.extend(text.split())
        if not tokens:raise ValueError(f'{path}: 文件没有内容')
        if any(not re.fullmatch(r'(?:0[xX])?[0-9A-Fa-f]{1,8}',t) for t in tokens):
            raise ValueError(f'{path}: .mem/.hex 必须是 uint32 8 位以内十六进制补码')
        return np.asarray([int(x,16) for x in tokens],dtype=np.int64)
    if ext in ('.npy','.npz'):
        val=np.load(path,allow_pickle=False)
        if isinstance(val,np.lib.npyio.NpzFile):
            key=next((n for n in ('measurements','y','arr_0') if n in val.files),None)
            if key is None and len(val.files)==1:key=val.files[0]
            if key is None:
                val.close();raise ValueError('NPZ 需要 measurements/y/arr_0 数据')
            data=np.asarray(val[key]);val.close()
        else:data=np.asarray(val)
        if not np.issubdtype(data.dtype,np.integer):raise ValueError('输入测量文件必须是整数 Q11，不能直接使用浮点数')
        if np.any(data.astype(np.float64)<-(1<<31)) or np.any(data.astype(np.float64)>0xffffffff):
            raise ValueError('测量值超出 32 位范围')
        return data.astype(np.int64)
    if ext in ('.csv','.txt'):
        rows=[]
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            line=line.split('#')[0].strip()
            if not line:continue
            split=[w.strip() for w in re.split(r'[,;\s]+',line) if w.strip()]
            if split and all(v.lower() in ('y','value','r','g','b','measurement') for v in split):continue
            if any(not re.fullmatch(r'[+-]?\d+',x) for x in split):raise ValueError(f'{path.name}: CSV/TXT 只能是十进制整数')
            rows.append([int(x) for x in split])
        if not rows:raise ValueError('输入数据为空')
        if len(set(map(len,rows)))!=1:raise ValueError('每行数据列数必须一致')
        return np.asarray(rows,dtype=np.int64) if len(rows[0])>1 else np.asarray([r[0] for r in rows],dtype=np.int64)
    raise ValueError('支持 .mem/.hex(16进制), .csv/.txt(10进制), .npy/.npz')


def _to_words(values:np.ndarray)->list[int]:
    a=np.asarray(values,dtype=np.int64).reshape(-1)
    if np.any((a<-(1<<31))|(a>0xffffffff)):
        raise ValueError('测量值必须在 int32 或 uint32 补码范围内')
    return [int(x)&0xffffffff for x in a]


@dataclass
class Prepared:
    mode:str
    source_kind:str
    source_path:str
    measurements:dict[str,list[int]]
    image:np.ndarray|None
    direct:np.ndarray

    @property
    def info(self):return mode_info(self.mode)


def make_prepared(path:Path|str,mode:str,kind:str)->Prepared:
    if kind=='image':
        image=prepare_image(path,mode)
        meas=from_image_array(image,mode)
    elif kind=='measurements':
        image=None;meas=read_external(path,mode)
    else:raise ValueError(f'未知输入类型 {kind}')
    return Prepared(mode,kind,str(Path(path).resolve()),meas,image,backproject(meas,mode))


def make_image(arr:np.ndarray)->Image.Image:
    a=np.asarray(arr)
    if a.ndim==2: return Image.fromarray(a.astype(np.uint8),'L')
    if a.ndim==3 and a.shape[2]==3:return Image.fromarray(a.astype(np.uint8),'RGB')
    raise ValueError(f'图片数组维度不正确: {a.shape}')


def psnr(reference:np.ndarray,result:np.ndarray)->float:
    err=np.asarray(reference,dtype=np.float64)-np.asarray(result,dtype=np.float64)
    mse=float(np.mean(err*err))
    if mse==0:return float('inf')
    return float(10*np.log10(255*255/mse))


def sha256_file(p:Path)->str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def write_measurement_files(target:Path,prepared:Prepared)->list[Path]:
    target.mkdir(parents=True,exist_ok=True)
    outs=[]
    for c,words in prepared.measurements.items():
        f=target/f'{c}_measurements_q11_s32.mem'
        f.write_text(''.join(f'{x:08x}\n' for x in words),encoding='ascii')
        outs.append(f)
    csvpath=target/'measurements_decimal.csv'
    keys=list(prepared.measurements)
    length=len(prepared.measurements[keys[0]])
    with csvpath.open('w',newline='',encoding='utf-8-sig') as stream:
        w=csv.writer(stream);w.writerow(keys)
        for i in range(length):w.writerow([int(signed32([prepared.measurements[c][i]])[0]) for c in keys])
    outs.append(csvpath)
    return outs
