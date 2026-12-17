"""Extract the final configuration from actual Vivado and RTL reports.
No hard-coded resource or timing entries. Run at release root.
"""
from pathlib import Path
import hashlib,json,re,csv,sys,math,argparse
ROOT=Path(__file__).resolve().parents[1]
R=ROOT/'reports'
I=R/'implementation'
V=R/'verification'
Q=R/'rtl'
def val(text,pattern,typ=float):
    m=re.search(pattern,text,re.M)
    if not m:raise ValueError('Missing evidence: '+pattern)
    return typ(m.group(1))
def read(f):return f.read_text(encoding='utf-8',errors='replace')
def h(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def get_util(fn):
    text=read(fn)
    table={}
    for k,name in [('LUT','Slice LUTs'),('FF','Slice Registers'),('BRAM','Block RAM Tile'),('DSP','DSPs'),('LUT_memory','LUT as Memory')]:
        x=re.search(r'^\|\s*'+name+r'\*?\s*\|\s*([\d.]+)\s*\|\s*\d+\s*\|\s*(\d+)\s*\|\s*([\d.]+)\s*\|',text,re.M)
        if x is None:raise KeyError(name)
        used,available,pct=map(float,x.groups())
        assert abs(100*used/available-pct)<.0051
        table[k]=dict(used=used,capacity=int(available),pct=pct)
    return table

def extract():
    m=json.loads(read(I/'manifest.json'))
    assert m['vivado_status']==0 and m['gated'] and not m['edited_while_building']
    assert m['part']=='xc7z020clg400-2' and m['lanes']==16 and m['mhz']==140
    assert (m['outer'],m['inner'],m['firmware'],m['profile'])==(40,35,'S8V6','quality')
    for name,hashval in m['sources'].items():assert h(ROOT/name)==hashval,name
    assert m['bit_sha256']==read(I/'original_bit.sha256').split()[0]
    build=read(I/'console.log')
    assert 'BUILD_PASS '+m['tag']+' 4 140 1' in build
    assert 'unrouted=0 errors=0' in build and not re.search(r'^(ERROR|CRITICAL WARNING):',build,re.M)
    timing=read(I/'timing.rpt')
    assert 'All user specified timing constraints are met.' in timing
    t=re.search(r'WNS\(ns\).*WPWS\(ns\).*\n[^\n]*\n([^\n]+)',timing)[1]
    keys='wns tns setup_failed setup_total whs ths hold_failed hold_total wpws tpws pw_failed pw_total'.split()
    t=dict(zip(keys,map(float,t.split()),strict=True))
    assert min(t['wns'],t['whs'],t['wpws'])>=0 and t['tns']==t['ths']==t['tpws']==0
    for key in ('setup','hold','pw'):assert t[key+'_failed']==0 and t[key+'_total']>0
    for name in ['raw_core','raw_link']:
        assert val(timing,r'^\s*'+name+r'\s+\{.*\}\s+[\d.]+\s+([\d.]+)')==m['mhz']
    routes=read(I/'route_status.rpt')
    nets=val(routes,r'# of routable nets\.+\s*:\s*(\d+)',int)
    assert nets==val(routes,r'# of fully routed nets\.+\s*:\s*(\d+)',int)>0
    assert val(routes,r'# of nets with routing errors\.+\s*:\s*(\d+)',int)==0
    power=read(I/'power.rpt')
    total=val(power,r'Total On-Chip Power \(W\)\s*\|\s*([\d.]+)')
    dynamic=val(power,r'Dynamic \(W\)\s*\|\s*([\d.]+)')
    assert 'PASS postroute' in read(I/'audit/console.log')
    assert 'No valid timing exceptions found' in read(I/'audit/exceptions.rpt')
    assert 'All paths are Safely Timed' in read(I/'audit/cdc.rpt')
    a=json.loads(read(Q/'summary.json'))
    assert a['lanes']==m['lanes'] and a['clock_hz']==m['mhz']*10**6
    assert a['profile']=='quality' and not a['board_tested']
    xs=read(V/'xsim_quality.log')
    assert 'PASS engine quality 49152/49152 RGB trace' in xs
    pairs=re.findall(r'^OUTER channel=(\d) k=(\d+) ticks=(\d+)',xs,re.M)
    assert len(pairs)==120
    fline=next(line for line in xs.splitlines() if line.startswith('PROFILE mode=quality'))
    d={k:int(s) for k,s in re.findall(r'(\w+)=(\d+)',fline)}
    z=json.loads(read(ROOT/'experiments/selection.json'))
    c=z['profiles']['quality']
    assert c['outer']==d['K']==40 and c['inner']==d['T']==35
    assert d['total']==a['frame_cycles']==d['wall']==3*d['plane']
    n=16384//a['lanes']
    latency=n-1+4+3*10
    init=17+latency+n
    steps=2*latency+c["inner"]*n+27
    projection=2*latency+12
    assert d['plane']==init+40*steps+projection+1
    for i,row in enumerate(pairs):
        assert tuple(map(int,row))==(i//40,i%40+1,(i//40)*d['plane']+init+(i%40+1)*steps)
    assert d['tv_busy']==120*((c["inner"]+1)*n+8) and d['fwht_groups']==249*n
    uart=read(V/'uart_final.log')
    assert 'PASS UART lanes=16 mode=3 MHz=140 Mbps=1 compact=2' in uart and 'matched=49152' in uart
    assert val(uart,r'WIRE_DONE ticks=\s*(\d+)',int)==d['total']
    assert 'PASS UART smoke 140 MHz 1 Mbps' in read(V/'xsim_smoke.log')
    gate=read(V/'xsim_gated.log')
    assert 'PASS gated TOP MMCM BUFGCE quality ticks=4570395 wall=4570395 starts=1 matched=49152' in gate
    assert 'WORK fwht=249 tv_starts=120 inner_sweeps=4200 projected_pairs=68812800 output_samples=49152' in xs
    assert 'PASS UART lanes=16 mode=3 MHz=140 Mbps=1 compact=2' in uart
    assert d['total']==4570395 and d['plane']==1523465 and steps==37981
    for row in csv.DictReader((Q/'quality.csv').open()):
        assert int(row['matched'])==49152 and int(row['cycles'])==a['frame_cycles']
    qs=list(csv.DictReader((Q/'quality.csv').open()))
    cs=[r for r in qs if r['split']=='test']
    assert len(qs)==25 and len(cs)==6 and len([k for k in qs if k['split']=='mask'])==6
    for key in ['psnr_db','ssim']:
        assert math.isclose(sum(float(r[key]) for r in cs)/len(cs),a['test_'+key],abs_tol=1e-10)
    assert 'PASS vl batch frames=25 components=1228800 guards=0 result=OK' in read(V/'rtl.log')
    old=json.loads(read(R/'parent/performance.json'))
    assert old['parameters']['inner']==6 and old['frame_cycles']==1006875 and old['clock_hz']==a['clock_hz']
    assert all(old['parameters'][k]==v for k,v in c.items() if k!='inner')
    assert 'K=40 T=6 plane=335625 total=1006875 wall=1006875' in read(R/'parent/xsim_quality.log')
    paired=json.loads(read(R/'algorithm/comparison.json'))
    assert paired['selection_hash']==h(ROOT/'experiments/selection.json')
    ht=json.loads(read(R/'div100/summary.json'))
    assert ht['rtl_test_count']==ht['rtl_frames']==100 and ht['rtl_components']==4915200
    assert 'PASS vl batch frames=100 components=4915200 guards=0 result=OK' in read(V/'div100_rtl.log')
    g=16384*3*c['outer']*c['inner']
    a.update(part=m['part'],clock_mhz=m['mhz'],parameters=c,bitstream_sha256=m['bit_sha256'],
        timing_ns=t,fully_routed=nets,drc_warnings=val(read(I/'drc.rpt'),r'Violations found:\s*(\d+)',int),
        methodology_advisories=val(read(I/'methodology.rpt'),r'Violations found:\s*(\d+)',int),
        vectorless_power_W=dict(total=total,dynamic=dynamic,static=val(power,r'Device Static \(W\)\s*\|\s*([\d.]+)')),
        synthesis=get_util(I/'synth_util.rpt'),routed=get_util(I/'utilization.rpt'),RTL=d,
        per_plane=dict(init=init,cycles_per_outer=steps,final_dc=projection,retire=1),
        TV_projections=g,core_seconds=d['total']/a['clock_hz'],equivalent_frames_per_compute_second=a['clock_hz']/d['total'],
        RGB_pixels_per_compute_second=16384*a['clock_hz']/d['total'],
        projections_per_compute_second=g*a['clock_hz']/d['total'],
        FWHT_transforms=d['fwht_groups']//n,
        FWHT_butterflies=(d['fwht_groups']//n)*8192*14,
        FWHT_add_sub=(d['fwht_groups']//n)*16384*14,
        TV_full_dual_sweeps=c['inner']*c['outer']*3,
        TV_primal_evaluations=(c['inner']+1)*c['outer']*3*16384,
        projection_slot_use=g/(a['lanes']*d['total']),
        native_firmware=m['firmware'],
        core_time_note='RTL clocks / post-route frequency. Excludes UART, optics and host.',
        prior_40x6=dict(cycles=old['frame_cycles'],projections=old['TV_projections'],
            psnr_test=old['test_psnr_db'],ssim_test=old['test_ssim'],routed=old['routed'],
            workload_ratio=g/old['TV_projections'],cycle_ratio=d['total']/old['frame_cycles'],
            projection_throughput_ratio=(g/d['total'])/(old['TV_projections']/old['frame_cycles'])),
        div100=ht,rtl_frames_total=ht['rtl_frames']+a['rtl_frames'],rtl_components_total=ht['rtl_components']+a['rtl_components'])
    assert a['TV_projections']==68812800 and a['FWHT_transforms']==249
    assert a['rtl_frames_total']==125 and a['rtl_components_total']==6144000
    return a
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--write',action='store_true',help='write a recomputed copy under build/')
    a=p.parse_args()
    r=extract()
    f=R/'performance.json'
    if a.write:
        f=ROOT/'build/performance.json'
        f.parent.mkdir(exist_ok=True)
        f.write_text(json.dumps(r,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    else:assert r==json.loads(read(f))
    print('PASS extracted implementation, XSim, Verilator and fixed-point evidence')
    print('core_ms',1000*r['core_seconds'],'test_PSNR',r['test_psnr_db'],'SSIM',r['test_ssim'])
