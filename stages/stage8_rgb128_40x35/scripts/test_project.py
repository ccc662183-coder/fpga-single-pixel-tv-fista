"""Run synth_1 and impl_1 on a temporary portable XPR copy; never touch the bundled project."""
from pathlib import Path
import argparse,shutil,subprocess,re,os,time,sys
import xml.etree.ElementTree as xml
from verify import check_project
ROOT=Path(__file__).resolve().parents[1]
def run(tag):
    if not re.fullmatch(r'[A-Za-z0-9_]+',tag):raise ValueError('choose a simple tag')
    target=ROOT/'build'/tag
    work=target/'audit'
    x=Path('vivado/Stage8_RGB128_40x35.xpr')
    check_project(ROOT/x)
    app=shutil.which('vivado') or str(Path(os.getenv('XILINX_VIVADO',r'C:\Xilinx\Vivado\2019.2'))/'bin/vivado.bat')
    if not Path(app).is_file():raise FileNotFoundError(app)
    target.mkdir(parents=True,exist_ok=False)
    work.mkdir()
    (target/x.parent).mkdir()
    shutil.copyfile(ROOT/x,target/x)
    for node in xml.parse(ROOT/x).getroot().findall('.//File'):
        name=node.attrib['Path']
        if not name.startswith('$PPRDIR/../'):raise ValueError(name)
        f=name.removeprefix('$PPRDIR/../')
        if not (target/f).resolve().is_relative_to(target):raise ValueError(f)
        (target/f).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT/f,target/f)
    cmd=[app,'-mode','batch','-notrace','-source',str(ROOT/'scripts/test_project.tcl'),'-tclargs',str(target/x)]
    print('RUN',subprocess.list2cmdline(cmd),flush=True)
    with (work/'console.log').open('wb') as fp:
        rc=subprocess.run(cmd,cwd=work,stdout=fp,stderr=subprocess.STDOUT).returncode
    log=(work/'console.log').read_text(encoding='utf8',errors='replace')
    for line in log.splitlines():
        if line.startswith(('ROM_LOADED','PROJECT_INPUTS','GENERICS','PHYSOPT','IDE_RESULT','SYNTH_RUN','IMPL_RUN','PASS ','ERROR:','CRITICAL WARNING:')):
            print(line)
    if rc or 'PASS IDE project through route_design' not in log or re.search(r'^(ERROR:|CRITICAL WARNING:)',log,re.M):
        print(log[-850:])
        sys.exit('Check Vivado project output under '+str(target))
    print('PASS Vivado IDE build',work)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--tag',default=time.strftime('xpr_%m%d_%H%M%S'))
    run(p.parse_args().tag)
