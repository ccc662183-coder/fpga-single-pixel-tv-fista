#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage-7A software-only 128×128 integer TV-FISTA reference.

The 64×64 frozen model is not modified. 128 changes only dimension,
Hadamard normalization (>>7 instead of >>6), mask geometry, and vector lengths.
Q5.11 proximal arithmetic, saturation-on-final-read only, FISTA beta ROM,
and strict int16/int32 overflow guards follow frozen Stage-0.2 semantics.
This is a *proposed* numerical contract; NO 128×128 RTL or board pass is implied.
"""
from __future__ import annotations
import argparse,hashlib,json,sys,time
from pathlib import Path
from dataclasses import dataclass
from typing import Any
import numpy as np
from PIL import Image,ImageOps
ROOT=Path(__file__).resolve().parent
REF=ROOT/'reference'
if str(REF) not in sys.path:sys.path.insert(0,str(REF))
import stage0_2_fixedpoint as frozen
import stage0_reference_64 as floating

QFRAC=11
ONE=1<<QFRAC
LAM_Q11=20
INNER_STEPS=35
OUTER_STEPS=40

@dataclass(frozen=True)
class Config:
    side:int=128
    ratio:float=0.25
    outer:int=40
    inner:int=35
    def __post_init__(self):
        if self.side not in (64,128):raise ValueError('Only 64 and 128 are supported')
        if self.ratio!=0.25:raise ValueError('Stage7A currently supports fixed 25% measurement rate only')
        if not 1<=self.outer<=40:raise ValueError('Only 1..40 outer steps with frozen 40-entry beta ROM')
        if self.inner !=35:raise ValueError('Only 35 inner steps are a frozen RTL-matching contract')
    @property
    def npix(self):return self.side*self.side
    @property
    def nmeas(self):return self.npix//4
    @property
    def log2norm(self):return self.side.bit_length()-1


def low_mask(cfg:Config)->np.ndarray:
    m=floating.make_low_sequency_mask(cfg.side,cfg.nmeas)
    assert m.dtype==bool and int(m.sum())==cfg.nmeas
    return m


def guard(array:np.ndarray,width:int,stage:str)->None:
    low=-(1<<(width-1));high=(1<<(width-1))-1
    if np.any((array<low)|(array>high)):
        bad=(array<low)|(array>high)
        raise OverflowError(f'{stage}: signed {width}-bit overflow: '
                            f'min={int(array.min())} max={int(array.max())}, pixels={int(bad.sum())}')


def fwht_2d(array:np.ndarray,cfg:Config,where:str)->np.ndarray:
    a=np.asarray(array,dtype=np.int64).copy()
    if a.shape!=(cfg.side,cfg.side):raise ValueError(f'{where}: shape {a.shape} != {(cfg.side,cfg.side)}')
    # Same row-then-column Sylvester natural FWHT as frozen 64-bit-accurate model.
    # A strict 32-bit guard after every butterfly stage avoids hiding RTL wraparound.
    for axis in (1,0):
        b=np.swapaxes(a,axis,-1).copy()
        step=1
        while step<cfg.side:
            c=b.reshape(cfg.side,cfg.side//(2*step),2,step)
            lo=c[...,0,:].copy();hi=c[...,1,:].copy()
            c[...,0,:]=lo+hi
            c[...,1,:]=lo-hi
            guard(b,32,f'{where}: FWHT axis={axis}, step={step}')
            step*=2
        a=np.swapaxes(b,axis,-1)
    return a


def image_u8(path:Path,side:int,rgb:bool=False)->np.ndarray:
    with Image.open(path) as opened:
        im=ImageOps.exif_transpose(opened)
        if rgb and (im.mode in ('RGBA','LA') or 'transparency' in im.info):
            a=im.convert('RGBA'); background=Image.new('RGBA',a.size,(255,255,255,255))
            im=Image.alpha_composite(background,a).convert('RGB')
        else:
            im=im.convert('RGB' if rgb else 'L')
        im=im.resize((side,side),Image.Resampling.LANCZOS)
        return np.asarray(im,dtype=np.uint8).copy()


def int_reference(plane:np.ndarray,cfg:Config,with_stats:bool=True)->dict[str,Any]:
    if np.asarray(plane).shape!=(cfg.side,cfg.side):raise ValueError('Expected one 2D channel')
    t0=time.monotonic()
    input_q=(np.asarray(plane,dtype=np.int64)*ONE+127)//255
    raw=fwht_2d(input_q,cfg,'Input forward')
    normalized=raw>>cfg.log2norm
    mask=low_mask(cfg)
    measured=np.where(mask,normalized,0)
    packed=measured.reshape(-1)[np.flatnonzero(mask.reshape(-1))].copy()
    guard(packed,32,'Packed input measurements')
    direct_raw=fwht_2d(measured,cfg,'Direct adjoint')
    direct=direct_raw>>cfg.log2norm
    guard(direct,16,'Initial backprojection')
    x=direct.copy();z=direct.copy()
    betas=frozen.make_beta_q15(40)
    telemetry=[]
    for i in range(cfg.outer):
        forward=fwht_2d(z,cfg,f'Iter{i+1} forward')>>cfg.log2norm
        residual=np.where(mask,forward-measured,0)
        guard(residual,32,f'Iter{i+1} residual')
        grad_raw=fwht_2d(residual,cfg,f'Iter{i+1} adjoint')
        projected=z-(grad_raw>>cfg.log2norm)
        guard(projected,16,f'Iter{i+1} gradient step')
        try:
            x_new,px,py,tv_stat=frozen.tv_prox_q11(projected,steps=cfg.inner)
        except OverflowError as ex:
            raise OverflowError(f'Iter{i+1} TV prox: {ex}') from ex
        momentum_product=(x_new-x)*int(betas[i])
        guard(momentum_product,34,f'Iter{i+1} momentum product')
        z_new=x_new+(momentum_product>>15)
        guard(z_new,16,f'Iter{i+1} momentum')
        if with_stats:
            telemetry.append({'iter':i+1,'input_min':int(projected.min()),'input_max':int(projected.max()),
                              'x_min':int(x_new.min()),'x_max':int(x_new.max()),
                              'tv_max_abs_dual':tv_stat['dual_abs_max'],
                              'z_min':int(z_new.min()),'z_max':int(z_new.max())})
        x=x_new;z=z_new
    clipped=np.clip(x,0,ONE)
    return {'image_q11':input_q,'measurements':packed,'mask':mask,'indices':np.flatnonzero(mask.reshape(-1)),
            'direct':np.clip(direct,0,ONE),'reconstruction':clipped,'beta_q15':betas,
            'stats':telemetry,'software_elapsed_s':time.monotonic()-t0}


def write_hex(path:Path,values:np.ndarray,bits:int)->None:
    a=np.asarray(values,dtype=np.int64).reshape(-1)
    guard(a,bits,path.name)
    path.write_text(''.join(f'{int(x)&((1<<bits)-1):0{bits//4}x}\n' for x in a),encoding='ascii')


def rgba_to_rgb(grayscale_or_rgb:np.ndarray)->np.ndarray:
    return np.uint8(np.clip((np.asarray(grayscale_or_rgb,dtype=np.int64)*255+1024)//ONE,0,255))


def evaluate(source:np.ndarray,reconstruction:np.ndarray)->dict[str,float]:
    arr=np.asarray(source,dtype=np.float64)/255
    out=np.asarray(reconstruction,dtype=np.float64)/ONE
    mse=float(np.mean((arr-out)**2))
    psnr=float('inf') if mse==0 else float(10*np.log10(1/mse))
    # optional library; keep tool runnable with NumPy+Pillow alone
    try:
        from skimage.metrics import structural_similarity
        ssim=float(structural_similarity(arr,out,data_range=1.0,channel_axis=-1 if arr.ndim==3 else None))
    except ImportError:
        ssim=None
    return {'psnr_db':psnr,'ssim':ssim}


def generate(input_path:Path,output:Path,cfg:Config,rgb:bool=False)->dict:
    if output.exists() and any(output.iterdir()):raise FileExistsError('Choose a new or empty output folder')
    image=image_u8(input_path,cfg.side,rgb=rgb)
    channels=('R','G','B') if rgb else ('gray',)
    planes=(image[:,:,i] for i in range(3)) if rgb else (image,)
    processed=[]
    # Deliberately compute ALL channels before writing final golden files.
    for name,plane in zip(channels,planes):
        print(f'[Stage-7A PC ONLY] computing {cfg.side}x{cfg.side} {name} {cfg.outer}x{cfg.inner}',flush=True)
        result=int_reference(plane,cfg)
        processed.append((name,result))
    output.mkdir(parents=True,exist_ok=True)
    mask=processed[0][1]['mask']
    (output/f'mask_{cfg.npix}_rowmajor.mem').write_text(''.join('1\n' if x else '0\n' for x in mask.flat),encoding='ascii')
    (output/f'measurement_indices_{cfg.nmeas}.txt').write_text(''.join(f'{x}\n' for x in processed[0][1]['indices']),encoding='ascii')
    write_hex(output/'fista_beta_q15.hex',processed[0][1]['beta_q15'],16)
    output_recon=[];summary_channels=[]
    for name,result in processed:
        write_hex(output/f'{name}_measurements_s32_q11.mem',result['measurements'],32)
        write_hex(output/f'{name}_expected_final_s16_q11.mem',result['reconstruction'],16)
        write_hex(output/f'{name}_direct_s16_q11.mem',result['direct'],16)
        write_hex(output/f'{name}_input_s16_q11.mem',result['image_q11'],16)
        out=result['reconstruction'];output_recon.append(out)
        original=image[:,:,list(channels).index(name)] if rgb else image
        q=evaluate(original,out)
        summary_channels.append({'channel':name,'psnr_db':q['psnr_db'],'ssim':q['ssim'],
            'time_pc_s':round(result['software_elapsed_s'],3),
            'range':[int(out.min()),int(out.max())],'sum':int(out.sum()),
            'measurements':[int(result['measurements'].min()),int(result['measurements'].max())]})
    output_q=np.stack(output_recon,axis=-1) if rgb else output_recon[0]
    Image.fromarray(image).save(output/'input.png')
    Image.fromarray(rgba_to_rgb(output_q)).save(output/'reconstruction_software_only.png')
    metrics=evaluate(image,output_q)
    info={'status':'PC_REFERENCE_ONLY','warning':'Software reference only. This run does not test RTL or a board.',
          'source':str(input_path),'source_sha256':hashlib.sha256(input_path.read_bytes()).hexdigest(),
          'mode':'RGB' if rgb else 'GRAY','side':cfg.side,'npix':cfg.npix,
          'measurement_count_per_channel':cfg.nmeas,'measurement_ratio':cfg.ratio,
          'lambda_q11':LAM_Q11,'outer_iters':cfg.outer,'tv_inner_steps':cfg.inner,
          'FWHT_normalization_shift':cfg.log2norm,
          'measurement_order':'ascending Sylvester row-major index of low-2D-sequency mask',
          'channel_metrics':summary_channels,'combined_metrics':metrics}
    (output/'summary.json').write_text(json.dumps(info,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf8')
    names=sorted(p for p in output.iterdir() if p.is_file())
    (output/'SHA256SUMS.txt').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.name+'\n' for p in names),encoding='utf8')
    return info


def main():
    p=argparse.ArgumentParser(description='Stage-7A 128×128 software-only fixed-point golden generator')
    p.add_argument('--input',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--side',type=int,default=128,choices=[64,128])
    p.add_argument('--rgb',action='store_true')
    p.add_argument('--outer',type=int,default=40)
    args=p.parse_args()
    info=generate(args.input,args.output,Config(side=args.side,outer=args.outer),rgb=args.rgb)
    print(json.dumps({'status':info['status'],'mode':info['mode'],
                      'side':info['side'],'channels':info['channel_metrics']},indent=2))

if __name__=='__main__':main()
