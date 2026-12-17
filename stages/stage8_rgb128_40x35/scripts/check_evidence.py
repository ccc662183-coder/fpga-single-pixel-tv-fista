"""Check the previous preset comparison and implementation artifacts with stdlib.
Does not rerun Vivado, read external photos or need access to a board.
"""
import csv,hashlib,json,math,re,sys
from pathlib import Path
from compare_build import timing, get_util
ROOT=Path(__file__).resolve().parents[1]
R=ROOT/'reports'
I=R/'implementation'
V=R/'verification'
P=R/'parent'
B=R/'rebuild'
H=P/'recheck100'
def read(p):return p.read_text(encoding='utf8',errors='replace')
def rows(p):return list(csv.DictReader(read(p).splitlines()))
def js(p):return json.loads(read(p))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def check(c,msg):
    if not c:raise ValueError(msg)
def hash_log(name):return {n:h for h,n in re.findall(r'^([0-9a-f]{64})\s+(\S+)',read(name),re.M)}
def parent_check():
    old=js(P/'manifest.json')['sources']
    new=js(I/'manifest.json')['sources']
    table=rows(R/'rtl_changes.csv')
    check(len(table)==34 and {r['file'] for r in table}=={n for n in new if not n.startswith('scripts/')},'hardware source coverage')
    mods=[]
    for r in table:
        f=r['file']
        check(old[f]==r['Stage8_RGB128_sha256'] and sha(ROOT/f)==new[f]==r['Stage8_RGB128_40x35_sha256'],f)
        label='identical' if old[f]==new[f] else 'changed'
        check(label==r['status'],f)
        if label=='changed':mods.append(f)
    check(sorted(mods)==['rtl/rgb128_link.sv','rtl/rgb128_top.sv','rtl/s8_engine.sv'],'unexpected hardware difference')
    h0,h1=hash_log(P/'selected_compile.log'),hash_log(H/'compile.log')
    check(h0==h1 and len(h0)>10 and 'sim/engine_vl.cpp' in h1,'prior RTL replay identity')
    for path,v in old.items():
        if path.startswith('rtl/s8') and path.endswith('.sv'):check(h0.get(path)==v,path)
    check('PASS vl batch frames=19 components=933888 guards=0 result=OK' in read(P/'selected_rtl.log'),'parent selection')
    check('PASS vl batch frames=100 components=4915200 guards=0 result=OK' in read(H/'rtl.log'),'parent holdout')
    check(sha(ROOT/'experiments/PROTOCOL.md')==js(ROOT/'experiments/frozen.json')['hash_original_protocol'],'evaluation protocol')
    scores=rows(H/'paired_rtl.csv')
    after=rows(R/'div100/quality.csv')
    check(len(scores)==len(after)==100,'comparison table')
    oldlog=read(H/'rtl.log')
    newlog=read(V/'div100_rtl.log')
    oldjobs=read(H/'jobs.txt').splitlines()
    newjobs=read(V/'div100_jobs.txt').splitlines()
    check(len(oldjobs)==len(newjobs)==100,'job count')
    for i,(d,r) in enumerate(zip(scores,after,strict=True),801):
        k='div%04d'%i
        check(d['image']==r['image']==k,k)
        check(d['old_rtl_sha256']==r['parent_sha'] and d['new_rtl_sha256']==r['rtl_chw_u16le_sha256'],k+' hashes')
        check(d['measurement_sha256']==r['meas_sha256'],k+' measurement')
        for j,c,b,t,x in [('old',1006875,'parent_',oldlog,oldjobs),('new',4570395,'',newlog,newjobs)]:
            check(int(d[j+'_gold_matches'])==49152 and int(d[j+'_cycles'])==c,k+' '+j+' counts')
            check(x[i-801]==f'inputs/{k} quality 3 {c} 40',k+' '+j+' job')
            check(t.count(f'PASS vl inputs/{k} quality {c} 49152 ')==1,k+' '+j+' log')
            for m in ('psnr_db','ssim'):
                check(abs(float(d[j+'_'+m])-float(r[b+m]))<1e-9,k+' '+m)
    print('PASS hardware comparison, 34 files, 3 RTL changes, 100 same-input paired RTL captures')
