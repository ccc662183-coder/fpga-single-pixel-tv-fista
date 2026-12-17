"""Deterministic independent codec vectors, including adversarial samples."""
from pathlib import Path
import sys
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'host'))
sys.path.insert(0,str(root/'experiments'))
from lossless import *
from dataset import readmemh
def emit(fp,payload):
    assert len(payload)<=256
    fp.write('%04x\n'%len(payload)+''.join('%02x\n'%i for i in payload))
def vectors(folder,profile,dry=False):
    folder.mkdir(exist_ok=True,parents=True)
    r=np.random.default_rng(1255)
    y=readmemh(root/'data/packed_rgb128_meas_12288.mem',32).reshape(3,4096)
    pix=readmemh(root/'data'/(profile+'.mem'),16).reshape(3,128,128)
    if dry:
        y[:]=r.integers(-262144,262145,size=y.shape)
        y[0,:8]=[0,-262144,262144,-262143,1,-1,2,-2]
        for k in range(20):
            y[1,k*8:k*8+8]=r.integers(-1<<k,(1<<k),size=8).clip(-262144,262144)
        y[2,:192]=0;y[2,192:288]=-1
        pix[:]=r.integers(0,2049,size=pix.shape)
        pix[0,:3]=0
        pix[1,0:4]=2048;pix[1,3,::2]=0
        pix[2,0]=np.arange(128)*16
        for k in range(11):
            pix[2,k+1]=r.integers(0,1<<(k+1),size=128)
    tx=rx=0
    with (folder/'lossless_input.mem').open('w') as u,(folder/'lossless_output.mem').open('w') as d:
        for ch,j,last,payload in measurement_packets(y):
            assert decode_measurements(payload[2:],last-j*96)==list(y[ch,j*96:last])
            emit(u,payload);tx+=len(payload)+10
        for c in range(3):
            prev=[0]*128
            for t in range(128):
                row=list(pix[c,t])
                data=encode_row(row,prev)
                assert decode_row(data,prev)==row
                assert len(data)<=200
                emit(d,bytes([c,t])+data);rx+=len(data)+12
                prev=row
    if dry:
        (folder/'codec_y.mem').write_text(''.join(f'{int(x)&0xffffffff:08x}\n' for x in y.ravel()))
        (folder/'codec_x.mem').write_text(''.join(f'{int(x):04x}\n' for x in pix.ravel()))
    print('PASS lossless',profile,'stress' if dry else 'synthetic','upload',tx,'ACK',129*14,
          'read',rx,'total_including_read_command',tx+129*14+rx+10)
if __name__=='__main__':
    for name in ['quality']:
        vectors(root/'build'/('codec_'+name),name)
    vectors(root/'build'/'codec_stress','quality',True)
    for data in [bytes(7),bytes.fromhex('ff'*8),bytes(200),bytes.fromhex('dd'*8+'00'),bytes.fromhex('dd'*7+'d1')]:
        try:decode_row(data,[0]*128)
        except ValueError:pass
        else:raise RuntimeError('accepted malformed row '+data.hex())
    for data in [bytes(11),bytes(13),bytes([21])+bytes(32),bytes([8])*10]:
        try:decode_measurements(data,96)
        except ValueError:pass
        else:raise RuntimeError('accepted malformed measurements')
    print('PASS malformed wire payloads')
