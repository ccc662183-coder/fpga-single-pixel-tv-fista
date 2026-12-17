"""Local academic research use only. Original DIV2K files are not redistributed.
https://data.vision.ee.ethz.ch/cvl/DIV2K/
Run --download once or put the two official .zip files in build/div2k.
Resizing follows the same LANCZOS policy as this project's UART host.
"""
import argparse,os,zipfile,sys,hashlib,json,io,time
from urllib.request import urlopen,Request
from pathlib import Path
from PIL import Image
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
CACHE=Path(os.environ.get('S8_DATA',ROOT/'build/div2k')).resolve()
BASE='https://data.vision.ee.ethz.ch/cvl/DIV2K/'
SPLITS={'train':range(1,801),'valid':range(801,901)}
SIZE={'train':246914039,'valid':31505881}
def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def name(split):return f'DIV2K_{split}_LR_bicubic_X4.zip'
def get(split,allow):
    CACHE.mkdir(exist_ok=True,parents=True)
    path=CACHE/name(split)
    if not path.is_file():
        if not allow:raise FileNotFoundError(str(path)+' (request --download or supply official archive)')
        url=BASE+name(split)
        tmp=path.with_suffix('.zip.part')
        for retry in range(5):
            offset=tmp.stat().st_size if tmp.exists() else 0
            if offset==SIZE[split]:break
            try:
                req=Request(url,headers={'Range':f'bytes={offset}-'} if offset else {})
                with urlopen(req,timeout=65) as fp:
                    if offset and fp.status!=206:raise ValueError("server did not honor the file offset")
                    if offset and not fp.headers.get('Content-Range','').startswith(f'bytes {offset}-'):raise ValueError('bad offset')
                    print(url,offset,fp.status,flush=True)
                    with tmp.open('ab' if offset else 'xb') as output:
                        while True:
                            data=fp.read(2**20)
                            if not data:break
                            output.write(data)
                            if output.tell()//(2**20)%16==0:print(split,output.tell(),'bytes',flush=True)
                if tmp.stat().st_size==SIZE[split]:break
            except Exception as e:
                print(type(e),e,flush=True)
                time.sleep(min(retry*2+1,9))
        if tmp.stat().st_size!=SIZE[split]:raise IOError('incomplete download')
        with zipfile.ZipFile(tmp,'r') as z:
            if z.testzip() is not None:raise ValueError('zip CRC failure')
        if path.exists():raise FileExistsError(path)
        tmp.rename(path)
    if path.stat().st_size!=SIZE[split]:raise ValueError('unexpected size')
    sha=digest(path)
    manifest=ROOT/'experiments/div2k_sha256.json'
    if manifest.is_file() and sha!=json.loads(manifest.read_text(encoding='utf8'))[split]:
        raise ValueError('archive content mismatch')
    print(split,sha,flush=True)
    return path
def read_frame(z,i):
    key=f'DIV2K_{"train" if i<=800 else "valid"}_LR_bicubic/X4/{i:04d}x4.png'
    if z.getinfo(key).file_size>5000000:raise ValueError('oversize member')
    with Image.open(io.BytesIO(z.read(key))) as f:
        if max(f.size)>600 or min(f.size)<128:raise ValueError(f.size)
        return np.asarray(f.convert('RGB').resize((128,128),Image.Resampling.LANCZOS),dtype=np.uint8).copy()
def load(split):
    d=CACHE/(split+'_128.npy')
    if not d.exists():
        with zipfile.ZipFile(get(split,False)) as z:
            a=np.stack([read_frame(z,i) for i in SPLITS[split]])
        with d.open('xb') as f:np.save(f,a,allow_pickle=False)
    return np.load(d,mmap_mode='r',allow_pickle=False)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('split',choices=SPLITS)
    ap.add_argument('--download',action='store_true')
    ap.add_argument('--prepare',action='store_true')
    a=ap.parse_args()
    p=get(a.split,a.download)
    if a.prepare:
        x=load(a.split)
        print(x.shape,hashlib.sha256(x.tobytes()).hexdigest(),flush=True)
