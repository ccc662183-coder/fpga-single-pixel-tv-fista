"""Safe local, independent Vivado implementation. Existing run directories are preserved."""
from pathlib import Path
import argparse,sys,subprocess,os,shutil,hashlib,json,re,time
ROOT=Path(__file__).resolve().parents[1]
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--tag',required=True)
    p.add_argument('--lg',type=int,choices=[2,3,4],default=4)
    p.add_argument('--mhz',type=int,choices=[100,110,120,125,130,140,150,160,170,175,180,200],default=140)
    p.add_argument('--ungated',action='store_true')
    p.add_argument('--strategy',choices=['default','explore','spread'],default='default')
    p.add_argument('--vivado',default=os.environ.get('XILINX_VIVADO',r'C:\Xilinx\Vivado\2019.2'))
    a=p.parse_args()
    if not re.fullmatch('[A-Za-z0-9_]+',a.tag): p.error('bad tag')
    d=ROOT/'build'/a.tag
    d.mkdir(parents=True,exist_ok=False)
    source=d/'source'
    for folder in ['rtl','constraints']:
        shutil.copytree(ROOT/folder,source/folder,ignore=shutil.ignore_patterns('__pycache__'))
    (source/'scripts').mkdir()
    for item in ['build.py','build.tcl','impl.tcl']:
        shutil.copyfile(ROOT/'scripts'/item,source/'scripts'/item)
    (source/'data').mkdir()
    for f in ['mask_16384_rowmajor.mem','fista_beta_q15.hex','inv2048.hex','lane_4.hex','lane_8.hex','lane_16.hex','mask_4.hex','mask_8.hex','mask_16.hex']:
        shutil.copyfile(ROOT/'data'/f,source/'data'/f)
    hashes={f.relative_to(source).as_posix():sha(f) for f in sorted(source.rglob('*')) if f.is_file()}
    config=dict(tag=a.tag,part='xc7z020clg400-2',lanes=2**a.lg,mhz=a.mhz,gated=not a.ungated,
                strategy=a.strategy,profile='quality',outer=40,inner=35,firmware='S8V6',sources=hashes)
    def save():
        (d/'manifest.json').write_text(json.dumps(config,indent=2)+'\n')
    save()
    viv=Path(a.vivado)/'bin'/'vivado.bat'
    if not viv.exists(): viv=shutil.which('vivado')
    # Build the exact snapshot, immune to edits while the run is active.
    cmd=[str(viv),'-mode','batch','-notrace','-source',str(source/'scripts/build.tcl'),'-tclargs',
          a.tag,str(a.lg),str(a.mhz),str(int(not a.ungated)),a.strategy]
    t=time.monotonic()
    with (d/'console.log').open('w',encoding='utf8') as log:
        print(subprocess.list2cmdline(cmd),file=log,flush=True)
        with subprocess.Popen(cmd,cwd=d,stdout=subprocess.PIPE,stderr=subprocess.STDOUT) as proc:
            for raw in proc.stdout:
                s=raw.decode('utf8',errors='replace').rstrip()
                print(s,file=log,flush=True)
                if re.match('^(ERROR|CRITICAL WARNING|ROUTE_RESULT|NO_BITSTREAM|BUILD_PASS|Command:|Synthesis finished|Phase [0-9]+ )',s):
                    print(s,flush=True)
            rc=proc.wait()
    config['elapsed_s']=round(time.monotonic()-t,2)
    config['edited_while_building']=[name for name,val in hashes.items() if not (ROOT/name).exists() or val!=sha(ROOT/name)]
    config['vivado_status']=rc
    bit=d/(a.tag+'.bit')
    if bit.exists() and rc==0: config['bit_sha256']=sha(bit)
    save()
    if rc or not bit.exists():sys.exit('No timing-qualified bitstream. See '+str(d))
    print('Wrote',bit,sha(bit),flush=True)
if __name__=='__main__':main()
