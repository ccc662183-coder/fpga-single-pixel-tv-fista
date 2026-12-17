"""NumPy oracle, independent of sweep.cpp. Exact integer Q11 with guards."""
from dataset import *
import math
def primal(f,p,q,lam,boxed):
    d=p+q
    d[1:]-=p[:-1]
    d[:,1:]-=q[:,:-1]
    u=f+((d*lam)>>11)
    frozen.guard(u,16,'primal')
    return np.clip(u,0,2048) if boxed else u
def tv(f,p,q,lam,inner,boxed,trace=None,strict=True):
    for _ in range(inner):
        u=primal(f,p,q,lam,boxed)
        gx=np.diff(u,axis=0,append=u[-1:])
        gy=np.diff(u,axis=1,append=u[:,-1:])
        vx=p+np.sign(gx)*((np.abs(gx)<<8)//lam)
        vy=q+np.sign(gy)*((np.abs(gy)<<8)//lam)
        if strict:
            frozen.guard(vx,18 if boxed else 16,'candidate x')
            frozen.guard(vy,18 if boxed else 16,'candidate y')
        p,q=frozen.frozen.proj_q11_array(vx,vy)
        if trace is not None: trace.append((p.copy(),q.copy()))
    return primal(f,p,q,lam,boxed),p,q
def transform(x):
    return frozen.fwht_2d(x,frozen.Config(),'Hadamard')>>7
def dc(z,y,mask):
    v=z-transform(np.where(mask,transform(z)-y,0))
    frozen.guard(v,16,'data consistency')
    return v
def reference(y_pack,c,strict=True,record=None):
    assert c.rounding==0 and c.extra==0 and c.debias<=1 and c.box in [0,2] and c.restart==0 and c.mix==8
    mask,beta=setup()
    planes=[]
    for ch,packed in enumerate(y_pack):
        y=np.zeros((128,128),np.int64);y[mask]=packed
        z=x=transform(y)
        frozen.guard(x,16,'backprojection')
        for k in range(c.outer):
            f=dc(z,y,mask)
            if k==0 or not c.warm:
                p=np.zeros_like(x);q=np.zeros_like(x)
            a,p,q=tv(f,p,q,c.lam if k<c.cut else c.end,c.inner,c.box==2,strict=strict)
            z=a+(((a-x)*beta[k])>>15);x=a
            frozen.guard(z,16,'momentum')
            if record is not None: record(ch,k,f,x,z)
        out=dc(x,y,mask) if c.debias else x
        planes.append(np.clip(out,0,2048))
    return np.stack(planes,axis=2).astype(np.int32)
def vm(path,a,bits):
    flat=np.asarray(a,dtype=np.int64).ravel() & ((1<<bits)-1)
    width=(bits+3)//4
    path.write_text(''.join(f'{i:0{width}x}\n' for i in flat),encoding='ascii')
def tv_vectors():
    """Both lambda values, each a fresh complete 35-sweep TV problem."""
    path=ROOT/'build'/'tv_vectors'
    path.mkdir(parents=True,exist_ok=True)
    rng=np.random.default_rng(18945)
    yy,xx=np.mgrid[:128,:128]
    a=rng.integers(-400,2400,size=(128,128),dtype=np.int64)
    a[0]=0;a[:,0]=1024;a[-1]=2048;a[:,-1]=yy[:,-1]*16
    b=np.where(((xx^yy)&1)!=0,2137,-33).astype(np.int64)
    b[10:19,45:112]=np.arange(67)[None,:]+940
    b[:,64]=yy[:,64]*16
    ps=[];res=[]
    for f,lam in [(a,8),(b,5)]:
        p=np.zeros_like(f);q=np.zeros_like(f)
        out,p,q=tv(f,p,q,lam,35,True,ps)
        res.append(out)
    assert len(ps)==70
    vm(path/'tv_inputs.mem',[a,b],16)
    vm(path/'tv_prox.mem',res,16)
    vm(path/'tv_dual.mem',[(px&8191)|((py&8191)<<13) for px,py in ps],26)
    print('TV oracle',path)
if __name__=='__main__':tv_vectors()