def display_check():
    data=js(H/'display_delta.json')
    per=rows(H/'display_delta.csv')
    check([r['image'] for r in per]==[f'div{i:04d}' for i in range(801,901)],'display cases')
    for group,n in [('components',4915200),('pixels_using_maximum_channel_delta',1638400)]:
        d=data[group]
        hist=d['histogram']
        check(n==d['total']==sum(hist) and min(hist)>=0 and len(hist)<=256,'display histogram')
        check(d['max_delta']==len(hist)-1==max(int(r['max_level_delta']) for r in per),'display peak')
        check(d['unchanged']==hist[0] and d['le_one']==sum(hist[:2]) and d['le_two']==sum(hist[:3]),group+' bins')
        check(math.isclose(d['mean_abs_levels'],sum(i*a for i,a in enumerate(hist))/n),group+' mean')
        comp='components' if group=='components' else 'pixels'
        check(sum(int(r['same_'+comp]) for r in per)==d['unchanged'],group+' zero')
        check(sum(int(r[comp+'_over_two']) for r in per)+d['le_two']==n,group+' two')
    check(sum(int(r['components_over_one']) for r in per)+data['components']['le_one']==4915200,'component difference')
    check(math.isclose(sum(float(r['mae_levels']) for r in per)/100,data['components']['mean_abs_levels']),'component mean')
    print('PASS display histogram and per-image comparison, %.4f%% of RGB channels within 1 display level'%(data['components']['le_one']*100/4915200))
def replay_check():
    x=read(V/'div100_numpy.log')
    m=re.findall(r'^MATCH (div\d{4}) ([a-f0-9]{64}) ([a-f0-9]{64}) ',x,re.M)
    want=[(r['image'],r['old_rtl_sha256'],r['new_rtl_sha256']) for r in rows(H/'paired_rtl.csv')]
    check(len(m)==100 and m==want and 'PASS Stage8_RGB128 quality 40x6 RTL capture' in x,'independent 100-pair NumPy audit')
    s=read(V/'host_offline.log')
    check('PASS offline rehearsal, 9 frames, 442368 decoded components' in s and s.count('PASS offline RTL replay ')==9,'host fixture')
    check('PASS additional mask stress: 6 frames, 294912' in s and 'PASS RGB128 GUI initialization' in s,'stress, GUI')
    check('PASS relocated inputs 36' in read(V/'ide/open.log') and 'OUTER channel=0 k=1 ticks=40079' in read(V/'ide/entry.log'),'IDE relocation')
    print('PASS paired NumPy hashes, offline host replay, mask cases, IDE startup')
def implementation_check():
    rpt=js(B/'comparison.json')
    first=js(I/'manifest.json')
    second=js(B/'manifest.json')
    check(first['sources']==second['sources'] and len(first['sources'])==rpt['shared_build_inputs']==37,'rebuild inputs')
    check(not first['edited_while_building'] and not second['edited_while_building'],'source consistency')
    check(rpt['delivered']['sha256']==read(I/'original_bit.sha256').split()[0],'archived bitstream digest')
    check(rpt['rebuilt']['sha256']==second['bit_sha256'] and rpt['delivered']['sha256']==first['bit_sha256'],'rebuild bit hashes')
    check(rpt['payload_equal'] and rpt['delivered']['payload_sha256']==rpt['rebuilt']['payload_sha256'],'FPGA config payload')
    check(rpt['equal_timing'] and timing(I/'timing.rpt')==timing(B/'timing.rpt')==rpt['timing_ns'],'timing')
    check(rpt['equal_utilization'] and get_util(I/'utilization.rpt')==get_util(B/'utilization.rpt')==rpt['routed'],'utilization')
    for d,m in [(I,first),(B,second)]:
        s=read(d/'console.log')
        check('BUILD_PASS '+m['tag']+' 4 140 1' in s and 'unrouted=0 errors=0' in s,'build or routing')
        check(not re.search(r'^(ERROR|CRITICAL WARNING):',s,re.M),m['tag']+' error')
        for n in ('lane_16.hex','mask_16.hex','fista_beta_q15.hex','inv2048.hex'):
            check("data file '"+n+"' is read successfully" in s,n)
        a=read(d/'audit/console.log')
        pairs=re.findall(r'^PAIR from=(\w+) to=(\w+) type=(\w+) slack=([\d.-]+)',a,re.M)
        check(len(pairs)==8 and min(float(p[3]) for p in pairs)>=0 and 'PASS postroute target' in a,'postroute timing pairs')
    print('PASS archived build records agree on configuration digest, timing and resources')
