"""Read-only integrity checks for the Stage-8 source tree and published report excerpts, stdlib only.
Checksums are for accidental changes, not an authenticated signature.
"""
from pathlib import Path
import argparse, hashlib, json, re, sys, csv, struct
ROOT=Path(__file__).resolve().parents[1]
R=ROOT/'reports'
V=R/'verification'

def check(cond,msg):
    if not cond:raise ValueError(msg)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def text(p):return p.read_text(encoding='utf-8',errors='replace')
def js(p):return json.loads(text(p))
def csv_rows(p):return list(csv.DictReader(text(p).splitlines()))
def check_project(path):
    """Vivado updates its project path and view options when a user opens an XPR."""
    from xml.etree import ElementTree as ET
    project=ET.parse(path).getroot()
    part=project.find("./Configuration/Option[@Name='Part']")
    check(part is not None and part.attrib['Val']=='xc7z020clg400-2','XPR target part')
    sources={p.resolve() for p in (ROOT/'rtl').glob('*') if p.suffix in ('.sv','.v')}
    sources.update(p.resolve() for p in (ROOT/'data').glob('*.hex'))
    sim={ROOT/'sim/tb_engine.sv',ROOT/'data/packed_rgb128_meas_12288.mem',ROOT/'data/quality.mem'}
    targets={'sources_1':(sources,'rgb128_top'),'constrs_1':({ROOT/'constraints/ax7020.xdc'},None),
             'sim_1':(sim,'tb_engine')}
    for name,(want,top) in targets.items():
        fs=project.find("./FileSets/FileSet[@Name='%s']"%name)
        check(fs is not None,'XPR missing '+name)
        got=set()
        for el in fs.findall('./File'):
            rel=el.attrib['Path']
            check(rel.startswith('$PPRDIR/'),'XPR path must be project-relative: '+rel)
            f=(path.parent/rel.removeprefix('$PPRDIR/')).resolve()
            check(f.is_file() and f not in got,'XPR file missing or repeated: '+rel)
            got.add(f)
            uses={x.attrib['Val'] for x in el.findall("./FileInfo/Attr[@Name='UsedIn']")}
            if f.suffix=='.mem':check(uses=={'simulation'},'XPR simulation vector usage')
            if f.suffix=='.hex':check({'synthesis','simulation'}<=uses,'XPR memory usage')
        check(want==got,'XPR file set '+name+' changed')
        if top:
            opt=fs.find("./Config/Option[@Name='TopModule']")
            check(opt is not None and opt.attrib['Val']==top,'XPR top '+name)
        if name=='sources_1':
            gen={x.attrib['Name']:x.attrib['Val'] for x in fs.findall('.//Generic')}
            check(gen==dict(LG='4',MHZ='140',BAUD='1000000',GATE='1'),'XPR parameters')
    print('PASS XPR targets, 36 relative files and synthesis settings')
def verify_uart_summary():
    rows=csv_rows(R/'uart/readbacks.csv')
    check([r['sample'] for r in rows]==['1','2'],'UART summary sample IDs')
    expected=dict(clock_hz=140000000,baud=1000000,outer=40,inner=35,lanes=16,
                  starts=1,load_packets=129,read_replies=384,cycles=4570395,
                  crc_errors=0,link_faults=0,error=0,flags=20,channel=2,mask=7,
                  last_index=39,offline_q11_matched=49152,jtag_programmed_this_run=0,
                  bitstream_hash_recorded=0)
    for row in rows:
        check(row['firmware']=='S8V6','UART firmware')
        for key,val in expected.items():
            check(int(row[key])==val,'UART summary '+key)
        check(all(3*int(row[c])==expected['cycles'] for c in ('red','green','blue')),'UART RGB cycles')
        ms=1000*expected['cycles']/expected['clock_hz']
        check(abs(float(row['core_ms'])-ms)<1e-6 and float(row['session_s'])*1000>ms,'UART timing')
    print('PASS two anonymized UART summaries (metadata only, raw captures kept locally)')

