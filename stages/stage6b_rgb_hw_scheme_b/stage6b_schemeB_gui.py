#!/usr/bin/env python3
# -*- coding: utf-8 -*-
'''Stage-6B Scheme B: GUI for REAL FPGA RGBB bitstream and recorded evidence.

No TV-FISTA is computed in this GUI. The actual FPGA data path is imported
from the already-verified Scheme-B scripts/rgb_hw_run.py.
'''
from __future__ import annotations
import json
import sys
import traceback
from datetime import datetime
from pathlib import Path

try:
    from PySide6.QtCore import Qt, QThread, Signal
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import (
        QApplication, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
        QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit,
        QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget,
    )
except ImportError:
    print('缺少 PySide6。请运行：python -m pip install PySide6 pyserial Pillow numpy')
    raise SystemExit(1)

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'scripts'))
try:
    from rgb_hw_run import load_golden, operate, save_results
    from schemeb_dual_input import MODE_RGB, MODE_GRAY, read_mode, prepare_image, prepare_measurements
except ImportError as err:
    raise RuntimeError('导入失败：请确认 stage6b_rgb_hw_scheme_b/scripts、同级 stage6b_rgb_project 和 requirements 已安装齐全。') from err

STYLE = '''
QWidget { font-family:'Microsoft YaHei','SimSun'; font-size:10pt; background:#f7f7f7; color:#161616; }
QFrame#card { background:#ffffff; border:1px solid #dcdcdc; border-radius:7px; }
QLabel#title { background:white; font-size:18pt; font-weight:600; }
QLabel#section { background:white; font-size:11pt; font-weight:600; }
QLabel#minor { background:white; color:#626262; font-size:9pt; }
QLabel#photo { background:#eeeeee; border:1px solid #e2e2e2; }
QPushButton { background:white; border:1px solid #bcbcbc; padding:8px; border-radius:5px; }
QPushButton:hover { background:#e9e9e9; }
QPushButton:disabled { color:#999999; }
QLineEdit, QComboBox { background:white; border:1px solid #c6c6c6; padding:7px; border-radius:5px; }
QPlainTextEdit { font-family:Consolas,'Microsoft YaHei'; background:#202020; color:white; font-size:9pt; }
QProgressBar { border:1px solid #d0d0d0; border-radius:4px; text-align:center; }
QProgressBar::chunk { background:#808080; }
'''


def card():
    frame=QFrame(); frame.setObjectName('card')
    lay=QVBoxLayout(frame); lay.setContentsMargins(12,12,12,12); lay.setSpacing(8)
    return frame,lay


class Preview(QFrame):
    def __init__(self,title):
        super().__init__(); self.setObjectName('card')
        lay=QVBoxLayout(self);lay.setContentsMargins(9,9,9,9)
        head=QLabel(title);head.setObjectName('section');lay.addWidget(head)
        self.photo=QLabel('暂无结果');self.photo.setObjectName('photo')
        self.photo.setAlignment(Qt.AlignCenter);self.photo.setMinimumSize(195,195)
        lay.addWidget(self.photo,1)
        self.footer=QLabel('64×64 RGB');self.footer.setObjectName('minor');lay.addWidget(self.footer)
        self.path=None
    def show_image(self,path:Path|None):
        self.path=Path(path) if path and Path(path).is_file() else None
        self.update_picture()
    def update_picture(self):
        if self.path is None:
            self.photo.setPixmap(QPixmap());self.photo.setText('暂无结果');return
        image=QPixmap(str(self.path))
        if image.isNull():
            self.photo.setText(f'无法加载图片: {self.path.name}');return
        self.photo.setText('')
        self.photo.setPixmap(image.scaled(self.photo.size(),Qt.KeepAspectRatio,Qt.FastTransformation))
    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.update_picture()


class PrepareWorker(QThread):
    succeeded=Signal(object)
    failed=Signal(str)
    def __init__(self, kind:str,source:Path,mode:str):
        super().__init__()
        self.kind=kind;self.source=source;self.mode=mode
    def run(self):
        try:
            if self.kind=='image': out,summary=prepare_image(self.source,self.mode)
            else:out,summary=prepare_measurements(self.source,self.mode)
            # Verify exported files are accepted by the actual board host.
            load_golden(out)
            self.succeeded.emit({'directory':str(out),'summary':summary})
        except Exception as exc:
            self.failed.emit(f'{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=4)}')