def netlist_check():
    import binascii, struct
    d=R/'postroute_functional'
    info=js(d/'inputs.json')
    check(set(info['files'])=={'scripts/export_routed.tcl','sim/tb_routed.sv','scripts/route_sim.py','vivado/routed.dcp'},'netlist inputs')
    check(all(sha(ROOT/f)==digest for f,digest in info['files'].items() if f!='vivado/routed.dcp'),'post-route sources')
    check('DCP '+info['files']['vivado/routed.dcp']+' functional netlist' in read(d/'run.log'),'checkpoint record')
    check('PASS exported functional netlist' in read(d/'export.log') and
          'routed_func.v' in read(d/'xvlog.log') and 'rgb128_top' in read(d/'xvlog.log') and
          'tb_routed' in read(d/'bench.log') and 'Built simulation snapshot routed_snapshot' in read(d/'xelab.log'),
          'post-route compilation')
    check(info['netlist_sha256'] in read(d/'run.log') and 'PASS archived checkpoint remained unchanged' in read(d/'run.log'),
          'DCP netlist hash')
    # Generate expected CRCs independently of both HDL testbenches.
    identity=b'S8V6'+bytes([3,16,1,0])+struct.pack('<II',140000000,1000000)+bytes(24)
    payloads=[(0x5d,identity),(0x7f,bytes([0x52,3])),(0x7f,bytes([0x5e,3])),(0x5f,b'\x03'),(0x5d,identity)]
    expected=[]
    for i,(op,payload) in enumerate(payloads):
        seq=(0xfffe+i)&0xffff
        body=struct.pack('<BBHH',1,op,seq,len(payload))+payload
        checksum=binascii.crc_hqx(body,0xffff)
        expected.append(f'REPLY op={op:02x} sequence={seq:04x} length={len(payload)} crc={checksum:04x} verified')
    for name in ['xsim.log','rtl_control/result.log']:
        text=read(d/name)
        check(not re.search(r'^(ERROR|CRITICAL WARNING|Fatal|FATAL|FAIL)[: ]',text,re.M),'pin test failed')
        check('exit 0' in text and 'PASS routed functional top' in text and 'no SDF' in text,'pin completion')
        lines=[line for line in text.splitlines() if line.startswith(('BEGIN ','REPLY ','ID ','PASS '))]
        check(lines==info['results'] and [l for l in lines if l.startswith('REPLY ')]==expected,'functional pin CRCs')
        check(text.count('ID S8V6 mode=3 lanes=16 flags=1 Hz=140000000 baud=1000000 counters=0')==2,'identity')
    print('PASS routed DCP vs RTL top, 5 wire replies and independent CRC check. I/O only, no SDF.')
def ide_check():
    d=R/'ide_implementation'
    info=js(d/'inputs.json')
    rp=read(d/'console.log')
    files=info['sources']
    check(len(files)==36 and all(sha(ROOT/f)==h for f,h in files.items()),'IDE build inputs')
    check(all(x in rp for x in ['PROJECT_INPUTS 36 xc7z020clg400-2 rgb128_top tb_engine',
           'GENERICS LG=4 MHZ=140 BAUD=1000000 GATE=1','SYNTH_RUN synth_design Complete!',
           'IMPL_RUN route_design Complete!','PASS IDE project through route_design',
           'IDE_RESULT wns=0.373 whs=0.024 drc_errors=0 unrouted=0']), 'IDE flow checks')
    check(not re.search(r'^(ERROR|CRITICAL WARNING):',rp,re.M),'IDE transcript error')
    check(rd(d/'route_status.rpt')==rd(I/'route_status.rpt')==(88272,88272,0),'IDE routing')
    check(timing(d/'timing.rpt')==timing(I/'timing.rpt')==info['timing_ns'],'IDE timing')
    check(get_util(d/'utilization.rpt')==get_util(I/'utilization.rpt')==info['routed'],'IDE utilization')
    check('ZPS7-1' in read(d/'drc.rpt') and 'All user specified timing constraints are met.' in read(d/'timing.rpt'),'IDE STA and DRC')
    check('PASS Vivado IDE build' in read(d/'run.log') and rp.count('ROM_LOADED ')==4,'IDE ROMs')
    print('PASS independent XPR synth_1 / impl_1, 36 sources, post-route timing and resources')
def rd(p):
    s=read(p)
    return tuple(int(re.search(r'# of '+k+r'\.+\s*:\s*(\d+)',s)[1]) for k in
                 ['routable nets','fully routed nets','nets with routing errors'])
if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions required')
    parent_check();display_check();replay_check();implementation_check();ide_check();netlist_check()
    from iterations import verify
    verify()
