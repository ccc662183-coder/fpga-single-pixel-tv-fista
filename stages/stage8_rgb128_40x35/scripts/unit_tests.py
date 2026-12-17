"""Run the S8V6 four-state unit tests and bit-level UART control checks."""
from pathlib import Path
import sys,subprocess,argparse,time,re
ROOT=Path(__file__).resolve().parents[1]
def run(*cmd):
    print('>',*cmd,flush=True)
    subprocess.run([sys.executable,'-B','-u',*cmd],cwd=ROOT,check=True)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--tag',default=time.strftime('unit_%Y%m%d_%H%M%S'))
    args=p.parse_args()
    if not re.fullmatch('[A-Za-z0-9_]+',args.tag):p.error('use a simple alphanumeric tag')
    for n in ('stream','project','tv','codec','smoke'):
        if (ROOT/'build'/('sim_'+args.tag+'_'+n)).exists():p.error('choose a new tag')
    run('tests/check_constants.py')
    run('scripts/mask_tables.py')
    run('scripts/reciprocal.py')
    run('experiments/oracle.py')
    run('tests/codec.py')
    for bench,flags in [('stream',[]),('project',[]),('tv',['--data','build/tv_vectors']),
                        ('codec',['--data','build/codec_stress']),('uart',['--glbl','-d','TOP','-d','SMOKE'])]:
        key='smoke' if bench=='uart' else bench
        run('scripts/sim.py',bench,'--tag',args.tag+'_'+key,*flags)
    print('PASS unit and serial control simulations')
