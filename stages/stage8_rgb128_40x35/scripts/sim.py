"""Batch XSim runner. No wave dumps. Invoke from any working directory."""
import os, sys, subprocess, shutil, argparse, re, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
    p=argparse.ArgumentParser()
    p.add_argument('bench',choices=['engine','gated','tv','stream','project','codec','uart'])
    p.add_argument('--tag')
    p.add_argument('-d','--define',action='append',default=[])
    p.add_argument('--data',action='append',default=[])
    p.add_argument('--glbl',action='store_true')
    p.add_argument('--opt',default='3',choices=['0','1','2','3'])
    p.add_argument('--vivado',default=os.environ.get('XILINX_VIVADO',r'C:\Xilinx\Vivado\2019.2'))
    a=p.parse_args()
    name='tb_'+a.bench
    tag=a.tag or a.bench
    if not re.fullmatch(r'[a-zA-Z0-9_]+',tag+name): raise ValueError('invalid simulation name')
    work=ROOT/'build'/('sim_'+tag)
    work.mkdir(parents=True,exist_ok=False)
    for folder in [ROOT/'data']+[Path(i).resolve() for i in a.data]:
        for f in folder.iterdir():
            if f.suffix in {'.hex','.mem'}: shutil.copyfile(f,work/f.name)
    src=ROOT/'rtl'
    rtl=sorted(src.glob('*.v'))+sorted(src.glob('*.sv'))
    if a.glbl: rtl.append(Path(a.vivado)/'data/verilog/src/glbl.v')
    bench=ROOT/'sim'/(name+'.v')
    if not bench.exists(): bench=bench.with_suffix('.sv')
    files=[f.as_posix() for f in rtl+[bench]]
    start=time.monotonic()
    with (work/'console.log').open('w',encoding='utf-8') as log:
        def run(exe,*args):
            app=shutil.which(exe) or str(Path(a.vivado)/'bin'/(exe+'.bat'))
            cmd=[app,*args]
            print('>',subprocess.list2cmdline(cmd),file=log,flush=True)
            print('>',exe,tag,flush=True)
            with subprocess.Popen(cmd,cwd=work,stdout=subprocess.PIPE,stderr=subprocess.STDOUT) as proc:
                passed=False
                errors=False
                for raw in proc.stdout:
                    s=raw.decode('utf-8',errors='replace').rstrip()
                    print(s,file=log,flush=True)
                    if re.match(r'^(ERROR|Fatal|FATAL|FAIL|Error:)',s): errors=True
                    if s.startswith('PASS '): passed=True
                    if re.match(r'^(ERROR|Fatal|FATAL|FAIL|Error:|PASS |PROFILE|RESULT|SUMMARY)',s): print(s,flush=True)
                rc=proc.wait()
                if rc or errors or (exe=='xsim' and not passed):
                    sys.exit(f'{exe} failed, status={rc}, check {log.name}')
        lines=[]
        for d in a.define:
            if not re.fullmatch(r'[A-Za-z_]\w*(=\d+)?',d): raise ValueError('invalid macro')
            lines.append('`define '+d.replace('=',' '))
        if lines:
            (work/'bench.sv').write_text('\n'.join(lines)+'\n`include "'+files[-1]+'"\n',encoding='utf8')
            files[-1]='bench.sv'
        run('xvlog','--relax','-sv',*files)
        libs=['-L','unisims_ver','glbl'] if a.glbl else []
        run('xelab','--relax','--debug','off','--O'+a.opt,'--mt','2','-s','snapshot',name,*libs)
        (work/'run.tcl').write_text('run all\nquit\n')
        run('xsim','snapshot','-tclbatch','run.tcl','-onfinish','quit')
        print(f'ELAPSED {time.monotonic()-start:.3f} s',file=log)
    print('Log:',work/'console.log')
if __name__=='__main__': main()
