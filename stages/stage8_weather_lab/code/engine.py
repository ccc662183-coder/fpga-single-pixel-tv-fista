"""Shared S8V6 Q11 measurement pipe, matched direct/ISTA/FISTA. No serial or FPGA access."""
from pathlib import Path
import sys
sys.dont_write_bytecode=True
import hashlib, ctypes as ct, io, time, os, math, json, csv
from functools import lru_cache
from PIL import Image, ImageOps
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
ASSETS=ROOT/'assets'
METHODS=('input','bp','ista','fista')
LABELS={'input':'测量前图像','bp':'直接反投影','ista':'TV-ISTA','fista':'TV-FISTA'}
VERSION='S8V6-40x35'
Q=2048
MASK=np.loadtxt(ASSETS/'mask_16384_rowmajor.mem',dtype=np.int32)
BETA=np.asarray([int(x,16) for x in (ASSETS/'fista_beta_q15.hex').read_text().split()],dtype=np.int32)
PAR=np.array([40,35,8,5,10,0,0,0,1,2,0,8],dtype=np.int32)
NO_MOMENTUM=np.zeros_like(BETA)
if MASK.shape!=(16384,) or MASK.sum()!=4096 or not np.isin(MASK,[0,1]).all() or BETA.shape!=(40,):
    raise RuntimeError("S8V6 掩码或动量表不完整")
BOOL=MASK.astype(bool)

def sha(a):
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()
def filehash(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def load_rgb(src):
    with Image.open(src) as im:
        if im.width*im.height>35000000: raise ValueError('不支持超过 3500 万像素的文件')
        im=ImageOps.exif_transpose(im)
        if im.mode in ('RGBA','LA') or 'transparency' in im.info:
            lay=im.convert('RGBA')
            im=Image.alpha_composite(Image.new('RGBA',lay.size,(255,255,255,255)),lay)
        return np.asarray(im.convert('RGB').resize((128,128),Image.Resampling.LANCZOS),dtype=np.uint8).copy()
def save_rgb(p,x):
    Image.fromarray(x).save(p,format='PNG',compress_level=3)
def check_img(x):
    if x.shape!=(128,128,3) or x.dtype!=np.uint8:raise ValueError("需要 128×128 uint8 彩色图")
def show8(q):
    return ((np.clip(q.astype(np.int64),0,Q)*255+1024)//Q).astype('uint8')
def fwht(x):
    a=np.ascontiguousarray(x,dtype=np.int64).reshape(3,16384).copy()
    for n in range(14):
        w=1<<n
        u=a.reshape(3,-1,2,w)
        lo=u[:,:,0].copy()
        u[:,:,0]+=u[:,:,1]
        u[:,:,1]=lo-u[:,:,1]
    return a>>7

def target(x,t_pct=100):
    check_img(x)
    t=int(t_pct)
    if not 0<t<=100 or t!=t_pct: raise ValueError('透射参数应为 1 至 100 的整数')
    return ((t*x.astype(np.int32)+(100-t)*240+50)//100).astype(np.uint8)
def measure(img,sigma=0,seed=3540):
    check_img(img)
    if not 0<=sigma<=256:raise ValueError('测量噪声标准差超出可用范围')
    q=(img.transpose(2,0,1).astype(np.int64)*Q+127)//255
    y=np.ascontiguousarray(fwht(q)[:,BOOL],dtype='<i4')
    if sigma:
        rng=np.random.Generator(np.random.PCG64(int(seed)))
        y+=np.rint(rng.normal(0,sigma,y.shape)).astype(np.int32)
        if int(np.abs(y.astype(np.int64)).max())>262144:
            raise ValueError("含噪测量超过 S8V6 范围，请降低噪声")
    y.flags.writeable=False
    return y
def check_y(y):
    if y.shape!=(3,4096) or not y.flags.c_contiguous or y.dtype!=np.int32 or np.abs(y.astype(np.int64)).max()>262144:
        raise ValueError('S8V6 需要按 RGB 排列的 3 × 4,096 个有效 Q11 系数')
def backproject(y):
    check_y(y)
    a=np.zeros((3,16384),np.int64)
    a[:,BOOL]=y
    return np.clip(fwht(a),0,Q).reshape(3,128,128).transpose(1,2,0).astype(np.int32)
def packed(q):
    return np.ascontiguousarray(q.transpose(2,0,1),dtype='<u2')
def load_mem(path):
    path=Path(path)
    if path.stat().st_size>2**21:raise ValueError("测量文件过大")
    if path.suffix.lower() in ('.hex','.mem'):
        tokens=path.read_text(encoding='utf-8-sig').split()
        if len(tokens)!=12288:raise ValueError("需要按 RGB 分组的 12,288 个十六进制补码字")
        a=np.array([int(x,16) for x in tokens],dtype=np.uint32).view(np.int32).reshape(3,4096)
    else:
        raise ValueError('仅支持 S8V6 的 .mem 和 .hex')
    check_y(a);a.flags.writeable=False
    return a
def vm(path,a,bits=32):
    lim=(1<<bits)-1;wid=bits//4
    Path(path).write_bytes(''.join(f'{int(i)&lim:0{wid}x}\n' for i in a.ravel()).encode('ascii'))
@lru_cache(maxsize=1)
def solver():
    p=ASSETS/('sweep.dll' if os.name=='nt' else 'sweep.so')
    # S8V6 released C++ integer oracle. No training or floating-point TV.
    lib=ct.CDLL(str(p))
    fn=lib.solve
    fn.argtypes=[np.ctypeslib.ndpointer(np.int32,flags='C_CONTIGUOUS')]*5+[np.ctypeslib.ndpointer(np.int64,flags='C_CONTIGUOUS')]
    fn.restype=None
    return fn
def iterative(y,method):
    check_y(y)
    if method not in ('ista','fista'):raise ValueError(method)
    fn=solver()
    b=BETA if method=='fista' else NO_MOMENTUM
    a=np.empty((3,128,128),np.int32)
    info=np.zeros((3,6),np.int64)
    for i in range(3):
        fn(y[i],MASK,b,PAR,a[i],info[i])
    # The legacy "over" counter refers to 16-bit candidates. Hardware allows 18.
    if info[:,0].max()>131071:raise OverflowError('TV 对偶候选值超出 18 位保护范围')
    return a.transpose(1,2,0)
def quality(ref,q):
    from skimage.metrics import structural_similarity
    a=ref.astype(np.float64)/255.
    b=q.astype(np.float64)/Q
    mse=float(np.mean(np.square(a-b)))
    ps=None if mse==0 else float(10*np.log10(1.0/mse))
    return {'psnr':ps,'perfect':mse==0,'ssim':float(structural_similarity(a,b,win_size=7,data_range=1.0,channel_axis=-1))}
def sanity():
    y=load_mem(ASSETS/'packed_rgb128_meas_12288.mem')
    g=np.array([int(s,16) for s in (ASSETS/'quality.mem').read_text().split()],dtype='<u2').reshape(3,128,128)
    if not np.array_equal(g,packed(iterative(y,'fista'))): raise RuntimeError('S8V6 自检失败')
    return sha(g)

if __name__=='__main__':
    print('QA',sanity())
    q=load_mem(ASSETS/'packed_rgb128_meas_12288.mem')
    print('memory',q.min(),q.max(),sha(q))
    for name in ['bp','ista','fista']:
        start=time.perf_counter()
        out=backproject(q) if name=='bp' else iterative(q,name)
        print(name,sha(packed(out)),round(time.perf_counter()-start,3))
