#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage-6B color reconstruction interface. Board results are never simulated."""
from __future__ import annotations
import json
import hashlib
import re
from pathlib import Path
import sys
from datetime import datetime
from PIL import Image
import numpy as np

try:
    from PySide6.QtCore import Qt, QThread, Signal
    from PySide6.QtGui import QImage, QPixmap
    from PySide6.QtWidgets import (
        QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
        QLabel, QPushButton, QLineEdit, QPlainTextEdit, QProgressBar,
        QFileDialog, QMessageBox, QFrame, QSizePolicy, QScrollArea,
    )
except ImportError:
    print('请先安装 PySide6：python -m pip install -r requirements.txt')
    raise SystemExit(1)

from rgb_core import ROOT, run_rgb, q11_to_rgb
from rgb_board import run_board, locate_stage5d


STYLESHEET = '''
QWidget {font-family:"Microsoft YaHei","Microsoft JhengHei";font-size:10pt;color:#131313;background:#f7f7f7;}
QFrame#Panel {background:white;border:1px solid #dedede;border-radius:8px;}
QLabel#Header {font-size:18pt;font-weight:bold;background:white;}
QLabel#Note {color:#555555;background:white;font-size:9pt;}
QLabel#CardTitle {font-weight:bold;background:white;}
QLabel#Image {background:#eeeeee;border:1px solid #dddddd;}
QPushButton {background:white;border:1px solid #bdbdbd;border-radius:5px;padding:9px;}
QPushButton:hover {background:#ededed;}
QPushButton:disabled {color:#999999;background:#f5f5f5;}
QLineEdit {background:white;padding:7px;border:1px solid #bdbdbd;border-radius:5px;}
QPlainTextEdit {background:#202020;color:white;font-family:Consolas,"Microsoft YaHei";font-size:9pt;padding:7px;}
QProgressBar {border:1px solid #cccccc;border-radius:5px;text-align:center;background:#eeeeee;}
QProgressBar::chunk {background:#777777;}
'''


def new_panel():
    frame=QFrame();frame.setObjectName('Panel')
    lay=QVBoxLayout(frame);lay.setContentsMargins(14,12,14,12);lay.setSpacing(9)
    return frame,lay


class ImagePreview(QFrame):
    def __init__(self,title):
        super().__init__();self.setObjectName('Panel')
        self.lay=QVBoxLayout(self);self.lay.setContentsMargins(10,10,10,10)
        head=QLabel(title);head.setObjectName('CardTitle');self.lay.addWidget(head)
        self.im=QLabel('尚无结果');self.im.setObjectName('Image')
        self.im.setAlignment(Qt.AlignCenter)
        self.im.setFixedSize(230,230);self.lay.addWidget(self.im,alignment=Qt.AlignHCenter)
        self.foot=QLabel('64×64 RGB');self.foot.setObjectName('Note');self.lay.addWidget(self.foot)
    def show_file(self,path:Path|None):
        if not path or not path.exists():
            self.im.clear();self.im.setText('尚无结果');return
        with Image.open(path) as image:
            a=np.ascontiguousarray(np.array(image.convert('RGB').resize((64,64))))
        qi=QImage(a.data,64,64,64*3,QImage.Format_RGB888).copy()
        self.im.setText('')
        self.im.setPixmap(QPixmap.fromImage(qi).scaled(230,230,Qt.KeepAspectRatio,Qt.FastTransformation))


class Task(QThread):
    progress=Signal(str)
    success=Signal(object)
    error=Signal(str)
    def __init__(self,mode,args,parent=None):
        super().__init__(parent)
        self.mode=mode;self.args=args;self.aborted=False
    def cancel(self):self.aborted=True
    def run(self):
        try:
            if self.mode=='golden':
                result=run_rgb(self.args['image'],self.args['out'])
                self.success.emit({'kind':'golden','result':result,'out':str(self.args['out'])})
            else:
                result=run_board(
                    self.args['golden'],self.args['out'],port=self.args['port'],
                    stage5d=self.args['stage5d'],
                    progress=lambda msg:self.progress.emit(msg),
                    cancelled=lambda:self.aborted,
                )
                self.success.emit({'kind':'board','result':result,'out':str(self.args['out'])})
        except Exception as exc:
            self.error.emit(f'{type(exc).__name__}: {exc}')


