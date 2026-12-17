"""Recheck original GUI recordings locally and export only non-image statistics.
Input order determines anonymous row numbers. Never scans the serial bus.
Run from the stage root. No output is written until every record passes.
"""
import argparse
import csv
import json
from pathlib import Path

from readback import verify, check


def summarize(folder, index):
    report = json.loads((folder/'board_report.json').read_text(encoding='utf8'))
    check(report['source_kind']=='image' and report['origin']=='REAL UART', 'expected a GUI UART capture')
    check(not report['real_optical_measurements_verified'], 'unexpected optical provenance')
    _, _, elapsed = verify(folder)
    tx = report['transaction']
    s = tx['state']
    check(report['output_pixel_count_total']==49152 and report['measurement_count_total']==12288, 'RGB sizes')
    check(report['outer_iterations_per_channel']==40 and report['tv_prox_inner_iterations']==35, 'unexpected iterations')
    check(report['clock_hz']==s['hz'] and report['uart_bps']==s['baud'], 'clock or baud mismatch')
    return dict(sample=index,firmware=report['firmware'],clock_hz=s['hz'],baud=s['baud'],
                outer=40,inner=35,lanes=s['lanes'],starts=tx['rgb_starts'],load_packets=tx['load_packets'],
                read_replies=tx['read_replies'],red=s['red'],green=s['green'],blue=s['blue'],
                cycles=s['ticks'],core_ms=round(1000*s['ticks']/s['hz'],6),session_s=round(elapsed,6),
                crc_errors=s['crc_errors'],link_faults=s['link_faults'],error=s['error'],
                flags=s['flags'],channel=s['channel'],mask=s['mask'],last_index=s['index'],
                offline_q11_matched=49152,jtag_programmed_this_run=int(report['jtag_programmed_this_run']),
                bitstream_hash_recorded=int(bool(report.get('bitstream_sha256'))))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folders', type=Path, nargs='+')
    parser.add_argument('--out', type=Path, default=Path('build/readbacks.csv'))
    args=parser.parse_args()
    check(len(set(f.resolve() for f in args.folders))==len(args.folders),'duplicate folder')
    rows=[summarize(d,k) for k,d in enumerate(args.folders,1)]
    args.out.parent.mkdir(exist_ok=True,parents=True)
    with args.out.open('x',encoding='ascii',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    print('PASS local recheck',len(rows),'GUI records. Summary only, raw measurements not exported.')
