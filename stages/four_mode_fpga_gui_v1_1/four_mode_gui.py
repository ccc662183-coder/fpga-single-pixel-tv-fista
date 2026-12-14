#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Four-mode AX7020 GUI: 64/128 grayscale/RGB with Vivado JTAG .bit switching.

Authoritative results come ONLY from real FPGA UART. Direct backprojection is
CPU-side and separately labelled; no software golden reference panels.
"""
from __future__ import annotations
from datetime import datetime
import json
from pathlib import Path
import queue
import shutil
import struct
import sys
import threading
import time
import traceback
import tkinter as tk
from tkinter import ttk,filedialog,messagebox

import numpy as np
from PIL import Image, ImageTk

from four_mode_core import MODES, make_prepared, q11_to_u8, make_image, psnr, write_measurement_files, sha256_file
from fpga_board import run_session, identify, BAUD
from vivado_programmer import find_vivado,program

ROOT=Path(__file__).resolve().parent
CONFIG=ROOT/'gui_settings.json'
PHOTO_TYPES=[('图片文件','*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp'),('所有文件','*.*')]
DATA_TYPES=[('测量数据','*.csv *.txt *.mem *.hex *.npy *.npz'),('所有文件','*.*')]


def safe_json(obj):
    if isinstance(obj,Path):return str(obj)
    if isinstance(obj,(np.integer,)):return int(obj)
    if isinstance(obj,(np.floating,)):return float(obj)
    raise TypeError(type(obj).__name__)


def find_rgb128_user_bit()->str:
    possible=[
        ROOT.parent/'stage8_rgb128_autonomous_v1_2_bram'/'vivado_project'/'sp_stage8_rgb128_autonomous.runs'/'impl_1'/'stage8_rgb128_autonomous_top.bit',
        ROOT.parent/'stage8_rgb128_autonomous_v1_2_bram'/'vivado_project'/'sp_stage8_rgb128_autonomous.runs'/'impl_1'/'stage8_rgb128_autonomous_top.bit',
    ]
    return str(next((p for p in possible if p.is_file()),''))


def new_path(prefix='fpga_'):
    directory=ROOT/'results'/(prefix+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    directory.mkdir(parents=True,exist_ok=False)
    return directory


def save_evidence(folder:Path,prepared,result,bit_path:str)->dict:
    """Store measurement input, backprojection, exact readback and human PNG.
    Does not fabricate a 'golden' comparison or alter hardware outputs.
    """
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    info=prepared.info;side=info['side']
    write_measurement_files(folder/'measurements',prepared)
    if prepared.image is not None:make_image(prepared.image).save(folder/'original_input.png')
    make_image(q11_to_u8(prepared.direct)).save(folder/'direct_backprojection.png')
    chans=result['channels']
    channel_order=('Y',) if info['channels']==1 else ('R','G','B')
    arrays=[]
    for c in channel_order:
        vals=chans[c]
        if len(vals)!=side*side:raise ValueError(f'{c} FPGA pixel count error')
        arrays.append(np.asarray(vals,dtype=np.int64).reshape(side,side))
        packed=struct.pack('<'+'H'*len(vals),*vals)
        (folder/f'{c}_fpga_q11_le.bin').write_bytes(packed)
        (folder/f'{c}_fpga_q11.mem').write_text(''.join(f'{x:04x}\n' for x in vals),encoding='ascii')
    pixels=arrays[0] if len(arrays)==1 else np.stack(arrays,axis=-1)
    final=q11_to_u8(pixels)
    filepath=folder/'fpga_reconstruction.png'
    make_image(final).save(filepath)
    rep=dict(result['report'])
    rep.update({'source_kind':prepared.source_kind,'source_path':prepared.source_path,
                'bitstream_path':bit_path,'bitstream_sha256':sha256_file(Path(bit_path)) if Path(bit_path).is_file() else None,
                'input_measurements_order':'ascending selected natural-Sylvester FWHT mask indices',
                'input_measurements_q_format':'signed S32.F11, hexadecimal 32-bit two-complement',
                'output_q_format':'clipped Q5.11 pixel data from FPGA',
                'hardware_result_png':str(filepath),'golden_reference_used':False})
    if prepared.image is not None:
        rep['psnr_vs_input_db']=psnr(prepared.image,final)
    else:
        rep['psnr_vs_input_db']=None
    (folder/'board_report.json').write_text(json.dumps(rep,ensure_ascii=False,indent=2,default=safe_json)+'\n',encoding='utf-8')
    sums=[]
    for p in sorted(folder.rglob('*')):
        if p.is_file() and p.name!='SHA256SUMS.txt':sums.append(f'{sha256_file(p)}  {p.relative_to(folder).as_posix()}')
    (folder/'SHA256SUMS.txt').write_text('\n'.join(sums)+'\n',encoding='utf-8')
    return {'folder':str(folder),'image':str(filepath),'report':rep}


class PicturePanel(ttk.LabelFrame):
    def __init__(self,parent,title):
        super().__init__(parent,text=title,padding=8)
        self.canvas=tk.Label(self,text='尚无图像',background='#f2f3f5',foreground='#686868',anchor='center',font=('Microsoft YaHei UI',10))
        self.canvas.pack(fill='both',expand=True)
        self.info=ttk.Label(self,text='—',anchor='center')
        self.info.pack(fill='x',pady=(5,0))
        self.source=None;self.photo=None
        self.canvas.bind('<Configure>',self._redraw)
    def show(self,array=None,footer='—'):
        self.source=None if array is None else make_image(np.asarray(array,dtype=np.uint8))
        self.info.configure(text=footer)
        self._redraw()
    def _redraw(self,_evt=None):
        if self.source is None:
            self.canvas.configure(image='',text='尚无图像');return
        w=max(80,self.canvas.winfo_width()-12);h=max(80,self.canvas.winfo_height()-12)
        side=max(1,min(w,h))
        display=self.source.resize((side,side),Image.Resampling.NEAREST)
        self.photo=ImageTk.PhotoImage(display)
        self.canvas.configure(image=self.photo,text='')


class GUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('AX7020 单像素成像 · 四模式 FPGA 重建（布局修正版）')
        self.geometry('1320x850');self.minsize(1000,620)
        self.config_data=self._load_config()
        self.mode=tk.StringVar(value='rgb128')
        self.port=tk.StringVar(value=self.config_data.get('port','COM10'))
        self.vivado=tk.StringVar(value=self.config_data.get('vivado') or find_vivado())
        self.bit=tk.StringVar()
        self.auto_program=tk.BooleanVar(value=self.config_data.get('auto_program',True))
        self.trust_manual=tk.BooleanVar(value=False)
        self.source_path=tk.StringVar(value='')
        self.source_kind=None
        self.prepared=None;self.board_result=None;self.saved_result=None
        self.loaded_firmware_mode=None
        self.busy=False;self.events=queue.Queue()
        self._style();self._layout();self._change_mode();self.refresh_ports()
        self.after(100,self._poll)

    def _load_config(self):
        if not CONFIG.is_file():return {'bits':{}}
        try:return json.loads(CONFIG.read_text(encoding='utf-8'))
        except (ValueError,OSError):return {'bits':{}}

    def _save_config(self):
        self.config_data['port']=self.port.get().strip()
        self.config_data['vivado']=self.vivado.get().strip()
        self.config_data['auto_program']=bool(self.auto_program.get())
        CONFIG.write_text(json.dumps(self.config_data,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')

    def _style(self):
        self.configure(bg='#f5f5f5')
        self.style=ttk.Style(self)
        if 'vista' in self.style.theme_names():self.style.theme_use('vista')
        self.style.configure('TLabel',font=('Microsoft YaHei UI',10))
        self.style.configure('TButton',font=('Microsoft YaHei UI',9),padding=5)
        self.style.configure('TLabelframe.Label',font=('Microsoft YaHei UI',10,'bold'),foreground='#111111')
        self.style.configure('Title.TLabel',font=('Microsoft YaHei UI',17,'bold'),foreground='#111111')
        self.style.configure('Sub.TLabel',font=('Microsoft YaHei UI',9),foreground='#444444')
        self.style.configure('Go.TButton',font=('Microsoft YaHei UI',10,'bold'),padding=10)

    def _layout(self):
        root=ttk.Frame(self,padding=14);root.pack(fill='both',expand=True)
        header=ttk.Frame(root);header.pack(fill='x')
        ttk.Label(header,text='单像素成像 FPGA · 四模式上位机',style='Title.TLabel').pack(anchor='w')
        ttk.Label(header,text='64 / 128 灰度、RGB ｜ 1 Mbps UART ｜ FPGA 完成 TV-FISTA ｜ 可选 PC 直接反投影 ｜ 无黄金结果显示',style='Sub.TLabel').pack(anchor='w',pady=(2,8))
        middle=ttk.Frame(root);middle.pack(fill='both',expand=True)
        left_shell=ttk.Frame(middle,width=400);left_shell.pack(side='left',fill='y',padx=(0,12));left_shell.pack_propagate(False)
        # Reserve the reconstruction controls before laying out the scrolling settings.
        d=ttk.LabelFrame(left_shell,text='04  FPGA 串口重建与保存',padding=8)
        d.pack(side='bottom',fill='x',pady=(6,0))
        settings=ttk.Frame(left_shell);settings.pack(side='top',fill='both',expand=True)
        canvas=tk.Canvas(settings,highlightthickness=0,borderwidth=0)
        scroll=ttk.Scrollbar(settings,orient='vertical',command=canvas.yview)
        scroll.pack(side='right',fill='y')
        canvas.pack(side='left',fill='both',expand=True)
        canvas.configure(yscrollcommand=scroll.set)
        left=ttk.Frame(canvas)
        item=canvas.create_window((0,0),window=left,anchor='nw')
        left.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>',lambda e:canvas.itemconfigure(item,width=e.width))
        def scroll_settings(e):
            # Only intercept the wheel within the settings area; leave other widgets alone.
            w=self.winfo_containing(e.x_root,e.y_root)
            while w is not None:
                if w in (settings,canvas,left):
                    n=-1 if getattr(e,'num',None)==4 else 1 if getattr(e,'num',None)==5 else -int(e.delta/120)
                    if n:canvas.yview_scroll(n,'units')
                    return 'break'
                w=getattr(w,'master',None)
        self.bind_all('<MouseWheel>',scroll_settings,add='+')
        self.bind_all('<Button-4>',scroll_settings,add='+')
        self.bind_all('<Button-5>',scroll_settings,add='+')
        right=ttk.Frame(middle);right.pack(side='left',fill='both',expand=True)
        a=ttk.LabelFrame(left,text='01  选择 FPGA 工作模式',padding=10);a.pack(fill='x',pady=(0,9))
        self.mode_box=ttk.Combobox(a,state='readonly',values=[MODES[k]['name'] for k in MODES],font=('Microsoft YaHei UI',10))
        self.mode_box.set(MODES['rgb128']['name']);self.mode_box.pack(fill='x')
        self.mode_box.bind('<<ComboboxSelected>>',self._mode_event)
        self.description=ttk.Label(a,text='',wraplength=360,justify='left');self.description.pack(fill='x',pady=(6,0))

        b=ttk.LabelFrame(left,text='02  本机图像 / 测量数据',padding=10);b.pack(fill='x',pady=(0,9))
        row=ttk.Frame(b);row.pack(fill='x')
        self.open_image=ttk.Button(row,text='打开照片',command=self.choose_image);self.open_image.pack(side='left',expand=True,fill='x',padx=(0,5))
        self.open_data=ttk.Button(row,text='打开数据文件',command=self.choose_data);self.open_data.pack(side='left',expand=True,fill='x',padx=3)
        self.open_dir=ttk.Button(row,text='数据文件夹',command=self.choose_dir);self.open_dir.pack(side='left',expand=True,fill='x',padx=(5,0))
        ttk.Entry(b,textvariable=self.source_path,state='readonly').pack(fill='x',pady=(8,5))
        self.prepare_button=ttk.Button(b,text='生成测量值与直接反投影（PC）',command=self.prepare)
        self.prepare_button.pack(fill='x')
        export_row=ttk.Frame(b);export_row.pack(fill='x',pady=(5,0))
        ttk.Button(export_row,text='导出测量向量',command=self.export_measurements).pack(side='left',expand=True,fill='x',padx=(0,4))
        ttk.Button(export_row,text='保存反投影照片',command=self.save_direct).pack(side='left',expand=True,fill='x',padx=(4,0))
        ttk.Label(b,text='输入照片会按模式缩放；外部测量须符合固定 Q11、掩码顺序。\nPC 不执行 TV-FISTA，预览不等于 FPGA 重建。',style='Sub.TLabel',wraplength=365).pack(anchor='w',pady=(7,0))

        c=ttk.LabelFrame(left,text='03  JTAG 下载所选 Bitstream',padding=10);c.pack(fill='x',pady=(0,9))
        ttk.Label(c,text='当前模式 Bitstream：').pack(anchor='w')
        line=ttk.Frame(c);line.pack(fill='x')
        self.bit_entry=ttk.Entry(line,textvariable=self.bit);self.bit_entry.pack(side='left',expand=True,fill='x')
        ttk.Button(line,text='浏览',command=self.choose_bit).pack(side='left',padx=(5,0))
        ttk.Label(c,text='Vivado 2019.2 可执行文件：',style='Sub.TLabel').pack(anchor='w',pady=(7,0))
        line=ttk.Frame(c);line.pack(fill='x')
        ttk.Entry(line,textvariable=self.vivado).pack(side='left',expand=True,fill='x')
        ttk.Button(line,text='浏览',command=self.choose_vivado).pack(side='left',padx=(5,0))
        self.prog_button=ttk.Button(c,text='下载当前模式 Bitstream 到 AX7020',command=self.program_now)
        self.prog_button.pack(fill='x',pady=(8,2))
        ttk.Checkbutton(c,text='重建前自动下载当前 Bitstream',variable=self.auto_program,command=self._save_config).pack(anchor='w')
        self.trust_check=ttk.Checkbutton(c,text='我已手动下载当前模式正确的 Bitstream',variable=self.trust_manual)
        self.trust_check.pack(anchor='w')
        ttk.Label(c,text='无需手动打开 Vivado：GUI 通过已安装的 Vivado 命令行调用 JTAG 下载。灰度64无 CAPS 标识。',style='Sub.TLabel',wraplength=355).pack(anchor='w',pady=(5,0))

        row=ttk.Frame(d);row.pack(fill='x')
        ttk.Label(row,text='串口').pack(side='left')
        self.port_combo=ttk.Combobox(row,textvariable=self.port,width=14)
        self.port_combo.pack(side='left',fill='x',expand=True,padx=7)
        ttk.Button(row,text='刷新',command=self.refresh_ports).pack(side='left')
        self.run_button=ttk.Button(d,text='开始 FPGA 实际重建（40×35）',style='Go.TButton',command=self.reconstruct)
        self.run_button.pack(fill='x',pady=(9,6))
        row=ttk.Frame(d);row.pack(fill='x')
        self.save_button=ttk.Button(row,text='保存 FPGA 重建照片',command=self.save_picture)
        self.save_button.pack(side='left',fill='x',expand=True,padx=(0,4))
        self.folder_button=ttk.Button(row,text='打开结果文件夹',command=self.open_result_folder)
        self.folder_button.pack(side='left',fill='x',expand=True,padx=(4,0))
        self.status=ttk.Label(d,text='请导入照片或测量数据',wraplength=365)
        self.status.pack(anchor='w',pady=(7,4))
        self.bar=ttk.Progressbar(d,maximum=100);self.bar.pack(fill='x')
        self.metrics=ttk.Label(d,text='计算周期：—     FPGA 时间：—     PSNR：—',wraplength=365)
        self.metrics.pack(anchor='w',pady=(5,0))

        photos=ttk.Frame(right);photos.pack(fill='both',expand=True)
        self.original=PicturePanel(photos,'输入照片（PC）')
        self.direct=PicturePanel(photos,'直接反投影（PC，仅预览）')
        self.result=PicturePanel(photos,'FPGA TV-FISTA 重建结果（PL）')
        for j,panel in enumerate((self.original,self.direct,self.result)):
            photos.columnconfigure(j,weight=1,uniform='images')
            panel.grid(row=0,column=j,sticky='nsew',padx=4)
        photos.rowconfigure(0,weight=1)
        logframe=ttk.LabelFrame(right,text='运行日志',padding=7)
        logframe.pack(fill='both',expand=False,pady=(12,0))
        self.log=tk.Text(logframe,height=11,font=('Consolas',9),foreground='#222222',background='#ffffff',wrap='word',state='disabled')
        self.log.pack(side='left',fill='both',expand=True)
        sb=ttk.Scrollbar(logframe,command=self.log.yview);sb.pack(side='right',fill='y');self.log.configure(yscrollcommand=sb.set)
        ttk.Label(root,text='注意：自动下载通过 Vivado JTAG；UART 经 J10 3.3V TTL TX/RX/GND。请勿将 USB 串口的 5V 接到 PL 信号脚。',style='Sub.TLabel').pack(anchor='w',pady=(9,0))

    def _log(self,text):
        self.log.configure(state='normal')
        self.log.insert('end',f'[{datetime.now():%H:%M:%S}] {text}\n')
        self.log.see('end');self.log.configure(state='disabled')

    def _mode_event(self,_event=None):
        for k,cfg in MODES.items():
            if self.mode_box.get()==cfg['name']:
                self.mode.set(k);break
        self._change_mode()

    def _change_mode(self):
        if self.busy:return
        mode=self.mode.get();d=MODES[mode]
        previous_photo=self.source_path.get().strip() if self.source_kind=='image' else ''
        self.prepared=None;self.board_result=None;self.saved_result=None
        self.loaded_firmware_mode=None;self.trust_manual.set(False)
        self.original.show();self.direct.show();self.result.show()
        self.metrics.configure(text='计算周期：—     FPGA 时间：—     PSNR：—')
        self.source_path.set('');self.source_kind=None
        configured=self.config_data.get('bits',{}).get(mode,'')
        default=ROOT/'bitstreams'/str(d['bit']) if d['bit'] else Path(find_rgb128_user_bit())
        self.bit.set(configured or (str(default) if str(default) not in ('.','') and default.is_file() else ''))
        self.description.configure(text=f'{d["firmware"]}  |  {d["side"]}×{d["side"]}  |  每通道 {d["measurements"]} 个测量值  |  {d["channels"]} 通道')
        self.trust_check.configure(state='normal' if mode=='gray64' else 'disabled')
        self.status.configure(text=f'已选择 {d["name"]}；请先导入数据')
        self.bar['value']=0
        self._log(f'切换模式：{d["name"]}。更换模式需要匹配的 Bitstream。')
        if previous_photo and Path(previous_photo).is_file():
            self.source_kind='image';self.source_path.set(previous_photo)
            self.prepare()

    def choose_image(self):
        f=filedialog.askopenfilename(title='选择本机图片',filetypes=PHOTO_TYPES)
        if f:self.source_kind='image';self.source_path.set(f);self.prepare()

    def choose_data(self):
        f=filedialog.askopenfilename(title='选择测量数据（mem/hex 是十六进制；csv/txt 是十进制）',filetypes=DATA_TYPES)
        if f:self.source_kind='measurements';self.source_path.set(f);self.prepare()

    def choose_dir(self):
        f=filedialog.askdirectory(title='选择含 R/G/B 测量数据的文件夹')
        if f:self.source_kind='measurements';self.source_path.set(f);self.prepare()

    def choose_bit(self):
        f=filedialog.askopenfilename(title='选择已生成的对应固件 .bit',filetypes=[('FPGA Bitstream','*.bit')])
        if f:
            self.bit.set(f);self.config_data.setdefault('bits',{})[self.mode.get()]=f
            self.loaded_firmware_mode=None;self._save_config();self._log(f'已设置 {self.mode.get()} Bitstream：{f}')

    def choose_vivado(self):
        f=filedialog.askopenfilename(title='选择 Vivado 2019.2 vivado.bat / vivado.exe',filetypes=[('Vivado','vivado.bat vivado.exe *.bat *.exe')])
        if f:self.vivado.set(f);self._save_config()

    def refresh_ports(self):
        try:
            from serial.tools import list_ports
            names=[p.device for p in list_ports.comports() if not p.description.lower().startswith('standard serial over bluetooth') and '蓝牙' not in p.description]
            self.port_combo.configure(values=names)
            if names and self.port.get() not in names:self.port.set(names[0])
        except Exception as e:self._log(f'串口列表获取失败：{e}')

    def _job(self,kind,fun):
        if self.busy:return
        self.busy=True
        for w in (self.mode_box,self.open_image,self.open_data,self.open_dir,self.prepare_button,self.prog_button,self.run_button):w.configure(state='disabled')
        self.status.configure(text='正在执行任务…')
        def worker():
            try:self.events.put(('success',kind,fun()))
            except Exception as exc:self.events.put(('error',kind,f'{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=3)}'))
        threading.Thread(target=worker,daemon=True).start()

    def _poll(self):
        try:
            while True:
                item=self.events.get_nowait();tag=item[0]
                if tag=='log':
                    self._log(item[1]);self.status.configure(text=item[1]);self.bar['value']=item[2]
                elif tag=='success':
                    _,kind,result=item;self._finish(kind,result)
                elif tag=='error':
                    _,kind,error=item;self._end_busy()
                    self._log(f'任务失败：{error}')
                    self.status.configure(text=f'{kind} 失败；请查看日志')
                    messagebox.showerror('操作失败',error)
        except queue.Empty:pass
        self.after(100,self._poll)

    def _end_busy(self):
        self.busy=False
        for w in (self.open_image,self.open_data,self.open_dir,self.prepare_button,self.prog_button,self.run_button):w.configure(state='normal')
        self.mode_box.configure(state='readonly')

    def prepare(self):
        f=self.source_path.get().strip()
        if not f or not self.source_kind:
            messagebox.showwarning('需要输入','请先选择本机图片或测量数据文件');return
        mode=self.mode.get();kind=self.source_kind
        self.prepared=None;self.board_result=None;self.saved_result=None
        self.result.show()
        self._job('prepare',lambda:make_prepared(f,mode,kind))

    def program_now(self):
        bit=self.bit.get().strip();vivado=self.vivado.get().strip()
        if not bit or not Path(bit).is_file():
            messagebox.showwarning('没有 Bitstream','请先为本模式选择对应的 .bit 文件。请从对应阶段的 Vivado 工程生成固件，再选择该 .bit 文件。');return
        if not vivado:
            messagebox.showwarning('没有 Vivado','请选择 Vivado 2019.2 的 vivado.bat 文件');return
        mode=self.mode.get();self.loaded_firmware_mode=None
        self._save_config()
        self._job('program',lambda:program(bit,vivado,lambda s:self.events.put(('log',s,20))))

    def reconstruct(self):
        if self.prepared is None:
            messagebox.showwarning('缺少输入','请先导入照片或测量数据并生成预览');return
        if self.prepared.mode!=self.mode.get():
            messagebox.showerror('模式已改变','导入数据与当前 FPGA 模式不一致');return
        bit=self.bit.get().strip();mode=self.mode.get();port=self.port.get().strip()
        auto=self.auto_program.get()
        if not port:
            messagebox.showwarning('缺少串口','请填写 AX7020 UART 串口号');return
        if auto and (not bit or not Path(bit).is_file() or not self.vivado.get().strip()):
            messagebox.showerror('下载准备不足','已选择自动下载，但未找到本模式 .bit 或 Vivado；请先配置。');return
        # Stage5B has no unique CAPS identity. A real program_hw_devices success
        # in the current session or explicit operator confirmation is mandatory.
        trusted=(self.loaded_firmware_mode==mode or self.trust_manual.get())
        if mode=='gray64' and not auto and not trusted:
            messagebox.showerror('固件安全检查','Stage-5B 灰度64固件没有唯一身份命令。请点击“下载当前模式 Bitstream”，或勾选“我已手动下载正确固件”。');return
        prepared=self.prepared
        def do_work():
            downloaded=None
            if auto:
                downloaded=program(bit,self.vivado.get().strip(),lambda s:self.events.put(('log',s,12)))
                self.events.put(('log','JTAG 下载成功；开始打开 UART 并核验固件',22))
                time.sleep(.5)
            import serial
            self.events.put(('log',f'连接真实 FPGA 串口 {port}，{BAUD:,} bps',23))
            with serial.Serial(port,BAUD,bytesize=8,parity='N',stopbits=1,timeout=.05,write_timeout=5) as ser:
                time.sleep(.2)
                hw=run_session(ser,prepared,timeout_s=300,
                    stage5b_trusted=(trusted or downloaded is not None),
                    progress=lambda txt,pct:self.events.put(('log',txt,max(pct,24))))
            out=new_path('fpga_')
            evidence=save_evidence(out,prepared,hw,bit)
            return {'evidence':evidence,'downloaded':downloaded,'mode':mode}
        self._save_config();self._job('reconstruct',do_work)

    def _finish(self,kind,value):
        self._end_busy()
        if kind=='prepare':
            self.prepared=value
            info=value.info;side=info['side']
            if value.image is None:self.original.show(None,'仅测量数据：无对应原始照片')
            else:self.original.show(value.image,f'{side}×{side}，本机预处理')
            self.direct.show(q11_to_u8(value.direct),f'{side}×{side}，PC 零填充逆 Hadamard')
            self.bar['value']=15
            n=info['measurements']*info['channels']
            self.status.configure(text=f'测量向量已就绪：共 {n} 个 Q11 整数；可下载固件并重建')
            self._log(f'数据准备完成：{info["name"]}，{n} 个 Q11 测量值；未执行 PC TV-FISTA。')
        elif kind=='program':
            self.loaded_firmware_mode=self.mode.get()
            self.trust_manual.set(True if self.mode.get()=='gray64' else False)
            self.bar['value']=20
            self.status.configure(text='JTAG Bitstream 下载成功。现在可执行真实 FPGA 重建。')
            self._log(f'JTAG 下载成功：{value["bitstream"]}')
        elif kind=='reconstruct':
            evidence=value['evidence'];report=evidence['report']
            self.saved_result=evidence
            self.board_result=report
            self.loaded_firmware_mode=self.mode.get()
            from PIL import Image
            with Image.open(evidence['image']) as image:
                self.result.show(np.array(image),f'{report["side"]}×{report["side"]}，FPGA 实际回读')
            extra='未提供原图' if report['psnr_vs_input_db'] is None else f'{report["psnr_vs_input_db"]:.2f} dB'
            self.metrics.configure(text=f'核心周期：{report["compute_cycles"]:,}  |  FPGA 核心时间：{report["core_s"]:.3f} s  |  PSNR：{extra}')
            self.bar['value']=100
            self.status.configure(text=f'成功：{report["mode_name"]}，{report["output_pixel_count_total"]} 个像素分量已从真实 FPGA 回读')
            self._log(f'实物重建成功，核心计算 {report["core_s"]:.3f} 秒（不含 UART），证据：{evidence["folder"]}')

    def export_measurements(self):
        if self.prepared is None:
            messagebox.showwarning('缺少测量向量','请先导入数据并完成测量预处理。');return
        folder=filedialog.askdirectory(title='选择导出测量数据的文件夹')
        if folder:
            written=write_measurement_files(Path(folder),self.prepared)
            self._log(f'测量数据已保存：{len(written)} 个文件，目录：{folder}')

    def save_direct(self):
        if self.prepared is None:
            messagebox.showwarning('缺少反投影图像','请先导入数据并生成 PC 直接反投影。');return
        dst=filedialog.asksaveasfilename(title='保存 PC 直接反投影预览',initialfile='direct_backprojection.png',
                                         defaultextension='.png',filetypes=[('PNG 图像','*.png')])
        if dst:
            make_image(q11_to_u8(self.prepared.direct)).save(dst)
            self._log(f'PC 直接反投影 PNG 已保存（不是 FPGA 重建）：{dst}')

    def save_picture(self):
        if self.saved_result is None:
            messagebox.showwarning('没有重建结果','请先完成一次真实 FPGA 重建；PC 直接反投影不计作 FPGA 重建照片。');return
        path=filedialog.asksaveasfilename(title='保存 FPGA 重建照片',defaultextension='.png',filetypes=[('PNG 图像','*.png'),('所有文件','*.*')],initialfile='fpga_reconstruction.png')
        if path:
            shutil.copyfile(self.saved_result['image'],path)
            self._log(f'FPGA 重建 PNG 已保存：{path}')

    def open_result_folder(self):
        if self.saved_result is None:
            messagebox.showinfo('没有板级结果','每次成功重建会自动保存到本程序 results 文件夹；现在尚无本次重建。');return
        target=self.saved_result['folder']
        import os,subprocess
        try:
            if sys.platform=='win32':os.startfile(target)
            elif sys.platform=='darwin':subprocess.Popen(['open',target])
            else:subprocess.Popen(['xdg-open',target])
        except Exception as e:messagebox.showinfo('结果目录',f'{target}\n\n打开失败：{e}')


def main():
    root=GUI()
    root.mainloop()


if __name__=='__main__':main()
