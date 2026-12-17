"""S8V6 lossless wire codec. Processing here is transport only."""
from __future__ import annotations
import numpy as np
def _check(b,msg):
    if not b: raise ValueError(msg)
def encode_measurements(a):
    """One 64/96-word measurement block. Width byte + signed MSB-first bit planes."""
    a=np.asarray(a,dtype=np.int64)
    _check(a.shape in ((96,),(64,)) and a.min()>=-262144 and a.max()<=262144,'measurement range')
    v=a.reshape(-1,8)
    high=np.where(v>=0,v,~v).max(axis=1)
    b=[int(u).bit_length()+1 if u or np.any(row) else 0 for u,row in zip(high,v)]
    planes=(v[:,:,None]>>np.arange(19,-1,-1))&1
    by=np.packbits(planes.astype('uint8'),axis=1,bitorder='little').reshape(len(b),20)
    return b''.join(bytes([k])+row[20-k:].tobytes() for k,row in zip(b,by))
def decode_measurements(payload,words):
    """Host reference for the hardware input decoder."""
    pos=0;ans=[]
    _check(words in (96,64),'word count')
    for _ in range(words//8):
        _check(pos<len(payload),'missing width')
        b=payload[pos];pos+=1
        _check(b<=20 and pos+b<=len(payload),'bad width')
        a=[0]*8
        for j in range(b):
            for i in range(8):
                bit=(payload[pos]>>i)&1
                a[i]=-bit if j==0 else 2*a[i]+bit
            pos+=1
        _check(all(-262144<=v<=262144 for v in a),'sample outside input bound')
        ans.extend(a)
    _check(pos==len(payload),'trailing measurement data')
    return ans
def measurement_packets(y):
    _check(y.shape==(3,4096),'RGB measurements shape')
    for ch in range(3):
        for k in range(43):
            last=min(4096,(k+1)*96)
            payload=bytes([ch,k])+encode_measurements(y[ch,k*96:last])
            _check(len(payload)<=254,'oversized measurement frame')
            yield ch,k,last,payload
def predictor(left,up,corner):
    if corner>=max(left,up):return min(left,up)
    if corner<=min(left,up):return max(left,up)
    return left+up-corner
def encode_row(row,above):
    """Independent software encoder for test vectors only."""
    left=corner=0
    z=[]
    for a,b in zip(map(int,row),map(int,above)):
        _check(0<=a<=2048 and 0<=b<=2048,'input to row codec')
        d=((a-predictor(left,b,corner)+2048)&4095)-2048
        z.append((d<<1)^(d>>11));corner=b;left=a
    _check(len(z)==128,'row length')
    bits=pos=0
    def put(x,n):
        nonlocal bits,pos
        bits|=x<<pos;pos+=n
    for j in range(0,128,8):
        block=z[j:j+8]
        if not any(block):put(13,4);continue
        cost,k=min([(96,12)]+[(8*(k+1)+sum(v>>k for v in block),k) for k in range(12)],
                   key=lambda t:t[0])
        put(k,4)
        for v in block:
            if k<12:
                q=v>>k
                put(1<<q,q+1)
            put(v&((1<<k)-1),k)
    return bits.to_bytes((pos+7)//8,'little')
def decode_row(data,above):
    _check(8<=len(data)<=200 and len(above)==128,'invalid row payload')
    buf=int.from_bytes(data,'little')
    row=[0]*128
    pos=corner=left=0
    for j in range(0,128,8):
        k=buf&15
        _check(k<=13,'bad Rice code')
        buf>>=4;pos+=4
        block_start=pos
        for i in range(j,j+8):
            if k==13:z=0
            elif k==12:
                z=buf&4095;buf>>=12;pos+=12
            else:
                _check(buf!=0,'unterminated quotient')
                zeros=(buf&-buf).bit_length()-1
                _check(zeros<=95,'excessive quotient')
                buf>>=zeros+1
                z=(zeros<<k)|(buf&((1<<k)-1))
                buf>>=k;pos+=zeros+1+k
            _check(z<4096 and pos-block_start<=96,'invalid Rice length')
            up=int(above[i])
            d=(z>>1)^-(z&1)
            a=(predictor(left,up,corner)+d)&4095
            _check(a<=2048,'invalid Q11 value')
            row[i]=a;left=a;corner=up
    _check(buf==0 and (pos+7)//8==len(data),'nonzero padding or wrong length')
    return row
