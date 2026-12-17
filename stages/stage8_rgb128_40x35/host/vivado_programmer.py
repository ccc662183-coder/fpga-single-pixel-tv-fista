#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Vivado JTAG programming from the GUI; single 128x128 RGB release."""
from __future__ import annotations
from pathlib import Path
import os
import shutil
import subprocess
from typing import Callable

ROOT=Path(__file__).resolve().parent


def find_vivado()->str:
    for candidate in (shutil.which('vivado.bat'),shutil.which('vivado'),
                      r'C:\Xilinx\Vivado\2019.2\bin\vivado.bat',
                      r'D:\Xilinx\Vivado\2019.2\bin\vivado.bat',
                      r'C:\Xilinx\Vivado\2019.2\bin\vivado.exe'):
        if candidate and Path(candidate).is_file():return str(Path(candidate))
    return ''


def program(bitfile:Path|str,vivado:str,progress:Callable[[str],None]=print,timeout=240)->dict:
    f=Path(bitfile).expanduser().resolve()
    if not f.is_file() or f.suffix.lower()!='.bit':raise FileNotFoundError(f'请指定真实存在的 .bit 文件：{f}')
    import hashlib
    checksum=ROOT.parent/'bitstreams/stage8_rgb128.bit.sha256'
    if not checksum.is_file() or hashlib.sha256(f.read_bytes()).hexdigest()!=checksum.read_text().split()[0]:
        raise ValueError("文件校验失败，请使用本包 bitstreams 下的 stage8_rgb128.bit")
    exe=Path(vivado).expanduser()
    if not exe.is_file():
        path=shutil.which(str(vivado))
        if not path:raise FileNotFoundError(f'Vivado 程序不存在：{vivado}')
        exe=Path(path)
    cmd=[str(exe),'-mode','batch','-nojournal','-nolog','-source',str(ROOT.parent/'scripts/program_fpga.tcl'),'-tclargs',str(f)]
    progress(f'准备通过 Vivado JTAG 下载：{f.name}（{f.stat().st_size:,} bytes）')
    progress('请关闭其他占用同一 JTAG 设备的 Vivado Hardware Manager 会话。')
    # Output is collected (not streamed) so batch logs cannot deadlock on pipes.
    flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
    try:
        completed=subprocess.run(cmd,capture_output=True,text=True,errors='replace',timeout=timeout,
                                 cwd=str(ROOT),creationflags=flags)
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError(f'Vivado JTAG 编程超时（{timeout}s），请检查下载器与开发板供电') from exc
    output=(completed.stdout or '')+'\n'+(completed.stderr or '')
    logtail='\n'.join(s for s in output.splitlines() if 'GUI_PROGRAM_' in s)
    logtail+='\n'+'\n'.join(output.splitlines()[-35:])
    for s in output.splitlines():
        if ('GUI_PROGRAM_' in s or 'ERROR:' in s or 'CRITICAL WARNING:' in s):progress(s[:350])
    if completed.returncode!=0 or 'GUI_PROGRAM_OK ' not in output:
        raise RuntimeError(f'JTAG 下载失败，Vivado 返回 {completed.returncode}。\n{logtail}')
    progress('Vivado 已返回 GUI_PROGRAM_OK；目标 FPGA 编程成功')
    return {'bitstream':str(f),'vivado':str(exe),'programmer_log_tail':logtail}