def package(hardware,strict=False):
    path=ROOT/'SHA256SUMS.txt'
    seen=set()
    xpr=ROOT/'vivado/Stage8_RGB128_40x35.xpr'
    check_project(xpr)
    for line in text(path).splitlines():
        wanted,rel=line.split('  ',1)
        p=(ROOT/rel).resolve()
        check(p.is_relative_to(ROOT) and p.is_file() and p not in seen,'missing or duplicate '+rel)
        if wanted!=sha(p):
            if p==xpr and not strict:
                print('NOTICE XPR bytes changed. Vivado can update absolute project paths and view settings on open.')
                print('Only core project settings, relative files and tops checked for this XPR. Use --strict for exact bytes.')
            else:raise ValueError('checksum mismatch '+rel)
        seen.add(p)
    check(xpr in seen,'XPR')
    archive=js(R/'ide_implementation/inputs.json')
    check(archive['input_xpr_sha256']==next(row.split('  ',1)[0] for row in text(path).splitlines()
          if row.endswith('  vivado/Stage8_RGB128_40x35.xpr')),'archived XPR source')
    meta=js(R/'implementation/manifest.json')
    check(text(R/'implementation/original_bit.sha256').split()[0]==meta['bit_sha256'],'reference bit digest')
    check(js(R/'rebuild/comparison.json')['delivered']['sha256']==meta['bit_sha256'],'build identity')
    bit=ROOT/'bitstreams/stage8_rgb128.bit'
    if bit.exists():
        from prepare_bit import validate
        validate(bit)
        check(sha(bit)==text(bit.with_suffix('.bit.sha256')).split()[0],'local bit checksum')
        print('PASS local bitstream and reference configuration payload')
    check((meta['part'],meta['mhz'],meta['lanes'],meta['gated'])==('xc7z020clg400-2',140,16,True),'hardware parameters')
    for f,v in meta['sources'].items():
        check(ROOT/f in seen and sha(ROOT/f)==v,'build snapshot '+f)
    for folder,glob in [('rtl','*.*'),('constraints','*.xdc')]:
        for f in (ROOT/folder).glob(glob):
            if f.is_file() and f.suffix.lower() in ['.sv','.v','.xdc','.vh','.svh']:
                check(f.relative_to(ROOT).as_posix() in meta['sources'],'unexpected build input '+f.name)
    check(sha(ROOT/'experiments/selection.json')==js(R/'algorithm/comparison.json')['selection_hash'],'configuration hash')
    print('PASS',len(seen),'source and evidence files,',len(meta['sources']),'build inputs')
    print('Original bitstream SHA256 (not distributed)',meta['bit_sha256'])
    check((meta['profile'],meta['firmware'],meta['outer'],meta['inner'])==('quality','S8V6',40,35),'wrong preset')
    check((ROOT/'data/quality.mem') in seen and (ROOT/'host/run_rgb.py') in seen,'host and vectors')
    if hardware:return
    check(sys.flags.optimize==0,'do not use python -O')
    from summarize import extract
    m=extract()
    check(m==js(R/'performance.json'),'performance.json')
    check(m['board_tested'] is False,'unexpected attribution')
    for name,token in {
        'xsim_project':'PASS projection vectors=160014',
        'xsim_tv':'PASS tv LG=4 dual_pairs=1146880 primal_samples=32768',
        'xsim_stream':'PASS stream LG=4 latency=1057 checked=147456',
        'xsim_codec':'PASS codec 12288 signed input + 4 atomic rejects',
        'xsim_quality':'PASS engine quality 49152/49152 RGB trace f/x/z=1966080 each',
        'xsim_smoke':'PASS UART smoke 140 MHz 1 Mbps',
        'xsim_gated':'PASS gated TOP MMCM BUFGCE quality ticks=4570395 wall=4570395 starts=1 matched=49152',
        'uart_final':'PASS UART lanes=16 mode=3 MHz=140 Mbps=1 compact=2'
    }.items():
        s=text(V/(name+'.log'))
        check(token in s and not re.search('^(ERROR|FATAL|FAIL|Fatal)[: ]',s,re.M),name)
    for rel,v in js(ROOT/'experiments/frozen.json')['sha256'].items():
        check(sha(ROOT/rel)==v,'evaluation input changed '+rel)
    for src,files in [('compile.log',[*(ROOT/'rtl').glob('s8*.sv'),ROOT/'sim/engine_vl.cpp']),
                      ('div100_compile.log',[*(ROOT/'rtl').glob('s8*.sv'),ROOT/'sim/engine_vl.cpp']),
                      ('uart_final.log',[*(ROOT/'rtl').glob('*.sv'),*(ROOT/'rtl').glob('*.v'),ROOT/'sim/tb_uart.sv'])]:
        hashes=dict((k,v) for v,k in re.findall(r'^([0-9a-f]{64})\s+(\S+)',text(V/src),re.M))
        for f in files:
            check(hashes.get(f.relative_to(ROOT).as_posix())==sha(f),'simulated source '+f.name)
    jobs={r['image']:r for r in js(V/'jobs.json') if r['profile']=='quality'}
    samples=csv_rows(R/'rtl/quality.csv')
    check(len(samples)==len(jobs)==25,'sample count')
    checked=0
    log=text(V/'rtl.log')
    for r in samples:
        key=r['image']
        job=jobs[key]
        check(job['out_sha']==r['rtl_chw_u16le_sha256'] and job['cpp_numpy_checked'],'oracle '+key)
        check(job['subset']==r['split'] and job['meas_sha']==r['meas_sha256'],'input '+key)
        check(log.count('PASS vl inputs/'+key+' quality 4570395 49152 ')==1,'RTL log '+key)
        f=R/'rtl'/(key+'_rtl_q11_le.bin')
        if key in ('synthetic','waves','tiles','shapes'):
            check(sha(f)==r['rtl_chw_u16le_sha256'] and f.stat().st_size==98304,'capture '+key)
            raw=f.read_bytes()
            check(max(i[0] for i in struct.iter_unpack('<H',raw))<=2048,'pixel range')
            if key=='synthetic':
                golden=b''.join(int(x,16).to_bytes(2,'little') for x in text(ROOT/'data/quality.mem').split())
                check(raw==golden,'project golden')
            checked+=1
    check(checked==4,'capture count')
    unseen=csv_rows(R/'div100/quality.csv')
    dj={j['image']:j for j in js(V/'div100_jobs.json')}
    check(len(unseen)==len(dj)==100,'DIV2K validation length')
    dlog=text(V/'div100_rtl.log')
    for i,row in enumerate(unseen,801):
        name='div%04d'%i
        check(row['image']==name and row['split']=='valid' and int(row['matched'])==49152,name)
        check(row['meas_sha256']==dj[name]['meas_sha'] and row['rtl_chw_u16le_sha256']==dj[name]['out_sha'],name+' output')
        check(dlog.count('PASS vl inputs/'+name+' quality 4570395 49152 ')==1,name+' log')
    from compare import audit
    audit(False)
    from check_evidence import parent_check,display_check,replay_check,implementation_check,ide_check,netlist_check
    parent_check();display_check();replay_check();implementation_check();ide_check();netlist_check()
    from iterations import verify as verify_iterations
    from replay_vectors import vector_hashes
    verify_iterations()
    vector_hashes()
    verify_uart_summary()
    print('PASS 40 x 35 RGB, STA, gated XSim, 1 Mbps wire, 125 matched RTL frames and 4 direct Q11 captures')
    print('128x128 RGB | 140 MHz | %d cycles | %.6f ms (core only)'%(
          m['frame_cycles'],m['core_seconds']*1000))
    print('6 regression images | %.4f dB | SSIM %.6f'%(m['test_psnr_db'],m['test_ssim']))
    print('100 independent images | %.4f dB | SSIM %.6f'%(m['div100']['test_psnr_db'],m['div100']['test_ssim']))
    print('125-frame archive: RTL simulation + routed STA. Two later UART exports summarized separately. No optical capture.')
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--hardware',action='store_true',help='check files and hardware identity only')
    ap.add_argument('--strict',action='store_true',help='require identical bytes even for an XPR rewritten on open by Vivado')
    args=ap.parse_args()
    try:package(args.hardware,args.strict)
    except Exception as e:
        print('FAIL',repr(e),file=sys.stderr)
        raise
