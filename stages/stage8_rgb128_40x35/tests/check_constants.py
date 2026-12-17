"""Independent arithmetic checks for the fixed 40 x 35 RGB design."""
from pathlib import Path
import json,sys
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'experiments'),str(ROOT/'host')]
from dataset import setup,source,gold,acquire,readmemh
def main():
    mask,beta=setup()
    assert mask.shape==(128,128) and mask.sum()==4096 and mask[0,0] and mask[-1,-1]==0
    assert beta.shape==(40,) and beta.min()>=0 and beta.max()<32768
    y=acquire(source('synthetic'))
    assert np.array_equal(y.ravel(),readmemh(ROOT/'data/packed_rgb128_meas_12288.mem',32))
    assert np.array_equal(gold().transpose(2,0,1).ravel(),readmemh(ROOT/'data/quality.mem',16))
    print('PASS measurement, mask, beta, 40 x 35 golden layout and Q11 range')
    constants={5:13421773,8:8388608,}
    for lam,m in constants.items():
        assert (2**26+lam-1)//lam==m
        a=np.arange(-65535,65536,dtype=np.int64)
        fl=np.sign(a)*((np.abs(a)*m)>>18)
        assert np.max(np.abs(a)*m)<2**40
        assert np.array_equal(fl,np.sign(a)*((np.abs(a)<<8)//lam))
        print('PASS lambda',lam,'mantissa',m,'signed gradients',len(a))
    assert 2048+(2048*256)//min(constants)==106905<2**17
    assert 128*2048<2**19 and 32768*128+262144<2**23
    from evaluate import selected
    from run_rgb import expected_ticks
    from oracle import reference
    trial=selected()['quality']
    assert expected_ticks(16,'quality')==4570395
    assert np.array_equal(readmemh(ROOT/'data/quality.mem',16),reference(y,trial).transpose(2,0,1).ravel())
    print('PASS fixed 40 x 35 synthetic golden, 49,152 components')
    profiles=json.loads((ROOT/'experiments/selection.json').read_text())['profiles']
    for c in profiles.values():
        assert {c['lam'],c['end']}<=constants.keys()
    # Projection: both signs, extrema and the exact doubled remainder tie.
    a=np.arange(1,185365,dtype=np.int64)
    for rem in (np.zeros_like(a),np.maximum(0,a//2-1),a//2,np.minimum(a-1,(a+1)//2),a-1):
        assert np.array_equal((rem+a//2)//a,(2*rem>=a).astype(int))
    print('PASS domain bounds and signed projection rounding thresholds')
if __name__=='__main__':main()
