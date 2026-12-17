"""Fixed RGB set, with a strict split and no external downloads."""
from pathlib import Path
from PIL import Image,ImageDraw
import numpy as np, hashlib,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'reference'))
import stage7a_fixedpoint as frozen
DEV=('synthetic','astronaut','coffee','rocket','ihc','ramp','shapes')
TEST=('chelsea','motorcycle_left','hubble_deep_field','retina','waves','tiles')
FILES={'astronaut':'astronaut.png','coffee':'coffee.png','rocket':'rocket.jpg','motorcycle_left':'motorcycle_left.png',
       'retina':'retina.jpg','hubble_deep_field':'hubble_deep_field.jpg','chelsea':'chelsea.png','ihc':'ihc.png'}
def source(name):
    if name=='synthetic':
        return frozen.image_u8(ROOT/'data/rgb128_reference/input_128_rgb.png',128,True)
    if name in FILES:
        import skimage.data as data
        return frozen.image_u8(Path(data.data_dir)/FILES[name],128,True)
    y,x=np.mgrid[:128,:128]/127.0
    if name=='ramp': a=[0.05+0.9*x,0.1+0.8*y,0.2+0.6*np.exp(-10*((x-.6)**2+(y-.35)**2))]
    elif name=='waves':
        a=[.5+.28*np.sin(2*np.pi*(x*(2+14*x)+y*3)+p)+.16*np.cos(2*np.pi*y**2*22-p) for p in [0,1.4,2.8]]
    elif name=='shapes':
        im=Image.new('RGB',(512,512),(29,36,71))
        d=ImageDraw.Draw(im)
        d.rectangle((40,65,360,285),fill=(204,89,50))
        d.ellipse((122,95,451,420),fill=(48,190,159))
        d.polygon([(12,422),(477,225),(401,468)],fill=(217,210,82))
        d.line([(48,124),(392,308),(458,28)],width=7,fill=(233,227,225))
        return np.array(im.resize((128,128),Image.Resampling.LANCZOS))
    elif name=='tiles':
        r=np.random.default_rng(1561)
        c=r.integers(18,238,(12,11,3),dtype=np.uint8)
        return np.array(Image.fromarray(c).resize((128,128),Image.Resampling.NEAREST))
    else: raise ValueError(name)
    return np.uint8(np.clip(np.stack(a,axis=-1)*255+.5,0,255))
def digest(a):
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()
def setup():
    cfg=frozen.Config()
    mask=frozen.low_mask(cfg)
    beta=np.array(frozen.frozen.make_beta_q15(40),dtype=np.int32)
    assert np.array_equal(mask.ravel(),np.loadtxt(ROOT/'data/mask_16384_rowmajor.mem',dtype=int))
    assert np.array_equal(beta,[int(x,16) for x in (ROOT/'data/fista_beta_q15.hex').read_text().split()])
    return mask,beta
def acquire(rgb,mask=None):
    if mask is None: mask=setup()[0]
    cfg=frozen.Config()
    return np.asarray([(frozen.fwht_2d((ch.astype('int64')*2048+127)//255,cfg,'acquire')>>7)[mask]
                       for ch in rgb.transpose(2,0,1)],dtype=np.int32)
def metrics(raw,recon):
    return frozen.evaluate(raw,recon)
def readmemh(path,bits):
    return np.array([int(x,16) for x in Path(path).read_text().split()],dtype=f'u{bits//8}').view(f'i{bits//8}').astype('int32')
def gold():
    """The sole delivered profile, 40 FISTA steps x 35 TV sweeps."""
    return readmemh(ROOT/'data/quality.mem',16).reshape(3,128,128).transpose(1,2,0)
