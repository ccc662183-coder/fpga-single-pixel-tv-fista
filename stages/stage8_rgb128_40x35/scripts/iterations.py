"""Build a compact FISTA tick ledger using the recorded OUTER events.
No command here invokes synthesis, simulation or the serial interface.
"""
from pathlib import Path
import csv, io, re, argparse

ROOT = Path(__file__).resolve().parents[1]
R = ROOT/'reports'
V = R/'verification'
OUT = V/'iterations.csv'
def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def parse(path, inner):
    s = path.read_text(encoding='utf-8',errors='replace')
    require('PASS engine quality 49152/49152 RGB trace f/x/z=1966080 each' in s, 'incomplete trace')
    require(not re.search(r'^(ERROR:|Fatal:|FATAL:|FAIL )',s,re.M), 'failed trace')
    fields = dict((k,int(v)) for k,v in re.findall(r'(\w+)=(\d+)',
                  next(l for l in s.splitlines() if l.startswith('PROFILE mode=quality '))))
    require(fields['lanes']==16 and fields['K']==40 and fields['T']==inner,'unexpected iteration parameters')
    plane = fields['plane']
    require(fields['total']==fields['wall']==plane*3,'wall and channel counters')
    events = [tuple(map(int, row)) for row in re.findall(r'^OUTER channel=(\d+) k=(\d+) ticks=(\d+)', s, re.M)]
    require(len(events)==120 and [(ch,k) for ch,k,_ in events]==[(ch,k) for ch in range(3) for k in range(1,41)],
            '120 ordered outer events required')
    # Only differences from k=2 onwards are directly observable iteration lengths.
    deltas = {t-events[i-1][2] for i,(_,k,t) in enumerate(events) if k>1}
    require(len(deltas)==1,'variable update schedule')
    stride = deltas.pop()
    initial = events[0][2]-stride
    tail = plane-events[39][2]
    require((initial,tail)==(2098,2127),'inconsistent initial or final overhead')
    for i,(ch,k,tick) in enumerate(events):
        require(tick==plane*ch+initial+stride*k,'unexpected OUTER tick '+str(i))
    require(stride == 2*1057+1024*inner+27,'loop count vs stride')
    return events, plane, stride

def render():
    prev, p0, d0 = parse(R/'parent/xsim_quality.log',6)
    current, p1, d1 = parse(V/'xsim_quality.log',35)
    require(d1-d0==29*1024 and 40*(d1-d0)==p1-p0,'TV write count increment')
    require(3*p0==1006875 and 3*p1==4570395,'frame ticks')
    mem = io.StringIO()
    w = csv.writer(mem,lineterminator='\n')
    w.writerow(['channel','outer_1based','frame_tick_40x35','channel_tick_40x35',
                'frame_tick_40x6','channel_tick_40x6','extra_channel_cycles','extra_frame_cycles'])
    for (ch,k,tick),(ch0,k0,old) in zip(current,prev,strict=True):
        require((ch,k)==(ch0,k0),'mismatched event')
        w.writerow(['RGB'[ch],k,tick,tick-ch*p1,old,old-ch*p0,k*(d1-d0),tick-old])
    print('PASS 120 matched OUTER events, period',d0,'->',d1,'cycles, extra per frame',3*(p1-p0))
    return mem.getvalue()

def verify():
    expected = render()
    require(OUT.read_text(encoding='ascii')==expected,'iterations.csv does not match both traces')
    s = (V/'xsim_gated.log').read_text(encoding='utf8',errors='replace')
    t = [tuple(map(int,row)) for row in re.findall(
        r'^CLOCK completed channel=(\d+) count=(\d+) wall=(\d+) edges=(\d+)',s,re.M)]
    require(t==[(i,)+((i+1)*1523465,)*3 for i in range(3)],'gated clock count differs from total')
    require(re.findall(r'^CLOCK output channel=(\d+) rows=128',s,re.M)==list('012'),'response rows')
    require(re.findall(r'^CLOCK loaded channel=(\d+)',s,re.M)==list('012'),'channel loads')
    require('PASS gated TOP MMCM BUFGCE quality ticks=4570395 wall=4570395 starts=1 matched=49152 packets=523 byte interface, no PHY' in s,
            'missing gated integration pass')
    require(re.search(r'^IDLE_CHECK .*requests=\s*140 replies=\s*523 state=\s*0 running=0 ce=0 pkt=0 ready=1',s,re.M),
            'gated top did not return to idle')
    w = (V/'uart_final.log').read_text(encoding='utf8',errors='replace')
    require(re.findall(r'^WIRE_DONE ticks=\s*(\d+) wall=\s*(\d+)',w,re.M)==[('4570395','4570395')],
            '1 Mbps UART wrapper cycle count')
    require('packets=544 matched=49152' in w,'UART response count')
    print('PASS one START, three gated channel boundaries, 384 returned rows and wire-level cycle count')
if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--write',action='store_true',help='write a new ledger in build/ only')
    if p.parse_args().write:
        f=ROOT/'build/iterations.csv'
        f.parent.mkdir(parents=True,exist_ok=True)
        result=render()
        with f.open('x',encoding='ascii',newline='') as out:
            out.write(result)
        print(f)
    else:
        verify()
