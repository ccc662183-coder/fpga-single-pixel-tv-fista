"""Post-route functional check of the distributed DCP using only the four board pins.
The ROMs and all clock primitives come from the checkpoint. No SDF is used.
The complete RGB numerical regression is run separately in RTL.
"""
from pathlib import Path
from datetime import datetime
import argparse, hashlib, json, os, re, shutil, subprocess, sys, time

ROOT = Path(__file__).resolve().parents[1]
DCP = ROOT/'vivado/routed.dcp'
BENCH = ROOT/'sim/tb_routed.sv'
EXPORT = ROOT/'scripts/export_routed.tcl'
PASS = 'PASS routed functional top, S8V6 twice, early START, fixed mode, 5 CRC replies, 1 Mbps, no SDF'
def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()
def check(ok,msg):
    if not ok:
        raise RuntimeError(msg)
def run(d, name, args, token=None):
    log = d/(name+'.log' if name == 'export' else 'console_'+name+'.log')
    started = time.monotonic()
    print('START', name, datetime.now().isoformat(timespec='seconds'), flush=True)
    with log.open('xb') as out:
        out.write((subprocess.list2cmdline(args)+'\n').encode('utf-8'))
        out.flush()
        rc = subprocess.run(args, cwd=d, stdout=out, stderr=subprocess.STDOUT).returncode
    text = log.read_text(encoding='utf-8', errors='replace')
    print('RETURN',name,rc,round(time.monotonic()-started,2),'s',flush=True)
    if rc or re.search(r'^(?:ERROR:|Fatal:|FATAL:|FAIL |CRITICAL WARNING:)', text,re.M) or (token and token not in text):
        print(text[-2000:],file=sys.stderr,flush=True)
        raise RuntimeError('inspect '+str(log))
    return text

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--tag', default=datetime.now().strftime('post_%Y%m%d_%H%M%S'))
    p.add_argument('--vivado',type=Path,default=Path(os.environ.get('XILINX_VIVADO', r'C:\Xilinx\Vivado\2019.2')))
    p.add_argument('--from-export',action='store_true',help='use a fresh export.log and routed_func.v already in this tag')
    a=p.parse_args()
    if not re.fullmatch('[a-zA-Z0-9_]+',a.tag):
        p.error('simple alphanumeric tag required')
    def exe(name):
        f=a.vivado/'bin'/(name+'.bat')
        if f.is_file():
            return str(f)
        app=shutil.which(name)
        check(app is not None,'missing Vivado 2019.2 '+name)
        return app
    d = ROOT/'build'/a.tag
    net = d/'routed_func.v'
    inputs={f.relative_to(ROOT).as_posix():sha(f) for f in (DCP,EXPORT,BENCH,Path(__file__).resolve())}
    check(inputs['vivado/routed.dcp']=='3968b1880ba63d5975164bcef78b905196c4856f125724e4f5477787d3518f6c',
          'use the S8V6 release checkpoint')
    if not a.from_export:
        d.mkdir(exist_ok=False,parents=True)
        run(d,'export',[exe('vivado'),'-mode','batch','-notrace','-source',str(EXPORT),'-tclargs',str(DCP)],
            'PASS exported functional netlist')
    raw = (d/'export.log').read_text(encoding='utf-8',errors='replace')
    check('PASS exported functional netlist' in raw and 'ERROR:' not in raw and
          'Vivado v2019.2' in raw and DCP.as_posix() in raw.replace('\\','/'),'invalid checkpoint export')
    check(net.stat().st_size>1000000 and b'module rgb128_top' in net.read_bytes(), 'unexpected netlist')
    check(not (d/'run.tcl').exists(), 'do not reuse simulation directories')
    print('DCP',sha(DCP),'functional netlist',sha(net),net.stat().st_size,'bytes',flush=True)
    (d/'run.tcl').write_text('run all\nquit\n',encoding='ascii')
    run(d,'xvlog',[exe('xvlog'),'--relax','routed_func.v'])
    run(d,'bench',[exe('xvlog'),'--relax','-sv',str(BENCH)])
    run(d,'xelab',[exe('xelab'),'--relax','--debug','off','--O2','--mt','off',
                   '-L','unisims_ver','-L','unimacro_ver','-L','secureip',
                   '-s','routed_snapshot','tb_routed','glbl'])
    s = run(d,'xsim',[exe('xsim'),'routed_snapshot','-tclbatch','run.tcl','-onfinish','quit'],PASS)
    lines=[l for l in s.splitlines() if l.startswith(('BEGIN ','ID ','REPLY ','PASS '))]
    print('\n'.join(lines),flush=True)
    check(s.count('ID S8V6')==2 and len(re.findall('^REPLY ',s,re.M))==5,'packet counts')
    check(all(sha(ROOT/path)==value for path,value in inputs.items()), 'simulation input changed')
    m=dict(files=inputs,netlist_sha256=sha(net),netlist_size=net.stat().st_size,
           test='Functional post-route netlist, top-level ports only. No delay annotation or board test.',
           results=lines)
    with (d/'inputs.json').open('x',encoding='utf-8') as f:
        json.dump(m,f,indent=2)
        f.write('\n')
    print('PASS archived checkpoint remained unchanged')
if __name__=='__main__':
    main()
