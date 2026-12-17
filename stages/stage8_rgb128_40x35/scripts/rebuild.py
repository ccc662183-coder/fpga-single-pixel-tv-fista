"""Public build entry point. Keep the exact routed options in one place."""
from pathlib import Path
import argparse, time, sys, subprocess, json, re
root=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser()
parser.add_argument('--tag',default=time.strftime('rgb128_%Y%m%d_%H%M%S'))
parser.add_argument('--audit',action='store_true')
a=parser.parse_args()
if not re.fullmatch('[A-Za-z0-9_]+',a.tag):parser.error('invalid tag')
target=root/'build'/a.tag
if target.exists():parser.error('choose a new tag, existing run left untouched')
def start(script,*args):
    subprocess.run([sys.executable,str(root/'scripts'/script),*args],cwd=root,check=True)
start('build.py','--tag',a.tag,'--lg','4','--mhz','140','--strategy','default')
if a.audit:start('audit_postroute.py','--tag',a.tag)
m=json.loads((target/'manifest.json').read_text())
if m['edited_while_building'] or m['vivado_status']!=0:raise RuntimeError('Unstable or failed build')
print('Timing-qualified user build',target/(a.tag+'.bit'),m['bit_sha256'])
print('Run scripts/prepare_bit.py '+a.tag+' after --audit to verify and install a local copy.')
