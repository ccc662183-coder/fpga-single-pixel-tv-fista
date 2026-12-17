"""Regenerate vectors and run the release XSim tests in isolated directories."""
from pathlib import Path
import subprocess,sys,time,re,argparse
ROOT=Path(__file__).resolve().parents[1]
def run(*args):
    print('>',*args,flush=True)
    subprocess.run([sys.executable,'-B','-u',*args],cwd=ROOT,check=True)
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--tag',default=time.strftime('xsim_%Y%m%d_%H%M%S'))
    p.add_argument('--suite',choices=['all','core','gated','unit'],default='all')
    a=p.parse_args()
    if not re.fullmatch('[A-Za-z0-9_]+',a.tag):p.error('use a simple tag')
    spec={'all':['unit','core','gated']}.get(a.suite,[a.suite])
    if 'unit' in spec:run('scripts/unit_tests.py','--tag',a.tag)
    if 'core' in spec:
        run('experiments/evaluate.py','--vectors','synthetic','--trace','--check')
        run('scripts/sim.py','engine','--tag',a.tag+'_trace','--data','build/vectors_synthetic','-d','TRACE')
    if 'gated' in spec:
        if 'unit' not in spec:run('tests/codec.py')
        run('scripts/sim.py','gated','--tag',a.tag+'_gate','--glbl','--data','build/codec_quality')
    print('PASS',a.tag,a.suite,flush=True)
if __name__=='__main__':main()
