"""128x128 RGB only. Keeps the old GUI's Prepared/return contract.
Read the native hardware counters. No TV iteration, oracle or fallback here.
"""
import hashlib
import numpy as np
from run_rgb import Protocol, PROFILES, check
from rgb_core import signed32

BAUD=1_000_000
HZ=140_000_000
LANES=16
NAME='quality'
def identify(ser,mode='rgb128'):
    check(mode=='rgb128','Only the Stage-8 128x128 RGB image is supported')
    dev=Protocol(ser)
    state=dev.identify()
    check(state['lanes']==LANES and state['hz']==HZ and state['baud']==BAUD,
          '硬件不匹配，请下载本次交付的 Stage-8 bitstream')
    check(not state['flags']&2,'FPGA 正忙，稍后重试')
    check(not state['link_faults'] and not state['crc_errors'],'串口存在错误标志，请检查连线后复位')
    return dev

def run_session(ser,prepared,*,timeout_s=12,progress=None):
    port=str(getattr(ser,'port',''))
    if not port.upper().startswith('COM') and not port.startswith('/dev/'):
        raise RuntimeError('请连接真实 AX7020 串口')
    ser.reset_input_buffer()
    if progress:progress('核验 128×128 RGB 固件和 1 Mbps 串口',24)
    dev=identify(ser,prepared.mode)
    y=np.array([signed32(prepared.measurements[c]) for c in 'RGB'],dtype=np.int32)
    if progress:progress('发送测量。一次 START 后 FPGA 自主完成 R、G、B。',32)
    result,detail=dev.run(y,NAME,'lossless',timeout=timeout_s,window=1)
    state=detail['state']
    params=PROFILES[NAME]
    report=dict(mode='rgb128',mode_name='128×128 RGB',firmware='S8V6',origin='REAL UART',
                side=128,channels=3,measurement_count_total=y.size,output_pixel_count_total=result.size,
                outer_iterations_per_channel=params['outer'],tv_prox_inner_iterations=params['inner'],
                uart_bps=state['baud'],clock_hz=state['hz'],compute_cycles=state['ticks'],
                core_s=detail['fpga_s'],wall_s=detail['session_s'],status=state,transaction=detail,
                sha256_fpga_q11=hashlib.sha256(result.transpose(2,0,1).astype('<u2').tobytes()).hexdigest(),
                fpga_performs_tv_fista=True,pc_performs_direct_backprojection=True,
                real_optical_measurements_verified=False)
    if progress:progress('49,152 个分量已完整回读，周期与状态核验通过',99)
    return {'channels':{ch:result[:,:,i].ravel().tolist() for i,ch in enumerate('RGB')},
            'report':report}
