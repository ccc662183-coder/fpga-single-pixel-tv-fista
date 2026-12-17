"""One real AX7020 acceptance run, or offline preflight without hardware.
No simulated serial device. No reference data are sent to the core.
Runs are always saved to a new directory. An aborted run cannot produce
a passing board summary. Timing comes from native device counters.
"""
from pathlib import Path
from datetime import datetime
import json,sys,csv,statistics,time,re,argparse,math,hashlib
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'host'),str(ROOT/'experiments')]
from dataset import acquire,source,digest,TEST,readmemh
from run_rgb import Protocol,save,check
from readback import status,verify
from vivado_programmer import program,find_vivado
from verify import package

def records():
    result={r['image']:r for r in csv.DictReader((ROOT/'reports/rtl/quality.csv').open(encoding='utf8'))}
    check({k for k,v in result.items() if v['split']=='test'}==set(TEST),'test split changed')
    jobs={r['image']:r for r in json.loads((ROOT/'reports/verification/jobs.json').read_text()) if r['profile']=='quality'}
    items=[]
    for name in ('synthetic',*TEST):
        rgb=source(name)
        y=acquire(rgb)
        check(rgb.shape==(128,128,3) and y.shape==(3,4096),'input dimensions')
        check(jobs[name]['rgb_sha']==digest(rgb) and digest(y.astype('<i4'))==result[name]['meas_sha256'],'input version mismatch '+name)
        items.append((name,rgb,y,result[name]))
    return [items[0]]*3+items[1:]

def compare_capture(name,obs,transaction,expected):
    status(transaction)
    check(obs.shape==(128,128,3) and np.issubdtype(obs.dtype,np.integer) and
          obs.min()>=0 and obs.max()<=2048,'invalid component data')
    check(transaction['transport']=='lossless' and transaction['window']==1,'unexpected transport')
    check(transaction['measured_input_sha256']==expected['meas_sha256'],'measurement hash mismatch')
    output=digest(obs.transpose(2,0,1).astype('<u2'))
    check(output==expected['rtl_chw_u16le_sha256'],'board output differs from RTL '+name)
    for i,ch in enumerate('RGB'):
        check(transaction['output_sha256'][ch]==digest(obs[:,:,i].astype('<u2')),'channel hash mismatch')
    if name=='synthetic':
        check(np.array_equal(obs.transpose(2,0,1).ravel(),readmemh(ROOT/'data/quality.mem',16)),'built-in golden mismatch')
    return output

def aggregate(rows):
    check([x['image'] for x in rows]==['synthetic']*3+list(TEST),'missing, unexpected or reordered trials')
    check(all(x['ticks']==4570395 and x['clock_hz']==140000000 and x['matched']==49152 for x in rows),'cycles or output count')
    check(all(math.isfinite(x['session_s']) and x['session_s']>=x['ticks']/x['clock_hz'] for x in rows),'session time')
    check(len({x['output_sha256'] for x in rows[:3]})==1,'three readings differ')
    held=rows[3:]
    check(all(x['split']=='test' for x in held),'historical regression split')
    ht=[x['session_s'] for x in held]
    return dict(rgb_frames=len(rows),components=sum(x['matched'] for x in rows),
                synthetic_identical_trials=3,test_images=len(held),test_psnr_db=statistics.mean(x['psnr_db'] for x in held),
                test_ssim=statistics.mean(x['ssim'] for x in held),clock_hz=rows[0]['clock_hz'],
                frame_cycles=rows[0]['ticks'],frame_ms=1000*rows[0]['ticks']/rows[0]['clock_hz'],
                test_session_s=dict(min=min(ht),median=statistics.median(ht),max=max(ht)))

def write_json(p,d):
    with p.open('x',encoding='utf8') as f:json.dump(d,f,ensure_ascii=False,indent=2,allow_nan=False);f.write('\n')

def select_port(value):
    import serial.tools.list_ports
    available={p.device.casefold():p for p in serial.tools.list_ports.comports()}
    check(value.casefold() in available,'serial port not found. Use python -m serial.tools.list_ports -v')
    port=available[value.casefold()]
    description=' '.join(str(x) for x in [port.description,port.hwid,port.manufacturer]).lower()
    check(not any(x in description for x in ('bluetooth','bthenum','蓝牙')),'Bluetooth port, use J10 USB UART instead')
    check(re.fullmatch(r'COM[1-9][0-9]*',port.device,re.I) or port.device.startswith('/dev/tty'),'unexpected UART device')
    return port

