"""Typed adapter for the inherited CPU-only fixed-point comparison model."""
from dataset import ROOT, setup
from pathlib import Path
import numpy as np, os,subprocess,ctypes as ct,shutil
from dataclasses import dataclass,asdict
from functools import lru_cache
@dataclass(frozen=True)
class Config:
    outer:int=40
    inner:int=35
    lam:int=8
    end:int=5
    cut:int=10
    warm:int=0
    rounding:int=0
    extra:int=0
    debias:int=1
    box:int=2
    restart:int=0
    mix:int=8
def compile_model():
    dest=ROOT/'build'/'sweep'
    dest.mkdir(exist_ok=True,parents=True)
    lib=dest/('sweep.dll' if os.name=='nt' else 'sweep.so')
    src=ROOT/'experiments'/'sweep.cpp'
    if not lib.exists() or src.stat().st_mtime>lib.stat().st_mtime:
        cc=shutil.which('g++') or r'C:\Xilinx\Vivado\2019.2\tps\mingw\6.2.0\win64.o\nt\bin\g++.exe'
        flags=['-static-libgcc','-static-libstdc++'] if os.name=='nt' else ['-fPIC']
        env=dict(os.environ,PATH=str(Path(cc).parent)+os.pathsep+os.environ['PATH'])
        subprocess.run([cc,'-O3','-std=c++14','-shared',*flags,str(src),'-o',str(lib)],cwd=dest,check=True,env=env)
    return lib
@lru_cache(None)
def model():
    lib=ct.CDLL(str(compile_model()))
    solve=lib.solve
    solve.argtypes=[np.ctypeslib.ndpointer(np.int32,flags='C_CONTIGUOUS')]*5+[np.ctypeslib.ndpointer(np.int64,flags='C_CONTIGUOUS')]
    solve.restype=None
    m,b=setup()
    return solve,m.astype(np.int32),b
def reconstruct(packed,c):
    fn,m,b=model()
    if packed.shape!=(3,4096) or packed.dtype!=np.int32 or not packed.flags.c_contiguous:raise ValueError('3 x 4096 C-contiguous int32 inputs required')
    if np.abs(packed.astype(np.int64)).max()>262144:raise ValueError('Q11 measurement range')
    if c not in (Config(),Config(inner=6)):raise ValueError('only fixed delivery and its parent comparator')
    pars=np.array(list(asdict(c).values()),dtype=np.int32)
    out=np.empty((3,128,128),np.int32)
    stats=np.zeros((3,6),np.int64)
    for i in range(3):
        fn(packed[i],m,b,pars,out[i],stats[i])
    return out.transpose(1,2,0),stats
