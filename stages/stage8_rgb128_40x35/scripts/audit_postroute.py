"""Read-only audit of a completed Vivado build. Existing reports are preserved."""
import sys, os, subprocess, shutil, argparse, re
from pathlib import Path
root=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser()
parser.add_argument('--tag',required=True)
parser.add_argument('--run',default='audit')
a=parser.parse_args()
if any(not re.fullmatch('[A-Za-z0-9_]+',x) for x in (a.tag,a.run)):parser.error('bad name')
d=root/'build'/a.tag
cp=d/'routed.dcp'
assert cp.is_file()
dest=d/a.run
dest.mkdir(exist_ok=False)
cmd=shutil.which('vivado') or str(Path(os.getenv('XILINX_VIVADO',r'C:\Xilinx\Vivado\2019.2'))/'bin/vivado.bat')
args=[cmd,'-mode','batch','-notrace','-source',str(root/'scripts/audit_postroute.tcl'),'-tclargs',str(cp)]
with (dest/'console.log').open('wb') as fp:
    r=subprocess.run(args,cwd=dest,stdout=fp,stderr=subprocess.STDOUT)
log=(dest/'console.log').read_text(errors='replace')
for s in log.splitlines():
    if s.startswith(('PASS ','NETLIST','PORT ','PAIR ','ERROR:','CRITICAL WARNING:')):print(s)
if r.returncode or 'PASS postroute' not in log or 'ERROR:' in log:
    print(log[-800:])
    sys.exit(1)