def run(options):
    package(True)
    items=records()
    print('PASS preflight, 3 repeated project frames and 6 historical regression images. Measurement hashes match.')
    if options.preflight:
        print('OFFLINE ONLY. No JTAG, no serial port opened, no board report.')
        return
    import serial
    port=select_port(options.port)
    bit=ROOT/'bitstreams/stage8_rgb128.bit'
    h=None
    if options.program:
        check(bit.is_file(),'Build the bitstream and run scripts/prepare_bit.py first')
        h=hashlib.sha256(bit.read_bytes()).hexdigest()
    d=ROOT/'board_runs'/('accept_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    d.mkdir(parents=True,exist_ok=False)
    print('New run',d,flush=True)
    if options.program:
        vivado=options.vivado or find_vivado()
        check(vivado,'Vivado 2019.2 was not found')
        p=program(bit,vivado)
        (d/'jtag.log').write_text(p['programmer_log_tail']+'\n',encoding='utf8')
        check('GUI_PROGRAM_OK ' in p['programmer_log_tail'],'missing JTAG status')
        time.sleep(.5)
    folders=[]
    with serial.Serial(port.device,1000000,bytesize=8,parity='N',stopbits=1,timeout=.1,write_timeout=3) as uart:
        time.sleep(.2)
        uart.reset_input_buffer()
        device=Protocol(uart)
        info=device.identify()
        check(info['lanes']==16 and info['hz']==140000000 and info['baud']==1000000,'wrong bitstream')
        check(not info['flags']&2 and not info['link_faults'] and not info['crc_errors'],'busy or previous link errors')
        device.train()
        write_json(d/'identification.json',dict(device=uart.port,response=info,echo_frames=4,
                   program_this_run=options.program,programmed_file_sha256=h if options.program else None))
        for trial,(name,rgb,y,expected) in enumerate(items,1):
            obs,tx=device.run(y,'quality','lossless',window=1)
            tx.update(source='REAL UART',simulated_measurements=True,physical_optics=False,
                      port=uart.port,trial=trial,sample=name,
                      programmed_this_run=options.program,programmed_file_sha256=h if options.program else None)
            folder=d/f'{trial:03d}_{name}'
            # Save genuine bytes before the independent check so an issue can be investigated.
            save(folder,rgb,y,obs,tx)
            compare_capture(name,obs,tx,expected)
            folders.append(folder)
            print('Read',name,tx['state']['ticks'],'cycles, identical to previously sampled RTL',flush=True)
    # There is no solver call until all actual UART results have been captured.
    rows=[]
    for (name,rgb,y,expected),folder in zip(items,folders,strict=True):
        verify(folder)
        t=json.loads((folder/'report.json').read_text(encoding='utf8'))
        data=b''.join((folder/(c+'_fpga_q11_le.bin')).read_bytes() for c in 'RGB')
        output=hashlib.sha256(data).hexdigest()
        check(output==expected['rtl_chw_u16le_sha256'],'capture changed '+name)
        for k in ('psnr_db','ssim'):
            check(abs(t['metrics'][k]-float(expected[k]))<1e-8,'metric mismatch '+name)
        rows.append(dict(image=name,split=expected['split'],trial=t['trial'],matched=49152,ticks=t['state']['ticks'],
                         clock_hz=t['state']['hz'],fpga_ms=1000*t['fpga_s'],session_s=t['session_s'],load_s=t['load_s'],read_s=t['read_s'],
                         **t['metrics'],input_sha256=t['measured_input_sha256'],output_sha256=output))
    total=aggregate(rows)
    total.update(source='AX7020 physical UART readback, simulated Hadamard measurements',optical_capture=False,
                 programmed_this_run=options.program,programmed_file_sha256=h if options.program else None,
                 port=port.device,baud=1000000,firmware='S8V6',profile='quality',reference_after_uart=True)
    with (d/'trials.csv').open('x',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader();writer.writerows(rows)
    seconds=total['test_session_s']
    note=(f"# Stage-8 128×128 RGB 板级验收\n\n"
          f"经真实 UART 回读，输入为无噪声模拟 Hadamard 测量。共 {total['rgb_frames']} 帧，"
          f"{total['components']:,} 个分量与独立 Q11 参考一致。项目示例连续三次一致。\n\n"
          f"硬件原生计数为 {total['frame_cycles']:,} 周期，按 {total['clock_hz']/1e6:g} MHz "
          f"换算为每帧 {total['frame_ms']:.6f} ms，不含串口。\n\n"
          f"六张历史回归图平均 PSNR 为 {total['test_psnr_db']:.4f} dB，SSIM 为 {total['test_ssim']:.6f}。"
          f"同组 UART 会话中位时间为 {seconds['median']:.6f} s，范围为 {seconds['min']:.6f} 至 {seconds['max']:.6f} s。"
          f"会话包含装入、命令、轮询及回传，未计 JTAG、保存、离线核验和 GUI 绘制。\n\n")
    note+=(f"同次 JTAG 下载文件 SHA-256 为 `{h}`。见 [下载日志](jtag.log)。" if options.program
           else "此次运行未在脚本内下载位流，需另外核对 JTAG 记录。")
    (d/'板级验收.md').write_text(note+'\n',encoding='utf8')
    write_json(d/'summary.json',total)
    files=sorted(f for f in d.rglob('*') if f.is_file())
    sums=''.join(hashlib.sha256(f.read_bytes()).hexdigest()+'  '+f.relative_to(d).as_posix()+'\n' for f in files)
    (d/'SHA256SUMS.txt').write_text(sums,encoding='utf8')
    print('PASS real UART plus offline validation',d)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    action=parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--preflight',action='store_true',help='offline only, no serial/JTAG')
    action.add_argument('--port',help='actual USB UART, e.g. COM10')
    parser.add_argument('--program',action='store_true',help='program the locally verified bitstream over JTAG first')
    parser.add_argument('--vivado',help='Vivado 2019.2 vivado.bat for --program')
    args=parser.parse_args()
    if args.preflight and (args.program or args.vivado):parser.error('preflight is offline')
    if args.vivado and not args.program:parser.error('specify --program when providing Vivado')
    run(args)