class BoardWorker(QThread):
    log_message=Signal(str)
    succeeded=Signal(object)
    failed=Signal(str)
    def __init__(self, port:str, golden:Path, destination:Path, parent=None):
        super().__init__(parent)
        self.port=port;self.golden=golden;self.destination=destination
    def run(self):
        try:
            summary,words,refs=load_golden(self.golden)
            self.log_message.emit('黄金数据验证通过；等待 RGBB 硬件响应')
            import serial
            with serial.Serial(self.port,1000000,bytesize=8,parity='N',stopbits=1,
                               timeout=0.05,write_timeout=4.0) as ser:
                self.msleep(200)
                report,pixels=operate(ser,words,refs,timeout_s=65,
                                      progress=self.log_message.emit)
            # operate validates RGBB firmware, full data, status and ALL 12288 pixels.
            save_results(self.destination,report,pixels,self.golden)
            self.succeeded.emit({'report':report,'directory':str(self.destination),
                                  'golden':str(self.golden)})
        except Exception as exc:
            self.failed.emit(f'{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=4)}')


class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('Stage-6B 方案 B | AX7020 RGB 自主调度 FPGA 上位机')
        self.resize(1300,860);self.setMinimumSize(1080,740)
        self.worker=None;self.prepare_worker=None
        self.golden=None;self.evidence=None
        self.source_kind=None;self.source_path=None
        self.build()
        self.refresh_ports()
        self.choose_latest_golden()

    def build(self):
        central=QWidget();self.setCentralWidget(central)
        layout=QVBoxLayout(central);layout.setContentsMargins(17,13,17,13);layout.setSpacing(10)
        header,hl=card();layout.addWidget(header)
        title=QLabel('灰度 / RGB 单核心 FPGA 重建（方案 B）');title.setObjectName('title');hl.addWidget(title)
        subtitle=QLabel('64×64  |  25% Hadamard 测量  |  RGBB v1 固件内部 R→G→B  |  每通道 40×35 次 TV-FISTA')
        subtitle.setObjectName('minor');hl.addWidget(subtitle)
        mainrow=QHBoxLayout();mainrow.setSpacing(10);layout.addLayout(mainrow,1)
        left,lc=card()
        sidebar=QScrollArea();sidebar.setWidgetResizable(True)
        sidebar.setFixedWidth(420);sidebar.setFrameShape(QFrame.NoFrame)
        sidebar.setWidget(left);mainrow.addWidget(sidebar)
        one=QLabel('01  运行模式与输入');one.setObjectName('section');lc.addWidget(one)
        row=QHBoxLayout();lc.addLayout(row)
        row.addWidget(QLabel('模式：'))
        self.mode=QComboBox();self.mode.addItem('RGB 彩色（3 个独立通道）',MODE_RGB)
        self.mode.addItem('灰度（复制到 3 通道）',MODE_GRAY)
        self.mode.currentIndexChanged.connect(self._change_mode)
        row.addWidget(self.mode,1)
        note=QLabel('方案 B RGBB v1 只能自动执行 3 通道。灰度模式将同一测量数据复制三份，仍计算 3 次；不宣称单通道加速。')
        note.setObjectName('minor');note.setWordWrap(True);lc.addWidget(note)
        row=QHBoxLayout();lc.addLayout(row)
        img_btn=QPushButton('打开本机图片');img_btn.clicked.connect(self.browse_image);row.addWidget(img_btn)
        data_btn=QPushButton('载入测量文件');data_btn.clicked.connect(self.browse_measure_file);row.addWidget(data_btn)
        dir_btn=QPushButton('测量文件夹');dir_btn.clicked.connect(self.browse_measure_dir);row.addWidget(dir_btn)
        self.input_path=QLineEdit();self.input_path.setPlaceholderText('本机图像、测量 CSV/MEM 或 RGB 测量目录')
        self.input_path.setReadOnly(True);lc.addWidget(self.input_path)
        self.prepare_btn=QPushButton('生成测量值与软件黄金参考（PC）')
        self.prepare_btn.clicked.connect(self.prepare_source);lc.addWidget(self.prepare_btn)
        note=QLabel('PC 只准备测量与独立校验参考；真实 TV-FISTA 会在 AX7020 PL 上执行。')
        note.setObjectName('minor');note.setWordWrap(True);lc.addWidget(note)
        row=QHBoxLayout();lc.addLayout(row)
        browse=QPushButton('加载已有黄金目录');browse.clicked.connect(self.browse_golden);row.addWidget(browse)
        latest=QPushButton('选择最新黄金');latest.clicked.connect(self.choose_latest_golden);row.addWidget(latest)
        self.golden_path=QLineEdit();self.golden_path.setPlaceholderText('已生成或选定的黄金目录')
        self.golden_path.setReadOnly(True);lc.addWidget(self.golden_path)
        lc.addSpacing(10)
        second=QLabel('02  AX7020 新 RGBB 固件');second.setObjectName('section');lc.addWidget(second)
        row=QHBoxLayout();lc.addLayout(row)
        self.ports=QComboBox();self.ports.setEditable(True);row.addWidget(self.ports,1)
        refresh=QPushButton('刷新串口');refresh.clicked.connect(self.refresh_ports);row.addWidget(refresh)
        note=QLabel('波特率 1,000,000 / 8N1，须下载方案 B 的 RGBB bitstream；不能用旧 Stage-5B 固件。')
        note.setWordWrap(True);note.setObjectName('minor');lc.addWidget(note)
        self.run_btn=QPushButton('开始 AX7020 实际重建与黄金比对')
        self.run_btn.clicked.connect(self.run_board);self.run_btn.setEnabled(False);lc.addWidget(self.run_btn)
        lc.addSpacing(10)
        third=QLabel('03  打开已有成功的板级记录');third.setObjectName('section');lc.addWidget(third)
        existing=QPushButton('选择 schemeB_* 记录目录（不重新计算）')
        existing.clicked.connect(self.browse_evidence);lc.addWidget(existing)
        self.status=QLabel('等待选择黄金数据');self.status.setWordWrap(True);lc.addWidget(self.status)
        self.progress=QProgressBar();self.progress.setRange(0,100);self.progress.setValue(0);lc.addWidget(self.progress)
        self.metrics=QLabel('固件：—\n像素验证：—\n核心计算周期：—\nPSNR：—\nSSIM：—')
        self.metrics.setWordWrap(True);lc.addWidget(self.metrics)
        note=QLabel('软件验证与真实板级记录分开展示；结果保存在 results/schemeB_*，绝不覆盖旧证据。')
        note.setWordWrap(True);note.setObjectName('minor');lc.addWidget(note)
        lc.addStretch()
        right=QVBoxLayout();mainrow.addLayout(right,1)
        photos=QGridLayout();photos.setSpacing(10);right.addLayout(photos,3)
        self.previews=[]
        for i,t in enumerate(['输入图像（PC）','直接反投影（PC）','软件黄金参考（PC）','FPGA 实际重建（PL）']):
            panel=Preview(t);photos.addWidget(panel,i//2,i%2);self.previews.append(panel)
        self.log=QPlainTextEdit();self.log.setReadOnly(True);self.log.setMaximumBlockCount(2000)
        right.addWidget(self.log,1)
        self.log_line('方案 B 上位机就绪。已验证的旧版 RGB GUI 不兼容本次新 RGBB 固件。')

    def log_line(self,line):
        self.log.appendPlainText(str(line))
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())
        if 'completed channels mask=' in line:
            try:
                m=line.split('mask=',1)[1].split(';',1)[0][:3]
                self.progress.setValue({'000':5,'001':30,'011':60,'111':85}.get(m,5))
            except Exception:pass

    def refresh_ports(self):
        selected=self.ports.currentText().strip() if self.ports.count() else 'COM10'
        self.ports.clear()
        try:
            from serial.tools import list_ports
            found=list(list_ports.comports())
            for port in found:
                if port.description and '蓝牙' in port.description:continue
                self.ports.addItem(port.device)
        except ImportError:
            self.log_line('未安装 pyserial：python -m pip install pyserial')
        if selected:
            ix=self.ports.findText(selected)
            if ix>=0:self.ports.setCurrentIndex(ix)
            elif self.ports.count()==0:self.ports.addItem(selected)
        self.log_line(f'串口列表更新：{[self.ports.itemText(i) for i in range(self.ports.count())]}')

    def _change_mode(self, _index):
        if (self.worker and self.worker.isRunning()) or (self.prepare_worker and self.prepare_worker.isRunning()):
            return
        # Prevent accidental reuse of previously generated vectors under another mode.
        self.golden=None;self.evidence=None
        self.source_kind=None;self.source_path=None
        self.golden_path.clear();self.input_path.clear()
        # Changing mode invalidates prior data, but must not lock the mode selector.
        self.run_btn.setEnabled(False)
        self.mode.setEnabled(True)
        self.prepare_btn.setEnabled(False)
        self.progress.setValue(0)
        self.status.setText('模式已切换；请重新载入图片或测量数据')
        self.metrics.setText('待准备输入及黄金结果')
        for v in self.previews:v.show_image(None)

    def current_mode(self):
        return self.mode.currentData()

    def _set_source(self, kind, path):
        if self.worker and self.worker.isRunning():return
        if self.prepare_worker and self.prepare_worker.isRunning():return
        self.source_kind=kind;self.source_path=Path(path)
        self.input_path.setText(str(path))
        self.golden=None;self.evidence=None;self.golden_path.clear()
        # A valid input enables software preparation; only the FPGA run remains locked.
        self.run_btn.setEnabled(False)
        self.mode.setEnabled(True)
        self.prepare_btn.setEnabled(True)
        self.progress.setValue(0)
        self.status.setText('输入已选择：请点击“生成测量值与软件黄金参考（PC）”')
        for v in self.previews:
            v.show_image(None)
        if kind == 'image':
            # Make file selection visible immediately, before golden preparation.
            self.previews[0].show_image(self.source_path)
        self.log_line(f'已选择 {kind} 输入：{path}；当前模式={self.current_mode()}')

    def browse_image(self):
        p,_=QFileDialog.getOpenFileName(self,'选择本机图像',str(ROOT.parent),
                                      'Images (*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp)')
        if p:self._set_source('image',p)

    def browse_measure_file(self):
        p,_=QFileDialog.getOpenFileName(self,'选择外部 Q11 测量文件',str(ROOT.parent),
                                      'Measurement files (*.csv *.mem);;All files (*)')
        if p:self._set_source('measure',p)

    def browse_measure_dir(self):
        p=QFileDialog.getExistingDirectory(self,'选择外部 R/G/B 三通道测量目录',str(ROOT.parent))
        if p:self._set_source('measure',p)

    def prepare_source(self):
        if self.prepare_worker and self.prepare_worker.isRunning():return
        if self.worker and self.worker.isRunning():return
        if not self.source_kind or not self.source_path:
            QMessageBox.warning(self,'未选输入','请先选择本机图片或外部测量数据。')
            return
        self.prepare_worker=PrepareWorker(self.source_kind,self.source_path,self.current_mode())
        self.prepare_worker.succeeded.connect(self._prepared)
        self.prepare_worker.failed.connect(self._prepare_failed)
        self.prepare_worker.finished.connect(self._prepare_finished)
        self.prepare_btn.setEnabled(False);self.run_btn.setEnabled(False);self.mode.setEnabled(False)
        self.status.setText('PC 正在准备测量和 40×35 黄金计算；尚未发送给 FPGA')
        self.log_line('PC 黄金计算开始（与 FPGA 实际计算分开）')
        self.prepare_worker.start()

    def _prepare_finished(self):
        self.prepare_btn.setEnabled(True)
        self.mode.setEnabled(True)

    def _prepared(self,info):
        path=Path(info['directory'])
        self.golden_path.setText(str(path))
        self.load_selected_golden()
        self.log_line(f'PASS: 生成黄金数据：{path}；现在可以执行真实 FPGA 计算')

    def _prepare_failed(self,error):
        self.run_btn.setEnabled(False);self.golden=None
        self.status.setText('输入或 PC 定点黄金计算失败（未运行 FPGA）')
        self.log_line('FAILED: '+error)
        QMessageBox.warning(self,'无法生成黄金参考',error)

    def browse_golden(self):
        if (self.worker and self.worker.isRunning()) or (self.prepare_worker and self.prepare_worker.isRunning()):return
        base=ROOT.parent/'stage6b_rgb_project'/'results'
        p=QFileDialog.getExistingDirectory(self,'选择 rgb_gold_* 黄金数据目录',str(base if base.exists() else ROOT))
        if p:self.golden_path.setText(p);self.load_selected_golden()

    def choose_latest_golden(self):
        if (self.worker and self.worker.isRunning()) or (self.prepare_worker and self.prepare_worker.isRunning()):return
        bases=[ROOT.parent/'stage6b_rgb_project'/'results',ROOT/'results']
        dirs=sorted((p for base in bases if base.exists() for p in base.iterdir()
                     if p.is_dir() and (p/'summary.json').is_file()),
                    key=lambda p:p.stat().st_mtime, reverse=True)
        if dirs:self.golden_path.setText(str(dirs[0]));self.load_selected_golden()
        else:self.log_line('未自动发现 rgb_gold_* 目录，请手动浏览选择。')

    def load_selected_golden(self):
        if self.worker and self.worker.isRunning():return
        path=Path(self.golden_path.text().strip())
        try:
            summary,words,gold=load_golden(path)
        except Exception as e:
            QMessageBox.warning(self,'黄金数据不符合要求',str(e));return
        self.golden=path;self.evidence=None
        desired=read_mode(path)
        if desired!=self.current_mode():
            self.mode.blockSignals(True)
            self.mode.setCurrentIndex(1 if desired==MODE_GRAY else 0)
            self.mode.blockSignals(False)
        for preview,fn in zip(self.previews,['original_rgb.png','direct_rgb.png','golden_rgb.png',None]):
            preview.show_image(path/fn if fn else None)
            preview.footer.setText('64×64 灰度' if desired==MODE_GRAY else '64×64 RGB')
        self.progress.setValue(0);self.status.setText('PC 黄金已加载；等待实际 AX7020 重建')
        self.metrics.setText(f'PC 黄金 PSNR：{self.fmt_metric(summary.get("rgb_psnr_db"),"dB")}\n'
                             f'PC 黄金 SSIM：{self.fmt_metric(summary.get("rgb_ssim"))}\n'
                             '真实 FPGA：尚未验证')
        self.run_btn.setEnabled(True)
        self.log_line(f'PASS: 黄金文件已校验：{path}；{desired} 模式，3×1024 测量 + 3×4096 黄金像素')

    @staticmethod
    def fmt_metric(value,unit=''):
        if value is None:return '无参考原图，不能计算'
        try:return f'{float(value):.4f}{(" " + unit) if unit else ""}'
        except (TypeError,ValueError):return '不可用'

    def browse_evidence(self):
        if (self.worker and self.worker.isRunning()) or (self.prepare_worker and self.prepare_worker.isRunning()):return
        base=ROOT/'results'
        p=QFileDialog.getExistingDirectory(self,'选择已有 schemeB_* 板级记录',str(base if base.exists() else ROOT))
        if p:self.show_evidence(Path(p), recorded=True)

    def show_evidence(self,folder:Path,recorded=False):
        try:
            report=json.loads((folder/'board_report.json').read_text(encoding='utf-8'))
            if (report.get('stage')!='6B_scheme_B' or report.get('all_pass') is not True
                or report.get('matched_pixels')!=12288 or report.get('total_pixels')!=12288
                or report.get('origin')!='real FPGA UART result'):
                raise ValueError('不是已成功通过 12,288 像素验证的真实方案 B 板级报告')
            golden_source=report.get('golden_source','')
            golden=Path(golden_source)
            if not golden.is_absolute():
                golden=folder/golden
            if not (golden/'summary.json').is_file():
                if self.golden is None:raise FileNotFoundError('找不到报告引用的黄金数据目录，请先手工加载相应 rgb_gold_* 数据。')
                golden=self.golden
            summary,words,refs=load_golden(golden)
            # Revalidate the raw data instead of trusting report text only.
            for c,gold in zip('rgb',refs):
                actual=(folder/f'{c}_actual_q11_s16.mem')
                if not actual.is_file():raise FileNotFoundError(actual)
                vals=[int(x,16) for x in actual.read_text(encoding='ascii').split()]
                if vals!=gold:raise ValueError(f'{c.upper()} 结果与黄金向量不一致')
            png=folder/'fpga_rgb.png'
            if not png.is_file():raise FileNotFoundError('记录缺少 fpga_rgb.png')
        except Exception as exc:
            QMessageBox.warning(self,'历史记录校验失败',str(exc));return
        self.golden=golden;self.evidence=folder;self.golden_path.setText(str(golden))
        desired=read_mode(golden)
        self.mode.blockSignals(True)
        self.mode.setCurrentIndex(1 if desired==MODE_GRAY else 0)
        self.mode.blockSignals(False)
        for preview,fn in zip(self.previews,['original_rgb.png','direct_rgb.png','golden_rgb.png',None]):
            preview.show_image(golden/fn if fn else png)
            preview.footer.setText('64×64 灰度' if desired==MODE_GRAY else '64×64 RGB')
        self.progress.setValue(100)
        cycles=int(report['total_cycles']);coretime=cycles/50_000_000
        self.metrics.setText(f'固件：{report.get("firmware","RGBB v1")}\n'
                             f'黄金像素：12,288/12,288 bit-exact\n'
                             f'PL 核心周期：{cycles:,}\n'
                             f'PL 核心时间：{coretime:.3f} s\n'
                             f'PSNR：{self.fmt_metric(summary.get("rgb_psnr_db"),"dB")}\n'
                             f'SSIM：{self.fmt_metric(summary.get("rgb_ssim"))}\n'
                             f'模式：{"灰度（三通道重复计算）" if desired==MODE_GRAY else "RGB"}')
        self.status.setText(('灰度有效像素 4096/4096，底层 RGBB 12288/12288；' if desired==MODE_GRAY else 'RGB 12288/12288；')
                            + '真实 FPGA 已通过验证' + ('（读取历史证据）' if recorded else ''))
        self.run_btn.setEnabled(True)
        self.log_line(f'PASS: 12288/12288；证据目录：{folder}')
        for channel in report.get('per_channel',[]):
            self.log_line(f'PASS: {channel["channel"]} 4096/4096；{channel["cycles"]:,} cycles')

    def run_board(self):
        if self.worker and self.worker.isRunning():return
        if self.golden is None:
            QMessageBox.warning(self,'无黄金数据','请先选择本机图片/测量数据并生成黄金，或加载已有黄金目录。')
            return
        port=self.ports.currentText().strip()
        if not port:
            QMessageBox.warning(self,'串口未指定','请先选择 USB-TTL 对应的 COM 端口');return
        out=ROOT/'results'/('schemeB_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
        self.worker=BoardWorker(port,self.golden,out,self)
        self.worker.log_message.connect(self.log_line)
        self.worker.succeeded.connect(self._success)
        self.worker.failed.connect(self._error)
        self.worker.finished.connect(self._finished)
        self.run_btn.setEnabled(False);self.mode.setEnabled(False);self.prepare_btn.setEnabled(False);self.progress.setValue(0)
        self.status.setText('连接真实 RGBB FPGA、上传测量数据并进行自主重建…')
        self.log_line(f'开始真实板级测试：{port}，黄金数据 {self.golden}')
        self.worker.start()

    def _success(self,info):
        self.log_line('ALL TESTS PASSED: RGBB hardware output 12288/12288 bit-exact')
        self.show_evidence(Path(info['directory']))

    def _error(self,error):
        self.status.setText('FAILED：方案 B 板级验证未通过')
        self.log_line('FAILED: '+error)
        QMessageBox.critical(self,'FPGA 任务失败',error)

    def _finished(self):
        self.run_btn.setEnabled(self.golden is not None)
        self.mode.setEnabled(True);self.prepare_btn.setEnabled(True)

    def closeEvent(self,event):
        if (self.worker and self.worker.isRunning()) or (self.prepare_worker and self.prepare_worker.isRunning()):
            QMessageBox.warning(self,'任务执行中','UART 或黄金准备任务尚未完成，请在完成后关闭窗口。')
            event.ignore()
        else:super().closeEvent(event)


def main():
    app=QApplication(sys.argv)
    app.setStyleSheet(STYLE)
    win=Main();win.show()
    return app.exec()

if __name__=='__main__':raise SystemExit(main())
