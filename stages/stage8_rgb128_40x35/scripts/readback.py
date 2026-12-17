"""Validate actual hardware results read by the supplied CLI or GUI.
The checker never opens a serial port. It accepts only recorded raw bytes
and metadata, never PNG as a substitute for Q11.
"""
from pathlib import Path
import argparse, json, sys, hashlib, re, math, numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'host'),str(ROOT/'experiments')]
from run_rgb import PROFILES,expected_ticks,check,readmemh
from dataset import acquire,frozen,metrics
from oracle import reference
from evaluate import selected
def sha(a):return hashlib.sha256(a).hexdigest()
def status(transaction):
    state=transaction['state']
    check(transaction['profile']=='quality' and transaction['parameters']==PROFILES['quality'],'wrong preset')
    check(state['mode']==3 and state['lanes']==16 and state['hz']==140000000 and state['baud']==1000000,'hardware identification')
    check(state['channel']==2 and state['flags']==20 and state['mask']==7 and state['index']==39,'RGB status')
    check(state['ticks']==expected_ticks(16,'quality')==4570395 and
          all(state[c]*3==state['ticks'] for c in ['red','green','blue']),'native timing')
    check(state['error']==0 and state['link_faults']==0 and state['crc_errors']==0,'error counters, reset and retest')
    check(transaction['rgb_starts']==1 and transaction['read_replies']==384,'incomplete transaction')
    expected={'lossless':129,'legacy':198,'compact':123}
    check(transaction.get('transport') in expected and
          transaction['load_packets']==expected[transaction['transport']],'incorrect upload packet count')
    check(transaction['legacy_50mhz_ticks']==state['ticks']*50000000//state['hz'],'legacy timer')
    check(math.isclose(transaction['fpga_s'],state['ticks']/state['hz'],rel_tol=1e-12),'timer scaling')
    return state

def check_outputs(y,out):
    check(y.shape==(3,4096) and np.abs(y.astype(np.int64)).max()<=262144,'input range or shape')
    check(out.shape==(128,128,3) and np.min(out)>=0 and np.max(out)<=2048,'output range or shape')
    ref=reference(y,selected()['quality'])
    mismatch=np.flatnonzero((out!=ref).transpose(2,0,1))
    check(not len(mismatch),f'mismatch {len(mismatch)}, first in CHW {mismatch[:1]}')

def verify(d):
    d=Path(d)
    gui=(d/'board_report.json').is_file()
    r=json.loads((d/('board_report.json' if gui else 'report.json')).read_text(encoding='utf8'))
    check(r.get('origin' if gui else 'source')=='REAL UART','only actual UART records are accepted')
    result=inspect_capture(d,r,gui)
    print('PASS recorded UART readback vs NumPy, 49152/49152; native cycles',4570395)
    return result

def inspect_capture(d,r,gui):
    """Numeric/content verification only. verify() separately enforces provenance."""
    transaction=r['transaction'] if gui else r
    state=status(transaction)
    if gui:
        check(r['firmware']=='S8V6' and r['status']==state and r['compute_cycles']==state['ticks'],'GUI status')
        checks={}
        for line in (d/'SHA256SUMS.txt').read_text(encoding='utf8').splitlines():
            digest,rel=line.split('  ',1)
            file=(d/rel).resolve()
            check(file.is_relative_to(d.resolve()) and sha(file.read_bytes())==digest,'GUI file '+rel)
            checks[rel]=digest
        check('board_report.json' in checks and all(f'{ch}_fpga_q11_le.bin' in checks for ch in 'RGB'),'GUI file list')
        y=np.stack([readmemh(d/'measurements'/(c+'_measurements_q11_s32.mem'),32) for c in 'RGB'])
    else:
        y=np.fromfile(d/'measurements_s32_q11_le.bin',dtype='<i4').reshape(3,4096)
    check(y.shape==(3,4096) and sha(y.astype('<i4').tobytes())==transaction['measured_input_sha256'],'input integrity')
    data=[]
    for c in 'RGB':
        block=(d/f'{c}_fpga_q11_le.bin').read_bytes()
        check(len(block)==32768 and sha(block)==transaction['output_sha256'][c],c+' output integrity')
        data.append(np.frombuffer(block,dtype='<u2').reshape(128,128))
    out=np.stack(data,axis=-1)
    check(np.max(out)<=2048,'output exceeds Q11 interval')
    if gui:
        check(r['sha256_fpga_q11']==sha(out.transpose(2,0,1).astype('<u2').tobytes()),'combined hash')
    if gui and r.get('jtag_programmed_this_run'):
        check(r['bitstream_sha256']==(ROOT/'bitstreams/stage8_rgb128.bit.sha256').read_text().split()[0],'downloaded hash')
        check('jtag.log' in checks and 'GUI_PROGRAM_OK ' in (d/'jtag.log').read_text(encoding='utf8'),'missing JTAG result')
    # Computes an independent oracle only after the transaction is over.
    check_outputs(y,out)
    if not gui and r.get('golden_checked'):
        check(r['matched']==49152 and r['first_mismatch_ch_major'] is None,'CLI golden metadata')
    f=d/('original_input.png' if gui else 'source.png')
    if f.is_file():
        raw=frozen.image_u8(f,128,True)
        check(np.array_equal(acquire(raw),y),'inconsistent input image and measurements')
        observed=metrics(raw,out)
        for k in ('psnr_db','ssim'):
            if np.isfinite(observed[k]):
                check(math.isclose(r['metrics'][k],observed[k],rel_tol=1e-8,abs_tol=1e-8),'recorded '+k)
            else:
                check(k=='psnr_db' and r['metrics'].get('zero_mse') and r['metrics'][k] is None,'zero MSE')
        print('Metrics',observed)
    elif not gui or r.get('source_kind')=='image':
        raise ValueError('missing stored input image')
    return transaction['measured_input_sha256'],transaction['output_sha256'],transaction['session_s']

def series(folder,expect=None):
    if (folder/'report.json').exists() or (folder/'board_report.json').exists():
        runs=[folder]
    else:
        runs=sorted(f for f in folder.glob('*_quality') if f.is_dir() and re.fullmatch(r'[0-9]+_quality',f.name))
        check(runs and all(int(f.name.split('_')[0])==i for i,f in enumerate(runs,1)),'missing or incomplete trials')
    check(expect is None or len(runs)==expect,'unexpected trial count')
    values=[verify(d) for d in runs]
    check(all(v[:2]==values[0][:2] for v in values),'trials have different inputs or outputs')
    times=[v[2] for v in values]
    check(all(math.isfinite(t) and t>=4570395/140000000 for t in times),'session timing')
    print(f'PASS {len(runs)} record(s). Session time min/median/max (s):',min(times),float(np.median(times)),max(times))
    print('The report provenance still requires a real board and the corresponding JTAG log.')
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('folder',type=Path)
    p.add_argument('--expect',type=int,help='expected number of identical trials')
    a=p.parse_args()
    series(a.folder,a.expect)
