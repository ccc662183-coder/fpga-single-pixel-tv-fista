"""Create an editable Vivado project without replacing a previous one."""
from pathlib import Path
import argparse,os,subprocess,shutil,re,time
ROOT=Path(__file__).resolve().parents[1]
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--tag',default=time.strftime('ide_%Y%m%d_%H%M%S'))
    p.add_argument('--check',action='store_true')
    p.add_argument('--open',action='store_true',help='open the created project in Vivado')
    p.add_argument('--vivado',default=os.getenv('XILINX_VIVADO',r'C:\Xilinx\Vivado\2019.2'))
    a=p.parse_args()
    tag=a.tag
    if not re.fullmatch('[A-Za-z0-9_]+',tag):p.error('use an alphanumeric project tag')
    target=ROOT/'build'/tag
    if target.exists():p.error('choose a new tag, no project was replaced')
    cmd=Path(a.vivado)/'bin'/'vivado.bat'
    if not cmd.is_file():
        cmd=shutil.which('vivado')
        if not cmd:p.error('Vivado not found. Set --vivado to the installation root')
    log=ROOT/'build'/('create_'+tag)
    log.mkdir(parents=True,exist_ok=False)
    args=[str(cmd),'-mode','batch','-notrace','-source',str(ROOT/'scripts/create_project.tcl'),'-tclargs',tag]
    if a.check:args+=['check']
    with (log/'console.log').open('wb') as fp:
        proc=subprocess.run(args,cwd=log,stdout=fp,stderr=subprocess.STDOUT)
    text=(log/'console.log').read_text(encoding='utf8',errors='replace')
    xpr=target/'Stage8_RGB128_40x35.xpr'
    if proc.returncode or not xpr.is_file() or 'PASS Vivado IDE project' not in text or 'ERROR:' in text:
        print(text[-2400:]);raise SystemExit(1)
    if a.check:
        sim=target/'Stage8_RGB128_40x35.sim/sim_1/behav/xsim'
        for name in ['compile.bat','elaborate.bat','simulate.bat','tb_engine_vlog.prj']:
            if not (sim/name).is_file() or (sim/name).stat().st_size<200:
                raise RuntimeError('missing or empty simulation script: '+name)
        for f in [*(ROOT/'data').glob('*.hex'),ROOT/'data/quality.mem',ROOT/'data/packed_rgb128_meas_12288.mem']:
            if (sim/f.name).read_bytes()!=f.read_bytes():raise RuntimeError('simulation input mismatch: '+f.name)
        print('PASS IDE simulation scripts and initialized memories')
    print('PASS editable Vivado project',xpr)
    if a.open:subprocess.Popen([str(cmd),str(xpr)],cwd=log)
if __name__=='__main__':main()
