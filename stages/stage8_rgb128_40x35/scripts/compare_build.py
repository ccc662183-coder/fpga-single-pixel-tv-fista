"""Compare an independently rebuilt .bit against the archived payload digest.
Reports differences, does not edit any .bit. Requires a completed --audit.
No custom Xilinx tools or modules required beyond the build itself.
"""
from pathlib import Path
import json,hashlib,struct,re,argparse,sys
from summarize import get_util,read,h
ROOT=Path(__file__).resolve().parents[1]
I=ROOT/'reports/implementation'

def parse_bit(p):
    data=p.read_bytes()
    pos=0
    def take(n):
        nonlocal pos
        if n<0 or n>len(data)-pos:raise ValueError('invalid field length')
        out=data[pos:pos+n]
        pos+=n
        return out
    def n16():return struct.unpack('>H',take(2))[0]
    if take(n16())!=b'\x0f\xf0\x0f\xf0\x0f\xf0\x0f\xf0\x00' or n16()!=1:
        raise ValueError('unexpected bitstream preamble')
    header={}
    for tag in 'abcde':
        if take(1)!=tag.encode():raise ValueError('unexpected field '+tag)
        if tag=='e':
            length=struct.unpack('>I',take(4))[0]
            payload=take(length)
            if pos!=len(data) or length==0:raise ValueError('inconsistent payload')
            return dict(header=header,bytes=len(data),sha256=h(p),payload_bytes=length,
                        payload_sha256=hashlib.sha256(payload).hexdigest())
        header[tag]=take(n16()).rstrip(b'\x00').decode('ascii')

def timing(p):
    s=read(p)
    row=re.search(r'WNS\(ns\).*WPWS\(ns\).*\n[^\n]*\n([^\n]+)',s)[1]
    keys='wns tns setup_failed setup_total whs ths hold_failed hold_total wpws tpws pw_failed pw_total'.split()
    return dict(zip(keys,map(float,row.split()),strict=True))

def compare(path):
    base=json.loads(read(I/'manifest.json'))
    new=json.loads(read(path/'manifest.json'))
    assert not new['edited_while_building'] and new['vivado_status']==0
    assert all(base[k]==new[k] for k in ['part','lanes','mhz','gated','strategy'])
    assert all(new['sources'].get(f)==v==h(ROOT/f) for f,v in base['sources'].items())
    for k in new['sources']:
        if k not in base['sources']:
            assert k.startswith('scripts/') and not k.endswith(('.sv','.v','.xdc','.hex','.mem')),k
    assert set(base['sources'])==set(new['sources'])
    archived=json.loads(read(ROOT/'reports/rebuild/comparison.json'))['delivered']
    built=parse_bit(path/(new['tag']+'.bit'))
    assert archived['sha256']==base['bit_sha256'] and built['sha256']==new['bit_sha256']
    assert all(archived['header'][k]==built['header'][k] for k in 'ab')
    result=read(path/'console.log')
    assert f"BUILD_PASS {new['tag']} 4 140 1" in result
    assert not re.search(r'^(ERROR|CRITICAL WARNING):',result,re.M)
    assert 'unrouted=0 errors=0' in result
    assert 'PASS postroute' in read(path/'audit/console.log')
    assert 'All user specified timing constraints are met.' in read(path/'timing.rpt')
    t=timing(path/'timing.rpt')
    assert min(t[k] for k in ('wns','whs','wpws'))>=0
    assert max(abs(t[k]) for k in ('tns','ths','tpws','setup_failed','hold_failed','pw_failed'))==0
    out=dict(part=new['part'],mhz=new['mhz'],tag=new['tag'],shared_build_inputs=len(base['sources']),
             note='Snapshot includes RTL, XDC, ROM data, build.py, build.tcl and impl.tcl. Compare every build input.',
             delivered=archived,rebuilt=built,
             payload_equal=archived['payload_sha256']==built['payload_sha256'],
             equal_entire_bit=archived['sha256']==built['sha256'],
             equal_timing=timing(I/'timing.rpt')==t,
             equal_utilization=get_util(I/'utilization.rpt')==get_util(path/'utilization.rpt'),
             timing_ns=t,routed=get_util(path/'utilization.rpt'))
    print(json.dumps(out,indent=2))
    if not out['payload_equal']:print('Different FPGA data. Check build environment, directives and reports.')
    return out

if __name__=='__main__':
    if not __debug__:raise RuntimeError('do not run with python -O')
    p=argparse.ArgumentParser()
    p.add_argument('folder',type=Path,help='build/<tag> from scripts/rebuild.py --audit')
    p.add_argument('--save',type=Path)
    p.add_argument('--require-identical',action='store_true')
    a=p.parse_args()
    report=compare(a.folder)
    if a.save:
        with a.save.open('x',encoding='utf8') as f:json.dump(report,f,indent=2);f.write('\n')
    if a.require_identical and not all(report[i] for i in ['payload_equal','equal_timing','equal_utilization']):sys.exit(2)