class Stage6BWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('Stage-6B | AX7020 彩色单像素成像 TV-FISTA')
        self.resize(1290,830);self.setMinimumSize(1130,760)
        self.golden_dir=None;self.board_dir=None;self.worker=None
        self._build()

    def _build(self):
        root=QWidget();self.setCentralWidget(root)
        main=QVBoxLayout(root);main.setContentsMargins(20,14,20,14);main.setSpacing(12)
        header,hl=new_panel();main.addWidget(header)
        name=QLabel('64×64 RGB 彩色单像素成像重建');name.setObjectName('Header')
        hl.addWidget(name)
        note=QLabel('Stage-6B  |  三个独立 25% Hadamard 测量通道  |  每通道 40×35 次 TV-FISTA  |  FPGA PL 顺序重建');note.setObjectName('Note')
        hl.addWidget(note)

        row=QHBoxLayout();row.setSpacing(12);main.addLayout(row,1)
        left,lc=new_panel();left.setFixedWidth(390);row.addWidget(left)
        lc.addWidget(QLabel('01  输入 RGB 图像'))
        rr=QHBoxLayout();lc.addLayout(rr)
        self.input_path=QLineEdit(str(ROOT/'examples'/'synthetic_rgb64.png'))
        rr.addWidget(self.input_path,1)
        choose=QPushButton('浏览');choose.clicked.connect(self._choose_input);rr.addWidget(choose)
        self.golden_btn=QPushButton('生成 R/G/B 测量与黄金结果')
        self.golden_btn.clicked.connect(self._start_golden);lc.addWidget(self.golden_btn)
        n=QLabel('软件参考：每个通道生成 1024 个 S32.F11 测量值、4096 个 Q5.11 黄金像素；不连接硬件。');n.setWordWrap(True);n.setObjectName('Note');lc.addWidget(n)

        lc.addSpacing(9);lc.addWidget(QLabel('02  原 Stage-5D 工程'))
        r=QHBoxLayout();lc.addLayout(r)
        self.stage5d_dir=QLineEdit(str(ROOT.parent/'stage5d_single_pixel_gui'))
        r.addWidget(self.stage5d_dir,1)
        bt=QPushButton('选择');bt.clicked.connect(self._select_stage5d);r.addWidget(bt)
        lc.addWidget(QLabel('串口（原已验证 1,000,000 bps，8N1）'))
        self.port=QLineEdit('COM13');lc.addWidget(self.port)
        self.board_btn=QPushButton('启动 FPGA 实际 RGB 三通道重建')
        self.board_btn.clicked.connect(self._start_board);self.board_btn.setEnabled(False)
        lc.addWidget(self.board_btn)
        note=QLabel('硬件模式复用原 Stage-5D 的 board_session.py，不更改 Vivado bitstream。每通道自动执行软复位、测量装载、40 轮重建及结果回读。')
        note.setObjectName('Note');note.setWordWrap(True);lc.addWidget(note)

        lc.addSpacing(9);lc.addWidget(QLabel('03  验证与导出'))
        self.status=QLabel('等待生成黄金结果');self.status.setWordWrap(True);lc.addWidget(self.status)
        self.progress=QProgressBar();self.progress.setRange(0,100);self.progress.setValue(0)
        lc.addWidget(self.progress)
        self.metrics=QLabel('RGB PSNR：—\nRGB SSIM：—\nR/G/B 精确匹配：—\nPL 总核心周期：—')
        self.metrics.setWordWrap(True);lc.addWidget(self.metrics)
        self.cancel_btn=QPushButton('取消板级任务（当前 UART 帧完成后生效）')
        self.cancel_btn.setEnabled(False);self.cancel_btn.clicked.connect(self._cancel)
        lc.addWidget(self.cancel_btn)
        self.export_hint=QLabel('运行结果自动保存在 results/ 日期文件夹，不覆盖以前数据。')
        self.export_hint.setWordWrap(True);self.export_hint.setObjectName('Note');lc.addWidget(self.export_hint)
        lc.addStretch()

        right=QVBoxLayout();row.addLayout(right,1)
        cards=QGridLayout();cards.setHorizontalSpacing(10);cards.setVerticalSpacing(10)
        self.cards=[]
        for i,title in enumerate(('输入彩色原图','直接反投影（PC）','TV-FISTA 黄金参考（PC）','FPGA 实际 RGB 结果')):
            c=ImagePreview(title);cards.addWidget(c,i//2,i%2);self.cards.append(c)
        right.addLayout(cards)
        self.log=QPlainTextEdit();self.log.setReadOnly(True);self.log.setMinimumHeight(120)
        right.addWidget(self.log)

    def _log(self,s):self.log.appendPlainText(s)
    def _choose_input(self):
        path,_=QFileDialog.getOpenFileName(self,'选择 RGB 图像','', '图像 (*.png *.jpg *.jpeg *.bmp *.tif *.tiff)')
        if path:self.input_path.setText(path);self.golden_dir=None;self.board_dir=None;self.board_btn.setEnabled(False)
    def _select_stage5d(self):
        path=QFileDialog.getExistingDirectory(self,'选择 Stage-5D 工程根目录',self.stage5d_dir.text())
        if path:self.stage5d_dir.setText(path)
    def _start_golden(self):
        self.golden_dir=None;self.board_dir=None;self.board_btn.setEnabled(False)
        self.cards[3].show_file(None)
        p=Path(self.input_path.text()).expanduser()
        if not p.is_file():QMessageBox.warning(self,'找不到图像',str(p));return
        folder=ROOT/'results'/('rgb_gold_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
        self._begin_task('golden',{'image':p,'out':folder})
    def _start_board(self):
        if self.golden_dir is None:
            QMessageBox.warning(self,'缺少黄金向量','请先生成 RGB 软件黄金结果');return
        # Prevent showing old golden/board results after changing the image path.
        try:
            gold_meta=json.loads((self.golden_dir/'summary.json').read_text(encoding='utf-8'))
            selected=Path(self.input_path.text()).expanduser()
            if not selected.is_file() or hashlib.sha256(selected.read_bytes()).hexdigest()!=gold_meta['source_sha256']:
                raise ValueError('输入图像已经改变。请重新生成当前图像的三通道黄金结果。')
        except Exception as exc:
            QMessageBox.warning(self,'黄金结果已过期',str(exc));return
        stage5d=Path(self.stage5d_dir.text())
        try:locate_stage5d(stage5d)
        except Exception as exc:QMessageBox.warning(self,'Stage-5D 目录错误',str(exc));return
        folder=ROOT/'results'/('rgb_fpga_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
        self._begin_task('board',{'golden':self.golden_dir,'out':folder,
                                   'stage5d':stage5d,'port':self.port.text().strip()})
    def _begin_task(self,mode,args):
        if self.worker and self.worker.isRunning():return
        self.golden_btn.setEnabled(False);self.board_btn.setEnabled(False)
        self.cancel_btn.setEnabled(mode=='board');self.progress.setValue(0)
        self.status.setText('软件生成中…' if mode=='golden' else 'FPGA RGB 三通道顺序重建中…')
        self.worker=Task(mode,args,self)
        self.worker.progress.connect(self._progress_line)
        self.worker.success.connect(self._success)
        self.worker.error.connect(self._error)
        self.worker.start()
    def _progress_line(self,line:str):
        self._log(line)
        match=re.search(r'\[(\d)/3\]',line)
        if match:
            self._channel_idx=int(match.group(1))
            self.progress.setValue(max(0,(self._channel_idx-1)*33))
        elif hasattr(self,'_channel_idx'):
            percent=re.search(r'\b[RGB]\s+(\d{1,3})%',line)
            if percent:
                p=int(percent.group(1))
                self.progress.setValue(min(99,(self._channel_idx-1)*33+int(p*33/100)))

    def _finish(self):
        self.golden_btn.setEnabled(True);self.board_btn.setEnabled(self.golden_dir is not None)
        self.cancel_btn.setEnabled(False)
    def _success(self,info):
        folder=Path(info['out']);summary=info['result']
        if info['kind']=='golden':
            self.golden_dir=folder
            self.board_dir=None
            for card,file in zip(self.cards,('original_rgb.png','direct_rgb.png','golden_rgb.png',None)):
                card.show_file(folder/file if file else None)
            self.metrics.setText(f'软件参考 RGB PSNR：{summary["rgb_psnr_db"]:.3f} dB\n'
                                 f'软件参考 RGB SSIM：{summary["rgb_ssim"]:.5f}\n'
                                 'FPGA 三通道：尚未验证')
            self.status.setText('三通道 PC 黄金输出通过；等待实际 FPGA 计算')
            self._log(f'PASS: R/G/B each 1024 measurements + 4096 golden pixels; {folder}')
        else:
            self.board_dir=folder
            self.cards[3].show_file(folder/'fpga_rgb.png')
            self.metrics.setText(f'真实 FPGA RGB PSNR：{summary["joint_rgb_psnr_db"]:.3f} dB\n'
                                 f'真实 FPGA RGB SSIM：{summary["joint_rgb_ssim"]:.5f}\n'
                                 'R/G/B：均 4096/4096 bit-exact\n'
                                 f'PL 总核心周期：{summary["sum_core_cycles"]:,}\n'
                                 f'PL 核心时间：{summary["sum_core_time_50mhz_s"]:.3f} s')
            self.status.setText('AX7020 RGB 三通道实物重建验证通过')
            self._log(f'PASS: 12288/12288 actual FPGA pixels exact; {folder}')
        self.progress.setValue(100)
        # Update button state AFTER golden_dir is assigned on successful PC run.
        # Previously _finish() happened before golden_dir was set, leaving
        # the FPGA board button disabled even after all three goldens passed.
        self._finish()
    def _error(self,message):
        self._finish();self.status.setText('FAILED — 请查看错误日志')
        self._log('FAILED: '+message)
        QMessageBox.critical(self,'Stage-6B 任务失败',message)
    def _cancel(self):
        if self.worker:self.worker.cancel();self._log('已请求取消')
    def closeEvent(self,event):
        if self.worker and self.worker.isRunning():
            QMessageBox.warning(self,'任务进行中','请先取消并结束当前 UART 报文');event.ignore()
        else:event.accept()


def main():
    app=QApplication(sys.argv)
    app.setStyle('Fusion');app.setStyleSheet(STYLESHEET)
    ui=Stage6BWindow();ui.show();sys.exit(app.exec())

if __name__=='__main__':main()
