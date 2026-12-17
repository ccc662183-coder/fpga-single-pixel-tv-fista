"""Generate a midpoint reciprocal table. Prove the correction interval."""
from pathlib import Path
root=Path(__file__).resolve().parents[1]
def table():
    return [((1<<29)+j)//(2*j+1) for j in range(2048,4096)]
def certify():
    m=table()
    assert min(m)>=65536 and max(m)<131072
    worst=(0,0)
    for n in range(2048,1<<18):
        k=n.bit_length()-12
        r=m[(n>>k)-2048]
        error=abs(r*n-(1<<(28+k)))
        # max over a in [0,n] occurs at a=n since error is linear in a.
        assert error < (1<<(17+k))
        worst=max(worst,(error/(1<<(17+k)),n))
    print('PASS reciprocal error<1 for all 260096 denominators, all a<=n. Worst',worst)
def generate():
    certify()
    f=root/'data'/'inv2048.hex'
    expected=''.join('%05x\n'%r for r in table())
    if f.exists(): assert f.read_text()==expected
    else: f.write_text(expected,encoding='ascii',newline='\n')
if __name__=='__main__':generate()
